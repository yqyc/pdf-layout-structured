#!/usr/bin/env python3
"""detect_sections.py — 从 pages.json 识别论文自身章节骨架（第 2 步，零模型请求）。

识别策略（按可信度从高到低）:
1. 行内编号标题: "1 Introduction" / "2.1 Methods"
2. 编号与标题分行（部分 PDF 提取会拆开）: 上一行 "3.2" + 下一行短标题
3. 整行恰为常见标题词: Abstract / Introduction / 摘要 / 结论 ...
4. 兜底: 按页生成"段落级伪章节"并打 warning。

标题卫生规则: 标题必须含 ≥3 个字母/汉字，纯数字或含大量数字的行不算标题
（避免把参考文献编号、图表轴数字当章节）。

输出 sections.json: {sections:[{id, level, title, page_start, page_end}],
headings_found, warnings}
"""
import argparse
import json
import re
import sys

NUMBERED = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,3})[. ]?\s+([A-Za-z\u4e00-\u9fff][^\n]{0,78})$")
BARE_NUMBER = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,2})$")
TITLE_WORDS = [
    r"abstract", r"introduction", r"background", r"related work", r"literature review",
    r"methods?", r"methodology", r"materials and methods", r"experimental(?:s| section)?",
    r"results?(?: and discussion)?", r"discussion", r"conclusions?", r"summary",
    r"acknowledg(?:e?ments?)?", r"references", r"appendix(?:es)?",
    r"摘要", r"引言", r"前言", r"相关工作", r"文献综述", r"方法", r"实验", r"材料与方法",
    r"结果(?:与分析)?", r"讨论", r"结论", r"总结", r"致谢", r"参考文献", r"附录",
]
TITLE_RE = re.compile(r"^(?:%s)\s*$" % "|".join(TITLE_WORDS), re.IGNORECASE)


def n_letters(s):
    return len(re.findall(r"[A-Za-z\u4e00-\u9fff]", s))


def is_clean_title(s):
    """标题卫生: 长度 2-80, 含 ≥3 个字母/汉字, 且不是纯数字串。"""
    s = s.strip()
    if not (2 <= len(s) <= 80):
        return False
    if n_letters(s) < 3:
        return False
    if re.fullmatch(r"[\d\s.,;:·|/\-–—()#]+", s):
        return False
    return True


def find_headings(pages):
    """返回 [(page, line_no, sid, title, level)]"""
    out = []
    for p in pages:
        lines = p["text"].split("\n")
        i = 0
        while i < len(lines):
            s = lines[i].strip()
            nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
            hit = None
            m = NUMBERED.match(s)
            if m and is_clean_title(m.group(2)):
                hit = (m.group(1), m.group(2).strip(), m.group(1).count(".") + 1)
            if not hit:
                # 编号行 + 下一行短标题（提取拆开的编号标题）
                bn = BARE_NUMBER.match(s)
                if bn and is_clean_title(nxt) and n_letters(nxt) >= 4 and len(nxt) <= 60 \
                        and not nxt.endswith((".", ";", ",")):
                    hit = (bn.group(1), nxt, bn.group(1).count(".") + 1)
                    i += 1  # 跳过标题行
            if not hit:
                # 整行恰为常见标题词（这个 PDF 把编号拆走了，标题词独立成行）
                if TITLE_RE.match(s) and n_letters(s) >= 3:
                    hit = (None, s, 1)
            if hit:
                number, title, level = hit
                out.append((p["page"], i, number, title, level))
            i += 1
    return out


def sequence_filter(headings):
    """章节序号连续性过滤: 真章节号续接前文层级，表格分数(88.3/23.75)自然被拒。"""
    acc, rejected = [], []
    last_l1, last_l2 = 0, 0
    for (page, line_no, number, title, level) in headings:
        if number is None:
            acc.append((page, line_no, None, title, level))
            continue
        parts = [int(x) for x in number.split(".")]
        ok = False
        if len(parts) == 1:
            n = parts[0]
            if n == 1 or (last_l1 and last_l1 <= n <= last_l1 + 2):
                ok, last_l1, last_l2 = True, n, 0
        elif len(parts) == 2:
            x, y = parts
            if (x == last_l1 or (x == last_l1 + 1 and y == 1)) and (y == 1 or last_l2 < y <= last_l2 + 3):
                ok = True
                if x == last_l1 + 1:
                    last_l1 = x
                last_l2 = y
        else:
            x, y = parts[0], parts[1]
            if x == last_l1 and y in (last_l2, last_l2 + 1):
                ok = True
        (acc if ok else rejected).append((page, line_no, number, title, level))
    return acc, rejected


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pages_json")
    ap.add_argument("-o", "--output", required=True)
    args = ap.parse_args()

    data = json.load(open(args.pages_json, encoding="utf-8"))
    pages = data.get("pages", [])
    warnings = list(data.get("warnings", []))

    headings, rejected_raw = sequence_filter(find_headings(pages))
    if rejected_raw:
        warnings.append(f"序号连续性过滤剔除 {len(rejected_raw)} 个疑似表格行/编号噪音")

    # 去重: 相同编号+标题的跨页重复（如页眉重复出现）
    seen, dedup = set(), []
    for h in headings:
        number, title = h[2], h[3]
        key = (number, title.lower())
        if number is not None and key in seen:
            continue
        seen.add(key)
        dedup.append(h)
    headings = dedup

    sections = []
    if headings:
        last_page = pages[-1]["page"] if pages else 1
        for idx, (page, _ln, number, title, level) in enumerate(headings):
            nxt = headings[idx + 1][0] if idx + 1 < len(headings) else last_page
            sid = number if number else f"t{idx + 1}"
            sections.append({"id": sid, "level": level, "title": title,
                             "page_start": page, "page_end": max(page, nxt)})
        warnings.append(f"识别到 {len(sections)} 个标题级章节；笔记骨架应按此组织")
        if not any(re.match(r"^\d", s["id"]) for s in sections):
            warnings.append("章节未带原文编号（提取时编号与标题分离或原文未编号），section_id 为顺序标签 t1,t2,...")
    else:
        for p in pages:
            sections.append({"id": f"p{p['page']}", "level": 1,
                             "title": f"第 {p['page']} 页段落组（原文献无显式章节标题）",
                             "page_start": p["page"], "page_end": p["page"]})
        warnings.append("未识别到显式章节标题，已按页生成段落级伪章节；笔记中必须注明'原文献无显式章节标题'")

    out = {"headings_found": bool(headings), "sections": sections, "warnings": warnings}
    json.dump(out, open(args.output, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"OK: {len(sections)} 个 section, headings_found={bool(headings)}, warnings={len(warnings)}")
    sys.exit(0)


if __name__ == "__main__":
    main()
