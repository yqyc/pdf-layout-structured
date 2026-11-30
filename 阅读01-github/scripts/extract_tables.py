#!/usr/bin/env python3
"""extract_tables.py — 表格结构化（零模型请求）。

三级方案（按可用性自动选择，结果里如实标注）：
1. PyMuPDF 内置 find_tables（无需额外依赖，评测镜像通常自带）
2. pdfplumber find_tables（边框表 + 文字排版推断）
3. 降级：不做结构化，保留版面结果中的 table_row 块，并在 warnings 标注

输出：{count, method, tables:[{page, bbox, n_rows, n_cols, rows, markdown}], warnings}
"""
import argparse
import json
import sys


def table_to_md(rows):
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    rows = [list(r) + [""] * (width - len(r)) for r in rows]
    out = ["| " + " | ".join(str(c or "").replace("\n", " ").strip() for c in rows[0]) + " |",
           "|" + "|".join(["---"] * width) + "|"]
    for r in rows[1:]:
        out.append("| " + " | ".join(str(c or "").replace("\n", " ").strip() for c in r) + " |")
    return "\n".join(out)


def expand_rows(rows):
    """把单元格内换行分隔的多值展开成多行，还原被合并的行列。"""
    out = []
    for r in rows:
        parts = [str(c or "").split("\n") for c in r]
        n = max(len(p) for p in parts) if parts else 1
        if n <= 1:
            out.append([str(c or "").replace("\n", " ").strip() for c in r])
            continue
        for i in range(n):
            out.append([(p[i] if i < len(p) else "").strip() for p in parts])
    return out


def keep(rows):
    """过滤伪表：至少 2 行 2 列、非空单元 ≥4、总字符 ≥12。"""
    if not rows or len(rows) < 2:
        return False
    width = max(len(r) for r in rows)
    if width < 2:
        return False
    cells = [str(c).strip() for r in rows for c in r if c and str(c).strip()]
    if len(cells) < 4:
        return False
    return sum(len(c) for c in cells) >= 12


def try_fitz(path):
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz
    out = []
    doc = fitz.open(path)
    for i, page in enumerate(doc, start=1):
        try:
            found = page.find_tables()
        except Exception:
            continue
        for t in getattr(found, "tables", []) or []:
            try:
                rows = t.extract()
            except Exception:
                continue
            if not keep(rows):
                continue
            rows = expand_rows([["" if c is None else str(c) for c in r] for r in rows])
            out.append({"page": i, "bbox": [round(float(v), 1) for v in t.bbox],
                        "n_rows": len(rows), "n_cols": max(len(r) for r in rows),
                        "rows": rows, "markdown": table_to_md(rows)})
    return out


def try_plumber(path, warnings):
    try:
        import pdfplumber
    except ImportError:
        warnings.append("pdfplumber 不可用（已尝试 PyMuPDF 方案）")
        return None
    out = []
    with pdfplumber.open(path) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            try:
                found = page.find_tables()
                if not found:
                    found = page.find_tables(table_settings={"vertical_strategy": "text",
                                                             "horizontal_strategy": "text"})
                for t in found:
                    rows = t.extract()
                    if not keep(rows):
                        continue
                    rows = expand_rows([["" if c is None else str(c) for c in r] for r in rows])
                    out.append({"page": i, "bbox": [round(float(v), 1) for v in t.bbox],
                                "n_rows": len(rows), "n_cols": max(len(r) for r in rows),
                                "rows": rows, "markdown": table_to_md(rows)})
            except Exception as e:
                warnings.append(f"p{i} 表格解析失败: {e}")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("-o", "--output", required=True)
    args = ap.parse_args()

    warnings, tables, method = [], [], "none"
    try:
        tables = try_fitz(args.pdf)
        method = "PyMuPDF.find_tables"
    except Exception as e:
        warnings.append(f"PyMuPDF 表格检测失败: {e}")
    if not tables:
        alt = try_plumber(args.pdf, warnings)
        if alt:
            tables, method = alt, "pdfplumber.find_tables"
    if method == "none" or not tables:
        warnings.append("未结构化任何表格：保留版面结果中的 table_row 块（内容不丢）")

    json.dump({"count": len(tables), "method": method, "tables": tables, "warnings": warnings},
              open(args.output, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"OK: 表格 {len(tables)} 个（{method}）" + (f"；warnings {len(warnings)}" if warnings else ""))
    sys.exit(0)


if __name__ == "__main__":
    main()
