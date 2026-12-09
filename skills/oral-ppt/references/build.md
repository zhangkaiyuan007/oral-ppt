# 生成与检查（otk/deck）

完整说明在 `$ORAL_PPT_ROOT/otk/deck/README.md`（storyboard.json 格式、版式、图示、构建步骤、检查、规划与措辞规则）。
写分镜前先读它的「What the planner must get from the author」「Planning rules」两节。

## 命令

```bash
$OTK deck build  "$W"   # storyboard.json -> deck.pptx（身份信息缺失、占位符、素材文件缺失时拒绝）
$OTK deck render "$W"   # OnlyOffice x2t（或 LibreOffice soffice）+ pdftoppm -> deck.pdf + pages/p-NN.png
$OTK deck gate   "$W"   # 真人参照线 + 模型腔 + 版式单一 + 渲染缺陷，写 gate.json，失败时非零退出
$OTK deck all    "$W"
```

## 向作者要什么

**用户自己的模板**（.pptx / .potx 或以前的 deck：照它设 `style`，没有再用预设），作者与机构（带上标）、讲者、会议与年份、机构/实验室/会议 logo、项目链接或二维码、邮箱、机器人 rollout 视频、实验平台或团队照片。
**缺了就问，不编造，不留占位。** 论文在匿名期就设 `"anonymous": true`（封面只放标题，不写 "Anonymous submission"）。
晚于今年的会议年份需要 `"venue_confirmed": true`。

## 版式与外观

- 版式：title、figure、full、pair、grid、statement、section、number、bullets、table、diagram、video、closing。
- 论文图表用 `{"pdf", "page", "bbox"}` 直接从论文 PDF 截取，保留论文字体；只截要讲的那几行几列。
- 方法图用 `diagram` 原生重画（4–10 个节点、两三种颜色、缩略图或 token 行），逐步长出 3–6 页。
- 外观先照用户自己的模板设 `style`（颜色、字体、标题栏、页脚、角标 logo）；没有模板才用 `style.preset`：plain / rule / banner / purple（紫色标题栏 + 细页脚）/ dark / lab / serif。

## 修正规则

看相的问题只做减法：删元素、缩短、放大焦点、拆分或合并页。密度不够时可以补回真实内容（贴论文图表、加引用）。
**加框、色带、标签、图标永远不是修法。** 不要交给 ppt-master / nature-paper2ppt。

## 已知限制

- 渲染优先用 OnlyOffice `x2t`（未安装时自动回退 LibreOffice `soffice`），未在 PowerPoint/Keynote 里验证视频点击播放和半透明变暗。
- 中文字体需系统已安装对应字体（如 Noto Sans CJK / Microsoft YaHei），否则渲染器会用替代字体。
- 图示没有曲线箭头和公式；连线可能穿过图下标签，虚线框可能没包住图下文字（待修）。
