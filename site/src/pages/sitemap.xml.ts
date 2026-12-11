import { SITE_URL, changeMonths, lawCodes } from "../lib/data";

export function GET() {
  const paths = !SITE_URL ? [] : ["/", "/issues/", "/laws/", "/about/", ...changeMonths.map((m) => `/changes/${m}/`), ...lawCodes.map((p) => `/law/${p}/`)];
  const urls = paths.map((p) => `  <url><loc>${SITE_URL}${p}</loc></url>`).join("\n");
  return new Response(
    `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls}\n</urlset>\n`,
    { headers: { "Content-Type": "application/xml" } },
  );
}
