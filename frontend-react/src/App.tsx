import { useState, useCallback, useEffect, useRef } from 'react';
import { A2uiSurface } from '@a2ui/react/v0_9';
import { useWorkflowStream } from './hooks/useWorkflowStream';
import type { StreamStatus, MessageLogEntry } from './hooks/useWorkflowStream';
import './App.css';

/* ── Constants ───────────────────────────────────────────────────── */

const DEFAULT_ITEMS = [
  { name: 'Margherita Pizza', qty: 2, price: 12.0 },
  { name: 'Caesar Salad', qty: 1, price: 8.5 },
  { name: 'Sparkling Water', qty: 2, price: 3.0 },
];

/* ── Hero Section ────────────────────────────────────────────────── */

function HeroSection() {
  return (
    <div className="hero">
      <div className="hero-contrast">
        <div className="contrast-card fragile">
          <div className="contrast-icon">💥</div>
          <div className="contrast-label">Traditional UI</div>
          <div className="contrast-text">
            Refresh the page? <strong>Gone.</strong><br />
            Server restart? <strong>Gone.</strong><br />
            Two tabs? <strong>Out of sync.</strong>
          </div>
        </div>
        <div className="contrast-divider">→</div>
        <div className="contrast-card durable">
          <div className="contrast-icon">✅</div>
          <div className="contrast-label">This Demo</div>
          <div className="contrast-text">
            Refresh, disconnect, crash —<br />
            <strong>the UI survives.</strong><br />
            Because it's projected from durable workflow state.
          </div>
        </div>
      </div>
    </div>
  );
}

/* ── Status Badge ────────────────────────────────────────────────── */

function StatusBadge({ status, workflowId, clientCount }: {
  status: StreamStatus;
  workflowId: string;
  clientCount: number;
}) {
  const labels: Record<StreamStatus, string> = {
    idle: 'Idle',
    connected: 'Live',
    reconnecting: 'Reconnecting…',
    disconnected: 'Disconnected',
    done: 'Complete',
  };
  return (
    <div className="connection-bar">
      <div className="connection-status">
        <span className={`dot ${status}`} />
        {labels[status]}
        <span className="workflow-id">{workflowId}</span>
      </div>
      {clientCount > 0 && (
        <div className="client-count">
          👁 {clientCount} viewer{clientCount !== 1 ? 's' : ''}
        </div>
      )}
    </div>
  );
}

/* ── QR Code ─────────────────────────────────────────────────────── */

function QRShare({ workflowId }: { workflowId: string }) {
  const [showQR, setShowQR] = useState(false);
  const shareUrl = `${window.location.origin}?wf=${workflowId}`;
  const qrUrl = `https://api.qrserver.com/v1/create-qr-code/?size=200x200&data=${encodeURIComponent(shareUrl)}&bgcolor=0c0c16&color=a78bfa`;

  return (
    <div className="qr-share">
      <button className="share-btn" onClick={() => setShowQR(!showQR)}>
        {showQR ? '✕ Close' : '📲 Share Live'}
      </button>
      {showQR && (
        <div className="qr-popover">
          <img src={qrUrl} alt="QR Code" width={180} height={180} />
          <p className="qr-hint">Scan to watch this workflow live on another device</p>
          <div className="qr-url" onClick={() => navigator.clipboard.writeText(shareUrl)}>
            {shareUrl.replace(window.location.origin, '')}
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

function EventLog({ messages, expanded, onToggle }: {
  messages: MessageLogEntry[];
  expanded: string | null;
  onToggle: (id: string) => void;
}) {
  const bottomRef = useRef<HTMLDivElement>(null);
  const [autoScroll, setAutoScroll] = useState(true);

  useEffect(() => {
    if (autoScroll) bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages.length, autoScroll]);

  return (
    <div className="event-log">
      <div className="event-log-header">
        <span>📡 A2UI Protocol</span>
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

function FragileOverlay({ onSwitchBack }: { onSwitchBack: () => void }) {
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

/* ── App ─────────────────────────────────────────────────────────── */

export default function App() {
  const urlParams = new URLSearchParams(window.location.search);
  const sharedWfId = urlParams.get('wf');

  const [workflowId, setWorkflowId] = useState<string | null>(sharedWfId);
  const [loading, setLoading] = useState(false);
  const [devMode, setDevMode] = useState(false);
  const [expandedMsg, setExpandedMsg] = useState<string | null>(null);
  const [fragileMode, setFragileMode] = useState(false);
  const [fragileTriggered, setFragileTriggered] = useState(false);
  const [customerName, setCustomerName] = useState('Bruce Arctor');
  const [clientCount, setClientCount] = useState(0);
  const [coldOpenDone, setColdOpenDone] = useState(false);
  const { surfaces, status, sendSignal, messages, simulateDisconnect } = useWorkflowStream(workflowId);

  // Track client count from SSE
  useEffect(() => {
    if (!workflowId) return;
    // Poll client count (simple approach)
    const interval = setInterval(async () => {
      try {
        const res = await fetch(`/api/sessions/${workflowId}/clients`);
        const data = await res.json();
        setClientCount(data.count);
      } catch { /* ignore */ }
    }, 3000);
    return () => clearInterval(interval);
  }, [workflowId]);

  // Cold open: auto-join a demo workflow if no ?wf= param
  useEffect(() => {
    if (sharedWfId || coldOpenDone) return;
    setColdOpenDone(true);

    const timer = setTimeout(async () => {
      try {
        const res = await fetch('/api/demo');
        const data = await res.json();
        if (data.workflow_id) {
          setWorkflowId(data.workflow_id);
          const url = new URL(window.location.href);
          url.searchParams.set('wf', data.workflow_id);
          window.history.replaceState({}, '', url.toString());
        }
      } catch {
        // Demo endpoint not available, that's fine
      }
    }, 1500);
    return () => clearTimeout(timer);
  }, [sharedWfId, coldOpenDone]);

  // Update URL when workflow starts
  useEffect(() => {
    if (workflowId) {
      const url = new URL(window.location.href);
      url.searchParams.set('wf', workflowId);
      window.history.replaceState({}, '', url.toString());
    }
  }, [workflowId]);

  const placeOrder = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch('/api/sessions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ customer: customerName, items: DEFAULT_ITEMS }),
      });
      const result = await res.json();
      setWorkflowId(result.workflow_id);
    } catch (err) {
      console.error('Failed to place order:', err);
    } finally {
      setLoading(false);
    }
  }, [customerName]);

  const resetDemo = useCallback(() => {
    setWorkflowId(null);
    setFragileMode(false);
    setFragileTriggered(false);
    const url = new URL(window.location.href);
    url.searchParams.delete('wf');
    window.history.replaceState({}, '', url.toString());
  }, []);

  const handleDisconnect = useCallback(() => {
    if (fragileMode) {
      setFragileTriggered(true);
    } else {
      simulateDisconnect();
    }
  }, [fragileMode, simulateDisconnect]);

  const isLive = workflowId && !fragileTriggered;

  return (
    <div className="app a2ui-dark">
      <header className="header">
        <h1>Durable Generative UI</h1>
        <p className="subtitle">A2UI × Temporal Workflow Streams</p>
        <div className="tech-badges">
          <span className="tech-badge">⚡ A2UI v0.9</span>
          <span className="tech-badge">⏳ Temporal</span>
          <span className="tech-badge">⚛ React</span>
        </div>
      </header>

      {!workflowId ? (
        <div className="start-section">
          <HeroSection />

          <div className="order-form">
            <h2>🍕 Try It Yourself</h2>
            <div className="form-field">
              <label htmlFor="customer-name">Your Name</label>
              <input
                id="customer-name"
                type="text"
                value={customerName}
                onChange={(e) => setCustomerName(e.target.value)}
                placeholder="Enter your name"
              />
            </div>
            <div className="order-items-preview">
              {DEFAULT_ITEMS.map((item, i) => (
                <div key={i} className="item-row">
                  <span>{item.name} × {item.qty}</span>
                  <span className="item-price">${(item.price * item.qty).toFixed(2)}</span>
                </div>
              ))}
              <div className="item-total">
                ${DEFAULT_ITEMS.reduce((s, i) => s + i.price * i.qty, 0).toFixed(2)}
              </div>
            </div>
            <button className="place-order-btn" onClick={placeOrder} disabled={loading || !customerName.trim()}>
              {loading ? '⏳ Starting workflow...' : '🚀 Place Order & Watch'}
            </button>
          </div>
        </div>
      ) : fragileTriggered ? (
        <FragileOverlay onSwitchBack={() => {
          setFragileTriggered(false);
          setFragileMode(false);
        }} />
      ) : (
        <div className={`main-layout ${devMode ? 'with-devtools' : ''}`}>
          <div className="main-content">
            <StatusBadge status={status} workflowId={workflowId} clientCount={clientCount} />

            {/* Durability Controls */}
            <div className="controls">
              {/* Mode Toggle */}
              <div className="mode-toggle">
                <button
                  className={`mode-btn ${!fragileMode ? 'active' : ''}`}
                  onClick={() => setFragileMode(false)}
                >
                  🔒 Durable
                </button>
                <button
                  className={`mode-btn fragile-mode ${fragileMode ? 'active' : ''}`}
                  onClick={() => setFragileMode(true)}
                >
                  💔 Fragile
                </button>
              </div>

              {status !== 'done' && (
                <>
                  <button className="ctrl-btn" onClick={() => sendSignal('fast_forward')}>
                    ⏩ Fast Forward
                  </button>
                  <button
                    className="ctrl-btn disconnect"
                    onClick={handleDisconnect}
                    disabled={status === 'disconnected' || status === 'reconnecting'}
                  >
                    {status === 'disconnected' ? '⏳ Recovering...' :
                     status === 'reconnecting' ? '🔄 Reconnecting...' :
                     '🔌 Disconnect'}
                  </button>
                </>
              )}
              {status === 'done' && (
                <button className="ctrl-btn primary" onClick={resetDemo}>↻ New Order</button>
              )}
              <button
                className={`ctrl-btn devtools ${devMode ? 'active' : ''}`}
                onClick={() => setDevMode(!devMode)}
              >
                {'</>'} Dev
              </button>
            </div>

            {/* Join Banner */}
            {status === 'connected' && messages.length > 3 && workflowId.startsWith('demo-') && (
              <div className="join-banner">
                ⚡ You joined a <strong>running workflow</strong>. The UI rebuilt from durable state.
              </div>
            )}

            {/* Shareable URL + QR */}
            <div className="share-bar">
              <QRShare workflowId={workflowId} />
              <span className="share-hint">💡 Open this URL in another tab — same live workflow</span>
            </div>

            {/* A2UI Surface */}
            <section className="surfaces">
              {surfaces.map((surface) => (
                <div key={surface.id} className="surface-wrapper">
                  <A2uiSurface surface={surface} />
                </div>
              ))}
            </section>
          </div>

          {/* Developer Mode Panel */}
          {devMode && (
            <EventLog
              messages={messages}
              expanded={expandedMsg}
              onToggle={(id) => setExpandedMsg(expandedMsg === id ? null : id)}
            />
          )}
        </div>
      )}
    </div>
  );
}
