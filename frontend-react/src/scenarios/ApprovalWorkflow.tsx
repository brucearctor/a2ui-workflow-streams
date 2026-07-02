/**
 * Approval Workflow scenario — multi-surface A2UI demo.
 * One workflow publishes to TWO topics (requester-ui, approver-ui).
 * This view renders both side by side with independent SSE connections.
 */
import { useState, useCallback, useMemo, useEffect, useRef } from 'react';
import { A2uiSurface } from '@a2ui/react/v0_9';
import { useWorkflowStream } from '../hooks/useWorkflowStream';
import type { StreamOptions } from '../hooks/useWorkflowStream';
import { StatusBadge, EventLog, ControlsBar, FragileOverlay } from '../components/shared';
import { ApprovalProgressBar } from '../components/ApprovalProgressBar';

const DEFAULT_EXPENSES = [
  { description: 'Conference tickets (2x)', amount: 1200, category: 'travel' },
  { description: 'Hotel — 3 nights', amount: 650, category: 'travel' },
  { description: 'Team dinner', amount: 200, category: 'other' },
  { description: 'Taxi to airport', amount: 85, category: 'travel' },
];

/* ── Narrative Caption ───────────────────────────────────────────── */

function Caption({ text }: { text: string }) {
  return <p className="narrative-caption">{text}</p>;
}

/* ── Approval Form ───────────────────────────────────────────────── */

function ApprovalForm({ onSubmit, loading }: {
  onSubmit: (data: { requester: string; title: string; justification: string }) => void;
  loading: boolean;
}) {
  const [requester, setRequester] = useState('Bruce Arctor');
  const [title, setTitle] = useState('Team offsite — Q3 planning');
  const [justification, setJustification] = useState(
    'Annual team offsite for Q3 planning and team building. Critical for cross-team alignment.'
  );

  return (
    <div className="order-form">
      <h2>📋 Submit Expense Request</h2>
      <div className="form-field">
        <label htmlFor="requester">Your Name</label>
        <input
          id="requester"
          type="text"
          value={requester}
          onChange={(e) => setRequester(e.target.value)}
        />
      </div>
      <div className="form-field">
        <label htmlFor="title">Expense Title</label>
        <input
          id="title"
          type="text"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
        />
      </div>
      <div className="form-field">
        <label htmlFor="justification">Justification</label>
        <textarea
          id="justification"
          value={justification}
          onChange={(e) => setJustification(e.target.value)}
          rows={2}
        />
      </div>
      <div className="order-items-preview">
        {DEFAULT_EXPENSES.map((item, i) => (
          <div key={i} className="item-row">
            <span>{item.description}</span>
            <span className="item-price">${item.amount.toFixed(2)}</span>
          </div>
        ))}
        <div className="item-total">
          ${DEFAULT_EXPENSES.reduce((s, i) => s + i.amount, 0).toFixed(2)}
        </div>
      </div>
      <button
        className="place-order-btn"
        onClick={() => onSubmit({ requester, title, justification })}
        disabled={loading || !requester.trim() || !title.trim()}
      >
        {loading ? '⏳ Submitting...' : '📨 Submit for Approval'}
      </button>
    </div>
  );
}

/* ── Hero ─────────────────────────────────────────────────────────── */

function ApprovalHero() {
  return (
    <div className="hero">
      <div className="hero-contrast">
        <div className="contrast-card" style={{ borderColor: 'rgba(167,139,250,0.2)' }}>
          <div className="contrast-icon">👤</div>
          <div className="contrast-label" style={{ color: '#a78bfa' }}>Requester View</div>
          <div className="contrast-text">
            Sees status updates in real-time.<br />
            <strong>Read-only</strong> — waits for approval.
          </div>
        </div>
        <div className="contrast-divider">⟷</div>
        <div className="contrast-card" style={{ borderColor: 'rgba(52,211,153,0.2)', background: 'rgba(52,211,153,0.03)' }}>
          <div className="contrast-icon">👔</div>
          <div className="contrast-label" style={{ color: '#34d399' }}>Approver View</div>
          <div className="contrast-text">
            Sees details + action buttons.<br />
            <strong>Approve or Reject</strong> — drives the workflow.
          </div>
        </div>
      </div>
      <p className="hero-subtitle">
        One workflow → two A2UI surfaces → two different experiences
      </p>
    </div>
  );
}

/* ── Split Surface Panel ─────────────────────────────────────────── */

function SurfacePanel({ label, icon, accentClass, stream, devMode }: {
  label: string;
  icon: string;
  accentClass: string;
  stream: ReturnType<typeof useWorkflowStream>;
  devMode: boolean;
}) {
  const [expandedMsg, setExpandedMsg] = useState<string | null>(null);

  return (
    <div className={`split-panel ${accentClass}`}>
      <div className="split-panel-header">
        <span>{icon} {label}</span>
        <span className={`dot ${stream.status}`} />
      </div>
      <div className="split-panel-body">
        {stream.surfaces.map((surface) => (
          <div key={surface.id} className="surface-wrapper">
            <A2uiSurface surface={surface} />
          </div>
        ))}
        {stream.surfaces.length === 0 && stream.status === 'connected' && (
          <div className="split-panel-empty">Waiting for surface...</div>
        )}
      </div>
      {devMode && (
        <EventLog
          messages={stream.messages}
          expanded={expandedMsg}
          onToggle={(id) => setExpandedMsg(expandedMsg === id ? null : id)}
          label={`${label} Protocol`}
        />
      )}
    </div>
  );
}

/* ── Main Component ──────────────────────────────────────────────── */

export default function ApprovalWorkflow() {
  const [workflowId, setWorkflowId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [devMode, setDevMode] = useState(false);
  const [fragileMode, setFragileMode] = useState(false);
  const [fragileTriggered, setFragileTriggered] = useState(false);
  const [surfaceFlash, setSurfaceFlash] = useState(false);
  const prevMsgCount = useRef(0);

  // Two independent streams from the same workflow — the key differentiator
  const requesterOpts: StreamOptions | undefined = useMemo(() =>
    workflowId ? {
      streamUrl: `/api/approvals/${workflowId}/stream/requester`,
      signalUrl: `/api/approvals/${workflowId}/signal`,
    } : undefined,
  [workflowId]);

  const approverOpts: StreamOptions | undefined = useMemo(() =>
    workflowId ? {
      streamUrl: `/api/approvals/${workflowId}/stream/approver`,
      signalUrl: `/api/approvals/${workflowId}/signal`,
    } : undefined,
  [workflowId]);

  const requesterStream = useWorkflowStream(workflowId, requesterOpts);
  const approverStream = useWorkflowStream(workflowId, approverOpts);

  // Combine messages from both streams for progress bar inference
  const allMessages = useMemo(
    () => [...requesterStream.messages, ...approverStream.messages],
    [requesterStream.messages, approverStream.messages],
  );

  // Use approver's status as primary (it has the action buttons)
  const primaryStatus = approverStream.status;

  // Surface flash on new messages
  useEffect(() => {
    const totalCount = requesterStream.messages.length + approverStream.messages.length;
    if (totalCount > prevMsgCount.current && prevMsgCount.current > 0) {
      setSurfaceFlash(true);
      const timer = setTimeout(() => setSurfaceFlash(false), 600);
      return () => clearTimeout(timer);
    }
    prevMsgCount.current = totalCount;
  }, [requesterStream.messages.length, approverStream.messages.length]);

  const submitRequest = useCallback(async (data: {
    requester: string;
    title: string;
    justification: string;
  }) => {
    setLoading(true);
    try {
      const res = await fetch('/api/approvals', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...data,
          items: DEFAULT_EXPENSES,
        }),
      });
      const result = await res.json();
      setWorkflowId(result.workflow_id);
    } catch (err) {
      console.error('Failed to submit request:', err);
    } finally {
      setLoading(false);
    }
  }, []);

  const resetDemo = useCallback(() => {
    setWorkflowId(null);
    setFragileMode(false);
    setFragileTriggered(false);
  }, []);

  const handleDisconnect = useCallback(() => {
    if (fragileMode) {
      setFragileTriggered(true);
    } else {
      requesterStream.simulateDisconnect();
      approverStream.simulateDisconnect();
    }
  }, [fragileMode, requesterStream, approverStream]);

  if (!workflowId) {
    return (
      <div className="start-section">
        <ApprovalHero />
        <ApprovalForm onSubmit={submitRequest} loading={loading} />
      </div>
    );
  }

  if (fragileTriggered) {
    return (
      <FragileOverlay onSwitchBack={() => {
        setFragileTriggered(false);
        setFragileMode(false);
      }} />
    );
  }

  return (
    <div className="main-layout">
      <div className="main-content">
        <StatusBadge status={primaryStatus} workflowId={workflowId} />

        <ControlsBar
          status={primaryStatus}
          fragileMode={fragileMode}
          devMode={devMode}
          onFragileToggle={setFragileMode}
          onDevToggle={() => setDevMode(!devMode)}
          onFastForward={() => approverStream.sendSignal('fast_forward')}
          onDisconnect={handleDisconnect}
          onReset={resetDemo}
        />
        <Caption text="Two surfaces, one workflow — each publishes to its own A2UI topic" />

        {/* Progress bar */}
        <div className="progress-section">
          <ApprovalProgressBar messages={allMessages} />
          <Caption text="Submitted → Review → Decision — each step is an A2UI surface update" />
        </div>

        {/* The split view — this is the money shot */}
        <div className={`split-view ${surfaceFlash ? 'surface-flash' : ''}`}>
          <SurfacePanel
            label="Requester"
            icon="👤"
            accentClass="panel-requester"
            stream={requesterStream}
            devMode={devMode}
          />
          <Caption text="Requester sees their view — same workflow, different A2UI topic" />
          <SurfacePanel
            label="Approver"
            icon="👔"
            accentClass="panel-approver"
            stream={approverStream}
            devMode={devMode}
          />
          <Caption text="Approver gets a separate surface with approve/reject buttons" />
        </div>
      </div>
    </div>
  );
}
