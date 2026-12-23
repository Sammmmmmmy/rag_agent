import { Fragment } from 'react';
import type { AnswerBlock, Citation, UnknownPart } from '../lib/types';
import { AnswerText } from './AnswerText';

interface AnswerBlocksProps {
  blocks: AnswerBlock[];
  citations: Citation[];
  traceId: string;
  unknownParts: UnknownPart[];
}

function citationMark(number: number): string {
  return `[${number}]`;
}

function itemText(text: string, citationNumbers: number[]): string {
  return `${text}${citationNumbers.map(citationMark).join('')}。`;
}

export function AnswerBlocks({
  blocks,
  citations,
  traceId,
  unknownParts,
}: AnswerBlocksProps) {
  return (
    <div className="answer-blocks">
      {blocks.map((block, blockIndex) =>
        block.type === 'list' ? (
          <ul className="answer-list" key={`block-${blockIndex}`}>
            {block.items.map((item, itemIndex) => (
              <li key={`item-${blockIndex}-${itemIndex}`}>
                <AnswerText
                  text={itemText(item.text, item.citation_numbers)}
                  citations={citations}
                  traceId={traceId}
                />
              </li>
            ))}
          </ul>
        ) : (
          <p className="answer-paragraph" key={`block-${blockIndex}`}>
            {block.items.map((item, itemIndex) => (
              <Fragment key={`item-${blockIndex}-${itemIndex}`}>
                <AnswerText
                  text={itemText(item.text, item.citation_numbers)}
                  citations={citations}
                  traceId={traceId}
                />
              </Fragment>
            ))}
          </p>
        ),
      )}
      {unknownParts.length > 0 && (
        <div className="answer-unknown">
          {unknownParts.map((part, index) => (
            <p key={`unknown-${index}`}>
              关于{part.text.replace(/[。．.!！?？;；]+$/u, '')}，不知道。知识库中没有找到可靠依据。
            </p>
          ))}
        </div>
      )}
    </div>
  );
}
