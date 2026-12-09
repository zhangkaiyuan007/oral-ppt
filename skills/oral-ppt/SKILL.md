---
name: oral-ppt
description: Plan and build a research-talk deck that looks like a real researcher made it — first capture the content's paradigm (contribution type, talk archetype, paragraph plan), match every planned paragraph against a local database of ~1760 real top-venue oral decks with transcripts (ICML/ICLR/NeurIPS/CVPR/ICCV/ECCV/RSS), then build the PPTX with the project's own builder and gate it against the measured human distribution. Use when the user wants to make or rework a conference oral / spotlight / 组会 / job-talk PPT; asks how top orals present X or wants similar oral talks found (找类似的 oral、参考顶会 oral 的 ppt、oral 怎么讲、范式、段落匹配); or wants the oral slides database searched or extended.
---

# oral-ppt

目标是**像真人认真做的** deck，其次才是逻辑更好。参照物是库里真人 deck 的实际分布（包括标签式标题、直接贴的论文图、几页 bullet），
不是设计教科书。真人 deck 不评分、不筛选，都是参照。AI deck 的问题是「每页一样满、一样的骨架、处处是模型腔」，
不是「不够简洁」——一味做减法会做出另一种整齐划一。

- 库与工具：运行 `eval "$(bash <本 skill 目录>/scripts/ensure-otk.sh --install)"` 获取 `$ORAL_PPT_ROOT` 与 `$OTK`（`$ORAL_PPT_ROOT/bin/otk`），命令见 [references/otk.md](references/otk.md)。
- 词表（role / device / archetype / contribution）唯一来源：`$ORAL_PPT_ROOT/paradigm/taxonomy.md`（机器版 `taxonomy.json`）。规划时只用其中的名字。
- 会议时长与节奏：[references/venues.md](references/venues.md)；真人参照线与 AI 特征：[references/talk-craft.md](references/talk-craft.md)；
  生成与检查：[references/build.md](references/build.md)（细节在 `$ORAL_PPT_ROOT/otk/deck/README.md`）。
- 工作目录：源材料在论文项目目录里时可用 `<论文目录>/output/oral-ppt/`，否则用当前目录下 `talk-plan/`。下文 `$W` 指它。

## 分支

| 用户要的 | 走哪几步 |
|---|---|
| 做一份新 talk / 改造一份 talk | 0 → 1 → 2 → 3 → 4 → 5 |
| 只想看「顶会 oral 怎么讲 X」 | 0 → 3（把问题当成一个段落） |
| 诊断已有的 PPT | 0 → 1 → 2（逐页归段，和先验对比）→ 3（只对弱段落找范例）；渲染后用 `$OTK measure` 与真人分布对比 |
| 扩库 | [references/extend-db.md](references/extend-db.md) |

## 0. 预检

先执行 `eval "$(bash <本 skill 目录>/scripts/ensure-otk.sh --install)"`（若尚未拉取工具箱或检索库会自动初始化），再跑 `$OTK stats`，看各会议年份的 deck 数和 `llm_labeled`。全部已标注时 `match`/`arcs` 可用；新入库未标注的 deck 只能 `search --pages`。

## 1. 简报与素材

写 `$W/brief.md`：场合与时长（查 venues.md；查不到只问这一项）、幻灯片与讲稿语言、听众、源材料清单。
**先问用户有没有自己的模板**：实验室 / 学校的 .pptx 或 .potx、或者以前讲过的一份 deck。有就照它的配色、字体、标题样式、页脚和 logo 设置
`style`；没有再从 build.md 的预设里挑一个接近的，并告诉用户选了哪个。不要替用户假定机构或模板。
同时列**只能由作者提供的东西**（见 build.md「向作者要什么」）：作者与机构、讲者、logo、项目链接/二维码、机器人视频、实验平台或团队照片。缺的**问作者**，不编造、不留占位；论文还在匿名期就在分镜里声明 `anonymous: true`。
**完成标准**：brief.md 每个字段有值，时长是具体分钟数，模板已问过（有或没有），缺的素材已向用户列出。

## 2. 范式捕捉

产物 `$W/paradigm.md`，格式见 [references/formats.md](references/formats.md)。

1. **论断账本**：列出能讲的每个论断（C1…）及证据（图/表/视频/定理）。
2. **贡献类型**：taxonomy 的 contributions 选一个。
3. **先验**：`$OTK arcs --contribution <c>`，领域样本够再加 `--topic "<领域词>"`。看中位页数、各角色出现率、占比和典型位置。
   真人的叙事弧非常分散（最常见的完整弧也只占个位数），所以参考的是「哪些段几乎必有、放在哪」，不是套一条弧。
4. **讲法原型**：taxonomy 的 archetypes 选一个（只看正文怎么组织，开场算 hook），写清理由和放弃的次优原型。
5. **段落计划**：P1…Pn，每段 role、要落的论断、用到的账本条目、页数（含构建步骤）与秒数。页数按 venues.md 的真人节奏换算。
   同时标出**为这次 talk 自己画的图**：至少把方法图用原生形状重画并逐步长出来，最好再有一张问题示意或简化结果——
   全靠论文截图是生成 deck 最大的破绽。

**完成标准**：每条论断要么进了段落、要么写明删掉的理由；秒数之和与时长差 ≤10%；名字都在 taxonomy 里。

## 3. 段落匹配

对每个段落：

1. 写一条**英文**查询，描述这段在做的事和内容，如 `why prior diffusion policies fail under camera shift, shown with failure videos`。
2. `$OTK match "<查询>" --role <role> --k 8 --sheets`；再分别加 `--topic` 或 `--contribution` 看同领域、同类型。命中少时依次去掉 `--topic` → `--role` → `search --pages`。
3. **打开前 3–5 个命中的拼版图**（`sheet:` 路径）。没看过图的命中不能当范例。细看用 `$OTK show <id> --pages a-b --text`（SlidesLive 来源带讲者原话）。
4. 每段选 1–3 个范例记到 `$W/matches.md`：talk_id、页码、链接、借的手法（device 名）、为什么合适、哪些不照搬。
   范例不按「做得好不好」挑，按「同一件事真人是怎么做的」挑；多看几个不同的做法比找一个「最好的」更有用。

**完成标准**：每段要么有看过拼版图的范例，要么写明「无合适范例」及试过的查询。

## 4. 分镜

直接写 `$W/storyboard.json`（格式见 `otk/deck/README.md`），每页带讲稿 `notes`。规划规则（build.md 有摘要）：

- 标题以标签为主（真人中位 3 个词），偶尔一句论断或问题；长度要有变化。
- 图下不写格言式说明，可以没有说明或只写残句；解释放进讲稿。不造带引号的标签，不写标语式结论。
- 页面密度要不均匀：有几乎无字的整图/视频页，也有贴论文表格的满页。
- 构建步骤用来揭示内容（图示逐块长出、表格逐行出现、高亮移动），不要只是复制整页加个红框。
- 有视频的段落放视频；没有素材就标 `video_todo` 并告诉用户，不拿小截图凑。

**完成标准**：每页能追溯到一个段落；总秒数与时长差 ≤10%；借用的手法都能追到 matches.md 的范例。

## 5. 生成与检查

运行 `$OTK deck all "$W"`：生成 PPTX，用 OnlyOffice（未装时自动回退 LibreOffice）渲染成 PDF 和逐页 PNG，
再检查。检查四类：真人参照线（各项指标落在真人 p5–p95）、模型腔、版式单一、渲染缺陷。**Read 每一页渲染图**，自己再看一遍。

修正规则：看相的问题只做减法（删元素、缩短、放大焦点、拆分或合并页）；密度不够时可以补回真实内容（贴论文图表、加引用），
**永远不要靠加框、色带、标签、图标来修**。不要交给 ppt-master 或 nature-paper2ppt——它们的默认值正是 AI 特征的来源。
外观用第 1 步问到的用户模板；没有模板时用预设，并在汇报里说明。

**完成标准**：gate 通过；逐页看过渲染图；`video_todo` 和缺的素材已列给用户。

最后向用户汇报：原型和理由、段落表（每段的范例链接）、PPTX 路径、还缺的素材（视频、logo 等）。
