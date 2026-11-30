#!/usr/bin/env python3
"""selfcheck.py — 解析结果完整性闸门（零模型请求）。PASS(0)/FAIL(1)。

检查：
1. 页与块：pages>0，block>0，每块都有 bbox/page/seq
2. 页眉页脚：已单列（或明确声明无）
3. 章节：识别成功，或已声明"无显式标题"降级
4. 题注：caption 块与 captions 列表一致
5. 表格：若给了 tables.json，result 中的表格数应一致
6. 契约：case.json 的 output_contract 字段齐全；status/limits 一致
"""
import argparse
import json
import sys

STATUS_ENUM = ("success", "partial", "failed", "stuck")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("result_json")
    ap.add_argument("doc_json")
    ap.add_argument("case_json")
    ap.add_argument("--sections", default=None)
    ap.add_argument("--tables", default=None)
    args = ap.parse_args()

    res = json.load(open(args.result_json, encoding="utf-8"))
    doc = json.load(open(args.doc_json, encoding="utf-8"))
    case = json.load(open(args.case_json, encoding="utf-8"))
    problems = []

    pages = doc.get("pages", [])
    blocks = [b for p in pages for b in p.get("blocks", [])]
    if not pages:
        problems.append("版面解析 0 页")
    if not blocks:
        problems.append("版面解析 0 块")
    bad = [b for b in blocks if not b.get("bbox") or b.get("seq") is None]
    if bad:
        problems.append(f"{len(bad)} 个块缺 bbox/seq（无法回链）")

    hf = [b for b in blocks if b.get("type") in ("header", "footer")]
    # 仅当确实存在跨页重复短行、却未被分流时才报错（无页眉的论文不应误判）
    from collections import Counter
    seen = Counter()
    for p in pages:
        H = p.get("height") or 0
        for b in p.get("blocks", []):
            t = b.get("text", "").strip()
            y0, y1 = (b.get("bbox") or [0, 0, 0, 0])[1], (b.get("bbox") or [0, 0, 0, 0])[3]
            if len(t) < 80 and (y0 < 0.10 * H or y1 > 0.90 * H):
                seen[t] += 1
    dup = [t for t, c in seen.items() if c >= max(2, int(0.3 * len(pages))) and t]
    if dup and not hf:
        problems.append(f"页边存在跨页重复行 {len(dup)} 条但未分流为页眉/页脚")

    if args.sections:
        secs = json.load(open(args.sections, encoding="utf-8")).get("sections", [])
        if not secs:
            problems.append("未识别章节（如原文无标题，需在 limits 声明降级）")
        res_ids = {s.get("id") for s in res.get("sections", [])}
        miss = [s.get("id") for s in secs if s.get("id") not in res_ids]
        if miss:
            problems.append(f"result 缺章节: {miss[:8]}")

    cap_blocks = [b for b in blocks if b.get("type") == "caption"]
    if len(cap_blocks) != len(res.get("captions", [])):
        problems.append(f"题注不一致：块 {len(cap_blocks)} 条 / result {len(res.get('captions', []))} 条")

    if args.tables:
        t = json.load(open(args.tables, encoding="utf-8"))
        if t.get("count", 0) != len(res.get("tables", [])):
            problems.append(f"表格数不一致：tables.json {t.get('count')} / result {len(res.get('tables', []))}")

    for f in (case.get("output_contract") or []):
        if f not in res:
            problems.append(f"output_contract 字段缺失: {f}")
    if res.get("status") not in STATUS_ENUM:
        problems.append(f"status 非法: {res.get('status')}")
    if res.get("status") != "success" and not res.get("limits"):
        problems.append("非 success 但 limits 为空")

    print(f"== 页 {len(pages)} | 块 {len(blocks)} | 双栏页 {sum(1 for p in pages if p.get('columns')==2)} "
          f"| 题注 {len(cap_blocks)} ==")
    if problems:
        print("FAIL:")
        for p in problems:
            print(" -", p)
        sys.exit(1)
    print("PASS: 全部检查通过，可组装")
    sys.exit(0)


if __name__ == "__main__":
    main()
