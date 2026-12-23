import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import type { FinalAnswer } from './types';

export interface CurrentChat {
  question: string;
  answer: FinalAnswer | null;
  loading: boolean;
  error: string | null;
}

interface ChatContextValue {
  current: CurrentChat;
  setCurrent: (value: CurrentChat) => void;
  reset: () => void;
}

const emptyChat: CurrentChat = {
  question: '',
  answer: null,
  loading: false,
  error: null,
};

const ChatContext = createContext<ChatContextValue | null>(null);

export function ChatProvider({ children }: { children: ReactNode }) {
  const [current, setCurrentState] = useState<CurrentChat>(emptyChat);
  const setCurrent = useCallback((value: CurrentChat) => {
    setCurrentState(value);
  }, []);
  const reset = useCallback(() => {
    setCurrentState(emptyChat);
  }, []);
  const value = useMemo(
    () => ({ current, setCurrent, reset }),
    [current, setCurrent, reset],
  );
  return <ChatContext.Provider value={value}>{children}</ChatContext.Provider>;
}

export function useChat(): ChatContextValue {
  const value = useContext(ChatContext);
  if (!value) {
    throw new Error('useChat must be used inside ChatProvider');
  }
  return value;
}
