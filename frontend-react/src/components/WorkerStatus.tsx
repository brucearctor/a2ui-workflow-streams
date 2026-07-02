/**
 * Worker kill/restart controls for the Temporal durability demo.
 * Shows dramatic overlay when worker is killed, with recovery animation.
 */
import { useState, useCallback, useEffect } from 'react';

export function useWorkerStatus() {
  const [workerAlive, setWorkerAlive] = useState(true);
  const [killing, setKilling] = useState(false);
  const [restarting, setRestarting] = useState(false);

  // Poll worker status
  useEffect(() => {
    const interval = setInterval(async () => {
      try {
        const res = await fetch('/api/admin/worker-status');
        const data = await res.json();
        setWorkerAlive(data.running);
      } catch {
        // BFF might be down too
      }
    }, 2000);
    return () => clearInterval(interval);
  }, []);

  const killWorker = useCallback(async () => {
    setKilling(true);
    try {
      await fetch('/api/admin/kill-worker', { method: 'POST' });
      setWorkerAlive(false);
    } catch (err) {
      console.error('Failed to kill worker:', err);
    } finally {
      setKilling(false);
    }
  }, []);

  const restartWorker = useCallback(async () => {
    setRestarting(true);
    try {
      await fetch('/api/admin/start-worker', { method: 'POST' });
      // Wait a moment for it to come up
      await new Promise(r => setTimeout(r, 2000));
      setWorkerAlive(true);
    } catch (err) {
      console.error('Failed to restart worker:', err);
    } finally {
      setRestarting(false);
    }
  }, []);

  return { workerAlive, killing, restarting, killWorker, restartWorker };
}

export function WorkerKillButton({ onKill, killing, workerAlive }: {
  onKill: () => void;
  killing: boolean;
  workerAlive: boolean;
}) {
  if (!workerAlive) {
    return (
      <span className="worker-dead-badge">☠️ Worker down</span>
    );
  }

  return (
    <button
      className="ctrl-btn danger"
      onClick={onKill}
      disabled={killing}
    >
      {killing ? '☠️ Killing...' : '☠️ Kill Worker'}
    </button>
  );
}

export function WorkerDeadOverlay({ onRestart, restarting }: {
  onRestart: () => void;
  restarting: boolean;
}) {
  return (
    <div className="worker-dead-overlay">
      <div className="worker-dead-content">
        <div className="worker-dead-icon">☠️</div>
        <h2>Worker Process Killed</h2>
        <p>The Temporal Worker is dead. But your workflow is safe.</p>
        <div className="worker-dead-details">
          <div className="worker-alive-item">✅ Workflow state — safe on Temporal Server</div>
          <div className="worker-alive-item">✅ A2UI stream — persisted in event history</div>
          <div className="worker-alive-item">✅ Timer positions — remembered</div>
          <div className="worker-dead-item">❌ Worker process — terminated</div>
        </div>
        <button
          className="place-order-btn"
          onClick={onRestart}
          disabled={restarting}
        >
          {restarting ? '🔄 Restarting worker...' : '🚀 Restart Worker & Watch Recovery'}
        </button>
        <p className="worker-dead-footnote">
          When the worker restarts, Temporal replays the workflow deterministically.
          <br />The UI stream rebuilds. No state was lost.
        </p>
      </div>
    </div>
  );
}
