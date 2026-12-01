#!/usr/bin/env python3
"""facts.py — 机器可得的派生事实（第 1.6 步，零模型请求）。

把"数得出来的事"先算好，模型不必自己数、更不该把它们申报成"未报告"：
页数 / 双栏页 / 章节数与清单 / 表格数与清单（含表头首行） / 题注数 / 参考文献条数与起始页
/ 公式块数（含可提取编号） / 标题块数。

输出 facts.json，SKILL 要求 S3-S7 的答案直接引用这些数字，并在 result 里登记 derived。
"""
import argparse
import json
import re
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("doc_json")
    ap.add_argument("-o", "--output", required=True)
    ap.add_argument("--sections", default=None)
    ap.add_argument("--tables", default=None)
    args = ap.parse_args()

    doc = json.load(open(args.doc_json, encoding="utf-8"))
    secs = []
    if args.sections:
        try:
            secs = json.load(open(args.sections, encoding="utf-8")).get("sections", [])
        except Exception:
            secs = []
    tabs = []
    if args.tables:
        try:
            tabs = json.load(open(args.tables, encoding="utf-8")).get("tables", [])
        except Exception:
            tabs = []

    pages = doc.get("pages", [])
    blocks = [{**b, "page": p["page"]} for p in pages for b in p.get("blocks", [])]
    refs = [b for b in blocks if b.get("type") == "ref"]
    forms = [b for b in blocks if b.get("type") == "formula"]
    caps = [b for b in blocks if b.get("type") == "caption"]
    heads = [b for b in blocks if b.get("type") == "heading"]

    # 参考文献：优先 ref 块；否则从 References 节起按行估
    ref_pages = sorted({b["page"] for b in refs})
    facts = {
        "pages": len(pages),
        "two_column_pages": sum(1 for p in pages if p.get("columns") == 2),
        "blocks": len(blocks),
        "headings": {"count": len(heads), "sample": [b["text"][:60] for b in heads[:8]]},
        "sections": {"count": len(secs),
                     "items": [{"id": s.get("id"), "title": s.get("title"),
                                "page_start": s.get("page_start"), "page_end": s.get("page_end")}
                               for s in secs[:40]]},
        "tables": {"count": len(tabs),
                   "items": [{"table_no": t.get("table_no"), "page": t.get("page"),
                              "n_rows": t.get("n_rows"), "n_cols": t.get("n_cols"),
                              "header": (t.get("rows") or [[]])[0],
                              "degraded": bool(t.get("degraded")),
                              "degraded_reason": t.get("degraded_reason", ""),
                              "spans": t.get("spans") or []} for t in tabs],
                   "degraded_count": sum(1 for t in tabs if t.get("degraded"))},
        "captions": {"count": len(caps), "sample": [b["text"][:80] for b in caps[:6]]},
        "formulas": {"count": len(forms),
                     "numbered": [{"no": b.get("formula_no"), "page": b["page"],
                                   "text": b["text"][:100]} for b in forms if b.get("formula_no")],
                     "sample": [{"page": b["page"], "text": b["text"][:100]} for b in forms[:6]]},
        "references": {"count": len(refs), "pages": ref_pages,
                       "first": (refs[0]["text"][:120] if refs else "")},
        "limits": [],
    }
    if facts["sections"]["count"] < 5 and len(heads) >= 10:
        facts["sections"]["degraded"] = True
        facts["sections"]["headings_fallback"] = [b["text"][:60] for b in heads[:30]]
        facts["limits"].append(
            f"章节识别仅得 {facts['sections']['count']} 个（可能被序号连续性过滤误删）；"
            f"已提供 {len(heads)} 个标题块作为替代，S3 应引用标题清单并说明降级"
        )
    if facts["tables"]["degraded_count"]:
        names = [f"表{t.get('table_no') or t.get('page')}" for t in tabs if t.get("degraded")]
        facts["limits"].append(f"{'、'.join(names)} 结构未还原（已标 degraded）：S5 只许引用未降级表的单元格值")
    if not refs:
        facts["limits"].append("未识别到 ref 类型块：参考文献条数不可用（若原文确有参考文献，属解析器限制）")
    if not forms:
        facts["limits"].append("未识别到公式块：可能在原文中不存在，也可能未被解析器识别")

    json.dump(facts, open(args.output, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"OK: facts.json | 页 {facts['pages']} | 双栏 {facts['two_column_pages']} | 章节 {facts['sections']['count']} "
          f"| 表 {facts['tables']['count']} | 题注 {facts['captions']['count']} | 公式 {facts['formulas']['count']} "
          f"| 参考文献 {facts['references']['count']}")
    sys.exit(0)


if __name__ == "__main__":
    main()
