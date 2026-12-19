import { issuesMarkdown } from "../lib/markdown";

export function GET() {
  return new Response(issuesMarkdown());
}
