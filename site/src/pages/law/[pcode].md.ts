import { citationsOf, lawCodes, lawDoc } from "../../lib/data";
import { lawMarkdown } from "../../lib/markdown";

export function getStaticPaths() {
  return lawCodes.map((pcode) => ({ params: { pcode } }));
}

export function GET({ params }: { params: { pcode: string } }) {
  return new Response(lawMarkdown(lawDoc(params.pcode), citationsOf(params.pcode)));
}
