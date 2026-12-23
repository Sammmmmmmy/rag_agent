import { ApiError } from './api';
import type { TraceStatus } from './types';

const shortDate = new Intl.DateTimeFormat('zh-CN', {
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
});

const longDate = new Intl.DateTimeFormat('zh-CN', {
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
});

export function formatDateTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return shortDate.format(date);
}

export function formatFullDateTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return longDate.format(date);
}

export function formatLatency(value: number | null | undefined): string {
  if (value === null || value === undefined) {
    return '—';
  }
  if (value >= 1000) {
    return `${(value / 1000).toFixed(2)} 秒`;
  }
  return `${value} 毫秒`;
}

export interface StatusMeta {
  label: string;
  tone: 'ok' | 'warn' | 'bad' | 'running';
}

export function statusMeta(status: TraceStatus): StatusMeta {
  switch (status) {
    case 'answered':
      return { label: '已核验', tone: 'ok' };
    case 'partial':
      return { label: '部分有据', tone: 'warn' };
    case 'refused':
      return { label: '未找到依据', tone: 'bad' };
    case 'error':
      return { label: '校验未完成', tone: 'bad' };
    case 'running':
      return { label: '查证中', tone: 'running' };
    default:
      return { label: status, tone: 'running' };
  }
}

export function eventLabel(type: string): string {
  const labels: Record<string, string> = {
    question_received: '收到问题',
    agent_model_call: 'Agent 模型调用',
    agent_answer: 'Agent 最终回答',
    tool_call: '调用检索工具',
    tool_result: '检索结果',
    structured_output_error: 'JSON 输出重试',
    evidence_verification: '证据可信度校验',
    evidence_gate: '证据门槛',
    synthesis: '答案综合',
    citation_check: '引用确定性校验',
    claim_verification: '陈述支持校验',
    claim_filter: '陈述过滤',
    final_audit: '最终答案审核',
    final_filter: '最终答案过滤',
    refusal: '拒答',
    final_answer: '最终回答',
    run_error: '运行错误',
  };
  return labels[type] ?? type;
}

export function eventTone(type: string): string {
  if (type === 'run_error' || type === 'refusal') {
    return 'bad';
  }
  if (type === 'evidence_gate' || type === 'citation_check' || type === 'claim_filter' || type === 'final_audit' || type === 'final_filter') {
    return 'check';
  }
  if (type === 'final_answer') {
    return 'final';
  }
  return 'normal';
}

export function usageLabel(key: string): string {
  const labels: Record<string, string> = {
    prompt_tokens: '输入 token',
    completion_tokens: '输出 token',
    total_tokens: '总 token',
    prompt_cache_hit_tokens: '缓存命中 token',
    prompt_cache_miss_tokens: '缓存未命中 token',
  };
  return labels[key] ?? key;
}

export function formatUsage(usage: Record<string, unknown>): string {
  const parts: string[] = [];
  for (const [key, value] of Object.entries(usage)) {
    if (typeof value === 'number') {
      parts.push(`${usageLabel(key)} ${value.toLocaleString('zh-CN')}`);
    }
  }
  return parts.join(' · ') || '—';
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message;
  }
  if (error instanceof Error) {
    return error.message;
  }
  return '发生了未知错误。';
}
