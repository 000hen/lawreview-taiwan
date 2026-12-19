import { lawsMarkdown } from "../lib/markdown";

export function GET() {
  return new Response(lawsMarkdown());
}
