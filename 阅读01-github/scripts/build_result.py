#!/usr/bin/env python3
"""build_result.py — 组装解析结果（零模型请求）。

输入：doc.json（版面块）+ sections.json + tables.json（可选）+ case.json
输出：/app/output/result.json 与 notes.md（结构报告：逐页块 + 章节树 + 表格）
"""
import argparse
import json
import os
import sys


def _load(p, default):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception as e:
        print(f"WARN: 读取 {p} 失败: {e}", file=sys.stderr)
        return default


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("doc_json")
    ap.add_argument("case_json")
    ap.add_argument("-o", "--output", required=True)
    ap.add_argument("--sections", default=None)
    ap.add_argument("--tables", default=None)
    args = ap.parse_args()

    os.makedirs(args.output, exist_ok=True)
    doc = _load(args.doc_json, {"pages": [], "warnings": []})
    case = _load(args.case_json, {})
    secs = _load(args.sections, {}).get("sections", []) if args.sections else []
    tabs = _load(args.tables, {}).get("tables", []) if args.tables else []

    case_id = case.get("case_id") or case.get("id") or case.get("caseId") or "unknown"
    pages = doc.get("pages", [])

    blocks_out, captions, unreadable = [], [], []
    for p in pages:
        for b in p.get("blocks", []):
            item = {"page": p["page"], "seq": b.get("seq"), "type": b.get("type"),
                    "bbox": b.get("bbox"), "col": b.get("col"), "text": b.get("text"),
                    "anchor": {"page": p["page"], "seq": b.get("seq"), "bbox": b.get("bbox")}}
            blocks_out.append(item)
            if b.get("type") == "caption":
                captions.append({"page": p["page"], "seq": b.get("seq"),
                                 "text": b.get("text"), "bbox": b.get("bbox")})
            if not (b.get("text") or "").strip():
                unreadable.append({"page": p["page"], "seq": b.get("seq"), "reason": "空文本块"})

    with_bbox = sum(1 for b in blocks_out if b.get("bbox"))
    hf = sum(1 for b in blocks_out if b.get("type") in ("header", "footer"))
    status = "success" if pages and blocks_out and with_bbox == len(blocks_out) else "partial"
    limits = [] if status == "success" else ["部分块缺少 bbox 或页面为空，见 verification"]
    if tabs == [] and args.tables:
        limits.append("未结构化表格（可能无表格或解析器不可用）")

    result = {
        "case_id": case_id,
        "status": status,
        "method": doc.get("method"),
        "pages": [{"page": p["page"], "width": p.get("width"), "height": p.get("height"),
                   "columns": p.get("columns"), "block_count": len(p.get("blocks", []))} for p in pages],
        "blocks": blocks_out,
        "sections": secs,
        "tables": tabs,
        "captions": captions,
        "verification": {
            "page_count": len(pages),
            "block_count": len(blocks_out),
            "blocks_with_bbox": with_bbox,
            "header_footer_blocks": hf,
            "two_column_pages": sum(1 for p in pages if p.get("columns") == 2),
            "sections_detected": len(secs),
            "tables_structured": len(tabs),
            "captions": len(captions),
            "unreadable": len(unreadable),
        },
        "unreadable": unreadable,
        "uncertain_items": doc.get("warnings", []),
        "conflicts": [],
        "changes": [{"step": "layout", "change": f"{doc.get('method')} 解析；双栏重排；页眉页脚单列"}],
        "limits": limits,
    }

    contract = case.get("output_contract") or case.get("outputContract") or []
    errors = []
    for f in contract:
        if f not in result:
            errors.append(f"output_contract 字段缺失: {f}")
    result["validation_errors"] = errors

    json.dump(result, open(os.path.join(args.output, "result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    # 结构报告
    L = [f"# 文档解析报告（{case_id}）", "",
         f"- 方法：{doc.get('method')} | 页数 {len(pages)} | 块 {len(blocks_out)} | 双栏页 "
         f"{result['verification']['two_column_pages']} | 章节 {len(secs)} | 表格 {len(tabs)}", ""]
    if secs:
        L += ["## 章节结构", ""]
        for s in secs:
            L.append(f"- {'  ' * (s.get('level', 1) - 1)}[{s.get('id')}] {s.get('title')}（p.{s.get('page_start')}–{s.get('page_end')}）")
        L.append("")
    if tabs:
        L += ["## 表格", ""]
        for i, t in enumerate(tabs, start=1):
            L += [f"### 表 {i}（p.{t['page']}，{t['n_rows']}×{t['n_cols']}）", "", t["markdown"], ""]
    L += ["## 逐页块（阅读顺序）", ""]
    for p in pages:
        L.append(f"### 第 {p['page']} 页（{p.get('columns')} 栏）")
        for b in p.get("blocks", []):
            L.append(f"- `{b.get('type')}` #{b.get('seq')} [{','.join(str(x) for x in (b.get('bbox') or []))}] {b.get('text', '')[:120]}")
        L.append("")
    open(os.path.join(args.output, "notes.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")

    print(f"OK: result.json + notes.md -> {args.output} | status={status} | 块 {len(blocks_out)} | "
          f"章节 {len(secs)} | 表格 {len(tabs)}")
    sys.exit(0)


if __name__ == "__main__":
    main()
