import { Fragment, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { citationPath } from '../lib/links';
import type { Citation } from '../lib/types';

interface AnswerTextProps {
  text: string;
  citations: Citation[];
  traceId: string;
}

export function AnswerText({ text, citations, traceId }: AnswerTextProps) {
  const byNumber = new Map(citations.map((citation) => [citation.number, citation]));
  const parts: ReactNode[] = [];
  const pattern = /\[(\d+)\]/g;
  let lastIndex = 0;
  let match = pattern.exec(text);
  while (match) {
    if (match.index > lastIndex) {
      parts.push(
        <Fragment key={`text-${lastIndex}`}>
          {text.slice(lastIndex, match.index)}
        </Fragment>,
      );
    }
    const number = Number(match[1]);
    const citation = byNumber.get(number);
    if (citation) {
      parts.push(
        <Link
          key={`cite-${match.index}`}
          className="cite-mark"
          to={citationPath(citation, traceId)}
          title={`查看引用：${citation.doc_name}`}
        >
          [{number}]
        </Link>,
      );
    } else {
      parts.push(<Fragment key={`raw-${match.index}`}>{match[0]}</Fragment>);
    }
    lastIndex = match.index + match[0].length;
    match = pattern.exec(text);
  }
  if (lastIndex < text.length) {
    parts.push(
      <Fragment key={`text-${lastIndex}`}>
        {text.slice(lastIndex)}
      </Fragment>,
    );
  }
  return <>{parts}</>;
}
