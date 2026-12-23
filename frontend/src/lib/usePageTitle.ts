import { useEffect } from 'react';

export function usePageTitle(title: string) {
  useEffect(() => {
    document.title = title ? `${title} · 青禾知识台` : '青禾知识台';
  }, [title]);
}
