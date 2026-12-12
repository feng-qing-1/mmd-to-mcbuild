"""上限一致性自检：前端滑块 / 后端夹取 / 管线校验三处必须同为 1024。"""
import io
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pmxvmd2litematic as P  # noqa: E402

ok = True


def check(name, condition, detail=''):
    global ok
    mark = 'PASS' if condition else 'FAIL'
    if not condition:
        ok = False
    print(f'[{mark}] {name}{("  -> " + detail) if detail else ""}')


# --- 1. 常量 ---
check('MAX_HEIGHT 常量 = 1024', P.MAX_HEIGHT == 1024, f'实际 {P.MAX_HEIGHT}')
check('MIN_HEIGHT 常量 = 8', P.MIN_HEIGHT == 8, f'实际 {P.MIN_HEIGHT}')

# --- 2. 夹取函数边界 ---
cases = [
    (8, 8, False),
    (380, 380, False),
    (512, 512, False),
    (1024, 1024, False),
    (1025, 1024, True),
    (2048, 1024, True),
    (4064, 1024, True),
    (10 ** 6, 1024, True),
    (7, 8, True),
    (0, 8, True),
    (-5, 8, True),
    ('abc', 380, True),
    (None, 380, True),
]
for raw, expect, expect_changed in cases:
    got, changed = P._clamp_height(raw)
    check(f'_clamp_height({raw!r}) = {expect}', got == expect and changed == expect_changed,
          f'实际 ({got}, changed={changed})')

# --- 3. 资源预算分档（上限 1024 后最高一档必须能覆盖 1024）---
heap_1024, timeout_1024 = P._ots_resource_budget(1024)
check('1024 档堆 >= 12288 MB', heap_1024 >= 12288, f'实际 {heap_1024}')
check('1024 档超时 >= 3600 秒', timeout_1024 >= 3600, f'实际 {timeout_1024}')
check('小尺寸沿用父进程堆设置', P._ots_resource_budget(380)[0] == 0,
      f'实际 {P._ots_resource_budget(380)[0]}')

# --- 4. 前端滑块 ---
html = io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'gui', 'index.html'), encoding='utf-8').read()
m = re.search(r'id="height"[^>]*min="(\d+)"[^>]*max="(\d+)"', html)
check('前端滑块 min=8 / max=1024', bool(m) and m.group(1) == '8' and m.group(2) == '1024',
      f'实际 {m.groups() if m else "未匹配"}')

presets_all = [int(x) for x in re.findall(r'data-h="(\d+)"', html)]
check('预设按钮全部 <= 1024', all(h <= 1024 for h in presets_all), f'实际 {presets_all}')
check('存在 1024 预设', 1024 in presets_all)
check('不含 2048 预设', 2048 not in presets_all)
check('不含 4064 预设', 4064 not in presets_all)

check('提示文案提到 1024', '上限 1024 格' in html)

# --- 5. 后端夹取 ---
app = io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'gui', 'app.py'), encoding='utf-8').read()
check('app.py 引用管线常量夹取高度',
      'min(pipeline.MAX_HEIGHT' in app and 'max(pipeline.MIN_HEIGHT' in app)
check('app.py 不再硬编码上限数字',
      'min(1024,' not in app and 'min(2048,' not in app and 'min(4064,' not in app)
check('app.py 高度非法值有回落',
      'except (TypeError, ValueError)' in app)

# --- 6. 可执行代码里不再有更高的上限残留 ---
# 说明性注释/文档允许保留历史数字，但夹取/滑块/常量不能再越界
for f, bad in (('pmxvmd2litematic.py', 'MAX_HEIGHT = 2048'),
               ('pmxvmd2litematic.py', 'min(4064'),
               ('gui/app.py', 'min(2048'),
               ('gui/app.py', 'min(4064'),
               ('gui/index.html', 'max="2048"'),
               ('gui/index.html', 'max="4064"')):
    content = io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), f), encoding='utf-8').read()
    check(f'{f} 无生效中的 {bad}', bad not in content)

print()
print('结果:', '全部通过' if ok else '存在失败项')
sys.exit(0 if ok else 1)
