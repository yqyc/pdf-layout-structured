#!/usr/bin/env python3
"""check_answers.py — 答卷核验（零模型请求）。

三条规则（对应"回答问题，也给出依据"）：
A1 有答案有依据：每题必须有答案 + ≥1 条证据（page/seq/quote）
A2 引句真实：quote 必须逐字出现在该 (page, seq) 块的原文里
A3 数字有据：答案里的数字，必须能在证据块原文中找到；结构统计类数字（章节数、表数）
             须在 derived 中申报来源（如 {"value":"25","source":"sections.json 章节计数"}）
"""
import argparse
import json
import re
import sys

NUM = re.compile(r"\d+(?:[.,]\d+)*")


def norm(s):
    return re.sub(r"\s+", " ", (s or "").lower()).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("answers_json")
    ap.add_argument("doc_json")
    ap.add_argument("-o", "--output", required=True)
    ap.add_argument("--sections", default=None, help="sections.json：章节号可豁免")
    ap.add_argument("--tables", default=None, help="tables.json：表号可豁免，并自动登记表数")
    ap.add_argument("--facts", default=None, help="facts.json：标题清单里的章节号可豁免")
    args = ap.parse_args()

    ans = json.load(open(args.answers_json, encoding="utf-8"))
    answers = ans.get("answers", ans) if isinstance(ans, dict) else ans
    doc = json.load(open(args.doc_json, encoding="utf-8"))

    blocks = {}
    for p in doc.get("pages", []):
        for b in p.get("blocks", []):
            blocks[(p["page"], b.get("seq"))] = b.get("text", "")

    # 定位符豁免集：证据页码、章节号、表号/图号
    exempt = set()
    for a in answers:
        for e in (a.get("evidence") or []):
            if e.get("page") is not None:
                exempt.add(str(e["page"]))
    if args.sections:
        try:
            for sec in json.load(open(args.sections, encoding="utf-8")).get("sections", []):
                sid = str(sec.get("id") or "")
                if sid:
                    exempt.add(sid)          # 完整章节号，如 3.1
                for part in sid.split("."):
                    if part.isdigit():
                        exempt.add(part)
                m = re.match(r"^(\d+)", sec.get("title") or "")
                if m:
                    exempt.add(m.group(1))
        except Exception:
            pass
    if args.tables:
        try:
            for t in json.load(open(args.tables, encoding="utf-8")).get("tables", []):
                if t.get("table_no"):
                    exempt.add(str(t["table_no"]))
                m = re.search(r"Table\s*(\d+)", t.get("caption") or "")
                if m:
                    exempt.add(m.group(1))
        except Exception:
            pass

    if args.facts:
        try:
            fj = json.load(open(args.facts, encoding="utf-8"))
            for h in (fj.get("sections", {}).get("headings_fallback") or []):
                m = re.match(r"^(\d+(?:\.\d+)+)", str(h).strip())
                if m:
                    exempt.add(m.group(1))
        except Exception:
            pass

    violations, stats = [], {"questions": len(answers), "with_evidence": 0,
                             "quotes_checked": 0, "quotes_ok": 0, "numbers_checked": 0}
    for a in answers:
        qid = a.get("qid")
        text = (a.get("answer") or "").strip()
        evs = a.get("evidence") or []
        if not text:
            violations.append({"qid": qid, "rule": "A1", "detail": "答案为空"})
            continue
        if not evs:
            violations.append({"qid": qid, "rule": "A1", "detail": "无证据"})
            continue
        stats["with_evidence"] += 1
        pool = ""
        for e in evs:
            key = (e.get("page"), e.get("seq"))
            src = blocks.get(key)
            if src is None:
                violations.append({"qid": qid, "rule": "A1",
                                   "detail": f"证据定位不存在: p{e.get('page')}#{e.get('seq')}"})
                continue
            pool += " " + src
            if e.get("quote"):
                stats["quotes_checked"] += 1
                if norm(e["quote"]) in norm(src):
                    stats["quotes_ok"] += 1
                else:
                    violations.append({"qid": qid, "rule": "A2",
                                       "detail": f"引句非逐字（p{e.get('page')}#{e.get('seq')}）"})
        # 页码类定位符：从"第 11、12 页""page 5""p.5"里提取
        for m in re.finditer(r"第\s*([\d、,，\s]+?)\s*页", text):
            for g in re.findall(r"\d+", m.group(1)):
                exempt.add(g)
        for m in re.finditer(r"(?:page|p\.)\s*(\d+)", text, re.I):
            exempt.add(m.group(1))
        derived = {str(d.get("value")) for d in (a.get("derived") or []) if d.get("source")}
        for n in NUM.findall(text):
            stats["numbers_checked"] += 1
            if n in derived or n in exempt:
                continue
            # 完整数值匹配（28.5 ≠ 28.4；2 ≠ 28.4），千分位两写法等价
            pat = r"(?<![\d.])" + re.escape(n) + r"(?![\d.])"
            pat2 = r"(?<![\d.])" + re.escape(n.replace(",", "")) + r"(?![\d.])"
            if re.search(pat, pool) or re.search(pat2, pool) or re.search(pat2, pool.replace(",", "")):
                continue
            violations.append({"qid": qid, "rule": "A3", "detail": f"答案中的数字无据: {n}"})

    out = {"ok": not violations, "stats": stats, "violations": violations}
    json.dump(out, open(args.output, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"OK: {stats['questions']} 题，有据 {stats['with_evidence']}，"
          f"引句 {stats['quotes_ok']}/{stats['quotes_checked']}，违规 {len(violations)}")
    sys.exit(0)


if __name__ == "__main__":
    main()
