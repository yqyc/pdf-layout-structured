#!/usr/bin/env python3
"""extract_tables.py — 表格结构化（零模型请求）。

核心：**按单元格 bbox 归列**，而不是按文本换行切——换行会把两个值塞进一格、把数值挤到错列。
流程：PyMuPDF find_tables 取 cells 的 bbox → 用列 x0 聚类得到列号 → 每格按自己的横坐标入列。
降级：pdfplumber → 保留 table_row 块并申报。

输出：{count, method, tables:[{page, bbox, n_rows, n_cols, rows, markdown, caption, table_no}], warnings}
"""
import argparse
import json
import re
import sys

CAP = re.compile(r"^(table|tab\.?)\s*(\d+)", re.I)


def table_to_md(rows, spans=None):
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    rows = [list(r) + [""] * (width - len(r)) for r in rows]
    spans = spans or []
    def cell_text(r, ci, val):
        txt = str(val or "").replace("\n", " ").strip()
        for sp in spans:
            if sp["row"] == r and sp["col"] == ci:
                txt += "（跨 2 列）"
        return txt
    out = ["| " + " | ".join(cell_text(0, i, c) for i, c in enumerate(rows[0])) + " |",
           "|" + "|".join(["---"] * width) + "|"]
    for ri, r in enumerate(rows[1:], start=1):
        out.append("| " + " | ".join(cell_text(ri, i, c) for i, c in enumerate(r)) + " |")
    return "\n".join(out)


def expand_rows(rows):
    """单元格内换行展开成多行：仅当多个单元格行数相近时才展开（避免单格误拆）。"""
    out = []
    for r in rows:
        parts = [str(c or "").split("\n") for c in r]
        counts = [len(x) for x in parts if len(x) > 1]
        if counts and len(counts) >= max(2, len(parts) // 2):
            n = max(counts)
            for i in range(n):
                out.append([(p[i] if i < len(p) else "").strip() for p in parts])
        else:
            out.append([str(c or "").replace("\n", " ").strip() for c in r])
    return out


def keep(rows):
    if not rows or len(rows) < 2:
        return False
    width = max(len(r) for r in rows)
    if width < 2:
        return False
    cells = [str(c).strip() for r in rows for c in r if c and str(c).strip()]
    return len(cells) >= 4 and sum(len(c) for c in cells) >= 12


def grid_from_cells(tab, all_text_rows):
    """用每个单元格的 bbox 归列：同一列的 x0 相近（±6pt）。"""
    cells = []
    for ri, row in enumerate(tab.rows):
        texts = all_text_rows[ri] if ri < len(all_text_rows) else []
        for ci, bbox in enumerate(row.cells):
            if not bbox:
                continue
            txt = texts[ci] if ci < len(texts) else ""
            cells.append((round(bbox[0], 1), bbox, (txt or "").strip()))
    if not cells:
        return []
    x0s = sorted({c[0] for c in cells})
    cols = []
    for x in x0s:
        if not cols or x - cols[-1][-1] > 6:
            cols.append([x])
        else:
            cols[-1].append(x)
    col_index = {}
    for ci, group in enumerate(cols):
        for x in group:
            col_index[x] = ci
    rows = {}
    for x0, bbox, txt in cells:
        key = round(bbox[1], 0)
        rows.setdefault(key, {})[col_index[x0]] = txt
    width = len(cols)
    return [[rows[y].get(i, "") for i in range(width)] for y in sorted(rows)]



def words_grid(page, bbox):
    # 返回 (rows, spans)；spans 标记"值横跨两列"的合并单元格
    """用词坐标自建网格：列边界取子表头（EN-DE/EN-FR 这类）的 x0，表头行按跨度归并。"""
    bx0, by0, bx1, by1 = bbox
    words = [w for w in page.get_text("words")
             if w[0] >= bx0 - 2 and w[2] <= bx1 + 2 and w[1] >= by0 - 2 and w[3] <= by1 + 2]
    if len(words) < 6:
        return [], []
    # 聚行
    rows = {}
    for x0, y0, x1, y1, t, *_ in words:
        key = next((k for k in rows if abs(k - y0) < 5), y0)
        rows.setdefault(key, []).append((x0, x1, y0, t))
    keys = sorted(rows)
    # 子表头行：含 ≥2 个 XX-XX 形态的词
    sub_i, col_xs = None, []
    for i, k in enumerate(keys):
        toks = [w for w in rows[k] if re.fullmatch(r"[A-Z]{2}-[A-Z]{2}", w[3])]
        if len(toks) >= 2:
            sub_i, col_xs = i, sorted(w[0] for w in toks)
            break
    if sub_i is None:
        return [], []
    # Model 列：子表头左侧的最小 x0
    left_xs = [w[0] for k in keys[sub_i + 1:] for w in rows[k] if w[0] < col_xs[0] - 10]
    if left_xs:
        col_xs = [min(left_xs)] + col_xs
    bounds = col_xs + [1e9]

    def col_of(x):
        idx = 0
        for i, b in enumerate(bounds[:-1]):
            if x >= b - 6:
                idx = i
        return idx

    out, spans = [], []
    for ri, k in enumerate(keys):
        cells = [""] * len(col_xs)
        xs = {}
        for x0, x1, y0, t in sorted(rows[k]):
            ci = col_of(x0)
            cells[ci] = (cells[ci] + " " + t).strip()
            lo, hi = xs.get(ci, (x0, x1))
            xs[ci] = (min(lo, x0), max(hi, x1))
        out.append(cells)
        # 合并单元格：值的横向范围**跨过列分界线**（lo < 分界 < hi），且右邻格为空
        HEADERISH = {"model", "bleu", "training cost", "(flops)", "training"}
        if any(str(c).strip().lower() in HEADERISH for c in cells):
            continue
        for ci, (lo, hi) in xs.items():
            if ci + 1 >= len(col_xs) or cells[ci + 1]:
                continue
            boundary = col_xs[ci + 1]
            if lo + 12 < boundary < hi - 2:
                spans.append({"row": ri, "col": ci, "span": 2})
    return out, spans


METRIC_WORDS = {"ppl", "bleu", "params", "f1", "em", "acc", "rouge", "n", "dmodel", "steps", "dev", "test"}


def judge_degraded(rows, n_cols, caption):
    """结构是否可信：表头若把多个指标词挤在一格，说明列没拆开 → 降级。"""
    if not rows:
        return True, "空表"
    header = [str(c).lower() for c in rows[0] if c]
    for h in header:
        hits = [w for w in re.findall(r"[a-z0-9_]+", h) if w in METRIC_WORDS]
        if len(hits) >= 2:
            return True, f"表头单元格含多个指标词（{'/'.join(hits)}），列结构未还原"
    widths = [sum(1 for c in r if str(c).strip()) for r in rows[1:]]
    if widths and n_cols >= 4 and sum(1 for w in widths if w <= 1) > len(widths) * 0.5:
        return True, "多数数据行仅 1 个非空单元格，列归属不可信"
    return False, ""


def try_fitz(path):
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz
    out = []
    doc = fitz.open(path)
    for i, page in enumerate(doc, start=1):
        text = page.get_text()
        try:
            found = page.find_tables()
        except Exception:
            continue
        for t in getattr(found, "tables", []) or []:
            spans = []
            try:
                all_rows = t.extract()
                rows = expand_rows(grid_from_cells(t, all_rows))
                wg, spans = words_grid(page, t.bbox)
                if wg and len(wg) >= 3 and max(len(r) for r in wg) > max(len(r) for r in rows):
                    rows = wg
                else:
                    spans = []
                if not keep(rows):
                    rows = expand_rows([[("" if c is None else str(c)) for c in r] for r in all_rows])
            except Exception:
                rows = t.extract()
            if not keep(rows):
                continue
            rows = [[("" if c is None else str(c).replace("\n", " ").strip()) for c in r] for r in rows]
            caption, table_no = "", None
            m = re.search(r"(Table\s*\d+:[^\n]{0,200})", text)
            if m:
                caption = m.group(1).strip()
                mm = CAP.match(caption)
                table_no = mm.group(2) if mm else None
            n_cols = max(len(r) for r in rows)
            degraded, reason = judge_degraded(rows, n_cols, caption)
            out.append({"page": i, "bbox": [round(float(v), 1) for v in t.bbox],
                        "n_rows": len(rows), "n_cols": n_cols,
                        "rows": rows, "markdown": table_to_md(rows, spans),
                        "caption": caption, "table_no": table_no,
                        "spans": spans, "degraded": degraded, "degraded_reason": reason})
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
                for t in page.find_tables():
                    rows = [[("" if c is None else str(c).replace("\n", " ").strip()) for c in r] for r in t.extract()]
                    if not keep(rows):
                        continue
                    out.append({"page": i, "bbox": [round(float(v), 1) for v in t.bbox],
                                "n_rows": len(rows), "n_cols": max(len(r) for r in rows),
                                "rows": rows, "markdown": table_to_md(rows, spans),
                                "caption": "", "table_no": None})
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
        method = "PyMuPDF.find_tables+bbox_grid"
    except Exception as e:
        warnings.append(f"PyMuPDF 表格检测失败: {e}")
    if not tables:
        alt = try_plumber(args.pdf, warnings)
        if alt:
            tables, method = alt, "pdfplumber.find_tables"
    if not tables:
        warnings.append("未结构化任何表格：保留版面结果中的 table_row 块（内容不丢）")

    json.dump({"count": len(tables), "method": method, "tables": tables, "warnings": warnings},
              open(args.output, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"OK: 表格 {len(tables)} 个（{method}）")
    for t in tables:
        head = " | ".join(t["rows"][0])[:90] if t["rows"] else ""
        print(f"   p{t['page']} {t['n_rows']}×{t['n_cols']} 表号={t.get('table_no')} 表头: {head}")
    sys.exit(0)


if __name__ == "__main__":
    main()
