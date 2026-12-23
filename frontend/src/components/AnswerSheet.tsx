import { Link } from 'react-router-dom';
import { tracePath } from '../lib/links';
import type { FinalAnswer } from '../lib/types';
import { AnswerBlocks } from './AnswerBlocks';
import { AnswerText } from './AnswerText';
import { CitationList } from './CitationList';
import { StatusStamp } from './StatusStamp';

interface AnswerSheetProps {
  answer: FinalAnswer;
  collapsibleSources?: boolean;
  defaultSourcesOpen?: boolean;
  showTraceLink?: boolean;
}

export function AnswerSheet({
  answer,
  collapsibleSources = true,
  defaultSourcesOpen = false,
  showTraceLink = true,
}: AnswerSheetProps) {
  return (
    <article className={`answer-sheet answer-${answer.status}`}>
      <div className="answer-head">
        <StatusStamp status={answer.status} />
      </div>
      <div className="answer-copy">
        {answer.answer_blocks && answer.answer_blocks.length > 0 ? (
          <AnswerBlocks
            blocks={answer.answer_blocks}
            citations={answer.citations}
            traceId={answer.trace_id}
            unknownParts={answer.unknown_parts}
          />
        ) : answer.answer_text ? (
          <AnswerText
            text={answer.answer_text}
            citations={answer.citations}
            traceId={answer.trace_id}
          />
        ) : (
          <span className="muted">没有可展示的回答。</span>
        )}
      </div>
      <CitationList
        citations={answer.citations}
        traceId={answer.trace_id}
        collapsible={collapsibleSources}
        defaultOpen={defaultSourcesOpen}
      />
      {showTraceLink && (
        <div className="answer-trace">
          <span>本次查证已留痕</span>
          <Link className="text-link" to={tracePath(answer.trace_id)}>
            查看轨迹
          </Link>
        </div>
      )}
    </article>
  );
}
