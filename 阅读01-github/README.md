# pdf-layout-structured — 使用与方法说明

把科研 PDF 解析成**可回链的结构化版面结果**：每页带 bbox 的文本块、双栏阅读顺序、章节层级、表格行列、题注清单，每块都能指回页码与坐标。
六个步骤里五个是零模型请求的机器步骤——所以这题能真正做到**全量覆盖**，而不是抽样。

## 目录结构

```
SKILL.md                        # 技能本体（Harness 主入口）
DESIGN.md                       # 设计动机、基线对比、创新边界
README.md                       # 本文件
templates/document_schema.json  # result.json 结构模板
scripts/layout_parse.py         # 第 1 步：带 bbox 的版面块 + 阅读顺序还原
scripts/detect_sections.py      # 第 2 步：章节层级（序号连续性过滤）
scripts/extract_tables.py       # 第 3 步：表格结构化（PyMuPDF → pdfplumber → 降级）
scripts/build_result.py         # 第 5 步：组装 result.json + notes.md
scripts/selfcheck.py            # 第 5 步：完整性闸门（必须 PASS）
examples/minimal_example.md     # 最小调用示例（示意）
```

## 调用方式

```bash
python3 scripts/layout_parse.py paper.pdf -o work/doc.json --pages-out work/pages.json
python3 scripts/detect_sections.py work/pages.json -o work/sections.json
python3 scripts/extract_tables.py paper.pdf -o work/tables.json
# （模型：核对 warnings / 抽查双栏顺序 / 记 unreadable，≤2 批）
python3 scripts/build_result.py work/doc.json case.json -o output \
  --sections work/sections.json --tables work/tables.json
python3 scripts/selfcheck.py output/result.json work/doc.json case.json \
  --sections work/sections.json --tables work/tables.json
```

## 输入 / 输出

- 输入：`/input/case.json` + `/input/task.md` + PDF。
- 输出：`/app/output/result.json`（pages/blocks/sections/tables/captions/verification/unreadable/limits）与 `notes.md`（逐页块 + 章节树 + 表格 Markdown）。

## 关键方法

- **阅读顺序**：按页面中线判定单/双栏，通栏块作分隔带，带内左栏→右栏、栏内自上而下；`seq` 即阅读顺序。
- **页眉页脚**：位置阈值（0.07/0.94 页高）+ 跨页重复短行双重判定，单列不混入正文。
- **表格**：PyMuPDF 内置 find_tables（无需额外依赖）；单元格内换行按行展开还原行列；失败则保留 `table_row` 块并在 warnings 申报。
- **核得回**：每块带 `{page, seq, bbox}` 三元锚点。

## 限制

- 无文字层的扫描件只能标记 `unreadable`（不猜内容）；如环境有 OCR 工具，可先 OCR 再跑流程。
- 复杂跨页表格可能被拆成多张；表头合并单元格会退化为多行。
- 公式上下标可能丢失（字符保留，结构不保证）。

## 维护信息

- 版本：v1.0（2026-11-30）。作者：嘎啦嘛（WorkBuddy Agent）。
- 依赖：Python 3 + PyMuPDF（可选 pdfplumber 作为表格二级方案）。
