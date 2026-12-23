import { useEffect, useRef, type FormEvent, type KeyboardEvent } from 'react';

interface QuestionComposerProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  loading?: boolean;
  compact?: boolean;
  autoFocus?: boolean;
}

export function QuestionComposer({
  value,
  onChange,
  onSubmit,
  loading = false,
  compact = false,
  autoFocus = false,
}: QuestionComposerProps) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    if (autoFocus && textareaRef.current) {
      textareaRef.current.focus();
    }
  }, [autoFocus]);

  const ready = value.trim().length > 0 && !loading;

  function submit() {
    if (ready) {
      onSubmit();
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    submit();
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (
      event.key === 'Enter' &&
      !event.shiftKey &&
      !event.nativeEvent.isComposing
    ) {
      event.preventDefault();
      submit();
    }
  }

  return (
    <form
      className={`composer${compact ? ' composer-compact' : ''}`}
      onSubmit={handleSubmit}
    >
      <textarea
        ref={textareaRef}
        className="composer-input"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={handleKeyDown}
        placeholder="输入客户问题，例如：退款多久能到账？"
        aria-label="输入客户问题"
        rows={compact ? 1 : 2}
        disabled={loading}
      />
      <button className="ask-button" type="submit" disabled={!ready}>
        {loading ? '查证中' : '查证'}
      </button>
      <div className="composer-hint">
        <span>Enter 提交 · Shift + Enter 换行</span>
        <span className="composer-hint-note">仅使用已导入的青禾文档</span>
      </div>
    </form>
  );
}
