---
name: pdf-parse-answer-sheet
description: "答题式 PDF 解析：先读案例列出「要答的题」，再用版面解析取证逐题作答，输出带页码/区块/原文引句的答卷。机械化取证（bbox 块、双栏阅读顺序、章节层级、表格结构化），模型只负责作答与判读；三条核验规则 A1 有据 / A2 引句逐字 / A3 数字有据必须通过。触发词：文献解析、PDF 解析、版面分析、阅读顺序、表格定位、document QA、parse and answer。"
---

# PDF Parse Answer Sheet — 答题式解析

**不要交一份"解析结果"，要交一份"回答了案例问题、每条都能指回原文"的答卷。**

评委关心三件事：问的东西答上了吗？依据在哪一页哪一块？那句话真的在原文里吗？

## 调用方式（Harness 执行流程）

输入：`/input/case.json` + `/input/task.md` + PDF。工作区 `/app/work`，产物 `/app/output`。

### 第 0 步 — 列问题清单（决定后面一切）

**先答固定九项，再答案例题。** 评分细则点名的"关键结构"就是这九项，缺一项就是完整性失分：

| qid | 必答题 | 依据来源 |
|-|-|-|
| S1 | 标题与作者、单位 | 首页 heading/正文块 |
| S2 | 摘要（定位 + 首句） | Abstract 节首块 |
| S3 | 章节树（层级与页码区间） | sections.json + 标题块 |
| S4 | 图表清单（编号、页码、题注） | caption 块 |
| S5 | 表格结构与表头（行列、首行） | tables.json + 表块 |
| S6 | 公式编号与位置（若有） | formula 块 |
| S7 | 参考文献（是否有、数量、起始页） | ref 块 |
| S8 | 页眉页脚（是否识别、是否已剔除） | header/footer 块 |
| S9 | 双栏页与阅读顺序（哪些页、是否重排） | doc.json columns/seq |

然后读 `/input/task.md` 与 `/input/case.json`，把案例自己的要求追加为 Q1、Q2…（原话或等价改写，不改原意）。
写 `/app/work/questions.json`：

```json
{"questions": [
  {"qid": "S1", "question": "论文标题、作者与单位是什么", "type": "定位"},
  {"qid": "S2", "question": "摘要在第几页、首句是什么", "type": "定位"},
  {"qid": "Q1", "question": "案例原话要求", "type": "数值|结构|顺序|清单|判断"}
]}
```

规则：九项 S1-S9 一条都不能少（材料里确实没有的，答案写"材料中未找到"并进 `unreported`）；案例题按任务书追加，题量合计 9-18 题。

### 第 1 步 — 取证（机器，零请求）

```bash
python3 scripts/layout_parse.py <PDF> -o /app/work/doc.json --pages-out /app/work/pages.json
python3 scripts/detect_sections.py /app/work/pages.json -o /app/work/sections.json
python3 scripts/extract_tables.py <PDF> -o /app/work/tables.json
```

每块有 `{page, seq, bbox, type, text}`，`seq` 即阅读顺序。**引句只能来自这里的 `text`，不许自己复述当引句。**

### 第 1.5 步 — 导出结构化文档（机器，零请求）

```bash
python3 scripts/render_document.py /app/work/doc.json -o /app/work/document.md \
  --sections /app/work/sections.json --tables /app/work/tables.json
```

按页、按阅读顺序渲染成 Markdown（标题层级、题注斜体、表格三线表、公式代码块、页眉页脚不入正文）。
这份文档与答卷一起交付——评委要的"可用的结构化结果"就是它。

### 第 1.6 步 — 派生事实（机器，零请求）

```bash
python3 scripts/facts.py /app/work/doc.json -o /app/work/facts.json \
  --sections /app/work/sections.json --tables /app/work/tables.json
```

`facts.json` 已算好：页数、双栏页、章节数与清单、表格数与每张表的表号/行列/表头、
题注数、公式块与可提取编号、参考文献条数与页码、标题块清单。

**S3–S7 的答案必须直接用这些数字**，并在答案里登记 `derived`（`{"value": "...", "source": "facts.json …"}`）。
**凡是 facts.json 能算的，一律不许写成"未报告"或"无法判断"。**

### 第 2 步 — 逐题作答（模型，1-2 批）

写 `/app/work/answers.json`：

```json
{"answers": [
  {"qid": "Q1", "question": "…", "answer": "结论（可含页码/数值）",
   "evidence": [{"page": 8, "seq": 12, "quote": "<该块逐字摘句>", "note": "为何这句支持"}],
   "confidence": "high|medium|low"}
]}
```

要求：
- 先结论后依据；**答案里的每个数字都必须能在所引块原文找到，或来自 facts.json（登记 derived）**；
- **答案要下到内容层，不是元信息层**：
  - S5 要给出指定单元格的值（例："表 2 中 Transformer (big) 的 EN-DE BLEU = 28.4、EN-FR = 41.8"），
    不能只写"共 4 张表、表头是什么"；
  - **只许引用 `facts.tables.items[].degraded == false` 的表**；degraded 表只写"原始行文本已保留，
    结构未还原（原因：…）"，**不许猜列、不许硬凑单元格值**；合并单元格按 `spans` 标注"（跨 2 列）"；
  - S6 要给出公式块数量、可提取编号（若有）、所在页与符号样例；
  - S7 要给出参考文献条数、起始页与首条前 40 字符；
- 结构类题（章节树/图表清单）也要给证据块（标题行、题注行）；
- **措辞纪律（硬性）**：
  - 材料里确实没有 → 写"材料中未发现"，进 `unreported`；
  - **解析器没识别出来 → 必须写"解析器未识别出（原因：…）"并进 `limits`，不许写成"材料中没有"**。
    这是可证伪的错答，比空答更严重。

### 第 3 步 — 核验（机器，零请求）

```bash
python3 scripts/check_answers.py /app/work/answers.json /app/work/doc.json \
  --sections /app/work/sections.json --tables /app/work/tables.json --facts /app/work/facts.json \
  -o /app/work/answer_report.json
```

- `A1` 无依据 → 补证据块
- `A2` 引句非逐字 → 回原文重摘（不改写、不跨块拼）
- `A3` 数字无据 → 换成原文里的数，或删掉

### 第 4 步 — 闸门与交付（机器，零请求）

```bash
python3 scripts/selfcheck.py /app/work/answers.json /app/work/questions.json /input/case.json \
  --report /app/work/answer_report.json --doc /app/work/doc.json
python3 scripts/answer_sheet.py /app/work/answers.json /input/case.json -o /app/output \
  --questions /app/work/questions.json --report /app/work/answer_report.json \
  --document /app/work/document.md
```

必须 PASS 才交付。产物：`result.json`（answers + 锚点 + 核验统计）与 `notes.md`（答题卡）。

## 输出格式（result.json 核心字段）

```
case_id       原样来自 case.json
status        success | partial | failed | stuck
answers[]     {qid, question, answer, evidence[{page,seq,quote,note}], confidence, anchor{page,seq}}
verification  {questions, answered, with_evidence, quotes_ok, quotes_checked, numbers_checked, violations}
document      结构化文档 {path, chars}（随卷交付的 document.md）
violations[]  A1-A3 明细
unreported[]  材料中找不到的题/项
limits        partial/failed 必填
```

## 硬性保底规则

任何一步失败，都必须在 `/app/output/result.json` 写最小结果（status=failed + limits + changes），不得异常退出——评测器以 result.json 是否存在为准。

## 异常处理

| 情况 | 处置 |
|-|-|
| 无文字层/扫描件 | 版面块为空 → 相关题答"材料中无文字层"，confidence=low，进 unreported；status=partial |
| 加密/无权限 | 立即 failed 拒答 |
| 双栏错序 | 以 `seq` 作答；抽查异常记 changes，该题 confidence=medium |
| 表格为图片 | 答"表格为图片、未结构化"，依据给题注块 |
| 题量过大 | 先答任务书明确要求的题，其余列 limits |

## 自查清单

- [ ] 题清单来自任务书，不是臆造
- [ ] 每题都有答案 + ≥1 条证据（A1 零违规）
- [ ] 引句全部逐字（A2 零违规），无跨块拼接
- [ ] 答案里的数字全部可在原文找到（A3 零违规）
- [ ] 答不上的题已如实申报
- [ ] selfcheck.py PASS
