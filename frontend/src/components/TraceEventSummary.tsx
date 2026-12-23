import { statusMeta } from '../lib/format';
import type { TraceEvent, TraceStatus } from '../lib/types';

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function asArray(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function asString(value: unknown): string {
  return typeof value === 'string' ? value : '';
}

function text(value: unknown): string {
  return asString(value);
}

function listOfStrings(value: unknown): string[] {
  return asArray(value).filter((item): item is string => typeof item === 'string');
}

function boolLabel(value: unknown): string {
  return value ? '是' : '否';
}

function supportLabel(value: unknown): string {
  if (value === null || value === undefined) {
    return '—';
  }
  return (
    {
      full: '完整',
      partial: '部分',
      none: '无',
    }[String(value)] ?? String(value)
  );
}

function finishLabel(value: unknown): string {
  if (value === null || value === undefined) {
    return '—';
  }
  return (
    {
      tool_calls: '工具调用',
      stop: '完成',
      length: '长度截断',
    }[String(value)] ?? String(value)
  );
}

function verdictLabel(value: unknown): string {
  if (value === null || value === undefined) {
    return '—';
  }
  return (
    {
      yes: '支持',
      partial: '部分支持',
      no: '不支持',
    }[String(value)] ?? String(value)
  );
}

function statusLabel(value: unknown): string {
  if (value === null || value === undefined) {
    return '—';
  }
  return statusMeta(String(value) as TraceStatus).label;
}

function HitList({ hits }: { hits: unknown }) {
  const rows = asArray(hits);
  if (rows.length === 0) {
    return null;
  }
  return (
    <div className="hit-list">
      {rows.map((raw, index) => {
        const hit = asRecord(raw);
        const heading = listOfStrings(hit.heading_path);
        const chunkId = text(hit.chunk_id);
        return (
          <div className="hit-row" key={`${chunkId}-${index}`}>
            <span className="hit-rank">{String(hit.final_rank ?? index + 1)}</span>
            <div className="hit-body">
              <div className="hit-meta">
                <strong>{text(hit.doc_name)}</strong>
                {heading.length > 0 && <span>{heading.join(' / ')}</span>}
                {chunkId && <code>{chunkId}</code>}
              </div>
              <p className="hit-snippet">{text(hit.content)}</p>
            </div>
          </div>
        );
      })}
    </div>
  );
}

function EvidenceList({ value }: { value: unknown }) {
  const rows = asArray(value);
  if (rows.length === 0) {
    return null;
  }
  return (
    <div className="evidence-list">
      {rows.map((raw, index) => {
        const item = asRecord(raw);
        const trusted = item.trusted === true;
        return (
          <div className="evidence-row" key={`${text(item.chunk_id)}-${index}`}>
            <span className={`mini-tag ${trusted ? 'mini-ok' : 'mini-muted'}`}>
              {trusted ? '可信' : '未采信'}
            </span>
            <div>
              <code>{text(item.chunk_id)}</code>
              <p>
                相关：{boolLabel(item.relevant)} · 支持：{supportLabel(item.answer_support)}
              </p>
              {text(item.reason) && <p className="muted">{text(item.reason)}</p>}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function ClaimList({ claims }: { claims: unknown }) {
  const rows = asArray(claims);
  if (rows.length === 0) {
    return null;
  }
  return (
    <div className="claim-list">
      {rows.map((raw, index) => {
        const claim = asRecord(raw);
        const citations = asArray(claim.citations ?? claim.citation_numbers);
        return (
          <div className="claim-row" key={`${text(claim.id)}-${index}`}>
            <span className="mini-tag">{text(claim.id)}</span>
            <div>
              <p>{text(claim.text)}</p>
              {citations.length > 0 && (
                <p className="muted">
                  引用：
                  {citations
                    .map((citation) =>
                      typeof citation === 'string'
                        ? citation
                        : text(asRecord(citation).chunk_id),
                    )
                    .join('、')}
                </p>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}


function AnswerBlockList({ blocks }: { blocks: unknown }) {
  const rows = asArray(blocks);
  if (rows.length === 0) {
    return null;
  }
  return (
    <div className="claim-list">
      {rows.map((raw, index) => {
        const block = asRecord(raw);
        const items = asArray(block.items);
        return (
          <div className="claim-row" key={`answer-block-${index}`}>
            <span className="mini-tag">
              {text(block.type) === 'list' ? '列表' : '段落'}
            </span>
            <div>
              {items.map((itemRaw, itemIndex) => {
                const item = asRecord(itemRaw);
                return (
                  <p key={`answer-item-${index}-${itemIndex}`}>
                    {text(item.text)}
                    {listOfStrings(item.hit_ids).length > 0 && (
                      <span className="muted">
                        {' '}· hit: {listOfStrings(item.hit_ids).join('、')}
                      </span>
                    )}
                  </p>
                );
              })}
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function TraceEventSummary({ event }: { event: TraceEvent }) {
  const payload = asRecord(event.payload);
  switch (event.type) {
    case 'question_received': {
      const params = asRecord(payload.retrieval_params);
      return (
        <>
          <p className="event-text">
            知识库快照 {String(payload.snapshot_id ?? '—')}，共{' '}
            {String(payload.chunk_count ?? '—')} 个片段。
          </p>
          <div className="param-grid">
            <span>最多检索 {String(params.max_search_calls ?? '—')} 次</span>
            <span>top_k {String(params.retrieval_top_k ?? '—')}</span>
            <span>rrf_k {String(params.rrf_k ?? '—')}</span>
            <span>rerank {params.rerank_enabled ? '开启' : '关闭'}</span>
          </div>
        </>
      );
    }
    case 'agent_model_call': {
      const toolCalls = asArray(payload.tool_calls);
      const content = asString(payload.content);
      return (
        <>
          {content && <p className="event-text">{content}</p>}
          {toolCalls.length > 0 && (
            <p className="event-text">
              发起 {toolCalls.length} 个工具调用
            </p>
          )}
          <div className="param-grid">
            <span>结束原因：{finishLabel(payload.finish_reason)}</span>
            <span>耗时：{String(payload.latency_ms ?? '—')} ms</span>
            <span>模型：{String(payload.model ?? '—')}</span>
          </div>
        </>
      );
    }
    case 'tool_call': {
      const raw = asString(payload.arguments);
      let query = '';
      try {
        const parsed = asRecord(JSON.parse(raw));
        query = asString(parsed.query);
      } catch {
        query = '';
      }
      return (
        <p className="event-text">
          调用 <code>{asString(payload.tool) || '—'}</code>
          {query && <> · query: <strong>{query}</strong></>}
        </p>
      );
    }
    case 'tool_result': {
      const hits = payload.hits;
      return (
        <>
          {payload.error ? (
            <p className="event-warning">错误：{asString(payload.error)}</p>
          ) : (
            <p className="event-text">
              查询：<strong>{asString(payload.query)}</strong> ·{' '}
              {asArray(hits).length} 个片段
              {asString(payload.rerank_error) && (
                <span className="event-warning">
                  {' '}· rerank 回退：{asString(payload.rerank_error)}
                </span>
              )}
            </p>
          )}
          <HitList hits={hits} />
        </>
      );
    }
    case 'structured_output_error':
      return (
        <p className="event-warning">
          阶段 {asString(payload.stage)} · 第 {String(payload.attempt ?? '—')} 次输出无法解析：
          {asString(payload.error)}
        </p>
      );
    case 'evidence_verification': {
      const result = asRecord(payload.result);
      const evidence = asArray(result.evidence);
      const trusted = evidence.filter((item) => asRecord(item).trusted === true).length;
      return (
        <>
          <div className="param-grid">
            <span>可回答范围：{supportLabel(result.answerable_scope)}</span>
            <span>可信片段：{trusted}/{evidence.length}</span>
          </div>
          <EvidenceList value={evidence} />
          {listOfStrings(result.conflicts).length > 0 && (
            <p className="event-warning">冲突：{listOfStrings(result.conflicts).join('；')}</p>
          )}
          {listOfStrings(result.missing_parts).length > 0 && (
            <p className="event-text">缺失：{listOfStrings(result.missing_parts).join('；')}</p>
          )}
        </>
      );
    }
    case 'evidence_gate':
      return (
        <div className="param-grid">
          <span>可回答范围：{supportLabel(payload.answerable_scope)}</span>
          <span>可信片段：{asArray(payload.trusted_chunk_ids).length}</span>
          {listOfStrings(payload.conflicts).length > 0 && (
            <span>冲突: {listOfStrings(payload.conflicts).join('；')}</span>
          )}
          {listOfStrings(payload.missing_parts).length > 0 && (
            <span>缺失: {listOfStrings(payload.missing_parts).join('；')}</span>
          )}
        </div>
      );
    case 'synthesis': {
      const result = asRecord(payload.result);
      return (
        <>
          <ClaimList claims={result.claims} />
          {asArray(result.unknown_parts).length > 0 && (
            <p className="event-text">
              未知部分：
              {asArray(result.unknown_parts)
                .map((part) => asString(asRecord(part).text))
                .join('；')}
            </p>
          )}
        </>
      );
    }
    case 'citation_check':
      return (
        <>
          <div className="param-grid">
            <span>有效陈述：{asArray(payload.valid_claims).length}</span>
            <span>被丢弃陈述：{asArray(payload.dropped_claims).length}</span>
            <span>无效引用: {asArray(payload.invalid_citations).length}</span>
          </div>
          {asArray(payload.dropped_claims).length > 0 && (
            <p className="event-text">
              丢弃原因：
              {asArray(payload.dropped_claims)
                .map((item) => {
                  const record = asRecord(item);
                  return `${asString(record.claim_id)}(${asString(record.reason)})`;
                })
                .join('；')}
            </p>
          )}
        </>
      );
    case 'claim_verification': {
      const result = asRecord(payload.result);
      const verdicts = asArray(result.verdicts);
      return (
        <div className="verdict-list">
          {verdicts.map((raw, index) => {
            const verdict = asRecord(raw);
            return (
              <div className="verdict-row" key={`${asString(verdict.claim_id)}-${index}`}>
                <span className={`mini-tag ${verdict.supported === 'yes' ? 'mini-ok' : 'mini-muted'}`}>
                  {verdictLabel(verdict.supported)}
                </span>
                <div>
                  <p>{asString(verdict.claim_id)}</p>
                  {asString(verdict.reason) && (
                    <p className="muted">{asString(verdict.reason)}</p>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      );
    }
    case 'claim_filter':
      return (
        <div className="param-grid">
          <span>保留陈述：{asArray(payload.kept_claim_ids).length}</span>
          <span>丢弃陈述：{asArray(payload.dropped_claims).length}</span>
          <span>移除引用: {asArray(payload.removed_citations).length}</span>
        </div>
      );
    case 'agent_answer': {
      const result = asRecord(payload.result);
      return (
        <>
          <AnswerBlockList blocks={result.blocks} />
          {asArray(result.unknown_parts).length > 0 && (
            <p className="event-text">
              未知部分：
              {asArray(result.unknown_parts)
                .map((part) => asString(asRecord(part).text))
                .join('；')}
            </p>
          )}
        </>
      );
    }
    case 'final_audit': {
      const result = asRecord(payload.result);
      const verdicts = asArray(result.verdicts);
      return (
        <>
          <div className="param-grid">
            <span>整体充足度：{supportLabel(result.sufficient)}</span>
            <span>条目：{verdicts.length}</span>
          </div>
          <div className="verdict-list">
            {verdicts.map((raw, index) => {
              const verdict = asRecord(raw);
              return (
                <div className="verdict-row" key={`${asString(verdict.item_id)}-${index}`}>
                  <span className={`mini-tag ${verdict.supported === 'yes' ? 'mini-ok' : 'mini-muted'}`}>
                    {verdictLabel(verdict.supported)}
                  </span>
                  <div>
                    <p>
                      {asString(verdict.item_id)} · 相关：{boolLabel(verdict.relevant)}
                    </p>
                    {asString(verdict.reason) && (
                      <p className="muted">{asString(verdict.reason)}</p>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
          {listOfStrings(result.conflicts).length > 0 && (
            <p className="event-warning">冲突：{listOfStrings(result.conflicts).join('；')}</p>
          )}
          {listOfStrings(result.missing_parts).length > 0 && (
            <p className="event-text">缺失：{listOfStrings(result.missing_parts).join('；')}</p>
          )}
        </>
      );
    }
    case 'final_filter':
      return (
        <div className="param-grid">
          <span>保留条目：{asArray(payload.kept_item_ids).length}</span>
          <span>丢弃条目：{asArray(payload.dropped_items).length}</span>
        </div>
      );
    case 'refusal':
      return (
        <>
          <p className="event-warning">拒答原因：{asString(payload.reason)}</p>
          <p className="event-text">{asString(payload.answer_text)}</p>
        </>
      );
    case 'final_answer':
      return (
        <div className="param-grid">
          <span>状态：{statusLabel(payload.status)}</span>
          <span>陈述：{String(payload.claim_count ?? '—')}</span>
          <span>引用: {String(payload.citation_count ?? '—')}</span>
          {asString(payload.refusal_reason) && (
            <span>原因：{asString(payload.refusal_reason)}</span>
          )}
        </div>
      );
    case 'run_error':
      return (
        <p className="event-warning">
          阶段 {asString(payload.stage)}：{asString(payload.error)}
        </p>
      );
    default:
      return null;
  }
}
