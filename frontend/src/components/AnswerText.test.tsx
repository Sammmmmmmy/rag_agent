import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { AnswerText } from './AnswerText';
import { AnswerSheet } from './AnswerSheet';
import type { FinalAnswer } from '../lib/types';

const citation = {
  number: 1,
  chunk_id: 'chunk-1',
  doc_id: 'doc-1',
  doc_name: 'refund.md',
  heading_path: ['退款', '退款时效'],
  quote: '退款在 3 个工作日内到账。',
  char_start: 10,
  char_end: 25,
};

function answer(overrides: Partial<FinalAnswer> = {}): FinalAnswer {
  return {
    trace_id: 'trace-1',
    status: 'answered',
    answer_text: '退款在 3 个工作日内到账[1]。',
    claims: [{ id: 'c1', text: '退款在 3 个工作日内到账', citation_numbers: [1] }],
    citations: [citation],
    unknown_parts: [],
    refusal_reason: null,
    ...overrides,
  };
}

describe('AnswerText', () => {
  it('renders citation markers as links into the original document', () => {
    render(
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <AnswerText
          text="退款在 3 个工作日内到账[1]。"
          citations={[citation]}
          traceId="trace-1"
        />
      </MemoryRouter>,
    );
    const link = screen.getByRole('link', { name: '[1]' });
    expect(link).toHaveAttribute(
      'href',
      expect.stringContaining('/kb/documents/doc-1?quote='),
    );
    expect(link).toHaveAttribute('href', expect.stringContaining('trace=trace-1'));
    expect(screen.getByText(/退款在 3 个工作日内到账/)).toBeInTheDocument();
  });

  it('leaves unknown markers as plain text', () => {
    render(
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <AnswerText text="没有引用[9]。" citations={[]} traceId="trace-1" />
      </MemoryRouter>,
    );
    expect(screen.getByText('没有引用[9]。')).toBeInTheDocument();
    expect(screen.queryByRole('link')).not.toBeInTheDocument();
  });
});

describe('AnswerSheet', () => {
  it('shows the verification stamp and keeps sources folded by default', () => {
    const { container } = render(
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <AnswerSheet answer={answer()} />
      </MemoryRouter>,
    );
    expect(screen.getByText('已核验')).toBeInTheDocument();
    expect(container.querySelector('details')).not.toHaveAttribute('open');
    expect(screen.getByRole('link', { name: '查看轨迹' })).toBeInTheDocument();
  });

  it('renders model-authored paragraph and list blocks with citations', () => {
    const { container } = render(
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <AnswerSheet
          answer={answer({
            answer_text: '第一项[1]。\n\n- 第二项[1]。',
            answer_blocks: [
              { type: 'paragraph', items: [{ text: '第一项', citation_numbers: [1] }] },
              { type: 'list', items: [{ text: '第二项', citation_numbers: [1] }] },
            ],
          })}
        />
      </MemoryRouter>,
    );
    expect(container.querySelectorAll('.answer-paragraph')).toHaveLength(1);
    expect(container.querySelectorAll('.answer-list li')).toHaveLength(1);
    expect(screen.getAllByRole('link', { name: '[1]' }).length).toBeGreaterThanOrEqual(2);
  });

  it('renders refusal and partial status labels', () => {
    const { rerender } = render(
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <AnswerSheet
          answer={answer({
            status: 'refused',
            answer_text: '不知道。暂时没有检索到相关依据。',
            claims: [],
            citations: [],
            refusal_reason: 'NO_RETRIEVED_CHUNKS',
          })}
        />
      </MemoryRouter>,
    );
    expect(screen.getByText('未找到依据')).toBeInTheDocument();
    rerender(
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <AnswerSheet
          answer={answer({
            status: 'partial',
            unknown_parts: [{ text: '发票时间', reason: 'NO_EVIDENCE' }],
          })}
        />
      </MemoryRouter>,
    );
    expect(screen.getByText('部分有据')).toBeInTheDocument();
  });
});
