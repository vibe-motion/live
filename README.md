# image-live-loop

把一张图片用 **Nano Banana 3** 拆解为图层并生成逐像素深度图，设计 **2–3 秒的 2.5D 分层动画**（视差运镜为主时做无缝循环；氛围/叙事/人像向优先自然单程运镜、光影与细节动效），再转成 **iPhone 实况照片（Live Photo）**。

Turn a single image into semantic layers and a pixel-aligned depth map with Nano Banana 3, animate them into a 2–3 second 2.5D motion clip (seamless loop when a parallax move is the main animation; natural one-shot motion for atmospheric, portrait, or cinematic scenes), and export an iPhone Live Photo (`.pvt`). Packaged as a Claude Code skill.

```
image ──prepare──▶ plan.json ──Nano Banana 3──▶ layers + depth ──align──▶ scene.json ──render──▶ live.mp4 / loop.mp4 ──▶ .pvt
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

在 Claude Code 里直接说「把这张图拆图层做成 live 图」或「做成 2 秒循环的 2.5D 视差 live 图」就会触发这个 skill。也可以手动运行：

```bash
SK=~/.claude/skills/image-live-loop; PY=$SK/.runtime/venv/bin/python
$PY $SK/scripts/prepare.py photo.jpg proj        # 1. 裁到 Nano Banana 3 支持的比例
#  2. 编写 proj/plan.json（见 references/layer-planning.md）
$PY $SK/scripts/gen_layers.py proj               # 3. Nano Banana 3 并行拆层 + 生成深度图（自动重试）
$PY $SK/scripts/align.py proj                    # 4. 对齐、提取逐层深度场，生成 scene.json 草稿
#  5. 编辑 proj/scene.json（见 references/motion-recipes.md；按需选 loop: true 视差循环或 loop: false 氛围单程）
$PY $SK/scripts/render.py proj                   #    -> proj/out/loop.mp4 (loop: true) 或 proj/out/live.mp4 (loop: false)
$PY $SK/scripts/make_live.py proj                # 6. 自动读取最新输出 -> proj/out/proj.pvt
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
