import { SITE_URL } from "../lib/data";

export function GET() {
  const sitemap = SITE_URL ? `\nSitemap: ${SITE_URL}/sitemap.xml\n` : "";
  return new Response(`User-agent: *\nAllow: /\n${sitemap}`, { headers: { "Content-Type": "text/plain" } });
}
