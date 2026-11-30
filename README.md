# PDF-layout-structured — 版面对齐的文档解析 Skill

Playground「阅读01｜文献文档解析」赛题作品。

**作品目录：`阅读01-github/`（入口 `阅读01-github/SKILL.md`）**&#8203;

把科研 PDF 解析成**可回链的结构化版面结果**：

- **提得全**：正文 / 题注 / 公式 / 表格行 / 页眉页脚分流，逐字提取不漏块
- **排得对**：双栏按「左栏→右栏」、通栏块作分隔带，`seq` 即阅读顺序
- **拆得清**：章节层级 + 表格行列（支持无边框表）+ 公式块
- **核得回**：每块带 `page / seq / bbox` 三元锚点

## 快速开始

详见 `阅读01-github/README.md`；设计动机与基线对比见 `阅读01-github/DESIGN.md`。

## 结构

- `SKILL.md` 技能主入口（六步流程，五步机器自动化）
- `scripts/` layout_parse / detect_sections / extract_tables / build_result / selfcheck
- `templates/` result.json 结构模板
- `examples/` 最小调用示例

## 说明

依赖 Python 3 + PyMuPDF；表格检测优先用 PyMuPDF 内置能力，pdfplumber 作兜底。
