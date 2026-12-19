---
title: Markdown 與 llms.txt 回應標明 UTF-8
type: fix
---

正式站回傳 `.md` 與 `llms.txt` 時 `Content-Type` 沒有 `charset`，瀏覽器以 Latin-1 解讀，中文變成亂碼。新增 `site/public/_headers`，為 `/*.md`、`/llms.txt`、`/robots.txt` 指定 `charset=utf-8`。
