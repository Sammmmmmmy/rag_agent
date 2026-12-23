import { statusMeta } from '../lib/format';
import type { TraceStatus } from '../lib/types';

export function StatusStamp({ status }: { status: TraceStatus }) {
  const meta = statusMeta(status);
  return (
    <span className={`status-stamp status-${meta.tone}`}>{meta.label}</span>
  );
}
