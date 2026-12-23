export type AnswerStatus = 'answered' | 'partial' | 'refused' | 'error';
export type TraceStatus = AnswerStatus | 'running';

export interface Citation {
  number: number;
  chunk_id: string;
  doc_id: string;
  doc_name: string;
  heading_path: string[];
  quote: string;
  char_start: number;
  char_end: number;
}

export interface Claim {
  id: string;
  text: string;
  citation_numbers: number[];
}

export interface UnknownPart {
  text: string;
  reason: string;
}

export interface AnswerItem {
  text: string;
  citation_numbers: number[];
}

export interface AnswerBlock {
  type: 'paragraph' | 'list';
  items: AnswerItem[];
}

export interface FinalAnswer {
  trace_id: string;
  status: AnswerStatus;
  answer_text: string;
  claims: Claim[];
  citations: Citation[];
  answer_blocks?: AnswerBlock[];
  unknown_parts: UnknownPart[];
  refusal_reason: string | null;
}

export interface DocumentSummary {
  id: string;
  name: string;
  doc_version: number;
  chunk_count: number;
  updated_at: string;
}

export interface DocumentDetail extends DocumentSummary {
  content: string;
}

export interface ImportResult {
  documents: DocumentSummary[];
  replaced: string[];
  snapshot_id: number;
}

export interface ConflictInfo {
  name: string;
  document_id: string;
}

export interface TraceSummary {
  id: string;
  created_at: string;
  question: string;
  status: TraceStatus;
  refusal_reason: string | null;
  latency_ms: number | null;
}

export interface TraceEvent {
  seq: number;
  type: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface TraceDetail extends TraceSummary {
  final_answer: FinalAnswer | null;
  events: TraceEvent[];
  model_ids: string[];
  prompt_versions: Record<string, string>;
  token_usage: Record<string, unknown>;
  snapshot_id: number | null;
}

export interface HealthResponse {
  status: string;
  snapshot_id: number | null;
  chunk_count: number;
}
