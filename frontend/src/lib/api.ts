import type {
  ConflictInfo,
  DocumentDetail,
  DocumentSummary,
  FinalAnswer,
  HealthResponse,
  ImportResult,
  TraceDetail,
  TraceSummary,
} from './types';

interface ErrorDetail {
  code?: string;
  message?: string;
  conflicts?: ConflictInfo[];
}

export class ApiError extends Error {
  status: number;
  code: string;
  conflicts: ConflictInfo[];
  detail: unknown;

  constructor(
    status: number,
    code: string,
    message: string,
    detail?: unknown,
    conflicts: ConflictInfo[] = [],
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.detail = detail;
    this.conflicts = conflicts;
  }
}

function messageFromDetail(detail: unknown): string {
  if (typeof detail === 'string') {
    return detail;
  }
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => {
        if (item && typeof item === 'object' && 'msg' in item) {
          const record = item as Record<string, unknown>;
          const location = Array.isArray(record.loc)
            ? record.loc.filter((part) => part !== 'body').join('.')
            : '';
          const message = typeof record.msg === 'string' ? record.msg : '请求参数不合法';
          return location ? `${location}: ${message}` : message;
        }
        return '';
      })
      .filter(Boolean);
    return messages.join('；') || '请求参数不合法';
  }
  if (detail && typeof detail === 'object') {
    const record = detail as ErrorDetail;
    if (record.message) {
      return record.message;
    }
  }
  return '';
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, init);
  } catch {
    throw new ApiError(0, 'NETWORK', '无法连接到本地服务，请确认后端已经启动。');
  }
  if (!response.ok) {
    let payload: unknown = null;
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
    const detail =
      payload && typeof payload === 'object' && 'detail' in payload
        ? (payload as { detail: unknown }).detail
        : null;
    const record =
      detail && typeof detail === 'object' ? (detail as ErrorDetail) : null;
    const message =
      messageFromDetail(detail) ||
      (response.status === 409
        ? '同名文档已存在。'
        : response.statusText || '请求失败');
    throw new ApiError(
      response.status,
      record?.code ?? `HTTP_${response.status}`,
      message,
      detail,
      record?.conflicts ?? [],
    );
  }
  return (await response.json()) as T;
}

export function askQuestion(question: string): Promise<FinalAnswer> {
  return request<FinalAnswer>('/qa', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question }),
  });
}

export function listDocuments(): Promise<DocumentSummary[]> {
  return request<DocumentSummary[]>('/documents');
}

export function getDocument(docId: string): Promise<DocumentDetail> {
  return request<DocumentDetail>(`/documents/${encodeURIComponent(docId)}`);
}

export function deleteDocument(docId: string): Promise<{ snapshot_id: number }> {
  return request<{ snapshot_id: number }>(
    `/documents/${encodeURIComponent(docId)}`,
    { method: 'DELETE' },
  );
}

export function importDocuments(
  files: File[],
  onConflict: 'reject' | 'replace' = 'reject',
): Promise<ImportResult> {
  const form = new FormData();
  for (const file of files) {
    form.append('files', file, file.name);
  }
  const query = onConflict === 'replace' ? '?on_conflict=replace' : '';
  return request<ImportResult>(`/documents/import${query}`, {
    method: 'POST',
    body: form,
  });
}

export function getHealth(): Promise<HealthResponse> {
  return request<HealthResponse>('/health');
}

export function listTraces(limit = 100): Promise<TraceSummary[]> {
  return request<TraceSummary[]>(`/traces?limit=${limit}`);
}

export function getTrace(traceId: string): Promise<TraceDetail> {
  return request<TraceDetail>(`/traces/${encodeURIComponent(traceId)}`);
}

export function traceExportUrl(traceId: string): string {
  return `/api/traces/${encodeURIComponent(traceId)}/export`;
}
