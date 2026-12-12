---
title: 法規頁搜尋確實隱藏不符的法規
type: site
---

法規頁的清單項目以 `display: flex` 排版，蓋過了瀏覽器對 `hidden` 屬性的預設 `display: none`，搜尋時計數會更新，但清單看起來沒有任何變化。改為對 `li[hidden]` 明確設定 `display: none`。
