# 扩库：加会议、年份或单个 deck

库在 `$ORAL_PPT_ROOT/`（`$OTK` = 其中的 `bin/otk`）。去哪找某个会议的 slides/视频，先查 `$ORAL_PPT_ROOT/sources/` 下的
`robotics.md` 和 `vision.md`。所有抓取命令都可中断重跑：页面有缓存，已入库的 deck 会跳过。

## 1. 入库

| 来源 | 命令 |
|---|---|
| 会议虚拟站点（icml / iclr / neurips / cvpr / iccv / eccv / wacv） | `$OTK harvest-virtual <venue> <year>` 抓 oral 列表、元数据和公开的 slides PDF |
| SlidesLive（ICML/ICLR/NeurIPS 的 oral 页几乎都嵌了；ECCV 的需登录） | `$OTK harvest-slideslive --venue <v> --year <y>`：没有 PDF 的 talk 取逐页幻灯片图 + 字幕；有 PDF 的只补字幕 |
| 只有录像（RSS / CoRL / IROS / ICRA / CVPR 录像） | `$OTK add-youtube --id <venue><year>-oral-<slug> --venue … --year … --title "…" --url <YouTube> [--start hh:mm:ss --end hh:mm:ss]`；批量用 `--jsonl`（每行一个 `{id, venue, year, title, url, start?, end?}`），session 长视频按 YouTube chapters 切 |
| 作者主页 / 别人发来的 PDF | `$OTK add --id … --venue … --year … --title "…" --pdf <文件>` 或 `--slides-url <pdf 链接>` |

批量脚本：`bin/harvest-all.sh`（各会议虚拟站点，每个 host 一个串行循环）、`bin/harvest-slideslive.sh`。日志在 `logs/`。
`add-youtube` 的切页原理：1 fps 抽帧，画面稳定 ≥3 s 记一页（取最后一帧，动画 build 已完成），不稳定 ≥4 s 记成一个 `[video clip]`，
连续的摄像机画面（讲者、观众、Q&A）合成一页 `[camera …]`。页文字为空，讲者原话在 `spoken`。

## 2. 标注

新 deck 入库后还没有段落，`match` 找不到它们，只有 `search --pages` 能搜到。标注规范是
`$ORAL_PPT_ROOT/paradigm/labeling-prompt.md`，按它做：

1. `$OTK export --unlabeled --sheets --n 10 --out <批次文件>`（或 `--ids …`）。
2. 逐个 deck 打开拼版图、读文字和讲者原话，写出标注 JSON。
3. `$OTK import-labels <标注文件> --labeler llm:<模型名>`；有 `REJECT` 就按提示改（页码要从 p1 连续铺到最后一页，名字必须在 taxonomy 里），重跑到 0 rejected。

量大时（几十个 deck 以上）用 Workflow 并行，每个 agent 一批 8–12 个 deck，各自导出、标注、导入。

## 3. 更新向量

`$OTK embed`（增量，只算新段落）。之后 `match` 就能用到新段落。最后 `$OTK stats` 确认 llm_labeled 数涨了。
