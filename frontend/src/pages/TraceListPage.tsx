import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { listTraces } from '../lib/api';
import { errorMessage, formatDateTime, formatLatency } from '../lib/format';
import { tracePath } from '../lib/links';
import type { TraceSummary } from '../lib/types';
import { usePageTitle } from '../lib/usePageTitle';
import { StatusStamp } from '../components/StatusStamp';

export function TraceListPage() {
  usePageTitle('轨迹');
  const [traces, setTraces] = useState<TraceSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      setTraces(await listTraces());
    } catch (loadError) {
      setError(errorMessage(loadError));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="page trace-page">
      <header className="page-head">
        <h1>轨迹</h1>
        <p>每一次问答的检索、校验和最终回答，都按时间留在这里。</p>
      </header>

      {loading && <p className="loading-text">正在读取轨迹…</p>}

      {!loading && error && (
        <div className="error-banner" role="alert">
          <strong>没有读到轨迹。</strong>
          <p>{error}</p>
          <button type="button" className="text-button" onClick={() => void load()}>
            重试
          </button>
        </div>
      )}

      {!loading && !error && traces.length === 0 && (
        <div className="empty-state">
          <h2>还没有问答轨迹</h2>
          <p>发出第一个问题后，这里会留下这次查证的完整记录。</p>
          <Link className="text-link-button" to="/chat">
            去问一个问题
          </Link>
        </div>
      )}

      {!loading && !error && traces.length > 0 && (
        <section className="trace-catalog" aria-label="问答轨迹">
          <div className="trace-head">
            <span>问题</span>
            <span>状态</span>
            <span>耗时</span>
            <span>时间</span>
          </div>
          {traces.map((trace) => (
            <Link className="trace-row" to={tracePath(trace.id)} key={trace.id}>
              <div className="trace-question">
                <span className="trace-question-text">{trace.question}</span>
                <span className="trace-id">{trace.id.slice(0, 8)}</span>
              </div>
              <StatusStamp status={trace.status} />
              <span className="trace-latency">{formatLatency(trace.latency_ms)}</span>
              <time className="trace-time" dateTime={trace.created_at}>
                {formatDateTime(trace.created_at)}
              </time>
            </Link>
          ))}
        </section>
      )}
    </div>
  );
}
