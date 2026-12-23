import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
} from 'react';
import { Link } from 'react-router-dom';
import {
  ApiError,
  deleteDocument,
  getHealth,
  importDocuments,
  listDocuments,
} from '../lib/api';
import { errorMessage, formatDateTime } from '../lib/format';
import { documentPath } from '../lib/links';
import type {
  ConflictInfo,
  DocumentSummary,
  HealthResponse,
} from '../lib/types';
import { usePageTitle } from '../lib/usePageTitle';
import { Modal } from '../components/Modal';

type Notice = { tone: 'ok' | 'bad'; text: string };

export function KbPage() {
  usePageTitle('知识库');
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [conflicts, setConflicts] = useState<ConflictInfo[] | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<DocumentSummary | null>(null);
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [docs, status] = await Promise.all([listDocuments(), getHealth()]);
      setDocuments(docs);
      setHealth(status);
    } catch (loadError) {
      setError(errorMessage(loadError));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  function chooseFiles(nextFiles: File[]) {
    setFiles(nextFiles);
    setNotice(null);
    if (nextFiles.length > 0) {
      setConflicts(null);
    }
  }

  function handleFileSelect(event: ChangeEvent<HTMLInputElement>) {
    chooseFiles(Array.from(event.target.files ?? []));
  }

  function handleDrop(event: DragEvent<HTMLElement>) {
    event.preventDefault();
    setDragging(false);
    if (event.dataTransfer.files.length > 0) {
      chooseFiles(Array.from(event.dataTransfer.files));
    }
  }

  async function submitImport(onConflict: 'reject' | 'replace' = 'reject') {
    if (files.length === 0) {
      setNotice({ tone: 'bad', text: '请选择至少一个 .md 或 zip 文件。' });
      return;
    }
    setBusy(true);
    setNotice(null);
    try {
      const result = await importDocuments(files, onConflict);
      setConflicts(null);
      setFiles([]);
      if (inputRef.current) {
        inputRef.current.value = '';
      }
      setNotice({
        tone: 'ok',
        text: `已导入 ${result.documents.length} 篇文档${
          result.replaced.length > 0
            ? `，替换 ${result.replaced.length} 篇`
            : ''
        }。`,
      });
      await load();
    } catch (importError) {
      if (importError instanceof ApiError && importError.status === 409) {
        setConflicts(importError.conflicts);
        return;
      }
      setConflicts(null);
      setNotice({ tone: 'bad', text: errorMessage(importError) });
    } finally {
      setBusy(false);
    }
  }

  async function confirmDelete() {
    if (!deleteTarget) {
      return;
    }
    setBusy(true);
    setNotice(null);
    try {
      await deleteDocument(deleteTarget.id);
      setNotice({ tone: 'ok', text: `已删除《${deleteTarget.name}》。` });
      setDeleteTarget(null);
      await load();
    } catch (deleteError) {
      setDeleteTarget(null);
      setNotice({ tone: 'bad', text: errorMessage(deleteError) });
    } finally {
      setBusy(false);
    }
  }

  const totalChunks = documents.reduce(
    (total, document) => total + document.chunk_count,
    0,
  );

  return (
    <div className="page kb-page">
      <header className="page-head">
        <h1>知识库</h1>
        <p>
          文档按 Markdown 原文入库。同名上传会先询问，确认后整批替换。
        </p>
      </header>

      <div className="kb-stats">
        <span>
          <strong>{documents.length}</strong> 篇文档
        </span>
        <span>
          <strong>{totalChunks}</strong> 个片段
        </span>
        {health?.snapshot_id !== null && health?.snapshot_id !== undefined && (
          <span>
            索引快照 <strong>{health.snapshot_id}</strong>
          </span>
        )}
      </div>

      <section
        className={`dropzone${dragging ? ' dropzone-active' : ''}`}
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
      >
        <div className="dropzone-copy">
          <h2>导入 Markdown</h2>
          <p>
            拖入 .md 或 zip 文件，或从电脑选择。zip 内只读取 Markdown，其他条目忽略。
          </p>
        </div>
        <div className="dropzone-actions">
          <input
            ref={inputRef}
            className="visually-hidden"
            type="file"
            accept=".md,.zip"
            multiple
            onChange={handleFileSelect}
          />
          <button
            type="button"
            className="secondary-button"
            onClick={() => inputRef.current?.click()}
            disabled={busy}
          >
            选择文件
          </button>
          <button
            type="button"
            className="ask-button"
            onClick={() => void submitImport()}
            disabled={busy || files.length === 0}
          >
            {busy ? '导入中' : '导入'}
          </button>
        </div>
      </section>

      {files.length > 0 && (
        <div className="selected-files">
          <span className="selected-files-label">
            已选择 {files.length} 个文件
          </span>
          <div className="file-chips">
            {files.map((file, index) => (
              <span className="file-chip" key={`${file.name}-${index}`}>
                {file.name}
              </span>
            ))}
          </div>
        </div>
      )}

      {busy && (
        <p className="working-note" role="status">
          正在解析、建立索引并更新知识库，请稍候。
        </p>
      )}

      {notice && (
        <div
          className={`notice notice-${notice.tone}`}
          role={notice.tone === 'bad' ? 'alert' : 'status'}
        >
          {notice.text}
        </div>
      )}

      {error && (
        <div className="error-banner" role="alert">
          <strong>没有读到知识库。</strong>
          <p>{error}</p>
          <button
            type="button"
            className="text-button"
            onClick={() => void load()}
          >
            重试
          </button>
        </div>
      )}

      {loading ? (
        <p className="loading-text">正在读取知识库…</p>
      ) : documents.length === 0 && !error ? (
        <div className="empty-state">
          <h2>知识库还是空的</h2>
          <p>把第一篇 Markdown 放进来，问答才会开始有依据。</p>
          <button
            type="button"
            className="text-link-button"
            onClick={() => inputRef.current?.click()}
          >
            选择第一篇文档
          </button>
        </div>
      ) : (
        <section className="catalog" aria-label="知识库文档">
          <div className="catalog-head">
            <span>文档</span>
            <span>版本</span>
            <span>片段</span>
            <span>更新时间</span>
            <span />
          </div>
          {documents.map((document) => (
            <div className="catalog-row" key={document.id}>
              <div className="catalog-doc">
                <Link className="doc-name" to={documentPath(document.id)}>
                  {document.name}
                </Link>
                <span className="doc-mobile-meta">
                  v{document.doc_version} · {document.chunk_count} 个片段
                </span>
              </div>
              <span className="doc-version">v{document.doc_version}</span>
              <span className="doc-chunks">{document.chunk_count}</span>
              <time className="doc-updated" dateTime={document.updated_at}>
                {formatDateTime(document.updated_at)}
              </time>
              <div className="doc-actions">
                <Link className="text-button" to={documentPath(document.id)}>
                  查看
                </Link>
                <button
                  type="button"
                  className="text-button danger"
                  onClick={() => setDeleteTarget(document)}
                >
                  删除
                </button>
              </div>
            </div>
          ))}
        </section>
      )}

      <Modal
        open={conflicts !== null}
        title="同名文档已存在"
        onClose={() => {
          if (!busy) {
            setConflicts(null);
          }
        }}
        actions={
          <>
            <button
              type="button"
              className="secondary-button"
              onClick={() => setConflicts(null)}
              disabled={busy}
            >
              取消
            </button>
            <button
              type="button"
              className="ask-button"
              onClick={() => void submitImport('replace')}
              disabled={busy}
            >
              {busy ? '替换中' : '替换并导入'}
            </button>
          </>
        }
      >
        <p>
          以下文档会被替换，旧版本不会保留。需要保留历史版本时，请先另存原文。
        </p>
        <ul className="conflict-list">
          {(conflicts ?? []).map((conflict) => (
            <li key={conflict.name}>{conflict.name}</li>
          ))}
        </ul>
      </Modal>

      <Modal
        open={deleteTarget !== null}
        title="删除文档"
        tone="danger"
        onClose={() => {
          if (!busy) {
            setDeleteTarget(null);
          }
        }}
        actions={
          <>
            <button
              type="button"
              className="secondary-button"
              onClick={() => setDeleteTarget(null)}
              disabled={busy}
            >
              取消
            </button>
            <button
              type="button"
              className="danger-button"
              onClick={() => void confirmDelete()}
              disabled={busy}
            >
              {busy ? '删除中' : '删除'}
            </button>
          </>
        }
      >
        <p>
          删除后，这篇文档的片段会从检索中移除。历史轨迹仍然保留当时的引用快照。
        </p>
        {deleteTarget && <p className="modal-target">{deleteTarget.name}</p>}
      </Modal>
    </div>
  );
}
