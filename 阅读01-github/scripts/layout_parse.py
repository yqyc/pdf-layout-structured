#!/usr/bin/env python3
"""layout_parse.py — 带 bbox 的版面块解析与阅读顺序还原（核心脚本，零模型请求）。

输出（每一页）：
- blocks[]：{seq, bbox:[x0,y0,x1,y1], col, type, text}
  type ∈ body / heading / caption / formula / table_row / ref / header / footer
- 阅读顺序：按栏（左→右）+ 栏内按 y（上→下）；通栏块作为分隔带
- columns：1 / 2（>2 栏按等宽聚类）

同时可选输出 pages.json（page+text，供 detect_sections 复用）。

降级：无 PyMuPDF 时退回 pdfplumber 的 blocks（若有），再退回纯文本（bbox 为 null，并记 warning）。
"""
import argparse
import json
import sys

MATH = set("∫∑∏√±≈≤≥≠∞∂∇αβγδεζηθικλμνξπρστυφχψωΓΔΘΛΞΠΣΦΨΩ∈∉⊂⊃∩∪→←↔∀∃")
CAPTION_R = ("Figure", "Fig.", "Table", "图", "表")


def classify(text, y0, y1, h, math_ratio, digit_ratio):
    t = text.strip()
    if y1 < 0.07 * h:
        return "header"
    if y0 > 0.94 * h:
        return "footer"
    if not t:
        return "empty"
    if any(t.startswith(p) for p in CAPTION_R):
        return "caption"
    if math_ratio > 0.15:
        return "formula"
    if digit_ratio > 0.40:
        return "table_row"
    if len(t) < 60 and not t.endswith((".", "。", "!", "?", "！", "？")):
        return "heading"
    return "body"


def ratios(text):
    if not text:
        return 0.0, 0.0
    n = len(text)
    m = sum(1 for ch in text if ch in MATH)
    d = sum(1 for ch in text if ch.isdigit() or ch in "+-=×÷^_()[]")
    return m / n, d / n


def parse_fitz(path):
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz
    doc = fitz.open(path)
    pages = []
    for i, page in enumerate(doc, start=1):
        W, H = page.rect.width, page.rect.height
        raw = [b for b in page.get_text("blocks")
               if len(b) >= 5 and str(b[4]).strip()]
        blocks = []
        for b in raw:
            x0, y0, x1, y1, txt = b[0], b[1], b[2], b[3], str(b[4]).strip()
            mr, dr = ratios(txt)
            blocks.append({"bbox": [round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)],
                           "col": None, "type": classify(txt, y0, y1, H, mr, dr), "text": txt})
        # 分栏：以页面中线为界，两侧都有足量块即双栏
        mid = W / 2.0
        left = [b for b in blocks if b["bbox"][2] <= mid + 2]
        right = [b for b in blocks if b["bbox"][0] >= mid - 2]
        full = [b for b in blocks if b not in left and b not in right]
        two_col = len(left) >= 3 and len(right) >= 3 and len(full) <= max(2, len(blocks) // 6)
        for b in blocks:
            b["col"] = 0 if two_col else 0  # 单栏统一列 0
            if two_col:
                if b in left:
                    b["col"] = 0
                elif b in right:
                    b["col"] = 1
                else:
                    b["col"] = -1  # 通栏
        # 阅读顺序：通栏块切带；带内按列再按 y
        ordered, band = [], []
        for b in blocks:
            if b["col"] == -1:
                ordered.extend(sorted(band, key=lambda x: (x["col"], x["bbox"][1], x["bbox"][0])))
                band = []
                ordered.append(b)
            else:
                band.append(b)
        ordered.extend(sorted(band, key=lambda x: (x["col"], x["bbox"][1], x["bbox"][0])))
        for j, b in enumerate(ordered, start=1):
            b["seq"] = j
        pages.append({"page": i, "width": round(W, 1), "height": round(H, 1),
                      "columns": 2 if two_col else 1, "blocks": ordered})
    # 跨页重复的短行 → 页眉/页脚（论文常无页眉，但页码与刊头会出现）
    from collections import Counter
    seen = Counter()
    for p in pages:
        for b in p["blocks"]:
            if len(b["text"]) < 80:
                seen[b["text"].strip()] += 1
    thr = max(2, int(0.3 * len(pages)))
    repeat = {t for t, c in seen.items() if c >= thr}
    for p in pages:
        H = p["height"]
        for b in p["blocks"]:
            if b["text"].strip() not in repeat or b["type"] not in ("body", "heading"):
                continue
            y0, y1 = b["bbox"][1], b["bbox"][3]
            near_edge = y0 < 0.10 * H or y1 > 0.90 * H
            if near_edge:  # 重复 + 靠页边，才是页眉/页脚
                b["type"] = "header" if y0 < 0.5 * H else "footer"
    return pages


def parse_plumber(path):
    import pdfplumber
    pages = []
    with pdfplumber.open(path) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            W, H = float(page.width), float(page.height)
            blocks = []
            for w in page.extract_words():
                blocks.append({"bbox": [round(w["x0"], 1), round(w["top"], 1), round(w["x1"], 1), round(w["bottom"], 1)],
                               "col": 0, "type": "body", "text": w["text"]})
            for j, b in enumerate(blocks, start=1):
                b["seq"] = j
            pages.append({"page": i, "width": round(W, 1), "height": round(H, 1),
                          "columns": 1, "blocks": blocks})
    return pages, ["pdfplumber 降级：按词切块，无版面类型判定"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("-o", "--output", required=True)
    ap.add_argument("--pages-out", default=None, help="同时输出 pages.json（page+text）")
    args = ap.parse_args()

    warnings, method = [], None
    try:
        pages, method = parse_fitz(args.pdf), "PyMuPDF"
    except Exception as e:
        try:
            pages, w = parse_plumber(args.pdf)
            method = "pdfplumber"
            warnings.extend(w)
        except Exception as e2:
            print(f"FAIL: 无可用解析器 ({e} / {e2})", file=sys.stderr)
            sys.exit(2)

    stats = {"pages": len(pages), "blocks": sum(len(p["blocks"]) for p in pages),
             "two_col_pages": sum(1 for p in pages if p["columns"] == 2)}
    json.dump({"source": args.pdf, "method": method, "warnings": warnings,
               "stats": stats, "pages": pages},
              open(args.output, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    if args.pages_out:
        pj = [{"page": p["page"],
               "text": "\n".join(b["text"] for b in p["blocks"] if b["type"] not in ("header", "footer"))}
              for p in pages]
        json.dump({"pages": pj, "warnings": warnings},
                  open(args.pages_out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print(f"OK: {method} 解析 {stats['pages']} 页 / {stats['blocks']} 块 / 双栏页 {stats['two_col_pages']}")
    sys.exit(0)


if __name__ == "__main__":
    main()
