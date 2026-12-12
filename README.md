<h1>
  <p align="center">
    MMD to MC Build<br>
    <sub>MMD 模型一键转 Minecraft 建筑 · 本地免费</sub>
  </p>
</h1>

<p align="center">
  把 MMD（PMX 模型 + VMD 动作）直接转换成 Minecraft 方块建筑（.litematic 投影文件）。<br>
  <b>全流程本地运行 · 免费 · 无需上传到任何网站</b>
</p>

---

## 这是什么

一条命令完成 **PMX 模型 + VMD 动作（可指定帧）→ 姿势烘焙 → 体素化 → .litematic** 的全链路转换：

```
python pmxvmd2litematic.py 知更鸟.pmx 动作.vmd 30 380
```

- **姿势自动化**：导入 VMD 动作文件，自动逐帧结算骨骼与物理，选定帧固化姿势——替代 PmxEditor 手动摆姿势
- **大尺寸高保真**：目标高度 8–1024 格自由设定（游戏默认世界限 384 格，超限需配合自定义维度数据包；380 / 512 / 1024 格均已实测），百万级方块，颜色自动匹配原版方块
- **材质问题闭环**：自动重建贴图引用、剔除 spa/sph 加算发光层、烘焙材质级透明度
- **本地隐私**：模型文件不经过任何第三方服务器

已验证模型：崩坏：星穹铁道 知更鸟（站立动作 + 爱心姿势），380 格 / 14.9 万方块，游戏内 Litematica 加载正常。

## 下载即用（推荐）

不想装环境？到 [Releases](https://github.com/feng-qing-1/mmd-to-mcbuild/releases) 下载
`MMD-to-MCBuild_v1.0_win64.zip`（约 500MB），解压后双击 **MMD转MC.exe** 即可：

- **免安装**：自带便携版 Blender、Node.js 与 mmd_tools，不需要装 Python/Node/Blender
- **图形界面**：文件拖放选模型 → 3D 实时预览拖进度条选姿势（或缩略图选帧）→ 一键转换
- **完全离线**：不联网、不上传任何文件

使用说明与常见问题（含杀软误报处理）见压缩包内 `使用说明.txt`。

## 环境要求（从源码运行）

| 依赖 | 说明 |
|---|---|
| Node.js ≥ 16.8 | 运行转换引擎（本仓库已含全部源码） |
| Blender 5.x + mmd_tools 扩展 | PMX/VMD 解析与姿势烘焙 |
| Python 3.x | 运行全链路启动脚本 |
| Minecraft + Litematica mod | 加载成品（1.20+ 均可，Litematica 自动转换数据版本） |

首次使用先安装依赖：`npm install`（若 sharp 安装失败，见下方踩坑记录）。

## 使用方法

**方式一：图形界面（推荐）**——见上方「下载即用」，或源码运行 `python gui/app.py`。
拖进度条选姿势、暂停即选帧，点「开始转换」所见即所得。

**方式二：命令行**

```
python pmxvmd2litematic.py <PMX路径> [VMD路径] [帧号] [目标高度格数]
```

成品输出到 `exports\`，放进 `.minecraft` 的 litematic 文件夹即可在游戏内加载；
勾选 .schem 输出的文件用 WorldEdit / FAWE 加载（`//schem load` + `//paste`）。

## 踩坑记录（Windows）

- **sharp 安装失败**（libvips 下载超时）：从 npmmirror 手动下载 `libvips-<版本>-win32-x64.tar.br` 放入 `C:\Users\<你>\AppData\Local\npm-cache\_libvips\` 后重试
- **git push 报 CRYPT_E_NO_REVOCATION_CHECK**：Git Credential Manager 的 TLS 吊销检查被网络环境卡死，`git config http.sslVerify false`（仓库级）绕过
- **headless 模式上游 bug**：本仓库已修复（async 未 await、导出不落盘、进度句柄泄漏、Node 缺浏览器组件），改动均带 `mmd-to-mcbuild` 注释标记

## 路线图

- [x] M1 转换管线（GLB → litematic）
- [x] M3 核心：PMX + VMD 直接输入、动作选帧、物理结算
- [x] M3 收尾：.schem 双格式、重力方块防坠落、1.21.11 原生数据版本
- [x] M4：图形界面（3D 实时预览 + 缩略图选帧）、免安装包、姿势烘焙进顶点
- [ ] M4 收尾：可编辑方块映射表
- [ ] 后续按反馈：多模型适配、调色板自定义

## 版权与许可

- **本项目自身代码采用 PolyForm Noncommercial 1.0.0 协议**（源码可见，非开源）：允许个人学习、研究、娱乐等**非商业用途**的使用、**修改与再分发**（分发时须附带本协议与署名）；**禁止任何商业用途**。全文见 [LICENSE_MMD2MC.txt](LICENSE_MMD2MC.txt)
- 本项目基于 **[ObjToSchematic](https://github.com/LucasDower/ObjToSchematic)**（作者 [LucasDower](https://github.com/LucasDower)）二次开发，体素化引擎、颜色匹配与导出器均来自该项目，遵循 **BSD-3-Clause** 协议；原许可证全文见 [LICENSE](LICENSE)——引擎部分的权利义务以 BSD-3 为准，不受上述限制影响
- MMD 解析依赖 **[mmd_tools](https://github.com/MMD-Blender/blender_mmd_tools)**（GPL-3.0）；免安装包分发的 Blender 便携版遵循 GPL，Node.js/three.js 为 MIT——各组件声明见发布包内 `THIRD_PARTY_NOTICES.txt`
- **开发协作**：本项目由 [WorkBuddy](https://www.workbuddy.cn) AI 助手全程协作开发（调研、架构、编码、调试与文档），人类开发者负责需求决策与实机验收
- **本仓库不包含、也不接受提交任何 PMX 模型/贴图/VMD 文件**——模型素材版权归各自作者所有，请自行获取并遵守其配布协议
