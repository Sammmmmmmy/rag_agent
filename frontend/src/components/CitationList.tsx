import { Link } from 'react-router-dom';
import { citationPath } from '../lib/links';
import type { Citation } from '../lib/types';

interface CitationListProps {
  citations: Citation[];
  traceId: string;
  collapsible?: boolean;
  defaultOpen?: boolean;
}

function CitationCards({
  citations,
  traceId,
}: {
  citations: Citation[];
  traceId: string;
}) {
  return (
    <div className="citation-list">
      {citations.map((citation) => (
        <article className="citation-card" key={`${citation.number}-${citation.chunk_id}`}>
          <span className="citation-number" aria-hidden="true">
            {citation.number}
          </span>
          <div className="citation-body">
            <div className="citation-meta">
              <Link
                className="citation-doc"
                to={citationPath(citation, traceId)}
              >
                {citation.doc_name}
              </Link>
              <span className="citation-heading">
                {citation.heading_path.length > 0
                  ? citation.heading_path.join(' / ')
                  : '正文'}
              </span>
            </div>
            <blockquote className="citation-quote">{citation.quote}</blockquote>
            <Link
              className="citation-open"
              to={citationPath(citation, traceId)}
            >
              查看原文
            </Link>
          </div>
        </article>
      ))}
    </div>
  );
}

export function CitationList({
  citations,
  traceId,
  collapsible = true,
  defaultOpen = false,
}: CitationListProps) {
  if (citations.length === 0) {
    return null;
  }
  if (!collapsible) {
    return (
      <section className="sources sources-static">
        <h3 className="sources-title">
          引用来源 <span className="sources-count">{citations.length}</span>
        </h3>
        <CitationCards citations={citations} traceId={traceId} />
      </section>
    );
  }
  return (
    <details className="sources" open={defaultOpen}>
      <summary className="sources-summary">
        <span>引用来源</span>
        <span className="sources-count">{citations.length}</span>
      </summary>
      <CitationCards citations={citations} traceId={traceId} />
    </details>
  );
}
