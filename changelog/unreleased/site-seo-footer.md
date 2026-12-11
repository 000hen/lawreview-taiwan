---
title: 網站加入 SEO 標記與頁尾連結
type: site
---

每頁加上 `description`、canonical 與 Open Graph 標記，法規頁與修正內容頁有各自的描述；新增 `/sitemap.xml` 與 `/robots.txt`。網址都取自組建環境變數 `SITE_URL`，沒設定時不輸出 canonical 與 sitemap 位置。

頁尾加上 MIT 授權、GitHub 存放庫、組建的 commit（取自 Cloudflare Workers Builds 的 `WORKERS_CI_COMMIT_SHA`，本機組建時改用 `git rev-parse HEAD`）與「Made by Muisnow Devs」。
