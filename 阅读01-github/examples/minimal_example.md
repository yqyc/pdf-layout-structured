# 最小调用示例（示意）

> 示意输出，非正式案例结果；数字为占位。

## 假想输入

```json
{ "case_id": "demo-001", "task": "解析论文：章节结构 + 表格 + 图文位置" }
```

## 调用

```bash
python3 scripts/layout_parse.py paper.pdf -o work/doc.json --pages-out work/pages.json
python3 scripts/detect_sections.py work/pages.json -o work/sections.json
python3 scripts/extract_tables.py paper.pdf -o work/tables.json
python3 scripts/build_result.py work/doc.json case.json -o output --sections work/sections.json --tables work/tables.json
python3 scripts/selfcheck.py output/result.json work/doc.json case.json --sections work/sections.json --tables work/tables.json
```

## 示意输出（result.json 节选）

```json
{
  "case_id": "demo-001",
  "status": "success",
  "method": "PyMuPDF",
  "blocks": [
    { "page": 1, "seq": 1, "type": "heading", "bbox": [72, 90, 540, 108],
      "text": "Attention Is All You Need",
      "anchor": { "page": 1, "seq": 1, "bbox": [72, 90, 540, 108] } }
  ],
  "tables": [
    { "page": 6, "n_rows": 7, "n_cols": 4,
      "markdown": "| Layer Type | Complexity per Layer | ... |" }
  ],
  "verification": { "page_count": 15, "block_count": 539, "blocks_with_bbox": 539,
                    "two_column_pages": 3, "sections_detected": 25,
                    "tables_structured": 4, "captions": 10, "unreadable": 0 }
}
```

## 说明

- 每块都有 `{page, seq, bbox}`，可回链到原文坐标。
- 表格给出行列 + Markdown 双形态。
- `status=success` 表示块全覆盖；缺 bbox 或空页会降为 partial 并写 limits。
