import { forwardRef } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

export const MarkdownContent = forwardRef<
  HTMLDivElement,
  { content: string; className?: string }
>(function MarkdownContent({ content, className = 'markdown-body' }, ref) {
  return (
    <div ref={ref} className={className}>
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{content}</ReactMarkdown>
    </div>
  );
});
