/**
 * CSS-only progress bar for order stages.
 * Renders a connected-dots progress indicator outside the A2UI surface.
 * Tracks stage by counting updateDataModel messages.
 */
import { useMemo } from 'react';
import type { MessageLogEntry } from '../hooks/useWorkflowStream';

const STAGES = ['placed', 'confirmed', 'preparing', 'shipped', 'delivered'];

const STAGE_LABELS: Record<string, string> = {
  placed: 'Placed',
  confirmed: 'Confirmed',
  preparing: 'Preparing',
  shipped: 'Shipped',
  delivered: 'Delivered',
};

/** Infer current stage from A2UI message stream. */
function inferStage(messages: MessageLogEntry[]): string {
  // Look through messages in reverse for stage clues
  for (let i = messages.length - 1; i >= 0; i--) {
    const msg = messages[i];
    if (msg.type === 'updateDataModel' && msg.data) {
      const data = msg.data as Record<string, unknown>;
      const updateData = data?.updateDataModel as Record<string, unknown>;
      const value = updateData?.data as Record<string, unknown>;
      // Look for title containing stage keywords
      const title = (value?.value as string) || '';
      const titleLower = title.toLowerCase();
      for (let j = STAGES.length - 1; j >= 0; j--) {
        if (titleLower.includes(STAGES[j]) || titleLower.includes(STAGE_LABELS[STAGES[j]].toLowerCase())) {
          return STAGES[j];
        }
      }
    }
    // Also check updateComponents for stage indicators
    if (msg.type === 'updateComponents' && msg.summary) {
      const summaryLower = msg.summary.toLowerCase();
      if (summaryLower.includes('delivered')) return 'delivered';
      if (summaryLower.includes('shipped')) return 'shipped';
      if (summaryLower.includes('preparing')) return 'preparing';
      if (summaryLower.includes('confirmed')) return 'confirmed';
    }
  }
  return 'placed';
}

export function StageProgressBar({ messages, cancelled }: {
  messages: MessageLogEntry[];
  cancelled?: boolean;
}) {
  const currentStage = useMemo(() => inferStage(messages), [messages]);
  const currentIdx = STAGES.indexOf(currentStage);

  if (cancelled) {
    return (
      <div className="progress-bar">
        <div className="progress-cancelled">❌ Cancelled</div>
      </div>
    );
  }

  return (
    <div className="progress-bar">
      <div className="progress-track">
        <div
          className="progress-fill"
          style={{ width: `${(currentIdx / (STAGES.length - 1)) * 100}%` }}
        />
      </div>
      <div className="progress-dots">
        {STAGES.map((stage, i) => (
          <div
            key={stage}
            className={`progress-dot-group ${
              i < currentIdx ? 'completed' :
              i === currentIdx ? 'active' :
              'pending'
            }`}
          >
            <div className="progress-dot">
              {i < currentIdx ? '✓' : i === currentIdx ? '' : ''}
            </div>
            <span className="progress-label">{STAGE_LABELS[stage]}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
