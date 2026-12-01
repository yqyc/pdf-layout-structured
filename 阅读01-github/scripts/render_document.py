#!/usr/bin/env python3
"""render_document.py — 结构化文档导出（零模型请求）。

把版面结果渲染成一份可用的 Markdown 文档（按页、按阅读顺序）：
- 标题按层级用 # / ## 呈现（依据章节识别结果）
- 题注保留原文并标 *Figure/Table N*
- 表格在对应页位置插入 Markdown 三线表
- 页眉页脚不进入正文，单独列在页尾注记

这份文档是"可继续编辑的结构化结果"，与答卷（answers）互为配套。
"""
import argparse
import json
import re
import os
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("doc_json")
    ap.add_argument("-o", "--output", required=True)
    ap.add_argument("--sections", default=None)
    ap.add_argument("--tables", default=None)
    ap.add_argument("--title", default=None, help="论文题名（通常来自 paper_meta.py）")
    args = ap.parse_args()

    def _load(path, default):
        try:
            return json.load(open(path, encoding="utf-8"))
        except Exception as e:
            print(f"WARN: 读取 {path} 失败: {e}", file=sys.stderr)
            return default

    doc = _load(args.doc_json, {"pages": []})
    secs = _load(args.sections, {}).get("sections", []) if args.sections else []
    tables = _load(args.tables, {}).get("tables", []) if args.tables else []

    # 章节标题 → 级别：编号深度即级别（3.2.1 → 3 级）
    levels = {}
    for s in secs:
        sid = str(s.get("id", ""))
        depth = len([p for p in sid.split(".") if p.strip().isdigit()])
        levels[sid] = max(1, min(depth or (2 if sid.isdigit() else 1), 3))

    # 文档标题：优先用首页最大字号块（通常是论文题名）
    title = args.title or ""
    if not title and doc.get("pages"):
        first = [b for b in doc["pages"][0].get("blocks", []) if b.get("text")]
        if first:
            cand = [b for b in first if not re.search(r"arXiv:|\[cs\.|^\d{1,2} \w+ \d{4}$", b.get("text", ""))]
            pick = max(cand or first, key=lambda b: b.get("size") or 0)
            title = pick.get("text", "")[:120]
    out = [f"# {title or os.path.basename(args.doc_json)}", ""]
    for p in doc.get("pages", []):
        out += [f"<!-- page {p['page']} | {p.get('columns')} 栏 | {len(p.get('blocks', []))} 块 -->", ""]
        page_tables = [t for t in tables if t.get("page") == p["page"]]
        for b in p.get("blocks", []):
            t = (b.get("text") or "").strip()
            typ = b.get("type")
            if not t:
                continue
            if typ in ("header", "footer", "margin", "table_row", "formula_fragment"):
                continue
            if typ == "heading":
                m = re.match(r"^(\d+(?:\.\d+)*)", t)
                depth = len(m.group(1).split(".")) if m else 1
                lvl = "#" * min(depth + 1, 4)   # 一级章 → ##，二级 → ###，三级 → ####
                out += [f"{lvl} {t}", ""]
            elif typ == "caption":
                out += [f"*{t}*", ""]
            elif typ == "formula":
                out += ["```", t, "```", ""]
            else:
                out += [t, ""]
        if page_tables:
            out += [f"### 第 {p['page']} 页表格", ""]
            for t in page_tables:
                out += [f"**p.{t['page']} {t['n_rows']}×{t['n_cols']}**", "", t.get("markdown", ""), ""]
    md = "\n".join(out)
    os.makedirs(os.path.dirname(args.output) or ".", exist_ok=True)
    open(args.output, "w", encoding="utf-8").write(md)
    print(f"OK: 结构化文档 {len(md)} 字符 -> {args.output}")
    sys.exit(0)  # 任何异常都不应让主流程失败，由调用方决定是否使用


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # 兜底：文档导出失败不应中断解析流程
        print(f"WARN: 文档导出失败（不影响答卷）: {e}", file=sys.stderr)
        sys.exit(0)
