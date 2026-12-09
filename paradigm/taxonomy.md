# 范式词表 (taxonomy v1.0)

机器版是 `taxonomy.json`，本文件由它生成，不要手改。词表来自 45 个真实 deck 的开放式观察，并在 24 个 deck 上做过双人独立试标（逐页角色一致率 94%）。
所有条目都是中性描述：记录真人怎么做，不评好坏。

## 段落角色 role

| name | definition |
|---|---|
| `title` | Title / author page, including a chair introduction over it. |
| `hook` | Opening that earns attention before the problem is defined: teaser demo or result, a vision, stakes, a paradox or provocative claim. |
| `context` | Neutral background the audience needs in order to follow: state of the field, task definition, primer, preliminaries, formal problem statement. Not the paper's contribution, wherever it sits in the talk. |
| `gap` | What goes wrong and why it matters, or what existing approaches cannot do / cost too much to do / get wrong: the problem's difficulty, prior-work limits, positioning against related work (also when the last click reveals ours), a baseline shown failing, the obstacle that blocks the obvious fix. |
| `question` | A research question, goal, hypothesis or explicit requirement list for the solution that is the main content of its own slide(s). A list of the tasks or problems addressed is context, not question. |
| `motivating_evidence` | The authors' own data or analysis that establishes a premise the talk then builds on (pilot study, diagnostic observation, evidence that a standard metric or assumption is broken), wherever it sits. |
| `insight` | The core idea in pre-formal form: one principle, analogy, reframing or schematic, before notation or architecture. |
| `example` | One concrete instance walked through in order to EXPLAIN (the problem, the idea or the method): worked example, running example, toy case. |
| `contributions` | Announces what the paper delivers: contribution list, solution preview, headline scale. |
| `overview` | The whole system or pipeline at one zoom level (before the components, or reassembled after them), including a pipeline built stage by stage on one diagram. |
| `method` | How the contribution works: one mechanism, component, derivation step, architecture module, hardware feature; for dataset/benchmark/system talks also what the artifact contains and how it was built (composition, statistics, coverage). Includes properties or advantages of the mechanism stated without evidence. |
| `theory` | A statement labelled theorem / proposition / guarantee / bound is on the slide and presented as a result (with or without proof sketch). A derivation step without such a statement is method. |
| `setup` | What is needed to read the results: tasks, data, metrics, baselines, robot/platform, evaluation protocol. |
| `results` | Quantitative evidence of how well it works: main comparison, generalisation to new settings measured with the same metrics, scaling, stress tests, efficiency, real-world numbers; independent replication or adoption by others. In empirical-study and benchmark talks, each finding, including condition ablations on the evaluated models. A slide that mixes baselines and ablations is results. |
| `qualitative` | Output samples for the audience to judge by eye (image rows, error maps, still frames), ours alone or against others. |
| `demo` | The system running, shown as video or animation with little text, even when introduced as 'an example'. |
| `ablation` | Removing, swapping or sweeping the paper's OWN components, design choices or hyperparameters to show each matters. |
| `analysis` | Evidence about WHY it works or what was learned: visualised internals or properties of the outputs, behaviour probes, mechanism evidence, explanation of an anomaly. |
| `extension` | Capabilities, applications or deliverables outside the main claim, often only gestured at: other tasks it also handles, compatibility, a released library or toolkit. |
| `limitations` | Limitations, failure cases, anticipated objections, ethics. |
| `recap` | Any slide that carries a summary, takeaways, conclusion or practical recommendation, also when fused with future work, QR codes or thanks. |
| `outlook` | Future work, forecast or broader implication, when it has its own slide(s). |
| `closing` | Thanks, links, QR codes, poster pointer, team credits, with no summary content. |
| `signpost` | Agenda / outline / section-divider slides whose only job is navigation, also when the divider text names the paper's idea. |
| `backup` | Appendix or backup slides after the closing, or slides revisited during Q&A. |
| `non_content` | Not part of the authored talk: venue bumpers, sponsor frames, camera-only Q&A frames, bibliography pages, blank pages. |

## 呈现手法 device

| name | definition |
|---|---|
| `progressive_build` | Content is added one element per click across consecutive pages (bullets, diagram parts, table rows). |
| `diagram_morph` | A diagram is transformed across slides: baseline greyed/ghosted and new modules added or highlighted, or one architecture redrawn as ours. |
| `spotlight_dim` | Everything except the current element is dimmed or greyed. |
| `zoom_inset` | A region of a figure or overview is enlarged in an inset or on the next slide. |
| `moving_highlight` | The figure/table/plot stays fixed while a highlight (box, colour, marker) moves across slides. |
| `assertion_title` | The slide title is a full-sentence claim, not a topic label. |
| `question_slide` | A question is the title, the main content or a prominent band of a slide, answered on that slide or the next. |
| `takeaway_line` | A short verdict (one to three lines, a callout box or a bottom bar) that states what to conclude from the slide, with or without a figure. |
| `big_number` | One to three numbers set very large as the focal point. |
| `keyword_color` | Key words in the text are coloured or bolded to carry the contrast. |
| `side_by_side` | Prior vs ours (or two conditions) in mirrored panels with the same visual grammar. |
| `problem_solution_pair` | A limitation and its remedy set as a marked pair on one slide (cross / check lines, 'Issue:' then 'Idea:'). |
| `before_after` | The same layout or plot shown before and after the change. |
| `small_multiples` | A grid of like panels with shared axes or an image row ordered by one variable. |
| `failure_gallery` | Several failures (or success/fail outcomes) shown together with marks or labels. |
| `field_map` | Prior work laid out as a map, table of axes or timeline with a marker for this work. |
| `fullscreen_video` | A video clip filling most of the slide with little or no text. |
| `video_grid` | Several videos shown together (synchronised, captioned or baseline vs ours). |
| `table_highlight` | A box, colour or bracket marks the rows/cells of a table that matter. |
| `chart_annotation` | Arrows, labels, brackets or reference lines drawn on a chart to state the reading. |
| `minimal_table` | A table reduced to the few rows/columns that carry the claim, set large. |
| `qualitative_grid` | Rows of outputs per method, often with zoom crops or error maps. |
| `annotated_image` | Arrows, boxes or labels drawn on a photo, frame or output image. |
| `chart_then_claim` | The chart is shown alone first, then the observation is revealed on it or replaces the caption. |
| `running_example` | One concrete example is reused across several slides as the explanation develops. |
| `toy_example` | A low-dimensional toy problem or cartoon plot that makes the mechanism visible. |
| `metaphor_figure` | A visual analogy or hand-drawn cartoon that carries the concept. |
| `equation_annotation` | Equation terms labelled in words (underbraces, colours) or a diff against the baseline equation highlighted. |
| `boxed_formula` | One equation or definition framed as the focal point of the slide. |
| `step_synced_diagram` | Numbered steps or bullets revealed in sync with the matching part of a diagram. |
| `semantic_color` | One colour = one meaning (ours, baseline, a component) kept across many slides. |
| `recurring_motif` | The same figure, icon set or layout returns several times, relabelled or recoloured as the story advances. |
| `checklist_callback` | A list of problems, hurdles or contributions returns later with the solved or current item ticked, dimmed or highlighted. |
| `parallel_columns` | The slide is split into N parallel columns/lanes that are compared slot by slot. |
| `agenda_progress` | An agenda slide, progress bar or navigation strip showing where the talk is. |
| `section_tag` | A section label or icon carried in every slide title or corner (e.g. 'Method: …', 'III. Results') without an agenda slide. |
| `bookend` | The opening question, example or visual returns at the end of the talk, now answered. |
| `teaser_on_title` | The title slide already carries the strongest figure, video or result. |
| `qr_link` | QR code(s) or links to paper / code / project, on any slide. |
| `paper_figure_paste` | A figure taken from the paper as is (paper fonts and caption still visible). |
| `paper_table_paste` | A full table taken from the paper as is, with no reduction or highlight. |
| `text_slide` | A slide that is mostly prose or bullets. |

## 讲法原型 archetype（只看组织顺序，与贡献类型无关）

| name | definition |
|---|---|
| `paper_order` | The slides carry the paper's section structure: an outline or section headers named Introduction / Related work / Method / Experiments / Conclusion, or no organising device other than that order. |
| `problem_gap_fix` | The body is organised around one named obstacle, hidden assumption or failure of the standard recipe, and the method is introduced as what removes it. No paper-section headers. |
| `demo_first` | The body is organised around showing the system or result first and then explaining what enabled it (a demo used only as the opening hook does not count). |
| `question_driven` | One or more explicit questions organise the talk; each section answers the question the previous one raised. |
| `diagnosis_then_fix` | An observed phenomenon or failure -> hypothesis -> the authors' own analysis confirms the cause -> a (often simple) fix -> re-test. |
| `example_driven` | One concrete example or metaphor carries the audience to the insight, then the method is run on it step by step. |
| `empirical_study` | Setup -> one finding per chart -> law or recommendation, with no explicit question organising the sections. |
| `theory_first` | Setting -> formal problem and assumptions -> theorem -> proof idea or algorithm -> (experiments). |
| `artifact_tour` | Dataset / benchmark / system talk: critique of current practice -> requirements -> design components -> statistics or uses. |
| `position_argument` | Thesis -> framing -> evidence -> counter-arguments -> forecast. |
| `contribution_walkthrough` | A numbered list of contributions or features, each presented in turn as a mini-talk. |

## 贡献类型 contribution

| name | definition |
|---|---|
| `method` | A new model, algorithm, architecture or training recipe evaluated on benchmarks. |
| `theory` | A theorem, bound or formal analysis is the main result (a derived algorithm may follow). |
| `empirical_study` | Findings from experiments or analysis are the contribution; any method is secondary. |
| `benchmark_dataset` | A dataset, benchmark or evaluation protocol. |
| `system` | An integrated system, robot, hardware design or framework judged by what it can do. |
| `position` | An argument about where the field should go. |
