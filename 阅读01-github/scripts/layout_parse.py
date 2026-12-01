#!/usr/bin/env python3
"""layout_parse.py — 带 bbox 的版面块解析与阅读顺序还原（核心脚本，零模型请求）。

判定不再只靠"短行无标点"，而是用**字号 / 粗体 / 数学字体**三重证据：
- body_size：本页正文段（长文本块）字号的中位数
- heading：字号 ≥ body×1.07 或粗体，且短行、不以标点结尾
- formula：数学字体（CMMI/CMSY/CMEX/Symbol/MSBM/STIX）或数学字符/等号密度高
- author/affiliation：首页、摘要之上、非标题的短行
- header/footer：页边 7%/94% + 跨页重复短行
- margin：极窄高块（arXiv 侧边栏水印）

输出每页 blocks[]：{seq, bbox, col, type, text, size, bold}；type ∈ body/heading/caption/formula/table_row/ref/author/header/footer/margin
可选输出 pages.json（page+text，供 detect_sections 复用）。
"""
import argparse
import json
import re
import statistics
import sys

MATH = set("∫∑∏√±≈≤≥≠∞∂∇αβγδεζηθικλμνξπρστυφχψωΓΔΘΛΞΠΣΦΨΩ∈∉⊂⊃∩∪→←↔∀∃")
MATH_FONT = re.compile(r"(CMMI|CMSY|CMEX|MSBM|STIX|Symbol|Math)", re.I)
CAPTION_R = re.compile(r"^(figure|fig\.?|table|tab\.?|algorithm|alg\.?|scheme|图|表|算法)\s*\d", re.I)
REF_LINE = re.compile(r"^\[\d+(?:[,–-]\s*\d+)*\]")
EQ_NO = re.compile(r"\((\d+[a-z]?)\)\s*$")


def ratios(text):
    if not text:
        return 0.0, 0.0
    n = len(text)
    m = sum(1 for ch in text if ch in MATH or ch in "=^_")
    d = sum(1 for ch in text if ch.isdigit() or ch in "+-=×÷^_()[]")
    return m / n, d / n


def classify(text, y0, y1, H, W, max_size, bold, body_size, math_font, abstract_y, page_no, x0=0.0):
    t = text.strip()
    if not t:
        return "empty"
    x1 = None  # 由调用方补齐 margin 判定
    if y1 < 0.07 * H:
        return "header"
    if y0 > 0.94 * H:
        return "footer"
    if CAPTION_R.match(t):
        return "caption"
    if REF_LINE.match(t):
        return "ref"
    mr, dr = ratios(t)
    # 作者/单位：首页、摘要之上、短行、几乎无数学符号（必须早于公式判定）
    if page_no == 1 and abstract_y and y1 <= abstract_y and len(t) < 80 and mr < 0.05:
        if "∗" in t or re.search(r"[A-Z][a-z]+\s+[A-Z][a-z]+", t) or re.search(r"(University|Institute|Research|Brain|Lab)", t):
            return "author"
    # 公式（最硬证据）：行末带编号 (1)(2)(3) 且含等号/求和
    if EQ_NO.search(t) and ("=" in t or "∑" in t or "∫" in t):
        return "formula"
    # 公式：要"像公式"——短块且数学符号密度高，或数学字体且有实质数学内容
    if len(t) <= 120 and mr >= 0.18:
        return "formula"
    if math_font and mr >= 0.10 and len(t) <= 160:
        return "formula"
    if len(t) < 120 and re.search(r"[A-Za-z]\s*[=≈]\s*[A-Za-z0-9(]", t) and mr >= 0.08:
        return "formula"
    # 居中且含等号：双栏/单栏论文里公式块的版式特征
    if "=" in t and len(t) < 140 and x0 > 0.28 * W:
        return "formula"
    if dr > 0.40:
        return "table_row"
    # 标题：字号显著大于正文，或粗体
    size_hi = body_size and max_size >= body_size * 1.07
    if (size_hi or bold) and len(t) < 90 and not t.rstrip().endswith((".", "。", ",", ";", "，", "；", ":", "：")):
        return "heading"
    return "body"


def page_blocks(page):
    """用 dict 取块，带字号/粗体/数学字体信息。"""
    out = []
    for b in page.get_text("dict").get("blocks", []):
        if b.get("type") != 0:
            continue
        texts, sizes, bolds, math_font = [], [], 0, False
        for ln in b.get("lines", []):
            for sp in ln.get("spans", []):
                s = sp.get("text", "")
                if not s.strip():
                    continue
                texts.append(s)
                sizes.append(round(sp.get("size", 0), 1))
                fname = sp.get("font", "")
                if MATH_FONT.search(fname):
                    math_font = True
                if "bold" in fname.lower() or (sp.get("flags", 0) & 16):
                    bolds += 1
        if not texts:
            continue
        text = re.sub(r"\s+", " ", " ".join(texts)).strip()
        if not text:
            continue
        out.append({"bbox": [round(v, 1) for v in b["bbox"]], "text": text,
                    "max_size": max(sizes) if sizes else 0,
                    "bold": bolds > 0, "math_font": math_font})
    return out


def merge_same_line(blocks, W):
    """把同一行被切开的相邻块合并（公式常被拆成 2-3 块，编号单独一块）。"""
    changed = True
    while changed:
        changed = False
        for i in range(len(blocks)):
            for j in range(i + 1, len(blocks)):
                a, b = blocks[i], blocks[j]
                ay0, ay1 = a["bbox"][1], a["bbox"][3]
                by0, by1 = b["bbox"][1], b["bbox"][3]
                ov = min(ay1, by1) - max(ay0, by0)
                if ov <= 0:
                    continue
                h = min(ay1 - ay0, by1 - by0)
                if h <= 0 or ov / h < 0.6:
                    continue
                gap = max(0.0, max(a["bbox"][0], b["bbox"][0]) - min(a["bbox"][2], b["bbox"][2]))
                if gap > 18:
                    continue
                left, right = (a, b) if a["bbox"][0] <= b["bbox"][0] else (b, a)
                lt, rt = left["text"].strip(), right["text"].strip()
                is_cont = (rt.startswith(")") or re.search(r"\(\d{1,2}\)\s*$", rt)
                           or (len(rt) <= 40 and "=" in lt))
                if not is_cont:
                    continue
                ca = (a["bbox"][0] + a["bbox"][2]) / 2
                cb = (b["bbox"][0] + b["bbox"][2]) / 2
                # x 有重叠 = 同一行的接续，不看栏；中间有空隙才要求同栏
                if gap > 0 and (ca < W / 2) != (cb < W / 2):
                    continue
                left["text"] = (left["text"].rstrip() + " " + right["text"].lstrip()).strip()
                left["bbox"] = [min(a["bbox"][0], b["bbox"][0]), min(ay0, by0),
                                max(a["bbox"][2], b["bbox"][2]), max(ay1, by1)]
                left["max_size"] = max(a["max_size"], b["max_size"])
                left["bold"] = a["bold"] or b["bold"]
                left["math_font"] = a["math_font"] or b["math_font"]
                blocks.pop(j)
                changed = True
                break
            if changed:
                break
    return blocks


def parse_fitz(path):
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz
    doc = fitz.open(path)
    pages = []
    for i, page in enumerate(doc, start=1):
        W, H = page.rect.width, page.rect.height
        raw = merge_same_line(page_blocks(page), W)
        # 正文字号：取长文本块字号的众数（中位数）
        long_sizes = [b["max_size"] for b in raw if len(b["text"]) >= 60 and b["max_size"]]
        body_size = statistics.median(long_sizes) if long_sizes else (statistics.median([b["max_size"] for b in raw]) if raw else 0)
        # 摘要位置：用于判定作者/单位行
        abstract_y = None
        for b in raw:
            if b["text"].strip().lower().startswith("abstract") or b["text"].strip() == "Abstract":
                abstract_y = b["bbox"][3]
                break
        blocks = []
        for b in raw:
            x0, y0, x1, y1 = b["bbox"]
            typ = classify(b["text"], y0, y1, H, W, b["max_size"], b["bold"],
                           body_size, b["math_font"], abstract_y, i, x0)
            # arXiv 侧边栏：极窄且高
            if (x1 - x0) < 0.12 * W and (y1 - y0) > (x1 - x0) * 3 and typ in ("body", "table_row"):
                typ = "margin"
            fno = None
            if typ == "formula":
                m = EQ_NO.search(b["text"].strip())
                fno = m.group(1) if m else None
            blocks.append({"bbox": b["bbox"], "col": None, "type": typ, "text": b["text"],
                           "size": b["max_size"], "bold": b["bold"], "formula_no": fno})
        # 分栏
        mid = W / 2.0
        left = [b for b in blocks if b["bbox"][2] <= mid + 2]
        right = [b for b in blocks if b["bbox"][0] >= mid - 2]
        two_col = len(left) >= 3 and len(right) >= 3 and (len(blocks) - len(left) - len(right)) <= max(2, len(blocks) // 6)
        for b in blocks:
            if not two_col:
                b["col"] = 0
            elif b in left:
                b["col"] = 0
            elif b in right:
                b["col"] = 1
            else:
                b["col"] = -1
        # 阅读顺序：通栏块切带，带内按列再按 y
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
                      "columns": 2 if two_col else 1, "body_size": body_size, "blocks": ordered})
    # 公式编号配对：同一页内 y 相邻的 "(n)" 块
    NUM_TAIL = re.compile(r"\((\d{1,2})\)\s*$")
    for p in pages:
        merged = set()
        for b in p["blocks"]:
            if b["type"] != "formula" or b.get("formula_no"):
                continue
            by0, by1 = b["bbox"][1], b["bbox"][3]
            for o in p["blocks"]:
                if o is b or id(o) in merged:
                    continue
                oy0, oy1 = o["bbox"][1], o["bbox"][3]
                overlap = min(by1, oy1) - max(by0, oy0)
                if overlap < 0.5 * min(by1 - by0, oy1 - oy0):
                    continue
                m = NUM_TAIL.search(o["text"].strip())
                if not m:
                    continue
                b["formula_no"] = m.group(1)
                if o["text"].strip().startswith(")"):  # 同行续块，合并正文
                    b["text"] = (b["text"] + " " + o["text"].strip()).strip()
                    o["type"] = "formula_fragment"
                merged.add(id(o))
                break

    # 同页同编号去重：保留正文更长的那个
    for p in pages:
        seen = {}
        for b in p["blocks"]:
            if b["type"] == "formula" and b.get("formula_no"):
                no = b["formula_no"]
                if no in seen:
                    keep_b = seen[no] if len(seen[no]["text"]) >= len(b["text"]) else b
                    drop_b = b if keep_b is seen[no] else seen[no]
                    drop_b["formula_no"] = None
                    seen[no] = keep_b
                else:
                    seen[no] = b

    # 跨页重复短行 + 靠页边 → 页眉页脚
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
            if b["text"].strip() in repeat and b["type"] in ("body", "heading"):
                y0, y1 = b["bbox"][1], b["bbox"][3]
                if y0 < 0.10 * H or y1 > 0.90 * H:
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
                               "col": 0, "type": "body", "text": w["text"], "size": 0, "bold": False})
            for j, b in enumerate(blocks, start=1):
                b["seq"] = j
            pages.append({"page": i, "width": round(W, 1), "height": round(H, 1),
                          "columns": 1, "body_size": 0, "blocks": blocks})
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

    from collections import Counter
    counts = Counter(b["type"] for p in pages for b in p["blocks"])
    stats = {"pages": len(pages), "blocks": sum(len(p["blocks"]) for p in pages),
             "two_col_pages": sum(1 for p in pages if p["columns"] == 2),
             "types": dict(counts)}
    json.dump({"source": args.pdf, "method": method, "warnings": warnings,
               "stats": stats, "pages": pages},
              open(args.output, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    if args.pages_out:
        pj = [{"page": p["page"],
               "text": "\n".join(b["text"] for b in p["blocks"]
                                 if b["type"] not in ("header", "footer", "margin"))}
              for p in pages]
        json.dump({"pages": pj, "warnings": warnings},
                  open(args.pages_out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print(f"OK: {method} 解析 {stats['pages']} 页 / {stats['blocks']} 块 / 双栏页 {stats['two_col_pages']}")
    print("   类型分布: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items(), key=lambda x: -x[1])))
    sys.exit(0)


if __name__ == "__main__":
    main()
