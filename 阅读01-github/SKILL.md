---
name: pdf-layout-structured
description: "把真实科研 PDF 解析成可回链的结构化版面结果：逐页带 bbox 的文本块（正文/标题/题注/公式/表格行/页眉页脚分流）、双栏与通栏的阅读顺序还原、章节层级、表格结构化（行列+Markdown）、图表题注清单，每块可指回页码与坐标。无文字层或解析器缺失时如实降级并申报。触发词：文献解析、PDF 解析、版面分析、阅读顺序、双栏、表格解析、document parsing、layout analysis。"
---

# PDF Layout Structured — 版面对齐的文档解析

把 PDF 解析成**结构可回链**的结果，而不是"看起来像全文"的一段文本。
四个硬指标：**提得全**（正文/题注/脚注/参考文献逐字提取，不混页眉页脚）、**排得对**（双栏/通栏按版面顺序，不串栏）、**拆得清**（章节层级、表格行列、公式符号）、**核得回**（每块指回页码与 bbox）。

## 调用方式（Harness 执行流程）

输入：`/input/case.json` + `/input/task.md` + PDF。工作区 `/app/work`，产物 `/app/output`。
本 Skill 的机器步骤占绝大多数，**模型只需读题、核对异常、组装**，因此可以做到全量覆盖。

### 第 0 步 — 读题（任务书优先）

读 `/input/case.json` 与 `/input/task.md`：解析目标（全文/指定页/指定结构）、是否有指定输出字段（`output_contract`）、语言。
**任务书要求覆盖默认行为。** `case.json` 缺失时用最小结构继续（case_id 记 unknown），不报错。

### 第 1 步 — 版面解析（机器，零请求）

```bash
python3 scripts/layout_parse.py <PDF> -o /app/work/doc.json --pages-out /app/work/pages.json
```

产物：每页 `blocks[]`（`seq / bbox / col / type / text`）。`type` 分流 header/footer/body/heading/caption/formula/table_row；
双栏页自动按"左栏→右栏"排序，通栏块（标题、跨栏图）作为分隔带；`seq` 即阅读顺序。

### 第 2 步 — 章节层级（机器，零请求）

```bash
python3 scripts/detect_sections.py /app/work/pages.json -o /app/work/sections.json
```

识别编号标题与常见标题词，带序号连续性过滤（防止把表格数字当章节）。无显式标题时退化为段落级伪章节，**必须在 limits 声明**。

### 第 3 步 — 表格结构化（机器，零请求）

```bash
python3 scripts/extract_tables.py <PDF> -o /app/work/tables.json
```

pdfplumber 可用时输出行列 + bbox + Markdown；不可用时降级并在 warnings 标注（此时 `table_row` 块仍在版面结果里，不会丢内容）。

### 第 4 步 — 异常核对（模型，≤2 批）

只看脚本给出的信号，做三件事：
1. `warnings` 里"双栏重排/降级/表格失败"的页，抽查 1-2 块是否顺序正确；
2. `type=formula` 的块，确认符号未被改写（上下标可丢，但字符不能丢）；
3. 空白页、纯图片页 → 记入 `unreadable`（原因：无文字层/图片页），不得猜测内容。

### 第 5 步 — 闸门与组装（机器，零请求）

```bash
python3 scripts/selfcheck.py /app/work/result_draft.json /app/work/doc.json /input/case.json \
  --sections /app/work/sections.json --tables /app/work/tables.json
python3 scripts/build_result.py /app/work/doc.json /input/case.json -o /app/output \
  --sections /app/work/sections.json --tables /app/work/tables.json
```

（`result_draft.json` 由 build_result 先生成一份再自检；如顺序不便，可直接 build 后用 result.json 自检。）
必须 PASS 才交付。产物：`/app/output/result.json` + `/app/output/notes.md`（逐页块 + 章节树 + 表格 Markdown）。

## 输出格式（result.json 核心字段）

```
case_id                 原样来自 case.json
status                  success | partial | failed | stuck
method                  解析器（PyMuPDF / pdfplumber 降级）
pages[]                 {page, width, height, columns, block_count}
blocks[]                {page, seq, type, bbox, col, text, anchor{page, seq, bbox}}
sections[]              {id, level, title, page_start, page_end}
tables[]                {page, bbox, n_rows, n_cols, rows, markdown}
captions[]              {page, seq, text, bbox}
verification            {page_count, block_count, blocks_with_bbox, header_footer_blocks, two_column_pages, sections_detected, tables_structured, captions, unreadable}
unreadable[]            读不出的页/块及原因
uncertain_items[]       解析器降级或可疑顺序
limits                  partial/failed 必填
```

## 硬性保底规则

无论哪一步失败，都必须在 `/app/output/result.json` 留结果（status=failed + limits + changes），不得异常退出——评测器以 result.json 是否存在为准。

## 异常处理

| 情况 | 处置 |
|-|-|
| 无文字层/扫描件 | layout_parse 仍产出空块页；标 unreadable，status=partial/failed，不 OCR 猜测（除非环境提供 OCR 工具，则调用后记 changes） |
| 加密/无权限 | 立即 failed 拒答 |
| 双栏错序 | 提取阶段按列重排；changes 记录重排页数 |
| 表格为图片 | 保留 table_row 块，tables 为空并申报 |
| 公式上下标丢失 | 保留字符本身，标 uncertain，不脑补公式含义 |
| pdfplumber 缺失 | 表格降级为 table_row 块，warnings 标注 |

## 自查清单

- [ ] 每块都有 page/seq/bbox（可回链）
- [ ] 双栏页顺序正确（抽查 2 页首块与末块）
- [ ] 页眉页脚已单列，未混入正文
- [ ] 章节层级完整，或已声明降级
- [ ] 题注数量与 caption 块一致；表格行列与 Markdown 输出一致
- [ ] unreadable / uncertain / limits 如实填写
- [ ] result.json 含 case_id 与 output_contract 字段
- [ ] selfcheck.py PASS
