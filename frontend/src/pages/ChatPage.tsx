import { useState } from 'react';
import { askQuestion } from '../lib/api';
import { useChat } from '../lib/chatContext';
import { errorMessage } from '../lib/format';
import { usePageTitle } from '../lib/usePageTitle';
import { AnswerSheet } from '../components/AnswerSheet';
import { QuestionComposer } from '../components/QuestionComposer';
import { StatusStamp } from '../components/StatusStamp';

const sampleQuestions = [
  'R1 Pro 的价格和保修期是多少？',
  '退款多久能到账？',
  '会员自动续费怎么关闭？',
];

export function ChatPage() {
  usePageTitle('问答');
  const { current, setCurrent } = useChat();
  const [draft, setDraft] = useState('');

  async function ask(question: string) {
    const trimmed = question.trim();
    if (!trimmed || current.loading) {
      return;
    }
    setDraft('');
    setCurrent({
      question: trimmed,
      answer: null,
      loading: true,
      error: null,
    });
    try {
      const answer = await askQuestion(trimmed);
      setCurrent({
        question: trimmed,
        answer,
        loading: false,
        error: null,
      });
    } catch (error) {
      setCurrent({
        question: trimmed,
        answer: null,
        loading: false,
        error: errorMessage(error),
      });
    }
  }

  const hasActivity =
    Boolean(current.question) ||
    Boolean(current.answer) ||
    current.loading ||
    Boolean(current.error);

  if (!hasActivity) {
    return (
      <div className="page chat-page">
        <section className="chat-hero">
          <div className="hero-panel">
            <span className="hero-badge">
              <span className="hero-badge-dot" aria-hidden="true" />
              青禾客服知识库
            </span>
            <h1 className="hero-title">向知识库提问</h1>
            <p className="hero-lede">
              回答只从已导入的客服文档中取证。每条事实都附原文来源，找不到依据时会直接说不知道。
            </p>
            <QuestionComposer
              value={draft}
              onChange={setDraft}
              onSubmit={() => ask(draft)}
              loading={current.loading}
              autoFocus
            />
          </div>
          <div className="samples">
            <span className="samples-label">试试这些问题</span>
            <div className="samples-list">
              {sampleQuestions.map((sample) => (
                <button
                  key={sample}
                  type="button"
                  className="sample-question"
                  onClick={() => ask(sample)}
                  disabled={current.loading}
                >
                  {sample}
                </button>
              ))}
            </div>
          </div>
        </section>
      </div>
    );
  }

  return (
    <div className="page chat-page">
      <header className="page-head page-head-compact">
        <h1>问答</h1>
      </header>

      <section className="query-slip" aria-label="当前问题">
        <span className="query-label">问题</span>
        <p className="query-text">{current.question}</p>
      </section>

      {current.loading && (
        <section className="loading-sheet" aria-live="polite" aria-busy="true">
          <div className="answer-head">
            <StatusStamp status="running" />
          </div>
          <p className="loading-text">正在从知识库中查证，请稍候。</p>
          <div className="loading-rule" aria-hidden="true">
            <span />
          </div>
        </section>
      )}

      {current.error && (
        <div className="error-banner" role="alert">
          <strong>这次没有拿到结果。</strong>
          <p>{current.error}</p>
        </div>
      )}

      {current.answer && (
        <div aria-live="polite">
          <AnswerSheet answer={current.answer} />
        </div>
      )}

      <section className="follow-up">
        <h2>再问一个问题</h2>
        <QuestionComposer
          value={draft}
          onChange={setDraft}
          onSubmit={() => ask(draft)}
          loading={current.loading}
          compact
        />
      </section>
    </div>
  );
}
