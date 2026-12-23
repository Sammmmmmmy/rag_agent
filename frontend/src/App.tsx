import { Navigate, Route, Routes } from 'react-router-dom';
import { AppShell } from './components/AppShell';
import { ChatProvider } from './lib/chatContext';
import { ChatPage } from './pages/ChatPage';
import { DocumentPage } from './pages/DocumentPage';
import { KbPage } from './pages/KbPage';
import { NotFoundPage } from './pages/NotFoundPage';
import { TraceDetailPage } from './pages/TraceDetailPage';
import { TraceListPage } from './pages/TraceListPage';

export default function App() {
  return (
    <ChatProvider>
      <Routes>
        <Route element={<AppShell />}>
          <Route index element={<Navigate to="/chat" replace />} />
          <Route path="chat" element={<ChatPage />} />
          <Route path="kb" element={<KbPage />} />
          <Route path="kb/documents/:docId" element={<DocumentPage />} />
          <Route path="trace" element={<TraceListPage />} />
          <Route path="trace/:traceId" element={<TraceDetailPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </ChatProvider>
  );
}
