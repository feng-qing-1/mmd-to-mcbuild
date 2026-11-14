# -*- coding: utf-8 -*-
"""
pmxvmd2litematic —— M3 全链路：PMX(+VMD动作选帧) → GLB → 体素化 → litematic

用法：
  python pmxvmd2litematic.py <PMX路径> [VMD路径] [帧号]
  例：python pmxvmd2litematic.py 知更鸟.pmx idle.vmd 30

依赖：
  - Blender 5.x + mmd_tools（复用上任务验证过的环境）
  - ObjToSchematic 源码（本目录 ObjToSchematic\\，npm install 已完成）

输出：exports\\<模型名>.litematic
"""
import os, re, sys, json, shutil, struct, zlib, subprocess, tempfile

# ============ [M4 打包] 路径解析：兼容"源码运行"与"PyInstaller 打包"两种模式 ============
# 打包后的目录结构（免安装压缩包）：
#   <root>/MMD转MC.exe        ← PyInstaller 主程序
#   <root>/gui/               ← 界面页面与 three.js 库
#   <root>/engine/            ← ObjToSchematic 引擎（src/tools/res/node_modules）
#   <root>/runtime/blender/   ← 便携 Blender（blender.exe 直接位于此或其下一层）
#   <root>/runtime/node/      ← 便携 Node（node.exe/npx.cmd 直接位于此）
#   <root>/exports/           ← 成品输出
# 源码模式：本文件就在 ObjToSchematic 仓库根，行为与历史一致。
_FROZEN = getattr(sys, 'frozen', False)
_APP_ROOT = os.path.dirname(sys.executable) if _FROZEN else os.path.dirname(os.path.abspath(__file__))

def _find_bundled(rel, exe):
    """在包内 runtime/<rel> 下找 exe：先直查，再兼容一层版本子目录。"""
    base = os.path.join(_APP_ROOT, 'runtime', rel)
    if not os.path.isdir(base):
        return None
    direct = os.path.join(base, exe)
    if os.path.exists(direct):
        return direct
    for name in sorted(os.listdir(base)):
        p = os.path.join(base, name, exe)
        if os.path.exists(p):
            return p
    return None

if _FROZEN:
    OTS_DIR = os.environ.get('OTS_ENGINE_DIR') or os.path.join(_APP_ROOT, 'engine')
else:
    OTS_DIR = os.path.dirname(os.path.abspath(__file__))  # 工具已在 ObjToSchematic 仓库根目录内

MMDTOOL_MODULES = ["mmd_tools", "bl_ext.blender_org.mmd_tools", "bl_ext.user_default.blender_mmd_tools"]

# [2026-11-14] 打包版（无控制台）下，Blender/npx 子进程会在 Windows 上弹黑框 CMD 窗口，
# 统一压掉：CREATE_NO_WINDOW 只隐藏窗口，不影响 stdout/stderr 重定向与管道。
_SUBPROC_FLAGS = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0

BLENDER_CANDIDATES = [
    # [M4 打包] 包内便携版优先（若存在），其次本机安装位置
    os.path.join(_APP_ROOT, 'runtime', 'blender', 'blender.exe'),
    r"D:/Program Files/Blender Foundation/Blender 5.2/blender.exe",
    r"C:/Program Files/Blender Foundation/Blender 5.2/blender.exe",
    r"C:/Program Files/Blender Foundation/Blender 4.5/blender.exe",
]

def find_blender():
    env_b = os.environ.get('OTS_BLENDER')
    if env_b and os.path.exists(env_b):
        return env_b
    b = _find_bundled('blender', 'blender.exe')
    if b:
        return b
    for c in BLENDER_CANDIDATES:
        if os.path.exists(c):
            return c
    for d in os.environ.get('PATH', '').split(os.pathsep):
        p = os.path.join(d, 'blender.exe')
        if os.path.exists(p):
            return p
    return None

def _with_node_path(env):
    """[M4 打包] 把包内便携 Node 前置到 PATH，使 npx/node 解析到包内版本。
    优先级：OTS_NODE_DIR 环境变量 > 包内 runtime/node > 沿用系统 PATH。"""
    n = os.environ.get('OTS_NODE_DIR')
    if not (n and os.path.exists(n)):
        found = _find_bundled('node', 'node.exe')
        n = os.path.dirname(found) if found else None
    if n and os.path.isdir(n):
        env['PATH'] = n + os.pathsep + env.get('PATH', '')
        env['OTS_NODE_DIR_ACTIVE'] = n
    return env

def _with_blender_home(env):
    """[M4 打包] 给 Blender 子进程指定用户资源目录（扩展/插件搜索位置）。
    mmd_tools 随包放在 <root>/runtime/blender_home/extensions/blender_org/mmd_tools，
    配合 --factory-startup + addon_enable(module='bl_ext.blender_org.mmd_tools') 启用。
    本机源码模式（无该目录）不干预，沿用用户已装的扩展。"""
    home = os.path.join(_APP_ROOT, 'runtime', 'blender_home')
    if os.path.isdir(home):
        env['BLENDER_USER_RESOURCES'] = home
    return env

# ============ Blender 无头脚本（基于 v4 验证版，新增 VMD 段有注释标记） ============
BLENDER_PY = r'''
import bpy, os, sys, json, struct
# [M3] 参数顺序：PMX, VMD(可空字符串), 帧号, OUT_DIR
PMX, VMD, FRAME, OUT_DIR = sys.argv[-4], sys.argv[-3], int(sys.argv[-2]), sys.argv[-1]
os.makedirs(OUT_DIR, exist_ok=True)
os.chdir(os.path.dirname(PMX))  # 相对路径贴图才能读到

def _tex_has_alpha(path):
    with open(path, 'rb') as f:
        head = f.read(33)
    if head[:8] == b'\x89PNG\r\n\x1a\n':
        return head[25] in (4, 6)
    if head[:2] == b'\xff\xd8':
        return False
    if head[:2] == b'BM':
        return int.from_bytes(head[28:30], 'little') == 32
    return True

bpy.ops.wm.read_factory_settings(use_empty=True)
ok = False
for m in __MODS__:
    try:
        bpy.ops.preferences.addon_enable(module=m)
        ok = True
        break
    except Exception:
        pass
if not ok:
    print("[FATAL] 无法启用 mmd_tools"); sys.exit(1)

imp = None
if hasattr(bpy.ops, 'mmd_tools') and hasattr(bpy.ops.mmd_tools, 'import_model'):
    imp = bpy.ops.mmd_tools.import_model
elif hasattr(bpy.ops, 'import_scene') and hasattr(bpy.ops.import_scene, 'mmd'):
    imp = bpy.ops.import_scene.mmd
if imp is None:
    print("[FATAL] 找不到 MMD 导入算子"); sys.exit(1)

kw = {'filepath': PMX}
props = imp.get_rna_type().properties.keys()
if 'types' in props: kw['types'] = {'MESH', 'ARMATURE'}
if 'scale' in props: kw['scale'] = 0.08
if 'log_level' in props: kw['log_level'] = 'WARNING'
try:
    imp(**kw)
except Exception:
    imp(filepath=PMX)
print("[OK] PMX imported")
bpy.context.view_layer.update()

# ==== [M3 新增] VMD 动作导入与选帧 ====
if VMD and VMD.lower() != 'none':
    vmd_op = None
    if hasattr(bpy.ops, 'mmd_tools') and hasattr(bpy.ops.mmd_tools, 'import_vmd'):
        vmd_op = bpy.ops.mmd_tools.import_vmd
    elif hasattr(bpy.ops, 'import_scene') and hasattr(bpy.ops.import_scene, 'mmd_vmd'):
        vmd_op = bpy.ops.import_scene.mmd_vmd
    if vmd_op is None:
        print("[FATAL] 找不到 VMD 导入算子"); sys.exit(1)
    vprops = vmd_op.get_rna_type().properties.keys()
    vkw = {'filepath': VMD}
    if 'scale' in vprops: vkw['scale'] = 0.08
    if 'log_level' in vprops: vkw['log_level'] = 'WARNING'
    try:
        vmd_op(**vkw)
    except Exception:
        vmd_op(filepath=VMD)
    print("[OK] VMD imported:", os.path.basename(VMD))

    scene = bpy.context.scene
    # [2026-11-01 帧号偏移修正] mmd_tools 导入 VMD 时把第 N 帧摆到 Blender 的
    # N + frame_current(1) + frame_margin(5) 帧（见 mmd_tools importer.py:
    # frame = k.frame_number + frame_start + frame_margin）。
    # 之前直接 frame_set(FRAME) 取的是 VMD 第 FRAME-6 帧 → 预览与成品姿势对不上。
    # 动态求偏移：动作最早关键帧的 Blender 位置 − VMD 文件最早骨骼帧号。
    import struct as _struct
    def _vmd_min_frame(p):
        d = open(p, 'rb').read()
        if len(d) < 54: return 0
        (n,) = _struct.unpack_from('<I', d, 50)
        mn = None; off = 54
        for _i in range(n):
            if off + 111 > len(d): break
            (fn,) = _struct.unpack_from('<I', d, off + 15)
            mn = fn if mn is None else min(mn, fn)
            off += 111
        return mn if mn is not None else 0
    _act = None
    for _o in bpy.data.objects:
        if _o.type == 'ARMATURE' and _o.animation_data and _o.animation_data.action:
            _act = _o.animation_data.action; break
    _mn_b = 0
    if _act:
        _first = [fcu.keyframe_points[0].co[0] for fcu in _act.fcurves if len(fcu.keyframe_points)]
        if _first: _mn_b = min(_first)
    OFFSET = int(round(_mn_b)) - _vmd_min_frame(VMD)
    print("[OK] VMD frame offset =", OFFSET)

    scene.frame_set(1)
    # 逐帧步进：驱动骨骼关键帧插值 + 刚体物理结算逐帧烘焙
    TARGET = FRAME + OFFSET          # VMD 第 FRAME 帧 → Blender 第 TARGET 帧
    step_end = max(2, min(TARGET, 4000))
    for f in range(2, step_end + 1):
        scene.frame_set(f)
        bpy.context.view_layer.update()
    scene.frame_set(TARGET)
    bpy.context.view_layer.update()
    print("[OK] pose set at blender frame", TARGET, "(vmd frame", FRAME, ")")

# ==== [2026-11-08 姿势烘焙（关键修复）] ====
# 实测（三帧几何差异仅 43 块）：export_apply 不应用骨架修改器——Blender glTF
# 导出器把 Armature 修改器特例跳过（留给蒙皮通道），而我们 export_skins=False，
# 结果无论选哪帧，GLB 里的都是绑定姿势。这里显式把当前帧姿势烘进顶点：
# 用评估后的网格（含骨骼变形+物理+形态键）替换原数据，解除骨架绑定，
# 让 GLB 成为纯静态模型，OTS 体素化拿到的就是真实姿势。
deps = bpy.context.evaluated_depsgraph_get()
_baked = 0
for _o in list(bpy.data.objects):
    if _o.type != 'MESH': continue
    if getattr(_o, 'mmd_type', '') in ('RIGID_BODY', 'JOINT', 'TRACK_TARGET'): continue
    _oe = _o.evaluated_get(deps)
    _me = bpy.data.meshes.new_from_object(_oe)
    _o.modifiers.clear()
    _o.data = _me
    if _o.parent is not None and _o.parent.type == 'ARMATURE':
        _mw = _o.matrix_world.copy()
        _o.parent = None
        _o.matrix_world = _mw
    _o.vertex_groups.clear()
    _baked += 1
bpy.context.view_layer.update()
print("[OK] pose baked into", _baked, "meshes")
# ==== [姿势烘焙结束] ====
# ==== [M3 新增结束] ====

# ---- 主贴图真源 = texture_rel_path（PMX 自带）----
img_by_name = {}
for im in bpy.data.images:
    if im.filepath:
        img_by_name.setdefault(os.path.basename(bpy.path.abspath(im.filepath)).lower(), im)

HELPER = ('toon', 'sphere', 'sph', 'spa', 'spec', 'shadow', 'highlight')
def pick_from_nodes(mat):
    cands = []
    def walk(nodes):
        for n in nodes:
            if n.type == 'TEX_IMAGE' and n.image: cands.append(n.image)
            if getattr(n, 'node_tree', None): walk(n.node_tree.nodes)
    if mat.node_tree: walk(mat.node_tree.nodes)
    good = [im for im in cands if not any(h in (im.filepath or '').lower() for h in HELPER)]
    pool = good or cands
    return max(pool, key=lambda im: (im.size[0]*im.size[1] if im.size else 0)) if pool else None

os.makedirs('_bake_tmp', exist_ok=True)
mapping = {}
for mat in bpy.data.materials:
    mmd = getattr(mat, 'mmd_material', None)
    img = None
    if mmd is not None:
        rel = getattr(mmd, 'texture_rel_path', None)
        if rel:
            img = img_by_name.get(os.path.basename(rel.replace('\\','/')).lower())
    if img is None or getattr(img, 'size', [0])[0] == 0:
        img = pick_from_nodes(mat) or img

    alpha = 1.0
    if mmd is not None:
        try: alpha = float(mmd.alpha)
        except Exception:
            try: alpha = float(mmd.diffuse_color[3])
            except Exception: alpha = 1.0

    additive = False
    if mmd is not None:
        rel = getattr(mmd, 'texture_rel_path', '') or ''
        base = os.path.basename(rel.replace('\\', '/')).lower()
        additive = 'spa' in base or 'sph' in base

    tex_alpha = False
    if img and img.filepath:
        src_abs = bpy.path.abspath(img.filepath)
        if os.path.exists(src_abs):
            tex_alpha = _tex_has_alpha(src_abs)
        if alpha < 0.99 and not tex_alpha:
            stem = os.path.splitext(os.path.basename(src_abs))[0]
            bake_name = f"{stem}_a{int(round(alpha*100)):02d}.png"
            try:
                w, h = img.size
                px = list(img.pixels)
                n = len(px) // 4
                for i in range(n):
                    px[i*4+3] = px[i*4+3] * alpha
                ni = bpy.data.images.new('bake_' + mat.name, w, h, alpha=True)
                ni.pixels = px
                ni.filepath_raw = os.path.join('_bake_tmp', bake_name)
                ni.file_format = 'PNG'
                ni.save()
                new_img = bpy.data.images.load(bpy.path.abspath(ni.filepath_raw))
                img = new_img
                tex_alpha = True
                print("[OK] baked:", bake_name)
            except Exception as e:
                print("[WARN] bake failed:", mat.name, e)

    mapping[mat.name] = {"tex": os.path.basename(bpy.path.abspath(img.filepath)) if img and img.filepath else '',
                         "alpha": alpha, "tex_alpha": tex_alpha, "additive": additive}

    mat.use_nodes = True
    nt = mat.node_tree; nt.nodes.clear()
    outn = nt.nodes.new('ShaderNodeOutputMaterial'); outn.location = (500, 0)
    bsdf = nt.nodes.new('ShaderNodeBsdfPrincipled'); bsdf.location = (200, 0)
    if img:
        tex = nt.nodes.new('ShaderNodeTexImage'); tex.image = img; tex.location = (-200, 0)
        nt.links.new(tex.outputs['Color'], bsdf.inputs['Base Color'])
        try: img.colorspace_settings.name = 'sRGB'
        except Exception: pass
        bsdf.inputs['Base Color'].default_value = (1.0, 1.0, 1.0, 1.0)
    else:
        dc = None
        try: dc = mmd.diffuse_color
        except Exception: pass
        c = (dc[0], dc[1], dc[2]) if dc else (1.0, 1.0, 1.0)
        bsdf.inputs['Base Color'].default_value = (c[0], c[1], c[2], 1.0)
    bsdf.inputs['Metallic'].default_value = 0.0
    bsdf.inputs['Roughness'].default_value = 0.5
    nt.links.new(bsdf.outputs['BSDF'], outn.inputs['Surface'])
print("[OK] materials rebuilt:", len(bpy.data.materials))
json.dump(mapping, open(os.path.join(OUT_DIR, '_matmap.json'), 'w', encoding='utf-8'), ensure_ascii=False)

# ---- 排除物理刚体与加算发光层；仅留第一套 UV；平滑着色 ----
additive_names = {n for n, i in mapping.items() if i.get('additive')}
if additive_names:
    import bmesh
    removed_faces = 0
    for o in [o for o in bpy.data.objects if o.type == 'MESH']:
        me = o.data
        bad = {i for i, m in enumerate(me.materials) if m and m.name in additive_names}
        if not bad:
            continue
        bm = bmesh.new()
        bm.from_mesh(me)
        faces = [f for f in bm.faces if f.material_index in bad]
        removed_faces += len(faces)
        if faces:
            bmesh.ops.delete(bm, geom=faces, context='FACES')
        bm.to_mesh(me)
        bm.free()
    print("[OK] additive glow faces removed:", removed_faces)
    bpy.ops.object.mode_set(mode='OBJECT')

bpy.ops.object.select_all(action='DESELECT')
mesh_objs = []
for o in bpy.data.objects:
    if o.type != 'MESH': continue
    if getattr(o, 'mmd_type', '') in ('RIGID_BODY', 'JOINT', 'TRACK_TARGET'): continue
    mesh_objs.append(o)
for o in mesh_objs:
    me = o.data
    for uv in list(me.uv_layers)[1:]:
        me.uv_layers.remove(uv)
    for p in me.polygons:
        p.use_smooth = True
    o.select_set(True)
if mesh_objs:
    bpy.context.view_layer.objects.active = mesh_objs[0]
print("[OK] export meshes:", len(mesh_objs))

# ---- OBJ 导出 ----
obj_path = os.path.join(OUT_DIR, os.path.splitext(os.path.basename(PMX))[0] + ".obj")
exp = getattr(bpy.ops.wm, 'obj_export', None) or getattr(bpy.ops.export_scene, 'obj', None)
kw = {'filepath': obj_path, 'path_mode': 'COPY'}
eprops = exp.get_rna_type().properties.keys()
if 'selected_only' in eprops:    kw['selected_only'] = True
if 'export_materials' in eprops: kw['export_materials'] = True
if 'export_animation' in eprops: kw['export_animation'] = False
if 'apply_modifiers' in eprops:  kw['apply_modifiers'] = True
if 'export_uv' in eprops:        kw['export_uv'] = True
if 'export_normals' in eprops:   kw['export_normals'] = True
if 'export_smooth_groups' in eprops: kw['export_smooth_groups'] = True
if 'forward_axis' in eprops:     kw['forward_axis'] = 'NEGATIVE_Z'
if 'up_axis' in eprops:          kw['up_axis'] = 'Y'
exp(**kw)
print("[OK] OBJ exported")

# ---- GLB 导出 ----
# [2026-11-08 更正] export_apply 并不烘焙骨架修改器（Blender 特例跳过），
# 姿势固化靠上方的"姿势烘焙"段（评估网格替换顶点），这里只管出文件。
glb_path = os.path.join(OUT_DIR, os.path.splitext(os.path.basename(PMX))[0] + ".glb")
gexp = bpy.ops.export_scene.gltf
geprops = gexp.get_rna_type().properties.keys()
gkw = {'filepath': glb_path, 'export_format': 'GLB', 'use_selection': True,
       'export_apply': True, 'export_yup': True}
if 'export_skins' in geprops:       gkw['export_skins'] = False
if 'export_morph' in geprops:       gkw['export_morph'] = False
if 'export_morphs' in geprops:      gkw['export_morphs'] = False
if 'export_animations' in geprops:  gkw['export_animations'] = False
if 'export_texcoords' in geprops:   gkw['export_texcoords'] = True
if 'export_normals' in geprops:     gkw['export_normals'] = True
if 'export_materials' in geprops:   gkw['export_materials'] = 'EXPORT'
if 'export_image_format' in geprops: gkw['export_image_format'] = 'AUTO'
if 'export_colors' in geprops:      gkw['export_colors'] = False
if 'export_extras' in geprops:      gkw['export_extras'] = False
if 'export_cameras' in geprops:     gkw['export_cameras'] = False
if 'export_lights' in geprops:      gkw['export_lights'] = False
gexp(**gkw)
print("[OK] GLB exported")
print("=== BLENDER_DONE ===")
'''

# ============ [M4] 动作帧预览：无头渲染缩略图 ============
PREVIEW_PY = r'''
import bpy, os, sys, json
PMX, VMD, OUT_DIR, SAMPLES = sys.argv[-4], sys.argv[-3], sys.argv[-2], int(sys.argv[-1])
os.chdir(os.path.dirname(PMX))

bpy.ops.wm.read_factory_settings(use_empty=True)
ok = False
for m in __MODS__:
    try:
        bpy.ops.preferences.addon_enable(module=m)
        ok = True
        break
    except Exception:
        pass
if not ok:
    print("[FATAL] mmd_tools 启用失败"); sys.exit(1)

imp = None
if hasattr(bpy.ops, 'mmd_tools') and hasattr(bpy.ops.mmd_tools, 'import_model'):
    imp = bpy.ops.mmd_tools.import_model
elif hasattr(bpy.ops, 'import_scene') and hasattr(bpy.ops.import_scene, 'mmd'):
    imp = bpy.ops.import_scene.mmd
kw = {'filepath': PMX}
props = imp.get_rna_type().properties.keys()
if 'types' in props: kw['types'] = {'MESH', 'ARMATURE'}
if 'scale' in props: kw['scale'] = 0.08
if 'log_level' in props: kw['log_level'] = 'WARNING'
try:
    imp(**kw)
except Exception:
    imp(filepath=PMX)
print("[OK] PMX imported")

frame_end = 60
if VMD and VMD.lower() != 'none':
    vmd_op = None
    if hasattr(bpy.ops, 'mmd_tools') and hasattr(bpy.ops.mmd_tools, 'import_vmd'):
        vmd_op = bpy.ops.mmd_tools.import_vmd
    elif hasattr(bpy.ops, 'import_scene') and hasattr(bpy.ops.import_scene, 'mmd_vmd'):
        vmd_op = bpy.ops.import_scene.mmd_vmd
    vprops = vmd_op.get_rna_type().properties.keys()
    vkw = {'filepath': VMD}
    if 'scale' in vprops: vkw['scale'] = 0.08
    if 'log_level' in vprops: vkw['log_level'] = 'WARNING'
    try:
        vmd_op(**vkw)
    except Exception:
        vmd_op(filepath=VMD)
    print("[OK] VMD imported")
    # [2026-11-01 帧号偏移修正] 同转换脚本：mmd_tools 把 VMD 第 N 帧摆在
    # Blender 第 N+偏移 帧，缩略图采样必须加偏移，标签换算回 VMD 帧号，
    # 否则"缩略图选的帧"和"3D 预览/转换用的帧"对不上。
    import struct as _struct
    def _vmd_min_frame(p):
        d = open(p, 'rb').read()
        if len(d) < 54: return 0
        (n,) = _struct.unpack_from('<I', d, 50)
        mn = None; off = 54
        for _i in range(n):
            if off + 111 > len(d): break
            (fn,) = _struct.unpack_from('<I', d, off + 15)
            mn = fn if mn is None else min(mn, fn)
            off += 111
        return mn if mn is not None else 0
    _act = None
    for _o in bpy.data.objects:
        if _o.type == 'ARMATURE' and _o.animation_data and _o.animation_data.action:
            _act = _o.animation_data.action; break
    _mn_b = 0
    if _act:
        _first = [fcu.keyframe_points[0].co[0] for fcu in _act.fcurves if len(fcu.keyframe_points)]
        if _first: _mn_b = min(_first)
    OFFSET = int(round(_mn_b)) - _vmd_min_frame(VMD)
    print("[OK] VMD frame offset =", OFFSET)
    frame_end = int(bpy.context.scene.frame_end)
print("[OK] frame_end =", frame_end)

# 相机：正面对准模型（MMD 朝 -Y），构图按模型实际包围盒自适应
import mathutils
bpy.context.view_layer.update()
minb, maxb = mathutils.Vector((9e9,)*3), mathutils.Vector((-9e9,)*3)
mesh_count = 0
for o in bpy.data.objects:
    # 排除物理刚体等辅助对象，保留所有真实网格（mmd_type 有多种值，不能只留空串）
    if o.type == 'MESH' and getattr(o, 'mmd_type', '') not in ('RIGID_BODY', 'JOINT', 'TRACK_TARGET'):
        mesh_count += 1
        for c in o.bound_box:
            w = o.matrix_world @ mathutils.Vector(c)
            minb = mathutils.Vector(map(min, minb, w))
            maxb = mathutils.Vector(map(max, maxb, w))
print("[OK] framing meshes:", mesh_count)
center = (minb + maxb) / 2
height = max((maxb - minb).y, 0.5)
cam_data = bpy.data.cameras.new('Cam')
cam = bpy.data.objects.new('Cam', cam_data)
bpy.context.collection.objects.link(cam)
dist = height * 2.0
cam.location = (center.x, center.y - dist, center.z)
direction = center - cam.location
cam.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()
cam_data.lens = 35
bpy.context.scene.camera = cam

scene = bpy.context.scene
scene.render.engine = 'BLENDER_WORKBENCH'
scene.display.shading.light = 'STUDIO'
scene.display.shading.color_type = 'TEXTURE'
scene.display.shading.show_shadows = False
scene.render.resolution_x = 240
scene.render.resolution_y = 320
scene.render.film_transparent = False
scene.world = bpy.data.worlds.new('W') if scene.world is None else scene.world
scene.world.color = (0.92, 0.95, 0.92)

results = []
HAS_VMD = VMD and VMD.lower() != 'none'
b_start = (OFFSET + 1) if HAS_VMD else 1     # OFFSET 之前是 mmd_tools 塞的默认姿势帧
for i in range(SAMPLES):
    b = b_start + round(i * (max(frame_end - b_start, 1)) / max(SAMPLES - 1, 1)) if SAMPLES > 1 else b_start
    scene.frame_set(b)
    bpy.context.view_layer.update()
    # [2026-11-01] 标签 = VMD 帧号（= Blender 帧 − 偏移），与转换端、3D 预览一致
    vmd_f = (b - OFFSET) if HAS_VMD else b
    out = os.path.join(OUT_DIR, 'preview_f%04d.png' % vmd_f)
    scene.render.filepath = out
    bpy.ops.render.render(write_still=True)
    results.append({'frame': vmd_f, 'png': out})
    print("[OK] preview blender frame", b, "(vmd frame", vmd_f, ")")
print("=== PREVIEW_DONE ===")
'''

def run_preview(pmx, vmd, out_dir, samples=8, log=print):
    """[M4] 渲染动作帧预览缩略图。返回 [{'frame':int,'png':path}, ...] 或 None。"""
    blender = find_blender()
    if not blender:
        log("[错误] 找不到 blender.exe")
        return None
    pmx, vmd = os.path.abspath(pmx), (os.path.abspath(vmd) if vmd else 'none')
    # [R10 坑] out_dir 必须转绝对路径：Blender 脚本内部会 chdir 到模型目录，
    # 相对路径会被解析到模型目录旁边，导致"渲染成功但文件消失"
    out_dir = os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    # [2026-11-07] 不再删除旧预览图：调用方按模型分子目录 + Blender 同名覆盖。
    # （运行时批量 os.remove 会被 WorkBuddy 安全删除钩子拦截挂起线程，实测坑）
    # 脚本写固定本地路径：%TEMP% 里新生成的 .py 会被杀毒实时扫描锁定，
    # 导致 Blender 偶发读到空脚本静默退出（实测坑）
    pyf = os.path.join(out_dir, '_preview_script.py')
    logf = pyf + '.log'
    with open(pyf, 'w', encoding='utf-8') as f:
        f.write(PREVIEW_PY.replace('__MODS__', json.dumps(MMDTOOL_MODULES)))
    try:
        # Windows 下 Blender 输出走管道（capture_output）有概率丢内容，改为日志文件；
        # 实测同代码偶发在收尾阶段提前退出（原因未查明）——因此收成果只认 PNG 文件，
        # 帧号已由 Blender 直接编进文件名（preview_f0030.png）
        out = ''
        for attempt in (1, 2):
            with open(logf, 'w', encoding='utf-8', errors='replace') as f:
                subprocess.run([blender, '--background', '--factory-startup', '--python', pyf, '--',
                                pmx.replace('\\', '/'),
                                (vmd.replace('\\', '/') if vmd != 'none' else 'none'),
                                out_dir.replace('\\', '/'), str(samples)],
                               stdout=f, stderr=subprocess.STDOUT, timeout=900,
                               env=_with_blender_home(os.environ.copy()),
                               creationflags=_SUBPROC_FLAGS)
            out = open(logf, encoding='utf-8', errors='replace').read()
            got = []
            for name in os.listdir(out_dir):
                m = re.match(r'preview_f(\d+)\.png$', name)
                if m:
                    got.append({'frame': int(m.group(1)),
                                'png': os.path.join(out_dir, name)})
            if len(got) >= samples:
                got.sort(key=lambda s: s['frame'])
                return got[:samples]
            if attempt == 1:
                log(f"[警告] 预览渲染只出了 {len(got)}/{samples} 张（Blender 偶发提前退出），自动重试…")
        log("[错误] 预览渲染失败（已重试），日志尾部：")
        log('\n'.join(out.splitlines()[-8:]))
        return None
    finally:
        # [2026-11-07] 保留脚本与日志不删除（排障用；运行时删除会被安全钩子挂起）
        pass

def _tga_to_png(src, dst):
    data = open(src, 'rb').read()
    id_len, cmap_type, img_type = data[0], data[1], data[2]
    w = data[12] | (data[13] << 8)
    h = data[14] | (data[15] << 8)
    bpp, desc = data[16], data[17]
    if img_type not in (2, 10) or bpp not in (24, 32):
        raise ValueError(f"TGA type={img_type} bpp={bpp} 不支持")
    bytes_pp = bpp // 8
    pos = 18 + id_len
    total = w * h
    pixels = bytearray()
    if img_type == 2:
        pixels = bytearray(data[pos:pos + total * bytes_pp])
    else:
        while len(pixels) < total * bytes_pp:
            hdr = data[pos]; pos += 1
            count = (hdr & 0x7F) + 1
            if hdr & 0x80:
                pixels += bytes(data[pos:pos + bytes_pp]) * count; pos += bytes_pp
            else:
                pixels += data[pos:pos + count * bytes_pp]; pos += count * bytes_pp
    raw = bytearray()
    row_bytes = w * bytes_pp
    for y in range(h):
        src_y = y if (desc & 0x20) else h - 1 - y
        row = pixels[src_y * row_bytes:(src_y + 1) * row_bytes]
        raw.append(0)
        for x in range(w):
            i = x * bytes_pp
            b, g, r = row[i], row[i+1], row[i+2]
            raw += bytes((r, g, b, row[i+3])) if bytes_pp == 4 else bytes((r, g, b))
    def chunk(tag, payload):
        return struct.pack('>I', len(payload)) + tag + payload + \
               struct.pack('>I', zlib.crc32(tag + payload) & 0xFFFFFFFF)
    png = (b'\x89PNG\r\n\x1a\n'
           + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6 if bytes_pp == 4 else 2, 0, 0, 0))
           + chunk(b'IDAT', zlib.compress(bytes(raw), 6)) + chunk(b'IEND', b''))
    open(dst, 'wb').write(png)
    return bytes_pp == 4

def patch_mtl(mtl_path, obj_path=None):
    mtl = open(mtl_path, encoding='utf-8', errors='replace').read()
    out_dir = os.path.dirname(mtl_path)
    used_mats = None
    if obj_path and os.path.exists(obj_path):
        used_mats = set(re.findall(r'^usemtl (.+)$',
                                   open(obj_path, encoding='utf-8', errors='replace').read(), flags=re.M))
    blocks = re.split(r'(?=^newmtl )', mtl, flags=re.M)
    fixed = []
    for blk in blocks:
        m = re.match(r'^newmtl (\S+)', blk)
        if m and used_mats is not None and m.group(1) not in used_mats:
            continue
        if 'map_Kd' in blk:
            blk = re.sub(r'^Kd [\d. ]+$', 'Kd 1.000000 1.000000 1.000000', blk, flags=re.M)
            blk = re.sub(r'^d [\d.]+$', 'd 1.000000', blk, flags=re.M)
        fixed.append(blk)
    open(mtl_path, 'w', encoding='utf-8').write(''.join(fixed))

def fix_glb(glb_path, matmap):
    data = open(glb_path, 'rb').read()
    assert data[:4] == b'glTF'
    jl = struct.unpack('<I', data[12:16])[0]
    j = json.loads(data[20:20 + jl])
    off = 20 + jl
    if off % 4: off += 4 - off % 4
    bclen = struct.unpack('<I', data[off:off + 4])[0]
    bin_data = data[off + 8: off + 8 + bclen]
    blend = 0
    for ma in j.get('materials', []):
        info = matmap.get(ma.get('name', ''))
        if info and info.get('tex_alpha'):
            ma['alphaMode'] = 'BLEND'
            blend += 1
        else:
            ma.pop('alphaMode', None)
        ma['doubleSided'] = True
    jout = json.dumps(j, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    jout += b' ' * ((4 - (len(jout) % 4)) % 4)
    bin_out = bin_data + b'\x00' * ((4 - (len(bin_data) % 4)) % 4)
    total = 12 + 8 + len(jout) + 8 + len(bin_out)
    out = (struct.pack('<4sII', b'glTF', 2, total)
           + struct.pack('<II', len(jout), 0x4E4F534A) + jout
           + struct.pack('<II', len(bin_out), 0x004E4942) + bin_out)
    open(glb_path, 'wb').write(out)
    return blend, len(out)

def blender_stage(pmx, vmd, frame, out_dir):
    """阶段1：Blender 无头转换 PMX(+VMD) → GLB/OBJ + 材质后处理"""
    blender = find_blender()
    if not blender:
        raise SystemExit("找不到 blender.exe，请检查 BLENDER_CANDIDATES")
    pmx = os.path.abspath(pmx)
    if not os.path.exists(pmx):
        raise SystemExit(f"PMX 不存在: {pmx}")
    if vmd:
        vmd = os.path.abspath(vmd)
        if not os.path.exists(vmd):
            raise SystemExit(f"VMD 不存在: {vmd}")
    base = os.path.splitext(os.path.basename(pmx))[0]

    # 同预览：避开 %TEMP% 杀软扫描坑
    pyf = os.path.join(out_dir, '_convert_script.py')
    logf = pyf + '.log'
    with open(pyf, 'w', encoding='utf-8') as f:
        f.write(BLENDER_PY.replace('__MODS__', json.dumps(MMDTOOL_MODULES)))
    try:
        # Windows 下 Blender 输出走管道（capture_output）有概率丢内容，改为日志文件
        with open(logf, 'w', encoding='utf-8', errors='replace') as f:
            subprocess.run([blender, '--background', '--factory-startup', '--python', pyf, '--',
                            pmx.replace('\\', '/'),
                            (vmd.replace('\\', '/') if vmd else 'none'),
                            str(frame),
                            out_dir.replace('\\', '/')],
                           stdout=f, stderr=subprocess.STDOUT, timeout=1200,
                           env=_with_blender_home(os.environ.copy()),
                           creationflags=_SUBPROC_FLAGS)
        out = open(logf, encoding='utf-8', errors='replace').read()
        if 'BLENDER_DONE' not in out:
            print("[错误] Blender 转换失败，日志尾部：")
            print('\n'.join(out.splitlines()[-12:]))
            return False
        for line in out.splitlines():
            if line.startswith(('[OK]', '[WARN]')):
                print("  ", line)
    finally:
        # [2026-11-07] 保留脚本与日志不删除（排障用；运行时删除会被安全钩子挂起）
        pass

    matmap = json.load(open(os.path.join(out_dir, '_matmap.json'), encoding='utf-8'))
    mtl_path = os.path.join(out_dir, base + '.mtl')
    if os.path.exists(mtl_path):
        mtl = open(mtl_path, encoding='utf-8', errors='replace').read()
        for tex in sorted({i['tex'] for i in matmap.values() if i.get('tex')}):
            if tex.lower().endswith('.tga'):
                src = os.path.join(out_dir, tex)
                dst = tex.rsplit('.', 1)[0] + '.png'
                if os.path.exists(src):
                    try:
                        _tga_to_png(src, os.path.join(out_dir, dst))
                        # [2026-11-07] 保留原 TGA 不删（运行时删除会被安全钩子挂起）
                        mtl = mtl.replace('map_Kd ' + tex, 'map_Kd ' + dst)
                    except Exception as e:
                        print(f"  [警告] {tex} 转换失败: {e}")
        open(mtl_path, 'w', encoding='utf-8').write(mtl)
        patch_mtl(mtl_path, os.path.join(out_dir, base + '.obj'))

    glb_path = os.path.join(out_dir, base + '.glb')
    if os.path.exists(glb_path):
        blend, size = fix_glb(glb_path, matmap)
        print(f"  GLB: {size/1024/1024:.2f} MB，透明材质 BLEND {blend} 个")
    return True

def ots_stage(glb_path, height):
    """阶段2：OTS headless 体素化 → litematic + schem 双格式（环境变量传参）"""
    env = os.environ.copy()
    env['OTS_INPUT'] = os.path.abspath(glb_path).replace('\\', '/')
    env['OTS_HEIGHT'] = str(height)
    # [M3] 双格式导出 + 1.21.11 原生数据版本（4671，2025-12-09 发布）
    env['OTS_FORMATS'] = 'litematic,schem'
    env['OTS_DATAVERSION'] = '4671'
    r = subprocess.run(['npx', 'ts-node', '--files', './tools/run-headless.ts'],
                       cwd=OTS_DIR, env=_with_node_path(env), capture_output=True, text=True,
                       timeout=1200, encoding='utf-8', errors='replace', shell=True,
                       creationflags=_SUBPROC_FLAGS)
    out = (r.stdout or '') + (r.stderr or '')
    tail = '\n'.join(out.splitlines()[-8:])
    print(tail)
    return 'Written:' in out

def run_pipeline(pmx, vmd=None, frame=1, height=380, formats='litematic,schem', log=print, work_dir=None):
    """[M4] 可编程入口：GUI/EXE 直接调用，print 输出通过 log 回调转发。
    返回 True=成功。
    [2026-11-14] work_dir：中间文件目录（GLB/OBJ 等）。缺省时——打包模式写入程序
    exports 区，不再在用户模型旁产生 <模型>_OTS上传 文件夹（用户要求）；源码 CLI
    模式保持旧行为（模型旁生成，便于直接查看中间产物）。"""
    base = os.path.splitext(os.path.basename(pmx))[0]
    if work_dir:
        out_dir = os.path.join(work_dir, base + "_OTS上传")
    elif _FROZEN or os.environ.get('OTS_WORK_DIR'):
        # [2026-11-14] 打包模式：中间文件（GLB/OBJ/贴图）写入系统临时目录，由系统回收；
        # 不在用户模型旁产生 <模型>_OTS上传 文件夹，exports 里最终只留投影文件。
        # 刻意不做运行时删除（本机安全删除钩子会挂起线程，R10 坑）。
        out_dir = os.path.join(tempfile.gettempdir(), 'mmdmc_work', base + "_OTS上传")
    else:
        out_dir = os.path.join(os.path.dirname(os.path.abspath(pmx)), base + "_OTS上传")
    os.makedirs(out_dir, exist_ok=True)

    log(f"=== 阶段1：Blender（PMX={os.path.basename(pmx)}, VMD={os.path.basename(vmd) if vmd else '无'}, 帧={frame}）===")
    if not blender_stage(pmx, vmd, frame, out_dir):
        return False
    glb = os.path.join(out_dir, base + '.glb')
    if not os.path.exists(glb):
        log("[错误] GLB 未生成")
        return False

    log(f"=== 阶段2：OTS 体素化（高度 {height} 格，格式 {formats}）===")
    env_extra = {
        'OTS_INPUT': os.path.abspath(glb).replace('\\', '/'),
        'OTS_HEIGHT': str(height),
        'OTS_FORMATS': formats,
        'OTS_DATAVERSION': '4671',
    }
    env = os.environ.copy()
    env.update(env_extra)
    r = subprocess.run(['npx', 'ts-node', '--files', './tools/run-headless.ts'],
                       cwd=OTS_DIR, env=_with_node_path(env), capture_output=True, text=True,
                       timeout=1200, encoding='utf-8', errors='replace', shell=True,
                       creationflags=_SUBPROC_FLAGS)
    out = (r.stdout or '') + (r.stderr or '')
    for line in out.splitlines()[-10:]:
        log(line)
    ok = 'Written:' in out
    log("[完成] 成品在 mmdmc\\exports\\ 下" if ok else "[错误] OTS 阶段失败")
    return ok

def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    pmx = sys.argv[1]
    vmd = sys.argv[2] if len(sys.argv) >= 3 and sys.argv[2].lower() != 'none' else None
    frame = int(sys.argv[3]) if len(sys.argv) >= 4 else 1
    height = int(sys.argv[4]) if len(sys.argv) >= 5 else 380
    formats = sys.argv[5] if len(sys.argv) >= 6 else 'litematic,schem'

    run_pipeline(pmx, vmd, frame, height, formats)

if __name__ == '__main__':
    main()
