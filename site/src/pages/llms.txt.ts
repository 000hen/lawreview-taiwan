import { SITE_URL, latest } from "../lib/data";

export function GET() {
  return new Response(`# 台灣法規引用審查

> 台灣法律條文引用檢查結果，資料日期 ${latest.source_date}。

- [法規索引](${SITE_URL}/laws.md)
- [懸空引用清單](${SITE_URL}/issues.md)
- 單一法規：${SITE_URL}/law/<pcode>.md
`);
}
