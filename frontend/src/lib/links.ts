import type { Citation } from './types';

export function tracePath(traceId: string): string {
  return `/trace/${encodeURIComponent(traceId)}`;
}

export function documentPath(docId: string): string {
  return `/kb/documents/${encodeURIComponent(docId)}`;
}

export function citationPath(citation: Citation, traceId: string): string {
  const params = new URLSearchParams({
    quote: citation.quote,
    trace: traceId,
  });
  return `${documentPath(citation.doc_id)}?${params.toString()}`;
}
