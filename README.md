# image-live-loop

把一张图片用 **Nano Banana 3** 拆解为图层并生成逐像素深度图，设计成 **2 秒无缝循环的连续 2.5D 视差动画**，再转成 **iPhone 实况照片（Live Photo）**。

Turn a single image into semantic layers and a pixel-aligned depth map with Nano Banana 3, animate them as a seamless 2-second continuous 2.5D parallax loop, and export an iPhone Live Photo (`.pvt`). Packaged as a Claude Code skill.

```
image ──prepare──▶ plan.json ──Nano Banana 3──▶ layers + depth ──align──▶ scene.json ──render──▶ loop.mp4 ──▶ .pvt
```

## 前置要求 / Requirements

- macOS，Xcode 命令行工具（`xcode-select --install`），带 libx264 的 `ffmpeg` / `ffprobe`
- **Antigravity CLI（`agy`）**：已交互式登录过一次，并且账号可以使用 **Nano Banana 3**。生图调用已经集成在 `scripts/nb3.py` 里，不需要其他 skill
- `uv`（可选，没有时会改用 `python3 -m venv`）
>  **还没搞定gemini？** 联系 微信 L0wiQ-UsEr

## 安装 / Install

```bash
git clone https://github.com/vibe-motion/live ~/.claude/skills/image-live-loop
~/.claude/skills/image-live-loop/setup.sh
```

`setup.sh` 会创建 `.runtime/`：一个装好 numpy / pillow / opencv / makelive 的 Python 虚拟环境，以及编译好的 AVFoundation Live Photo 写入工具。

## 使用 / Usage

在 Claude Code 里直接说「把这张图拆图层做成 2 秒循环的 live 图」就会触发这个 skill。也可以手动运行：

```bash
SK=~/.claude/skills/image-live-loop; PY=$SK/.runtime/venv/bin/python
$PY $SK/scripts/prepare.py photo.jpg proj        # 1. 裁到 Nano Banana 3 支持的比例
#  2. 编写 proj/plan.json（见 references/layer-planning.md）
$PY $SK/scripts/gen_layers.py proj               # 3. Nano Banana 3 并行拆层 + 生成深度图（自动重试）
$PY $SK/scripts/align.py proj                    # 4. 对齐、提取逐层深度场，生成 scene.json 草稿
#  5. 编辑 proj/scene.json（见 references/motion-recipes.md）
$PY $SK/scripts/render.py proj                   #    -> proj/out/loop.mp4
$PY $SK/scripts/make_live.py proj                # 6. -> proj/out/proj.pvt
```

把整个 `.pvt` 包隔空投送到 iPhone，就会以实况照片存进「照片」。

## 目录 / Layout

| 路径 | 内容 |
|---|---|
| `SKILL.md` | skill 入口和工作流程 |
| `scripts/nb3.py` | 通过 `agy` 调用 Nano Banana 3（Python API + CLI，带重试和透明度校验） |
| `scripts/prepare.py` · `gen_layers.py` · `align.py` · `render.py` · `make_live.py` | 流水线各步骤 |
| `scripts/livephoto/` | 视频转 Live Photo 模块（ffmpeg 转码、原生元数据写入、打包 `.pvt`、校验） |
| `references/` | 拆层规划、动效参数手册、Nano Banana 3 使用说明 |
