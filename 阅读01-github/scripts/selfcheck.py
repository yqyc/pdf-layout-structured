#!/usr/bin/env python3
"""selfcheck.py — 答卷完整性闸门（零模型请求）。PASS(0)/FAIL(1)。

检查：
1. 题目覆盖：questions.json 的每题都有非空答案
2. 依据合规：A1 无证据 / A2 引句非逐字 / A3 数字无据，违规必须为 0
3. 定位有效：每条 evidence 的 (page, seq) 必须在版面结果里存在
4. 契约与状态：output_contract 字段齐全；非 success 必须有 limits
"""
import argparse
import json
import sys

STATUS_ENUM = ("success", "partial", "failed", "stuck")
BUILD_FIELDS = {"case_id", "verification", "violations", "answers",
                "limits", "unreported", "uncertain_items", "conflicts", "changes"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("answers_json")
    ap.add_argument("questions_json")
    ap.add_argument("case_json")
    ap.add_argument("--report", default=None)
    ap.add_argument("--doc", default=None)
    args = ap.parse_args()

    ans = json.load(open(args.answers_json, encoding="utf-8"))
    answers = ans.get("answers", ans) if isinstance(ans, dict) else ans
    qs = json.load(open(args.questions_json, encoding="utf-8"))
    qlist = qs.get("questions", [])
    case = json.load(open(args.case_json, encoding="utf-8"))
    rep = json.load(open(args.report, encoding="utf-8")) if args.report else {}

    problems = []
    # 固定结构清单：评分细则点名要覆盖的九项，缺一不可（答不出须在 unreported 申报）
    required = {f"S{i}" for i in range(1, 10)}
    qids = {q.get("qid") for q in qlist}
    absent = sorted(required - qids)
    if absent:
        problems.append(f"questions.json 缺固定结构清单题: {absent}")
    amap = {a.get("qid"): a for a in answers}
    missing = [q.get("qid") for q in qlist if not (amap.get(q.get("qid"), {}).get("answer") or "").strip()]
    if missing:
        problems.append(f"{len(missing)} 题未作答: {missing[:8]}")

    if not args.report:
        problems.append("缺少 check_answers 报告（未核验）")
    else:
        v = rep.get("violations", [])
        for rule in ("A1", "A2", "A3"):
            hit = [x for x in v if x.get("rule") == rule]
            if hit:
                label = {"A1": "无依据", "A2": "引句非逐字", "A3": "数字无据"}[rule]
                problems.append(f"{label} {len(hit)} 条")

    if args.doc:
        doc = json.load(open(args.doc, encoding="utf-8"))
        valid = {(p["page"], b.get("seq")) for p in doc.get("pages", []) for b in p.get("blocks", [])}
        bad = [(a.get("qid"), e.get("page"), e.get("seq"))
               for a in answers for e in (a.get("evidence") or [])
               if (e.get("page"), e.get("seq")) not in valid]
        if bad:
            problems.append(f"{len(bad)} 条证据定位不存在: {bad[:5]}")

    for f in (case.get("output_contract") or []):
        if f in BUILD_FIELDS:
            continue
        if f not in (ans if isinstance(ans, dict) else {}):
            problems.append(f"output_contract 字段缺失: {f}")
    status = ans.get("status") if isinstance(ans, dict) else None
    if status not in STATUS_ENUM:
        problems.append(f"status 非法: {status}")
    if status != "success" and isinstance(ans, dict) and not ans.get("limits"):
        problems.append("非 success 但 limits 为空")

    print(f"== 题 {len(qlist)} | 已答 {len(qlist) - len(missing)} | 违规 {len(rep.get('violations', []))} ==")
    if problems:
        print("FAIL:")
        for p in problems:
            print(" -", p)
        sys.exit(1)
    print("PASS: 答卷齐全、依据可回查，可交付")
    sys.exit(0)


if __name__ == "__main__":
    main()
