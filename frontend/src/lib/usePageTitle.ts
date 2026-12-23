import { useEffect } from 'react';

export function usePageTitle(title: string) {
  useEffect(() => {
    document.title = title ? `${title} · 客服知识库` : '客服知识库';
  }, [title]);
}
