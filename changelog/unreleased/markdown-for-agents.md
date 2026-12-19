---
title: 網站提供給 AI agent 讀的 Markdown 與 llms.txt
type: site
---

建置時從 `data/laws/` 與最新快照另外產生純文字版本，讓 AI agent 不必解析 HTML：

- `/llms.txt`：Markdown 入口。
- `/law/<pcode>.md`：每部法規一份，保留編章節、條、項、款、目；每條後列出引用文字、種類、目標（跨法目標連到該法的 `.md`）與判定，問題引用附 issue id 與人工判定狀態，最後列出被哪些法規引用。
- `/laws.md`：法規索引（名稱、pcode、類別、狀態、待審查引用數）。
- `/issues.md`：本月懸空引用清單。

法規頁、問題清單與法規列表的 HTML 以 `<link rel="alternate" type="text/markdown">` 指向對應的 Markdown。1351 部法規的 `.md` 合計約 25 MB。
