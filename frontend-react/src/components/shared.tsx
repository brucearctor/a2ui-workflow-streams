/**
 * Shared UI components used by both Order Tracking and Approval scenarios.
 * Each scenario imports what it needs — no scenario-specific logic here.
 */
import { useState, useEffect, useRef } from 'react';
import type { StreamStatus, MessageLogEntry } from '../hooks/useWorkflowStream';

/* ── Status Badge ────────────────────────────────────────────────── */

const STATUS_LABELS: Record<StreamStatus, string> = {
  idle: 'Idle',
  connected: 'Live',
  reconnecting: 'Reconnecting…',
  disconnected: 'Disconnected',
  done: 'Complete',
};

export function StatusBadge({ status, workflowId, clientCount, messageCount }: {
  status: StreamStatus;
  workflowId: string;
  clientCount?: number;
  messageCount?: number;
}) {
  return (
    <div className="connection-bar">
      <div className="connection-status">
        <span className={`dot ${status}`} />
        {STATUS_LABELS[status]}
        <span className="workflow-id">{workflowId}</span>
      </div>
      <div className="connection-meta">
        {(messageCount ?? 0) > 0 && (
          <span className="message-count">📨 {messageCount} msg{messageCount !== 1 ? 's' : ''}</span>
        )}
        {(clientCount ?? 0) > 0 && (
          <span className="client-count">
            👁 {clientCount} viewer{clientCount !== 1 ? 's' : ''}
          </span>
        )}
      </div>
    </div>
  );
}

/* ── QR Code Share ───────────────────────────────────────────────── */

export function QRShare({ workflowId, role }: { workflowId: string; role?: string }) {
  const [showQR, setShowQR] = useState(false);
  // Point to audience kiosk app (port 5174) when running locally
  const audienceOrigin = window.location.port === '5173'
    ? window.location.origin.replace(':5173', ':5174')
    : window.location.origin;
  const roleParam = role ? `&role=${role}` : '';
  const shareUrl = `${audienceOrigin}?wf=${workflowId}${roleParam}`;
  const qrUrl = `https://api.qrserver.com/v1/create-qr-code/?size=200x200&data=${encodeURIComponent(shareUrl)}&bgcolor=0c0c16&color=a78bfa`;

  return (
    <div className="qr-share">
      <button className="share-btn" onClick={() => setShowQR(!showQR)}>
        {showQR ? '✕ Close' : '📲 Share Live'}
      </button>
      {showQR && (
        <div className="qr-popover">
          <img src={qrUrl} alt="QR Code" width={180} height={180} />
          <p className="qr-hint">Scan to watch on another device (audience kiosk)</p>
          <div className="qr-url" onClick={() => navigator.clipboard.writeText(shareUrl)}>
            {shareUrl.replace(audienceOrigin, '')}
            <span className="copy-hint">click to copy</span>
          </div>
        </div>
      )}
    </div>
  );
}

/* ── Event Log ───────────────────────────────────────────────────── */

const TYPE_ICONS: Record<string, string> = {
  createSurface: '🟢',
  updateComponents: '🧩',
  updateDataModel: '📊',
  deleteSurface: '🔴',
};

export function EventLog({ messages, expanded, onToggle, label }: {
  messages: MessageLogEntry[];
  expanded: string | null;
  onToggle: (id: string) => void;
  label?: string;
}) {
  const bottomRef = useRef<HTMLDivElement>(null);
  const [autoScroll, setAutoScroll] = useState(true);

  useEffect(() => {
    if (autoScroll) bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages.length, autoScroll]);

  return (
    <div className="event-log">
      <div className="event-log-header">
        <span>📡 {label || 'A2UI Protocol'}</span>
        <span className="event-count">{messages.length}</span>
      </div>
      <div
        className="event-log-entries"
        onScroll={(e) => {
          const el = e.currentTarget;
          setAutoScroll(el.scrollHeight - el.scrollTop - el.clientHeight < 40);
        }}
      >
        {messages.map((msg, i) => (
          <div
            key={msg.id}
            className={`event-entry ${i === messages.length - 1 ? 'flash' : ''}`}
            onClick={() => onToggle(msg.id)}
          >
            <div className="event-entry-header">
              <span className="event-icon">{TYPE_ICONS[msg.type] || '❓'}</span>
              <span className="event-type">{msg.type}</span>
              <span className="event-summary">{msg.summary}</span>
              <span className="event-id">#{msg.id}</span>
            </div>
            {expanded === msg.id && (
              <pre className="event-json">{JSON.stringify(msg.data, null, 2)}</pre>
            )}
          </div>
        ))}
        <div ref={bottomRef} />
      </div>
    </div>
  );
}

/* ── Fragile Mode Overlay ────────────────────────────────────────── */

export function FragileOverlay({ onSwitchBack }: { onSwitchBack: () => void }) {
  return (
    <div className="fragile-overlay">
      <div className="fragile-content">
        <div className="fragile-icon">💥</div>
        <h2>Connection Lost</h2>
        <p>Your UI state has been destroyed.<br />This is what happens without durable workflows.</p>
        <div className="fragile-details">
          <div className="fragile-lost-item">❌ Component tree — gone</div>
          <div className="fragile-lost-item">❌ Order status — unknown</div>
          <div className="fragile-lost-item">❌ User actions — lost</div>
        </div>
        <button className="place-order-btn" onClick={onSwitchBack}>
          ✅ Switch to Durable Mode
        </button>
        <p className="fragile-footnote">
          In Durable Mode, the UI rebuilds from Temporal workflow state.
        </p>
      </div>
    </div>
  );
}

/* ── Controls Bar ────────────────────────────────────────────────── */

export function ControlsBar({
  status,
  fragileMode,
  devMode,
  onFragileToggle,
  onDevToggle,
  onFastForward,
  onDisconnect,
  onReset,
}: {
  status: StreamStatus;
  fragileMode: boolean;
  devMode: boolean;
  onFragileToggle: (fragile: boolean) => void;
  onDevToggle: () => void;
  onFastForward: () => void;
  onDisconnect: () => void;
  onReset: () => void;
}) {
  return (
    <div className="controls">
      <div className="mode-toggle">
        <button
          className={`mode-btn ${!fragileMode ? 'active' : ''}`}
          onClick={() => onFragileToggle(false)}
        >
          🔒 Durable
        </button>
        <button
          className={`mode-btn fragile-mode ${fragileMode ? 'active' : ''}`}
          onClick={() => onFragileToggle(true)}
        >
          💔 Fragile
        </button>
      </div>

      {status !== 'done' && (
        <>
          <button className="ctrl-btn" onClick={onFastForward}>
            ⏩ Fast Forward
          </button>
          <button
            className="ctrl-btn disconnect"
            onClick={onDisconnect}
            disabled={status === 'disconnected' || status === 'reconnecting'}
          >
            {status === 'disconnected' ? '⏳ Recovering...' :
             status === 'reconnecting' ? '🔄 Reconnecting...' :
             '🔌 Disconnect'}
          </button>
        </>
      )}
      {status === 'done' && (
        <button className="ctrl-btn primary" onClick={onReset}>↻ New</button>
      )}
      <a
        className="ctrl-btn temporal-link"
        href="http://localhost:8233"
        target="_blank"
        rel="noopener noreferrer"
      >
        ⏱ Temporal UI
      </a>
      <button
        className={`ctrl-btn devtools ${devMode ? 'active' : ''}`}
        onClick={onDevToggle}
      >
        {'</>'} Dev
      </button>
    </div>
  );
}

/* ── Connection Banner ──────────────────────────────────────────── */

export function ConnectionBanner({ status }: { status: StreamStatus }) {
  if (status === 'connected' || status === 'idle') return null;

  const config: Record<string, { className: string; icon: string; text: string }> = {
    disconnected: {
      className: 'banner-disconnected',
      icon: '🔌',
      text: 'SSE disconnected — reconnecting in 3s. Workflow continues on Temporal.',
    },
    reconnecting: {
      className: 'banner-reconnecting',
      icon: '🔄',
      text: 'Reconnecting from offset 0 — replaying full stream...',
    },
    done: {
      className: 'banner-done',
      icon: '✅',
      text: 'Workflow complete. All state is persisted in Temporal history.',
    },
  };

  const c = config[status];
  if (!c) return null;

  return (
    <div className={`connection-banner ${c.className}`}>
      <span>{c.icon}</span>
      <span>{c.text}</span>
    </div>
  );
}
