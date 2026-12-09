# 产物格式

三份文件都放在 `$W/`，后一份引用前一份的编号（C 论断、P 段落、S 页）。

## paradigm.md

```markdown
# 范式：<talk 标题>
场合：CoRL 2026 oral，8 min + 2 min Q&A　语言：英文幻灯片 / 英文讲稿　听众：机器人学习同行

## 论断账本
| id | 论断 | 证据 |
|---|---|---|
| C1 | 现有 VLA 在相机位姿偏移 15° 时成功率掉到 20% 以下 | Fig.2, video/shift.mp4 |
| C2 | ... | Tab.1 |

## 类型与原型
contribution: method
先验（`otk arcs --contribution method`，n=…）：中位 18 页；problem 出现 92%，占 12%……；最常见弧：…
archetype: <name> — 选它因为……；次优：<name>，没选因为……

## 段落计划
| P | role | 这一段要落的论断 | 用到 | 页 | 秒 |
|---|---|---|---|---|---|
| P1 | title | ... | — | 1 | 15 |
| P2 | hook | ... | C1 | 1 | 40 |
...
合计：17 页 / 480 秒（目标 480 秒）

## 删掉的论断
- C7：……（理由）
```

## matches.md

```markdown
## P3 gap — 「现有方法没有显式 3D 先验，所以需要 100+ GPU」
查询：`$OTK match "prior feed-forward 3D reconstruction needs huge compute because it lacks 3D priors" --role gap --k 8 --sheets`
| 范例 | 页 | 手法 | 借什么 | 不照搬 |
|---|---|---|---|---|
| neurips2024-oral-97945 MeshFormer | p10-14 | question_as_title, black_box_vs_prior | 用一个反问标题+黑箱对比图引出缺口 | 小黄人素材 |
链接：https://slideslive.com/39031601 （p13 在视频 3:54）
```

## storyboard.json

分镜直接写成 `otk/deck` 的 `storyboard.json`（格式与完整示例见 `$ORAL_PPT_ROOT/otk/deck/README.md`）。
每页的 `notes` 写讲稿（能直接念的句子，包括从页面上删掉的解释）；在 notes 里注明对应段落（P3）和借用手法的范例（talk_id pN），
方便回溯到 matches.md。缺素材时用 `video_todo` 或在 brief.md 里列给作者，不在页面上写 TODO。
