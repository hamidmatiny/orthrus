// A breadth-first crawler: each page's links, parsed by its content type, go back into the queue
// (ADR-0044 F17 negative).
import { fetchPage, htmlLinks, sitemapLinks } from "./pages";

const PARSERS: Record<string, (body: string) => string[]> = {
  "text/html": htmlLinks,
  "application/xml": sitemapLinks,
};

export async function crawl(start: string, limit = 50): Promise<Set<string>> {
  const queue: string[] = [start];
  const seen = new Set<string>();
  while (queue.length > 0 && seen.size < limit) {
    const url = queue.shift()!;
    if (seen.has(url)) continue;
    seen.add(url);
    const { contentType, body } = await fetchPage(url);
    const parse = PARSERS[contentType];
    if (!parse) continue;
    for (const link of parse(body)) queue.push(link);
  }
  return seen;
}
