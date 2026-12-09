# otk 命令速查

`eval "$(bash <skill_dir>/scripts/ensure-otk.sh)"` 解析出 `$ORAL_PPT_ROOT` 与 `OTK="$ORAL_PPT_ROOT/bin/otk"`（自带 venv；在任何目录都能调用）。所有检索命令都接受这些过滤：
`--venue icml cvpr …`、`--year 2024 2025`、`--contribution <c>`、`--archetype <a>`、`--topic "<子串>"`（匹配标注的 topics）、
`--k N`、`--per-talk N`（同一 talk 最多出几条，默认 1）、`--json`、`--sheets`（为每条命中生成该段页码的拼版图并打印路径；本地还没有缩略图时自动从公开源拉取并缓存）。

| 命令 | 用途 |
|---|---|
| `$OTK stats` | 每个会议/年份：talk 数、有幻灯片的 deck 数、页数、已标注数 |
| `$OTK arcs [--contribution c] [--topic t] [--venue v]` | 范式先验：中位页数、原型/贡献分布、各角色出现率、占比、典型位置（0=开头 1=结尾）、最常见叙事弧（已去掉封面/致谢/目录等导航段；弧非常分散，看出现率和位置为主） |
| `$OTK match "<英文查询>" [--role r …]` | **段落匹配**：BM25 与向量检索做 RRF 融合，按段落返回 |
| `$OTK search "<关键词>" [--role r …]` | 只用 BM25 搜段落；加 `--pages` 改为逐页搜（未标注的 deck 也能搜到） |
| `$OTK show <talk_id> [--pages a-b] [--text]` | talk 元数据、段落表；`--text` 打印逐页文字和讲者原话 |
| `$OTK sheet <talk_id> [--pages a-b] [--cols n]` | 生成拼版图（整套或某几页），打印路径 |

## 写查询

- 用英文，写这段**在做什么事**加上内容：`teaser showing the robot recovering from a pushed-off grasp`，
  比 `robot grasping` 更能命中同角色的段落。向量模型是英文的，中文查询会掉很多。
- 角色过滤是最强的信号。先带 `--role`，命中太少再去掉。
- `--topic` 是子串匹配标注出的 topics（如 `manipulation`、`diffusion`、`3d`、`navigation`），用来看同领域怎么讲；
  `--contribution` 用来看同类型工作（benchmark / analysis / method …）怎么讲。两种视角都看，最好的手法常来自别的领域。
- 命中里的 `devices` 是标注出的呈现手法名，含义查 taxonomy.md。

## 输出字段

`[role] talk_id pA-B (venue year, contribution/archetype)`，之后是 title、headline（这一段落的论断）、summary（画面和讲法）、devices、sheet。
SlidesLive 来源的 talk 在 `show --text` 里每页带 `[spoken]`（讲者原话）；`pages.t_start` 是该页在视频里出现的秒数，
拼链接时用 `video_url`（SlidesLive 页面）并注明时间点。

## 库的现状（2026-11-12）

1761 个真人 deck 全部按 taxonomy v1.0 标注（26029 个段落；9 个蛋白质/分子方向的由 Sonnet 标注，labeler 字段可区分）。
不评分：库里只有中性的角色、手法、原型标签。25 个不是 talk deck 的条目已置 `has_slides=0`，清单在 `paradigm/labels/excluded.json`。
度量单个 deck：`$OTK measure <talk_id 或图片目录> [--pdf deck.pdf] --json`；真人分布在 `$ORAL_PPT_ROOT/paradigm/envelope/`。
