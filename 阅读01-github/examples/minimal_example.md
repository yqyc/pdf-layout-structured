# 最小调用示例（示意）

> 示意输出，非正式案例结果。

## 输入

```json
{ "case_id": "demo-001", "task": "解析这份 PDF：表 2 在哪、章节结构如何、第 3 页是否双栏" }
```

## 调用

```bash
python3 scripts/layout_parse.py paper.pdf -o work/doc.json --pages-out work/pages.json
python3 scripts/detect_sections.py work/pages.json -o work/sections.json
python3 scripts/extract_tables.py paper.pdf -o work/tables.json
# 模型：写 work/questions.json（拆题）与 work/answers.json（逐题作答 + 证据）
python3 scripts/check_answers.py work/answers.json work/doc.json -o work/answer_report.json
python3 scripts/selfcheck.py work/answers.json work/questions.json case.json \
  --report work/answer_report.json --doc work/doc.json
python3 scripts/answer_sheet.py work/answers.json case.json -o output \
  --questions work/questions.json --report work/answer_report.json
```

## 示意输出（notes.md 节选）

```markdown
## Q4. 表 2 中 Transformer (big) 的英德与英法 BLEU 分别是多少

**答：** Transformer (big) 英德 28.4 BLEU、英法 41.8 BLEU。

**依据：**
- p.8 第 12 块："Transformer (big) 28.4 41.8 2.3 · 1019"
```

## 说明

- 答案里的每个数字都能在上面的证据块里找到（A3 会核）。
- 如果某题材料里没有，答案写"材料中未找到"并进 `unreported`——闸门不会因为"答不上来"扣你，但会因为"编答案"扣你。
