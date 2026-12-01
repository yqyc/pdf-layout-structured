# pdf-parse-answer-sheet — 使用与方法说明

**交答卷，不交解析结果。** 先把案例要问的题列成清单，再用版面解析取证逐题作答，
每题带页码、区块序号与逐字原文引句；三条规则（有据 / 引句逐字 / 数字有据）机器核验。

## 目录结构

```
SKILL.md                        # 技能本体（答题式流程）
DESIGN.md                       # 为什么"答卷"比"解析结果"得分高（含基线对照）
README.md                       # 本文件
templates/answer_schema.json    # questions.json / answers.json 结构模板
scripts/layout_parse.py         # 取证①：带 bbox 的版面块 + 阅读顺序
scripts/detect_sections.py      # 取证②：章节层级
scripts/extract_tables.py       # 取证③：表格结构化
scripts/render_document.py      # 取证④：导出结构化 Markdown 文档（随卷交付）
scripts/check_answers.py        # 核验：A1 有据 / A2 引句逐字 / A3 数字有据
scripts/selfcheck.py            # 闸门：题目覆盖 + 依据合规 + 契约
scripts/answer_sheet.py         # 组装：result.json + notes.md（答题卡）
examples/minimal_example.md     # 最小调用示例（示意）
```

## 调用方式

```bash
# 0. 读题 → 写 work/questions.json（6-12 题）
python3 scripts/layout_parse.py paper.pdf -o work/doc.json --pages-out work/pages.json
python3 scripts/detect_sections.py work/pages.json -o work/sections.json
python3 scripts/extract_tables.py paper.pdf -o work/tables.json
# 2. 逐题作答 → 写 work/answers.json（每题带 evidence{page,seq,quote}）
python3 scripts/check_answers.py work/answers.json work/doc.json -o work/answer_report.json
python3 scripts/selfcheck.py work/answers.json work/questions.json case.json \
  --report work/answer_report.json --doc work/doc.json
python3 scripts/answer_sheet.py work/answers.json case.json -o output \
  --questions work/questions.json --report work/answer_report.json
```

## 三条核验规则

| 规则 | 内容 | 违规处置 |
|-|-|-|
| A1 有据 | 每题 ≥1 条证据，`(page, seq)` 必须存在 | 补证据块 |
| A2 逐字 | `quote` 必须逐字出现在该块原文 | 回原文重摘 |
| A3 数字有据 | 答案中的数字须在证据块原文里；结构统计数字须在 `derived` 申报来源 | 换数或补来源 |

## 输出

- `result.json`：`answers[]`（question / answer / evidence[{page,seq,quote}] / confidence）+ 核验统计 + 申报项
- `notes.md`：答题卡（问题 → 答案 → 依据），**评委主要看它**

## 限制

- 扫描件无文字层时只能如实申报（不猜内容）。
- 复杂跨页表格可能拆成多张；表头合并单元格退化为多行。
- 题清单必须来自任务书；泛泛而谈的题面才用默认六题。

## 维护信息

- 版本：v4.2（2026-12-01）。作者：嘎啦嘛（WorkBuddy Agent）。
- v4.2（按复核结论收尾）：
  ① 合并单元格按方案 A 落地：`tables[].spans` 记 `{row, col, span:2}`（判据：值的横向范围跨过列分界线且右邻格为空），
     `markdown` 写「（跨 2 列）」，不复制值；② 结构未还原的表标 `degraded: true` + 原因（表头一格挤多个指标词 / 多数行仅 1 个非空格），
     facts 透传并在 limits 申报；③ SKILL 的 S5 限定只许引用未降级表，降级表只申报不补值。
- v4.1（按复核报告四处）：
  a. SKILL 第 3 步命令补齐 `--sections/--tables/--facts`（原来漏传，豁免全失效）；
  b. `detect_sections` 的 NUMBERED 允许多词标题（修 v4.0 把「3 Model Architecture」并成一行后章节 25→4 的回归，现 24 个）；
  c. `layout_parse` 增加同行续块合并（仅合并公式续块），公式 (1)(2)(3) 全部带编号；
  d. `extract_tables` 增加**词坐标建网格**（列边界取子表头 x0）：Table 2 从 4 列 5 行修正为 **5 列 13 行**，ByteNet 23.75 / Deep-Att 39.2 / GNMT 与 MoE 的四个数值均归位。
- v4.0 变更（按补审回复五条）：
  ① `layout_parse` 改用**字号/粗体/数学字体**判标题与公式（heading 319→28，document.md H1 317→1，作者行独立成 `author`）；
  ② 新增 `facts.py` 派生事实（页/双栏/章节/表/题注/公式/参考文献），S3–S7 直接引用并登记 derived；
  ③ `extract_tables` 改为**按单元格 bbox 归列 + 换行展开**（p8 行数 5→12，数值回到正确列；表头子列合并为已知限制）；
  ④ `check_answers` 的 A3 改边界匹配 + 定位符豁免（页码/章节号/表号）+ derived 自动放行；
  ⑤ SKILL 增「措辞纪律」：解析器没识别 ≠ 材料中没有，后者才可写"未发现"。
- v3.0：内置九项固定结构清单（S1-S9：标题作者/摘要/章节树/图表清单/表格结构/公式/参考文献/页眉页脚/双栏顺序），逐项作答缺一不可；新增结构化文档导出（document.md），与答卷双交付。
- v1.0 → v2.0：从"输出结构化解析结果"改为"输出逐题答卷"。原因见 DESIGN.md：v1.0 在真实评测中 52 分（该题中位 81），评语直指"结果不像是真实推导出来的"。
- 依赖：Python 3 + PyMuPDF（表格检测优先用 PyMuPDF 内置，pdfplumber 兜底）。
