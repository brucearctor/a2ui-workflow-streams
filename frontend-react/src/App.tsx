import { useState, useCallback } from 'react';
import { A2uiSurface } from '@a2ui/react/v0_9';
import { useWorkflowStream } from './hooks/useWorkflowStream';
import './App.css';

const DEMO_ORDER = {
  customer: 'Alex Chen',
  address: '123 Main St, San Francisco, CA',
  items: [
    { name: 'Margherita Pizza', qty: 2, price: 12.0 },
    { name: 'Caesar Salad', qty: 1, price: 8.5 },
    { name: 'Sparkling Water', qty: 2, price: 3.0 },
  ],
};

export default function App() {
  const [workflowId, setWorkflowId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const { surfaces, connected, sendSignal } = useWorkflowStream(workflowId);

  const placeOrder = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch('/api/sessions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(DEMO_ORDER),
      });
      const data = await res.json();
      setWorkflowId(data.workflow_id);
    } catch (err) {
      console.error('Failed to place order:', err);
    } finally {
      setLoading(false);
    }
  }, []);

  const fastForward = useCallback(async () => {
    await sendSignal('fast_forward');
  }, [sendSignal]);

  return (
    <div className="app">
      <header className="header">
        <h1>🛒 Durable Generative UI</h1>
        <p className="subtitle">A2UI + Temporal Workflow Streams</p>
        {workflowId && (
          <div className="connection-status">
            <span className={`dot ${connected ? 'connected' : 'disconnected'}`} />
            {connected ? 'Connected' : 'Reconnecting...'}
            <span className="workflow-id">ID: {workflowId}</span>
          </div>
        )}
      </header>

      {!workflowId ? (
        <div className="start-section">
          <div className="order-preview">
            <h2>Demo Order</h2>
            <p>
              <strong>{DEMO_ORDER.customer}</strong>
            </p>
            <p>{DEMO_ORDER.address}</p>
            <ul>
              {DEMO_ORDER.items.map((item, i) => (
                <li key={i}>
                  {item.name} × {item.qty} — ${(item.price * item.qty).toFixed(2)}
                </li>
              ))}
            </ul>
            <p className="total">
              Total: ${DEMO_ORDER.items.reduce((s, i) => s + i.price * i.qty, 0).toFixed(2)}
            </p>
          </div>
          <button className="place-order-btn" onClick={placeOrder} disabled={loading}>
            {loading ? 'Placing Order...' : '🍕 Place Order'}
          </button>
        </div>
      ) : (
        <>
          <div className="controls">
            <button className="ff-btn" onClick={fastForward} title="Skip to next stage">
              ⏩ Fast Forward
            </button>
          </div>

          <section className="surfaces">
            {surfaces.map((surface) => (
              <A2uiSurface key={surface.id} surface={surface} />
            ))}
          </section>
        </>
      )}
    </div>
  );
}
