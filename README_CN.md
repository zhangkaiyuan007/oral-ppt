# oral-ppt

[English](README.md) | **简体中文**

`oral-ppt` 是一个面向科研汇报与顶会口头报告（Oral / Spotlight / 组会 / Job Talk）的 Agent Skill 与 Python 工具箱（`otk`）。它的核心目标不是套用设计教科书口号或千篇一律的卡片模板，而是让做出来的幻灯片**像真人研究者认真做出来的 deck**：先按贡献类型与讲法原型规划叙事段落，再在本地 **1,761 份真实顶会 oral 幻灯片库**（覆盖 ICML / ICLR / NeurIPS / CVPR / ICCV / ECCV / RSS，共 26,029 个已标注修辞段落、50,014 页）中逐段匹配真人范例，最后用自带生成器产出可编辑 `.pptx` 并对照 1,533 份真人 deck 的实测分布逐项质检。

## 为什么做这个 Skill

常见 AI 生成 PPT 的通病不在于配色好不好看，而在于**每页一样满、同一副骨架、处处是模型腔**：长句对仗标题、中等大小的图片配几块彩色标签卡片、页底一句重复标题的格言式结论，且整套幻灯片没有任何逐步揭示的构建步骤（build steps）。反过来一味做减法，又会做出每页一张小图加半句标语的另一种整齐划一。

真实的顶会 oral 幻灯片密度高度不均匀：既有近乎无字的整屏结果视频与问题示意，也有直接从论文 PDF 高清裁切的结果大表；标题以短标签为主（真人中位数仅 3 个词）；方法图往往用原生形状专门重画，在 3–6 页里逐块长出。`oral-ppt` 把这套真人实测先验、段落检索、原生图示构建与自动闸门封装成了可复用的 Skill。

## 工作流概览

1. **简报与素材采集（`brief.md`）**：确认会议场合与时长、语言和听众；**优先询问用户是否有自己的实验室/学校 `.pptx` / `.potx` 模板**（没有再选内置预设），并向作者收集只能由作者提供的姓名、机构 logo、演示视频、项目链接/二维码（双盲审稿期可设 `anonymous: true`），绝不编造或留 `TODO` 占位。
2. **范式捕捉（`paradigm.md`）**：建立论文论断与证据账本，调用 `otk arcs` 查询同类型工作的真人页数与角色分布先验，从 [`paradigm/taxonomy.md`](paradigm/taxonomy.md) 选定讲法原型，规划各段时长及需要原生重画的方法图。
3. **段落匹配（`matches.md`）**：对每个段落用 BM25 + `model2vec` 向量混合检索 26,029 个真人段落（`otk match --sheets`），按需从会议官网公开 PDF、SlidesLive 或 YouTube 拉取命中页的缩略图拼版，挑选可借鉴的呈现手法（device）。
4. **分镜编写（`storyboard.json`）**：直接写出 `otk/deck` 分镜与逐页讲稿（`notes`），论文结果图表直接按页码与坐标从论文 PDF 300 DPI 矢量级裁切，方法图用原生可编辑形状分步揭示。
5. **生成、渲染与真人分布质检（`otk deck all`）**：生成 `deck.pptx`，通过 OnlyOffice `x2t`（未装时自动回退 LibreOffice `soffice`）+ Poppler 渲染出 PDF 与逐页 PNG，自动检查 50+ 项真人参照线指标（落在真人 p5–p95 区间内）、模型腔措辞、版式单一性与文字越界重叠缺陷（详见 [`paradigm/envelope/README.md`](paradigm/envelope/README.md)）。

## 安装指南

支持 **Linux** 与 **macOS**（Python ≥ 3.10）。Python 依赖全部是轻量级 CPU 包（`model2vec`、`numpy`、`pillow`、`python-pptx`、`lxml`、`qrcode`、`yt-dlp`），无需安装 PyTorch 或 GPU。

### 第一步：安装系统依赖

- **Poppler**（`pdftoppm`、`pdftotext`、`pdftohtml`、`pdfinfo`）：用于从论文 PDF 高清裁图以及把幻灯片渲染为 PNG（必装）。
- **OnlyOffice Desktop Editors**（推荐，使用其中的 `x2t` 转换器，还原度最高）或 **LibreOffice**（`soffice`，未装 OnlyOffice 时自动回退）：用于把生成的 `.pptx` 渲染为 PDF 做视觉质检（运行 `otk deck render` / `gate` 时需要）。
- **FFmpeg**（可选）：用于截取嵌入视频首帧封面及拉取 YouTube 录像关键帧。

**Ubuntu / Debian：**

```bash
sudo apt update && sudo apt install -y poppler-utils libreoffice ffmpeg
```

**macOS (Homebrew)：**

```bash
brew install poppler ffmpeg
brew install --cask onlyoffice   # 或安装 LibreOffice: brew install --cask libreoffice
```

**Arch Linux：**

```bash
sudo pacman -S poppler libreoffice-fresh ffmpeg
```

> 若 OnlyOffice 安装在非标准路径，可通过环境变量 `export OTK_X2T=/path/to/x2t` 指定。

### 第二步：安装 Skill 与 1,761 份顶会检索库

任选以下两种方式之一即可：

#### 方式一：`git clone` + 一键脚本安装（推荐）

`./install.sh` 会自动创建 `.venv`（优先使用 `uv`，无 `uv` 时自动使用 `python3 -m venv`）、从 GitHub Releases 下载预构建的 1,761 份顶会 oral 检索库与向量索引（`~103 MB`），并将 `oral-ppt` 软链到各主流 Agent 的技能目录：

```bash
git clone https://github.com/zhangkaiyuan007/oral-ppt.git ~/.local/share/oral-ppt
cd ~/.local/share/oral-ppt
./install.sh
```

脚本会自动为以下 Agent 建立技能软链：
- `~/.agents/skills/oral-ppt`（适用 Google Antigravity、Cursor、Windsurf、OpenCode 等通用 Agent）
- `~/.claude/skills/oral-ppt`（适用 Claude Code）
- `~/.codex/skills/oral-ppt`（检测到 `~/.codex` 目录或传入 `--codex` 时自动链接，适用 OpenAI Codex CLI）
- `~/.local/bin/otk`（当 `~/.local/bin` 存在时自动创建命令软链）

可通过 `./install.sh --help` 查看 `--no-link`、`--skip-data`、`--force-data` 等可选参数。

#### 方式二：通过 Skills CLI（`npx skills`）安装

如果你习惯用 `npx skills` 管理技能，可先全局安装技能包，再运行一次内置引导脚本拉取 Python 工具箱与检索库：

```bash
npx skills add zhangkaiyuan007/oral-ppt -g
bash ~/.agents/skills/oral-ppt/scripts/ensure-otk.sh --install
```

即使你只执行了第一行 `npx skills add`，在第一次唤醒 `oral-ppt` 时，Skill 的第 0 步预检也会自动执行 `ensure-otk.sh --install` 完成初始化。

### 第三步：验证安装

运行以下命令确认检索库就绪：

```bash
~/.local/share/oral-ppt/bin/otk stats
```

输出末尾出现 `TOTAL talks=2408 decks=1761 pages=50014` 即表示安装成功。

## 如何使用

安装完成后，在论文目录中打开 Claude Code、Codex、Cursor 或 Antigravity，直接用自然语言调用：

- **从论文制作整套汇报 PPT**：
  > 「用 oral-ppt 帮我把当前目录下的 `paper.pdf` 做成一份 12 分钟的 ICML oral PPT，模板用 `lab-template.pptx`，机器人实验视频在 `videos/` 里。」
- **检索顶会真人是怎么讲某个环节的**：
  > 「参考顶会 oral 的 PPT，看看别人怎么在开场 1 分钟讲清楚已有扩散策略在相机偏移下的失败案例？给我找几个真实范例和拼版图。」
- **诊断并改造已有 PPT**：
  > 「用 oral-ppt 诊断一下我现有的 `draft.pptx`，和真人分布对比看看哪里像 AI 模板腔，帮我重做薄弱段落。」

## `otk` 命令行速查

除交给 Agent 自动调用外，你也可以在终端直接使用 `otk`（设 `OTK=~/.local/share/oral-ppt/bin/otk`）：

```bash
# 查看各会议/年份入库与标注统计
$OTK stats

# 查询经验先验：某类贡献/领域的真人中位页数、各角色出现率与典型位置
$OTK arcs --contribution method --topic "manipulation"

# 段落混合检索（BM25 + 向量；带 --sheets 时自动按需拉取公开课件生成缩略图拼版）
$OTK match "real robot results across tasks" --role results --k 8 --sheets

# 查看单个 talk 的段落切分、逐页文字与对齐的讲者原话
$OTK show icml2024-oral-35440 --text

# 从 storyboard.json 一键生成 deck.pptx、渲染预览图并运行真人分布质检闸门
$OTK deck all ./talk-plan

# 单独度量任意已渲染的 PPT 页面指标并与 1,533 份真人分布对比
$OTK measure ./talk-plan/pages --pdf ./talk-plan/deck.pdf --json
```

- `storyboard.json` 完整字段规范、13 种版式、原生图示语法、分步构建与质检规则见 [`otk/deck/README.md`](otk/deck/README.md)。
- 抓取新一年顶会课件或手动导入 PDF / YouTube 录像扩库的方法见 [`skills/oral-ppt/references/extend-db.md`](skills/oral-ppt/references/extend-db.md)。

## 目录结构

```text
bin/otk                         命令行入口（自动调用项目 .venv）
install.sh                      一键配置 Python 环境、下载检索库并链接各 Agent Skill
otk/                            课件抓取、SQLite FTS5 + model2vec 检索、页面版面度量
otk/deck/                       生成器：storyboard.json -> PPTX -> 渲染 -> 真人分布质检闸门
paradigm/taxonomy.md            受控范式词表（段落角色 / 呈现手法 / 讲法原型 / 贡献类型）
paradigm/labeling-prompt.md     LLM 段落标注规范
paradigm/envelope/              1,533 份真人 oral deck 的各项版面指标分位数分布
paradigm/labels/                1,761 份顶会 oral 的段落级修辞标注 JSON
skills/oral-ppt/                Skill 主文件（SKILL.md、references/、scripts/）
sources/                        各顶会公开幻灯片与录像来源实测记录
```

## 许可证与版权说明

本仓库的源代码、Skill 工作流、范式词表与真人分布统计采用 [MIT License](LICENSE) 开源。

本仓库及 Release 压缩包**不打包分发**原始会议幻灯片 PDF 或原图；当使用 `--sheets` 或 `otk sheet` 查看拼版图时，工具会按需从会议公开页面、SlidesLive 或 YouTube 拉取对应 talk 的缩略图并缓存在本地 `data/decks/`。各报告幻灯片与讲稿版权归原作者及会议所有，仅供个人科研检索与讲法结构参考，制作自己的 PPT 时请勿照搬他人素材内容。
