import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ApiError, getTrace, traceExportUrl } from '../lib/api';
import {
  errorMessage,
  eventLabel,
  eventTone,
  formatFullDateTime,
  formatLatency,
  formatUsage,
} from '../lib/format';
import type { TraceDetail } from '../lib/types';
import { usePageTitle } from '../lib/usePageTitle';
import { AnswerSheet } from '../components/AnswerSheet';
import { StatusStamp } from '../components/StatusStamp';
import { TraceEventSummary } from '../components/TraceEventSummary';

export function TraceDetailPage() {
  usePageTitle('轨迹详情');
  const { traceId } = useParams<{ traceId: string }>();
  const [trace, setTrace] = useState<TraceDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!traceId) {
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    setNotFound(false);
    getTrace(traceId)
      .then((nextTrace) => {
        if (!cancelled) {
          setTrace(nextTrace);
        }
      })
      .catch((loadError) => {
        if (cancelled) {
          return;
        }
        setTrace(null);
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
  }, [traceId]);

  if (!traceId) {
    return (
      <div className="page">
        <div className="error-banner" role="alert">
          <strong>没有指定轨迹。</strong>
        </div>
      </div>
    );
  }

  return (
    <div className="page trace-detail-page">
      <header className="page-head trace-public-head">
        <div className="breadcrumb">
          <Link to="/trace">轨迹</Link>
          <span aria-hidden="true">/</span>
          <span>详情</span>
        </div>
        <div className="trace-public-title">
          <h1>轨迹详情</h1>
          {trace && (
            <a
              className="secondary-button"
              href={traceExportUrl(trace.id)}
              download
            >
              导出 JSON
            </a>
          )}
        </div>
      </header>

      {loading && <p className="loading-text">正在读取轨迹…</p>}

      {!loading && error && (
        <div className="error-banner" role="alert">
          <strong>
            {notFound ? '这条轨迹不存在。' : '没有读到这条轨迹。'}
          </strong>
          <p>{error}</p>
          <Link className="text-link" to="/trace">
            返回轨迹列表
          </Link>
        </div>
      )}

      {!loading && trace && (
        <>
          <dl className="record-facts">
            <div>
              <dt>轨迹 ID</dt>
              <dd>
                <code>{trace.id}</code>
              </dd>
            </div>
            <div>
              <dt>记录时间</dt>
              <dd>{formatFullDateTime(trace.created_at)}</dd>
            </div>
            <div>
              <dt>耗时</dt>
              <dd>{formatLatency(trace.latency_ms)}</dd>
            </div>
            <div>
              <dt>知识库快照</dt>
              <dd>{trace.snapshot_id ?? '—'}</dd>
            </div>
            <div>
              <dt>状态</dt>
              <dd>
                <StatusStamp status={trace.status} />
              </dd>
            </div>
            <div>
              <dt>模型</dt>
              <dd>{trace.model_ids.length > 0 ? trace.model_ids.join(' / ') : '—'}</dd>
            </div>
            <div>
              <dt>Token 用量</dt>
              <dd>{formatUsage(trace.token_usage)}</dd>
            </div>
            <div className="record-facts-wide">
              <dt>提示版本</dt>
              <dd>
                {Object.keys(trace.prompt_versions).length > 0
                  ? Object.entries(trace.prompt_versions)
                      .map(([key, value]) => `${key}: ${value}`)
                      .join(' / ')
                  : '—'}
              </dd>
            </div>
          </dl>

          <section className="query-slip">
            <span className="query-label">问题</span>
            <p className="query-text">{trace.question}</p>
          </section>

          <section className="trace-final">
            <div className="section-head">
              <h2>最终回答</h2>
            </div>
            {trace.final_answer ? (
              <AnswerSheet
                answer={trace.final_answer}
                collapsibleSources={false}
                showTraceLink={false}
              />
            ) : (
              <div className="empty-state">
                <h2>没有最终回答</h2>
                <p>这条轨迹没有写入最终回答，请查看下方事件。</p>
              </div>
            )}
          </section>

          <section className="trace-events">
            <div className="section-head">
              <h2>取证与校验过程</h2>
              <span>{trace.events.length} 个事件</span>
            </div>
            <ol className="timeline">
              {trace.events.map((event) => (
                <li
                  className={`timeline-item tone-${eventTone(event.type)}`}
                  key={event.seq}
                >
                  <span className="timeline-marker" aria-hidden="true" />
                  <div className="event-card">
                    <div className="event-head">
                      <div className="event-title">
                        <span className="event-seq">#{event.seq}</span>
                        <h3>{eventLabel(event.type)}</h3>
                      </div>
                      <time dateTime={event.created_at}>
                        {formatFullDateTime(event.created_at)}
                      </time>
                    </div>
                    <code className="event-type">{event.type}</code>
                    <TraceEventSummary event={event} />
                    <details className="event-raw">
                      <summary>查看原始事件</summary>
                      <pre>{JSON.stringify(event.payload, null, 2)}</pre>
                    </details>
                  </div>
                </li>
              ))}
            </ol>
          </section>
        </>
      )}
    </div>
  );
}
