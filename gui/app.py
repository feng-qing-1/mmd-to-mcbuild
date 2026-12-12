# -*- coding: utf-8 -*-
"""
MMD to MC Build — GUI 壳（M4）
pywebview 原生窗口 + 纯 HTML 单文件界面 + 复用现有转换管线。
运行：python gui/app.py
"""
import os
import sys
import base64
import hashlib
import shutil
import struct
import tempfile
import threading
import time
import urllib.parse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

# [2026-12-12] WebView2 渲染进程沙箱在本机会创建失败（安全软件拦截低完整性子进程），
# 症状：窗口出来了但整片空白，日志报 "Main window failed to start"。
# 实测关闭渲染/GPU 沙箱后 renderer 正常创建、页面完整加载。
# 本程序只加载本地自建页面，不渲染外部内容；setdefault 保证外部自设参数优先。
os.environ.setdefault('WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS', '--no-sandbox --disable-gpu-sandbox')

import webview

# [M4 打包] 两种运行模式：
#   源码模式：gui/ 在 ObjToSchematic 仓库里，一切同历史；
#   打包模式（PyInstaller 冻结）：目录结构
#     <root>/MMD转MC.exe + gui/ + engine/ + runtime/... + exports/
GUI_DIR = os.path.dirname(os.path.abspath(__file__))       # 源码模式: ObjToSchematic\gui
if getattr(sys, 'frozen', False):
    _ROOT = os.path.dirname(sys.executable)                # 免安装包根目录
    GUI_DIR = os.path.join(_ROOT, 'gui')                   # 界面文件（随包）
    REPO_DIR = os.path.join(_ROOT, 'engine')               # 引擎目录（含 pmxvmd2litematic 依赖的资源）
    ROOT_DIR = _ROOT                                       # 成品/日志输出根
else:
    REPO_DIR = os.path.dirname(GUI_DIR)                    # ObjToSchematic\
    ROOT_DIR = os.path.dirname(REPO_DIR)                   # mmdmc\
EXPORT_DIR = os.path.join(ROOT_DIR, 'exports')


def _cache_root():
    """[2026-12-12] 缓存根目录：挪到系统本地应用数据，不再落进 exports/。
    exports/ 是「成品输出目录」，用户打开只该看到 .litematic/.schem；
    VMD 精简副本、预览帧 PNG 这些都是内部缓存，属于可随时重生成的东西。"""
    base = (os.environ.get('LOCALAPPDATA')
            or os.environ.get('TEMP')
            or tempfile.gettempdir())
    root = os.path.join(base, 'MMD2MC', 'cache')
    try:
        os.makedirs(root, exist_ok=True)
    except OSError:                      # 极端情况（权限/盘满）退回系统临时目录
        root = os.path.join(tempfile.gettempdir(), 'MMD2MC_cache')
        try:
            os.makedirs(root, exist_ok=True)
        except OSError:
            pass
    return root


CACHE_DIR = _cache_root()
VMD_THIN_DIR = os.path.join(CACHE_DIR, 'vmd_thin')        # 3D 预览用的 VMD 精简副本
PREVIEW_DIR = os.path.join(CACHE_DIR, 'preview')          # 动作帧预览的 PNG

# [2026-12-12] 缓存不能无边无际长。上限按实测定：
#   单份精简 VMD 约 5MB（30MB 源文件），一次预览帧约 0.6MB。
#   留 6 份 × 5MB ≈ 30MB，正常用起来永远碰不到上限，也不会吃满 C 盘。
CACHE_MAX_FILES = 6          # vmd_thin 最多留几份（按最近使用）
CACHE_MAX_MB = 200           # vmd_thin 总容量硬上限（兜底，防单份超大）


def _prune_vmd_thin():
    """只保留最近用过的 CACHE_MAX_FILES 份精简 VMD，且总量不超 CACHE_MAX_MB。
    都是可重生成的东西，删掉只是下次点 3D 预览多等几秒。"""
    try:
        entries = []
        for name in os.listdir(VMD_THIN_DIR):
            if not name.endswith('_thin.vmd'):
                continue
            p = os.path.join(VMD_THIN_DIR, name)
            try:
                st = os.stat(p)
            except OSError:
                continue
            entries.append((st.st_mtime, st.st_size, p))
        entries.sort(key=lambda t: t[0], reverse=True)     # 新的在前
        total = 0
        for i, (_, size, p) in enumerate(entries):
            total += size
            if i < CACHE_MAX_FILES and total <= CACHE_MAX_MB * 1024 * 1024:
                continue
            for f in (p, p + '.src'):
                try:
                    os.remove(f)
                except OSError:
                    pass
    except OSError:
        pass


def _prune_preview():
    """预览帧 PNG 跨会话没有复用价值（界面每次重新渲染就重写），
    启动时整个清空，避免按模型一个个堆下去。"""
    try:
        if os.path.isdir(PREVIEW_DIR):
            shutil.rmtree(PREVIEW_DIR, ignore_errors=True)
    except OSError:
        pass


def _clean_legacy_caches():
    """老版本把这两个缓存写在 exports\\_vmd_thin、exports\\_preview_cache。
    启动时清掉遗留目录（内容全是可重生成的缓存），免得被误当成品。
    只动这两个固定名字，且只在 exports 下存在时才动。"""
    for name in ('_vmd_thin', '_preview_cache'):
        p = os.path.join(EXPORT_DIR, name)
        if os.path.isdir(p):
            try:
                shutil.rmtree(p)
                print('[GUI] 已清理旧缓存目录: %s' % p, flush=True)
            except OSError:
                pass


try:
    _clean_legacy_caches()
except Exception:
    pass
try:
    _prune_preview()        # 预览帧跨会话无用，启动即清
    _prune_vmd_thin()       # 精简 VMD 按「最近 6 份 + 200MB」两个上限收口
except Exception:
    pass
sys.path.insert(0, REPO_DIR)

import pmxvmd2litematic as pipeline  # noqa: E402


def _thin_vmd_file(src, dst, keep_every=6):
    """按 keep_every 抽稀 VMD 骨骼关键帧（其余段原样复制）。
    首尾帧保留，动画时长不变。返回 True/False。"""
    REC_BONE = 111   # name[15] + frame u32 + pos f32x3 + rot f32x4 + interp[64]
    data = open(src, 'rb').read()
    if len(data) < 54:
        return False
    pos = 50  # 30 magic + 20 model name
    (bone_count,) = struct.unpack_from('<I', data, pos)
    pos += 4
    by_name = {}
    for i in range(bone_count):
        off = pos + i * REC_BONE
        if off + REC_BONE > len(data):
            return False
        key = data[off:off + 15]          # 用原始字节做键，回避编码问题
        (fn,) = struct.unpack_from('<I', data, off + 15)
        by_name.setdefault(key, []).append((fn, off))
    kept = []
    for lst in by_name.values():
        lst.sort(key=lambda t: t[0])
        n = len(lst)
        if n <= keep_every:
            kept.extend(lst)
            continue
        for j in range(0, n, keep_every):
            kept.append(lst[j])
        if (n - 1) % keep_every != 0:
            kept.append(lst[-1])          # 尾帧保留，动画时长不变
    kept.sort(key=lambda t: t[0])
    out = bytearray()
    out += data[:50]
    out += struct.pack('<I', len(kept))
    for _, off in kept:
        out += data[off:off + REC_BONE]
    pos += bone_count * REC_BONE
    # 其余段（morph/camera/light/shadow/IK）不动，原样复制到结尾——
    # 只改骨骼段，后面的段保持字节级一致（包括变长 IK 段）
    out += data[pos:]
    with open(dst, 'wb') as f:
        f.write(out)
    return True


def start_local_server():
    """本地 HTTP 服务：静态文件(gui 目录) + /file?path= 读取模型/贴图。
    3D 实时预览需要 fetch 本地文件，file:// 协议会被 WebView2 拦，必须走 http。"""
    IMG_TYPES = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
                 '.bmp': 'image/bmp', '.gif': 'image/gif', '.tga': 'application/octet-stream'}

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=GUI_DIR, **kw)

        def log_message(self, *a):  # 静默访问日志
            pass

        def do_POST(self):
            # 前端异常落盘（3D 预览的报错 WebView 会吞掉，必须主动送回来）
            if self.path == '/clientlog':
                length = int(self.headers.get('Content-Length', 0))
                body = self.rfile.read(length).decode('utf-8', errors='replace')
                logf = os.path.join(ROOT_DIR, '_client_debug.log')
                with open(logf, 'a', encoding='utf-8') as f:
                    f.write(time.strftime('[%H:%M:%S] ') + body + '\n')
                self.send_response(200)
                self.send_header('Content-Length', '2')
                self.end_headers()
                self.wfile.write(b'ok')
                return
            self.send_error(404)

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == '/file':
                qs = urllib.parse.parse_qs(parsed.query)
                p = (qs.get('path', [''])[0]).replace('\\', '/')
                # 请求日志：排查 3D 预览加载卡住时，看最后一个请求是谁
                try:
                    with open(os.path.join(ROOT_DIR, '_file_access.log'), 'a', encoding='utf-8') as f:
                        f.write('%s %s -> %s\n' % (
                            __import__('time').strftime('%H:%M:%S'),
                            p,
                            'OK' if p and os.path.isfile(p) else 'MISS'))
                except OSError:
                    pass
                if p and os.path.isfile(p):
                    ext = os.path.splitext(p)[1].lower()
                    ctype = IMG_TYPES.get(ext, 'application/octet-stream')
                    try:
                        with open(p, 'rb') as f:
                            data = f.read()
                    except OSError:
                        self.send_error(404)
                        return
                    self.send_response(200)
                    self.send_header('Content-Type', ctype)
                    self.send_header('Content-Length', str(len(data)))
                    self.send_header('Access-Control-Allow-Origin', '*')
                    self.end_headers()
                    self.wfile.write(data)
                else:
                    self.send_error(404)
                return
            super().do_GET()

    httpd = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    port = httpd.server_address[1]
    print('[GUI] local server: http://127.0.0.1:%d/' % port, flush=True)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return port


class Api:
    """暴露给前端 JS 的接口（window.pywebview.api.xxx）"""

    def __init__(self):
        self._log_lines = []
        self._log_pos = 0
        self._busy = False
        self._last_ok = None
        self._preview_status = 'idle'   # idle / running / done / failed
        self._preview_frames = []       # [{'frame':int,'png':path}, ...]
        self._preview_dir = PREVIEW_DIR  # 当前预览输出目录（按模型分子目录）
        self._preview_gen = 0           # [2026-11-07] 预览代数：换模型重置时 +1，
                                        # 渲染中的旧任务完成后不得回填旧图
        # [2026-12-12] 转换进度：512/1024 格要跑 1~5 分钟，界面原来只有滚动日志，
        # 用户容易误判卡死而强关。这里记开始时间，poll 时算出已用时与当前阶段。
        self._job_start = None
        self._job_height = 0

    # ---- VMD 精简（供 3D 实时预览用） ----
    def thin_vmd(self, vmd_path):
        """逐帧烘焙的大型 VMD（几十万关键帧）会让 three.js 构建动画轨道时冻结
        主线程数分钟。按 keep_every 抽稀关键帧（首尾帧保留，姿势无损），
        生成预览专用精简版；正式转换仍用原版。带缓存。"""
        try:
            vmd_path = os.path.abspath(vmd_path)
            if not os.path.isfile(vmd_path):
                return {'ok': False, 'msg': 'VMD 不存在'}
            if os.path.getsize(vmd_path) < 8 * 1024 * 1024:   # 小文件直接用原版
                return {'ok': True, 'path': vmd_path, 'thinned': False}
            cache_dir = VMD_THIN_DIR
            os.makedirs(cache_dir, exist_ok=True)
            base = os.path.splitext(os.path.basename(vmd_path))[0]
            # [2026-12-12] 不同模型目录下往往都叫「动作.vmd」，只按文件名会互相顶掉、
            # 每次预览都重算。加一段源目录短哈希，同名不同源各占一份。
            tag = hashlib.md5(os.path.dirname(vmd_path).encode('utf-8', 'replace')).hexdigest()[:6]
            out = os.path.join(cache_dir, '%s_%s_thin.vmd' % (base, tag))
            stat = os.stat(vmd_path)
            marker = out + '.src'
            if os.path.exists(out) and os.path.exists(marker) \
                    and open(marker).read() == str(stat.st_mtime) + ':' + str(stat.st_size):
                try:
                    os.utime(out, None)      # 刷新「最近使用」时间，供 LRU 淘汰判断
                except OSError:
                    pass
                return {'ok': True, 'path': out, 'thinned': True}
            ok = _thin_vmd_file(vmd_path, out)
            if not ok:
                return {'ok': True, 'path': vmd_path, 'thinned': False}  # 精简失败就用原版
            with open(marker, 'w') as f:
                f.write(str(stat.st_mtime) + ':' + str(stat.st_size))
            _prune_vmd_thin()                # 生成完立刻按上限淘汰旧份，防止越堆越多
            return {'ok': True, 'path': out, 'thinned': True}
        except Exception as e:
            return {'ok': True, 'path': vmd_path, 'thinned': False, 'msg': str(e)}

    # ---- 动作帧预览 ----
    def preview_action(self, pmx, vmd):
        if self._busy or self._preview_status == 'running':
            return {'ok': False, 'msg': '已有任务在运行'}
        if not pmx or not os.path.exists(pmx):
            return {'ok': False, 'msg': '请先选择 PMX 模型'}
        if not vmd:
            return {'ok': False, 'msg': '请先选择 VMD 动作'}
        self._preview_status = 'running'
        self._preview_dir = os.path.join(PREVIEW_DIR, os.path.splitext(os.path.basename(os.path.abspath(pmx)))[0])
        gen = self._preview_gen         # 本任务所属代数；期间被 reset 则结果作废
        self._log_lines.append('[预览] 开始渲染动作帧预览（30 张，约 3 分钟）…')

        def work():
            try:
                # [2026-11-07] 每个模型独立预览子目录：Blender 同名覆盖，无需删除旧图
                # （运行时批量删除会被 WorkBuddy 安全删除钩子拦截挂起线程，实测坑）
                base = os.path.splitext(os.path.basename(os.path.abspath(pmx)))[0]
                pdir = os.path.join(PREVIEW_DIR, base)
                os.makedirs(pdir, exist_ok=True)
                self._preview_dir = pdir
                frames = pipeline.run_preview(
                    os.path.abspath(pmx), os.path.abspath(vmd),
                    pdir, samples=30,
                    log=lambda m: self._log_lines.append('[预览] ' + str(m)))
                if gen != self._preview_gen:
                    self._log_lines.append('[预览] 渲染完成，但期间已换模型，旧结果不入预览窗')
                    return
                if frames:
                    self._preview_frames = frames
                    self._preview_status = 'done'
                    self._log_lines.append('[预览] ✅ 完成，拖动滑块或点播放选姿势')
                else:
                    self._preview_status = 'failed'
                    self._log_lines.append('[预览] ❌ 失败，详见日志')
            except Exception as e:
                if gen == self._preview_gen:
                    self._preview_status = 'failed'
                    self._log_lines.append(f'[预览] ❌ 异常: {type(e).__name__}: {e}')

        threading.Thread(target=work, daemon=True).start()
        return {'ok': True}

    def get_preview_data(self):
        """前端取缩略图（base64 data URL，避开本地文件加载限制）"""
        if self._preview_status != 'done':
            return []
        out = []
        for f in self._preview_frames:
            try:
                b = base64.b64encode(open(f['png'], 'rb').read()).decode('ascii')
                out.append({'frame': f['frame'], 'url': 'data:image/png;base64,' + b})
            except OSError:
                pass
        return out

    def reset_preview(self):
        """[2026-11-07 换模重置] 前端换了模型/动作后调用：清空预览状态，
        旧缩略图不再下发；渲染中的旧任务完成后也不会回填（代数守卫）。"""
        self._preview_gen += 1
        self._preview_status = 'idle'
        self._preview_frames = []
        return True

    # ---- 对话框 ----
    def pick_pmx(self):
        if self._busy:
            return None
        result = webview.windows[0].create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=('PMX 模型 (*.pmx)', '所有文件 (*.*)'),
        )
        return result[0] if result else None

    def pick_vmd(self):
        if self._busy:
            return None
        result = webview.windows[0].create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=('VMD 动作 (*.vmd)', '所有文件 (*.*)'),
        )
        return result[0] if result else None

    # ---- 任务 ----
    def check_memory(self, height, formats):
        """[2026-12-12] 转换前内存体检（A）：前端拿它决定要不要弹确认。
        返回 {avail, est, level: ok|warn|risk}，取不到内存信息时 level 恒为 ok。"""
        try:
            v = pipeline.memory_verdict(height, formats)
            return {'ok': True, 'avail': v['avail'], 'est': v['est'], 'level': v['level']}
        except Exception as e:
            return {'ok': False, 'avail': 0, 'est': 0, 'level': 'ok', 'msg': str(e)}

    def start_job(self, pmx, vmd, frame, height, formats, colour='enhance'):
        if self._busy:
            return {'ok': False, 'msg': '已有任务在运行'}
        if not pmx or not os.path.exists(pmx):
            return {'ok': False, 'msg': '请先选择 PMX 模型文件'}
        if vmd and not os.path.exists(vmd):
            return {'ok': False, 'msg': 'VMD 文件不存在'}

        self._busy = True
        self._log_lines = []
        self._log_pos = 0
        self._job_start = __import__('time').time()
        self._job_height = 0
        frame = max(1, int(frame or 1))
        # [2026-12-12] 色彩增强开关：只接受 'enhance' / 'original'，脏值一律回落到 enhance
        if colour not in ('enhance', 'original'):
            colour = 'enhance'
        # [2026-11-01] 任务审计落盘：每次转换实际收到的参数，排查"转出来的帧不对"类问题
        try:
            with open(os.path.join(ROOT_DIR, '_job_log.txt'), 'a', encoding='utf-8') as f:
                f.write('%s frame=%s height=%s colour=%s vmd=%s\n' % (
                    __import__('time').strftime('%m-%d %H:%M:%S'),
                    frame, height, colour, os.path.basename(vmd) if vmd else 'none'))
        except OSError:
            pass
        # [2026-12-12] 高度夹取改为引用管线常量：上限这个数字已变过 4 次
        # （380→4064→2048→1024），每处硬编码都是一次漏改的机会。
        try:
            _height_int = int(height or 380)   # 空/0/None 回落默认值，与旧行为一致
        except (TypeError, ValueError):
            _height_int = 380
        height = min(pipeline.MAX_HEIGHT, max(pipeline.MIN_HEIGHT, _height_int))
        self._job_height = height
        if formats not in ('litematic', 'schem', 'litematic,schem'):
            formats = 'litematic,schem'

        def work():
            def log(msg):
                for line in str(msg).splitlines():
                    self._log_lines.append(line)
            try:
                os.environ.pop('OTS_INPUT', None)
                ok = pipeline.run_pipeline(
                    os.path.abspath(pmx),
                    os.path.abspath(vmd) if vmd else None,
                    frame, height, formats, log=log, colour=colour)
                self._last_ok = ok
                self._log_lines.append('[GUI] ' + ('✅ 转换成功' if ok else '❌ 转换失败'))
            except Exception as e:
                self._last_ok = False
                self._log_lines.append(f'[GUI] ❌ 异常: {type(e).__name__}: {e}')
            finally:
                self._busy = False

        threading.Thread(target=work, daemon=True).start()
        return {'ok': True, 'msg': '已启动'}

    # [2026-12-12] 从最新日志行里倒推当前处于哪一步。
    # 倒序扫描：后出现的标记覆盖先出现的，所以永远拿到"最近一次"的阶段。
    _STAGE_MARKERS = (
        ('阶段1', '模型处理中'),
        ('Importing', '导入模型'),
        ('阶段2', '体素化中'),
        ('Voxelising', '体素化中'),
        ('Assigning', '配块中'),
        ('Exporting', '导出中'),
        ('Written', '写入文件'),
    )

    def _current_stage(self):
        for line in reversed(self._log_lines[-400:]):
            for key, name in self._STAGE_MARKERS:
                if key in line:
                    return name
        return '准备中'

    def poll(self):
        """前端轮询：返回新增日志 + 状态 + 预览状态 + 转换进度"""
        new = self._log_lines[self._log_pos:]
        self._log_pos = len(self._log_lines)
        running = self._busy
        status = 'running' if running else ('done' if self._last_ok is True else ('failed' if self._last_ok is False else 'idle'))
        # 转换进度：已用时（秒）与当前阶段，仅运行中有意义
        elapsed = 0
        if running and self._job_start:
            elapsed = int(max(0, __import__('time').time() - self._job_start))
        # 预览渲染进度：数当前模型预览目录里已出的 PNG 张数
        pcount = 0
        if self._preview_status == 'running':
            try:
                pcount = len([n for n in os.listdir(self._preview_dir)
                              if n.startswith('preview_f') and n.endswith('.png')])
            except OSError:
                pass
        return {'new': new, 'status': status, 'preview': self._preview_status, 'previewCount': pcount,
                'elapsed': elapsed, 'stage': self._current_stage() if running else '',
                'jobHeight': self._job_height if running else 0}

    def open_exports(self):
        os.makedirs(EXPORT_DIR, exist_ok=True)
        os.startfile(EXPORT_DIR)
        return True


def main():
    # [2026-11-07] stdout 重定向到文件：管道输出无人消费时会写满阻塞，
    # 任何 print() 都可能冻住转换线程（实测坑）。落文件永不阻塞，还能排障。
    _out = open(os.path.join(ROOT_DIR, '_gui_stdout.log'), 'a', buffering=1, encoding='utf-8', errors='replace')
    sys.stdout = _out
    sys.stderr = _out

    api = Api()
    port = start_local_server()
    window = webview.create_window(
        'MMD to MC Build',
        f'http://127.0.0.1:{port}/index.html',
        js_api=api,
        width=1040, height=840,
        min_size=(860, 680),
    )

    # ---- [2026-11-07 拖放支持] ----
    # WebView2 出于安全不把文件路径给 JS；pywebview 的做法是：
    # drop 监听必须经它的 DOM API 注册（num_listeners>0），原生层才会
    # 从 FilesDropped 附加对象里取出真实路径回填 pywebviewFullPath。
    # 页面自己的 addEventListener 拿不到路径，只能当提示用。
    import json as _json

    def on_drop(event):
        # 诊断：确认回调链是否打通
        try:
            files = (event.get('dataTransfer') or {}).get('files') or []
            names = [f.get('name') for f in files]
            paths = [f.get('pywebviewFullPath') for f in files if f.get('pywebviewFullPath')]
            print('[DROP] 收到事件 files=%s names=%s paths=%s' % (len(files), names, paths), flush=True)
            if paths:
                window.evaluate_js('__acceptDroppedFiles(%s)' % _json.dumps(paths))
        except Exception:
            import traceback
            print('[DROP] on_drop 异常:\n' + traceback.format_exc(), flush=True)

    def _setup_dom():
        # 页面加载需要一点时间，注册失败就重试几次
        for _ in range(25):
            try:
                # 注意：EventContainer 是属性式访问（events.drop），不是字典下标
                window.dom.document.events.drop += on_drop
                print('[DOM] drop 监听注册成功', flush=True)
                return
            except Exception:
                import traceback
                print('[DOM] 注册失败重试:\n' + traceback.format_exc(), flush=True)
                threading.Event().wait(0.2)

    webview.start(_setup_dom)


if __name__ == '__main__':
    main()
