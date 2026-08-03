import { useState, useEffect } from 'react';
import OrderTracking from './scenarios/OrderTracking';
import ApprovalWorkflow from './scenarios/ApprovalWorkflow';
import AiConcierge from './scenarios/AiConcierge';
import './App.css';

/* ── Route Helpers ──────────────────────────────────────────────── */

type Scenario = 'order' | 'approval' | 'ai-concierge' | null;

function getRouteFromPath(): Scenario {
  const path = window.location.pathname.replace(/^\/+|\/+$/g, '');
  if (path === 'order') return 'order';
  if (path === 'approval') return 'approval';
  if (path === 'ai-concierge') return 'ai-concierge';
  return null;
}

function navigateTo(path: string) {
  window.history.pushState({}, '', path);
  window.dispatchEvent(new PopStateEvent('popstate'));
}

/* ── Scenario Tabs / Landing ────────────────────────────────────── */

const SCENARIOS: { id: 'order' | 'approval' | 'ai-concierge'; path: string; label: string; icon: string; tagline: string }[] = [
  { id: 'order', path: '/order', label: 'Order Tracking', icon: '🍕', tagline: 'Single surface, stage progression' },
  { id: 'approval', path: '/approval', label: 'Expense Approval', icon: '📋', tagline: 'Multi-surface, role-based views' },
  { id: 'ai-concierge', path: '/ai-concierge', label: 'AI Concierge', icon: '🤖', tagline: 'LLM-generated UI, durable conversations' },
];

function ScenarioTabs({ active }: { active: Scenario }) {
  return (
    <div className="scenario-tabs">
      {SCENARIOS.map((s) => (
        <button
          key={s.id}
          className={`scenario-tab ${active === s.id ? 'active' : ''}`}
          onClick={() => navigateTo(s.path)}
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
  const [scenario, setScenario] = useState<Scenario>(getRouteFromPath);

  // Listen for browser back/forward
  useEffect(() => {
    const onNav = () => setScenario(getRouteFromPath());
    window.addEventListener('popstate', onNav);
    return () => window.removeEventListener('popstate', onNav);
  }, []);

  return (
    <div className="app a2ui-dark">
      <header className="header" onClick={() => navigateTo('/')} style={{ cursor: 'pointer' }}>
        <h1>Durable Generative UI</h1>
        <p className="subtitle">A2UI × Temporal Workflow Streams</p>
        <div className="tech-badges">
          <span className="tech-badge">⚡ A2UI v0.9</span>
          <span className="tech-badge">⏳ Temporal</span>
          <span className="tech-badge">⚛ React</span>
        </div>
      </header>

      <ScenarioTabs active={scenario} />

      {scenario === 'order' && <OrderTracking />}
      {scenario === 'approval' && <ApprovalWorkflow />}
      {scenario === 'ai-concierge' && <AiConcierge />}
      {scenario === null && (
        <div className="landing">
          <p className="landing-prompt">Pick a scenario to explore</p>
          <div className="landing-cards">
            {SCENARIOS.map((s) => (
              <button
                key={s.id}
                className="landing-card"
                onClick={() => navigateTo(s.path)}
              >
                <span className="landing-card-icon">{s.icon}</span>
                <span className="landing-card-label">{s.label}</span>
                <span className="landing-card-tagline">{s.tagline}</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
