interface RawUnit {
  char: string;
  node: Text | null;
  offset: number;
}

interface NormalizedUnit {
  char: string;
  rawStart: number;
  rawEnd: number;
}

function normalizeWhitespace(value: string): string {
  return value.replace(/\s+/g, ' ').trim();
}

function stripMarkdown(value: string): string {
  let text = value;
  text = text.replace(/```[^\n]*\n?/g, '');
  text = text.replace(/!\[([^\]]*)\]\([^)]*\)/g, '$1');
  text = text.replace(/\[([^\]]+)\]\([^)]*\)/g, '$1');
  text = text.replace(/^\s{0,3}#{1,6}\s+/gm, '');
  text = text.replace(/^\s{0,3}>\s?/gm, '');
  text = text.replace(/^\s*(\d+\.|[-*+])\s+/gm, '');
  text = text.replace(
    /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$/gm,
    '',
  );
  text = text.replace(/\|/g, ' ');
  text = text.replace(/<\/?[^>]+>/g, ' ');
  text = text.replace(/[`*_~]/g, '');
  return text;
}

function collectTextNodes(container: HTMLElement): Text[] {
  const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
  const nodes: Text[] = [];
  let node = walker.nextNode();
  while (node) {
    if (node.nodeType === Node.TEXT_NODE && node.textContent) {
      const textNode = node as Text;
      if (textNode.data.length > 0) {
        nodes.push(textNode);
      }
    }
    node = walker.nextNode();
  }
  return nodes;
}

function buildNormalizedText(textNodes: Text[]): {
  units: NormalizedUnit[];
  text: string;
} {
  const raw: RawUnit[] = [];
  textNodes.forEach((node, nodeIndex) => {
    if (nodeIndex > 0) {
      raw.push({ char: ' ', node: null, offset: 0 });
    }
    for (let offset = 0; offset < node.data.length; offset += 1) {
      raw.push({ char: node.data[offset], node, offset });
    }
  });
  const normalized: NormalizedUnit[] = [];
  for (let index = 0; index < raw.length; index += 1) {
    const unit = raw[index];
    if (/\s/.test(unit.char)) {
      const previous = normalized[normalized.length - 1];
      if (previous && previous.char === ' ') {
        previous.rawEnd = index + 1;
        continue;
      }
      normalized.push({ char: ' ', rawStart: index, rawEnd: index + 1 });
    } else {
      normalized.push({ char: unit.char, rawStart: index, rawEnd: index + 1 });
    }
  }
  while (normalized.length > 0 && normalized[0].char === ' ') {
    normalized.shift();
  }
  while (normalized.length > 0 && normalized[normalized.length - 1].char === ' ') {
    normalized.pop();
  }
  return {
    units: normalized,
    text: normalized.map((unit) => unit.char).join(''),
  };
}

/**
 * Highlight the first occurrence of a citation quote in rendered Markdown.
 *
 * The quote is matched after whitespace normalization. If the literal quote
 * cannot be found, a Markdown-stripped version is tried so table/list quotes
 * can still be located in the rendered DOM.
 */
export function highlightQuote(
  container: HTMLElement,
  quote: string,
): HTMLElement | null {
  if (!quote.trim()) {
    return null;
  }
  const textNodes = collectTextNodes(container);
  const { units: normalizedUnits, text: normalizedText } =
    buildNormalizedText(textNodes);
  if (!normalizedText) {
    return null;
  }
  const candidates = Array.from(
    new Set(
      [normalizeWhitespace(quote), normalizeWhitespace(stripMarkdown(quote))].filter(
        Boolean,
      ),
    ),
  );
  let matchIndex = -1;
  let matchLength = 0;
  for (const candidate of candidates) {
    const position = normalizedText.indexOf(candidate);
    if (position >= 0) {
      matchIndex = position;
      matchLength = candidate.length;
      break;
    }
  }
  if (matchIndex < 0 || matchLength <= 0) {
    return null;
  }
  const rawStart = normalizedUnits[matchIndex].rawStart;
  const rawEnd = normalizedUnits[matchIndex + matchLength - 1].rawEnd;

  const rawUnits: RawUnit[] = [];
  textNodes.forEach((node, nodeIndex) => {
    if (nodeIndex > 0) {
      rawUnits.push({ char: ' ', node: null, offset: 0 });
    }
    for (let offset = 0; offset < node.data.length; offset += 1) {
      rawUnits.push({ char: node.data[offset], node, offset });
    }
  });

  const nodeRanges = new Map<Text, { start: number; end: number }>();
  for (let index = rawStart; index < rawEnd; index += 1) {
    const unit = rawUnits[index];
    if (!unit.node) {
      continue;
    }
    const existing = nodeRanges.get(unit.node);
    if (existing) {
      existing.start = Math.min(existing.start, unit.offset);
      existing.end = Math.max(existing.end, unit.offset + 1);
    } else {
      nodeRanges.set(unit.node, {
        start: unit.offset,
        end: unit.offset + 1,
      });
    }
  }

  let firstMark: HTMLElement | null = null;
  for (const [node, range] of nodeRanges) {
    const domRange = document.createRange();
    domRange.setStart(node, range.start);
    domRange.setEnd(node, range.end);
    const mark = document.createElement('mark');
    mark.className = 'quote-mark';
    try {
      domRange.surroundContents(mark);
      if (!firstMark) {
        firstMark = mark;
      }
    } catch {
      // If a browser cannot wrap this range, leave the text untouched and let
      // the caller show the citation excerpt fallback.
    }
  }
  if (firstMark) {
    const reduced =
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    firstMark.scrollIntoView({
      block: 'center',
      behavior: reduced ? 'auto' : 'smooth',
    });
  }
  return firstMark;
}
