#!/usr/bin/env python3
"""answer_sheet.py — 答卷组装（零模型请求）。

把 questions.json（案例要问什么）+ answers.json（模型逐题作答）组装成：
- result.json：answers[]（问题/答案/证据锚点/置信度）+ 核验统计 + 申报项
- notes.md：人类可读的答题卡（评委主要看它）
"""
import argparse
import json
import os
import sys


def _load(p, default=None):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception as e:
        print(f"WARN: 读取 {p} 失败: {e}", file=sys.stderr)
        return default


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("answers_json")
    ap.add_argument("case_json")
    ap.add_argument("-o", "--output", required=True)
    ap.add_argument("--questions", default=None)
    ap.add_argument("--report", default=None)
    ap.add_argument("--document", default=None, help="结构化文档 markdown，随卷交付")
    args = ap.parse_args()

    os.makedirs(args.output, exist_ok=True)
    ans = _load(args.answers_json, {"answers": [], "status": "failed", "limits": ["缺少答卷"]})
    answers = ans.get("answers", ans) if isinstance(ans, dict) else ans
    qs = _load(args.questions, {}) or {}
    qlist = qs.get("questions", [])
    case = _load(args.case_json, {}) or {}
    rep = _load(args.report, {}) or {}

    qmap = {q.get("qid"): q.get("question") for q in qlist}
    case_id = case.get("case_id") or case.get("id") or "unknown"

    rows = []
    for a in answers:
        qid = a.get("qid")
        rows.append({"qid": qid,
                     "question": a.get("question") or qmap.get(qid) or "",
                     "answer": a.get("answer"),
                     "evidence": [{"page": e.get("page"), "seq": e.get("seq"),
                                   "quote": e.get("quote"), "note": e.get("note")}
                                  for e in (a.get("evidence") or [])],
                     "confidence": a.get("confidence", "high"),
                     "anchor": ({"page": (a.get("evidence") or [{}])[0].get("page"),
                                 "seq": (a.get("evidence") or [{}])[0].get("seq")}
                                if a.get("evidence") else None)})

    answered = sum(1 for r in rows if (r["answer"] or "").strip())
    with_ev = sum(1 for r in rows if r["evidence"])
    status = ans.get("status") or ("success" if answered == len(rows) == len(qlist) and len(rows) else "partial")
    limits = ans.get("limits") or []
    if status != "success" and not limits:
        limits = ["未全部作答或未全部取证，按 partial 交付"]

    result = {
        "case_id": case_id,
        "status": status,
        "answers": rows,
        "verification": {
            "questions": len(qlist) or len(rows),
            "answered": answered,
            "with_evidence": with_ev,
            "quotes_ok": rep.get("stats", {}).get("quotes_ok", 0),
            "quotes_checked": rep.get("stats", {}).get("quotes_checked", 0),
            "numbers_checked": rep.get("stats", {}).get("numbers_checked", 0),
            "violations": len(rep.get("violations", [])),
        },
        "violations": rep.get("violations", []),
        "unreported": ans.get("unreported", []),
        "uncertain_items": ans.get("uncertain_items", []),
        "conflicts": ans.get("conflicts", []),
        "changes": ans.get("changes", []),
        "limits": limits,
    }
    if args.document and os.path.exists(args.document):
        md = open(args.document, encoding="utf-8").read()
        open(os.path.join(args.output, "document.md"), "w", encoding="utf-8").write(md)
        result["document"] = {"path": "document.md", "chars": len(md)}
    json.dump(result, open(os.path.join(args.output, "result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    L = [f"# 解析答卷（{case_id}）", "",
         f"- 题数 {len(rows)} | 已答 {answered} | 有据 {with_ev} | 违规 {len(result['violations'])}", ""]
    for r in rows:
        L += [f"## {r['qid']}. {r['question']}", "", f"**答：** {r['answer'] or '（未作答）'}", ""]
        if r["evidence"]:
            L.append("**依据：**")
            for e in r["evidence"]:
                L.append(f"- p.{e['page']} 第 {e['seq']} 块：\"{str(e['quote'])[:160]}\"")
            L.append("")
    if result["limits"]:
        L += ["## 边界与限制", ""] + [f"- {x}" for x in result["limits"]]
    open(os.path.join(args.output, "notes.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")

    print(f"OK: result.json + notes.md -> {args.output} | 题 {len(rows)} | 已答 {answered} | 违规 {len(result['violations'])}")
    sys.exit(0)


if __name__ == "__main__":
    main()
