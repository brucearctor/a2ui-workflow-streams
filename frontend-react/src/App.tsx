import { useState } from 'react';
import OrderTracking from './scenarios/OrderTracking';
import ApprovalWorkflow from './scenarios/ApprovalWorkflow';
import './App.css';

/* ── Scenario Tabs ───────────────────────────────────────────────── */

type Scenario = 'order' | 'approval';

const SCENARIOS: { id: Scenario; label: string; icon: string; tagline: string }[] = [
  { id: 'order', label: 'Order Tracking', icon: '🍕', tagline: 'Single surface, stage progression' },
  { id: 'approval', label: 'Expense Approval', icon: '📋', tagline: 'Multi-surface, role-based views' },
];

function ScenarioTabs({ active, onChange }: {
  active: Scenario;
  onChange: (s: Scenario) => void;
}) {
  return (
    <div className="scenario-tabs">
      {SCENARIOS.map((s) => (
        <button
          key={s.id}
          className={`scenario-tab ${active === s.id ? 'active' : ''}`}
          onClick={() => onChange(s.id)}
        >
          <span className="scenario-tab-icon">{s.icon}</span>
          <span className="scenario-tab-label">{s.label}</span>
          <span className="scenario-tab-tagline">{s.tagline}</span>
        </button>
      ))}
    </div>
  );
}

/* ── App Shell ───────────────────────────────────────────────────── */

export default function App() {
  const [scenario, setScenario] = useState<Scenario>('order');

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

      <ScenarioTabs active={scenario} onChange={setScenario} />

      {scenario === 'order' ? <OrderTracking /> : <ApprovalWorkflow />}
    </div>
  );
}
