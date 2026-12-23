import { useEffect, useRef, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { ApiError, getDocument } from '../lib/api';
import { errorMessage, formatDateTime } from '../lib/format';
import { highlightQuote } from '../lib/highlight';
import { tracePath } from '../lib/links';
import type { DocumentDetail } from '../lib/types';
import { usePageTitle } from '../lib/usePageTitle';
import { MarkdownContent } from '../components/MarkdownContent';

type HighlightState = 'idle' | 'found' | 'missing';

export function DocumentPage() {
  const { docId } = useParams<{ docId: string }>();
  const [searchParams] = useSearchParams();
  const quote = searchParams.get('quote') ?? '';
  const traceId = searchParams.get('trace');
  const [document, setDocument] = useState<DocumentDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [highlightState, setHighlightState] = useState<HighlightState>('idle');
  const articleRef = useRef<HTMLDivElement>(null);

  usePageTitle(document?.name ?? '文档原文');

  useEffect(() => {
    if (!docId) {
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    setNotFound(false);
    getDocument(docId)
      .then((nextDocument) => {
        if (!cancelled) {
          setDocument(nextDocument);
        }
      })
      .catch((loadError) => {
        if (cancelled) {
          return;
        }
        setDocument(null);
        setNotFound(loadError instanceof ApiError && loadError.status === 404);
        setError(errorMessage(loadError));
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [docId]);

  useEffect(() => {
    if (!document || !quote) {
      setHighlightState('idle');
      return;
    }
    setHighlightState('idle');
    const frame = window.requestAnimationFrame(() => {
      const mark = articleRef.current
        ? highlightQuote(articleRef.current, quote)
        : null;
      setHighlightState(mark ? 'found' : 'missing');
    });
    return () => window.cancelAnimationFrame(frame);
  }, [document, quote]);

  if (!docId) {
    return (
      <div className="page">
        <div className="error-banner" role="alert">
          <strong>没有指定文档。</strong>
        </div>
      </div>
    );
  }

  return (
    <div className="page document-page">
      <header className="page-head doc-head">
        <div className="breadcrumb">
          <Link to="/kb">知识库</Link>
          <span aria-hidden="true">/</span>
          <span>文档原文</span>
        </div>
        {document ? (
          <>
            <h1>{document.name}</h1>
            <div className="doc-meta">
              <span>v{document.doc_version}</span>
              <span>{document.chunk_count} 个片段</span>
              <span>更新于 {formatDateTime(document.updated_at)}</span>
            </div>
          </>
        ) : (
          <h1>文档原文</h1>
        )}
      </header>

      {loading && <p className="loading-text">正在读取文档…</p>}

      {!loading && error && (
        <div className="error-banner" role="alert">
          <strong>
            {notFound ? '这篇文档可能已被替换或删除。' : '没有读到这篇文档。'}
          </strong>
          <p>{error}</p>
          {traceId && (
            <Link className="text-link" to={tracePath(traceId)}>
              查看这次查证的轨迹
            </Link>
          )}
        </div>
      )}

      {!loading && document && (
        <div className={`document-layout${quote ? ' has-aside' : ''}`}>
          <article className="document-sheet">
            <div className="document-tools">
              <Link className="text-link" to="/chat">
                返回问答
              </Link>
              <Link className="text-link" to="/kb">
                返回知识库
              </Link>
            </div>
            {highlightState === 'missing' && (
              <div className="highlight-warning" role="status">
                <strong>未能在渲染后的正文中定位到引用片段。</strong>
                <p>
                  原文可能已变化，或引用片段包含 Markdown 结构。引用原文已放在右侧，仍可对照查看。
                </p>
              </div>
            )}
            <MarkdownContent
              key={`${document.id}-${quote}`}
              ref={articleRef}
              content={document.content}
            />
          </article>

          {quote && (
            <aside className="citation-aside" aria-label="引用片段">
              <span className="aside-label">引用片段</span>
              <blockquote className="aside-quote">{quote}</blockquote>
              {traceId && (
                <Link className="text-link" to={tracePath(traceId)}>
                  查看这次查证的轨迹
                </Link>
              )}
              <p className="aside-note">
                原文位于左侧。若未能高亮，请以上面的引用片段为准。
              </p>
            </aside>
          )}
        </div>
      )}
    </div>
  );
}
