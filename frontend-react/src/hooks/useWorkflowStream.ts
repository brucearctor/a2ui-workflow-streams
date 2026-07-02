import { useState, useEffect, useCallback, useRef } from 'react';
import { MessageProcessor, SurfaceModel } from '@a2ui/web_core/v0_9';
import { basicCatalog } from '@a2ui/react/v0_9';
import type { ReactComponentImplementation } from '@a2ui/react/v0_9';
import type { A2uiMessage, A2uiClientAction } from '@a2ui/web_core/v0_9';

export type StreamStatus = 'idle' | 'connected' | 'reconnecting' | 'disconnected' | 'done';

export interface MessageLogEntry {
  id: string;
  timestamp: number;
  type: string;
  summary: string;
  data: unknown;
}

function classifyMessage(msg: A2uiMessage): { type: string; summary: string } {
  if ('createSurface' in msg) {
    const cs = (msg as any).createSurface;
    return { type: 'createSurface', summary: `Surface "${cs.surfaceId}"` };
  }
  if ('updateComponents' in msg) {
    const uc = (msg as any).updateComponents;
    const count = uc.components?.length ?? 0;
    return { type: 'updateComponents', summary: `${count} component${count !== 1 ? 's' : ''}` };
  }
  if ('updateDataModel' in msg) {
    const ud = (msg as any).updateDataModel;
    const keys = ud.value ? Object.keys(ud.value) : [];
    return { type: 'updateDataModel', summary: keys.join(', ') || '/' };
  }
  if ('deleteSurface' in msg) {
    return { type: 'deleteSurface', summary: (msg as any).deleteSurface.surfaceId };
  }
  return { type: 'unknown', summary: JSON.stringify(msg).slice(0, 60) };
}

/**
 * Safely process an A2UI message, ignoring "already exists" errors that
 * occur during reconnect/replay when the processor already has the surface.
 */
function safeProcess(processor: MessageProcessor, msg: A2uiMessage): void {
  try {
    processor.processMessages([msg]);
  } catch (err: unknown) {
    const message = err instanceof Error ? err.message : String(err);
    // "Surface X already exists" is expected during replay/reconnect — skip it.
    // All other errors are real problems.
    if (message.includes('already exists')) {
      console.debug('[A2UI] Skipping duplicate surface on replay');
    } else {
      console.error('[A2UI] Failed to process message:', err, msg);
    }
  }
}

function createProcessor(workflowIdRef: React.RefObject<string | null>): MessageProcessor {
  return new MessageProcessor([basicCatalog], (action: A2uiClientAction) => {
    const id = workflowIdRef.current;
    if (!id) return;
    console.log('[A2UI] User action:', action);
    fetch(`/api/sessions/${id}/signal/user_action`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(action),
    }).catch((err) => console.error('Failed to send action:', err));
  });
}

export function useWorkflowStream(workflowId: string | null) {
  const workflowIdRef = useRef(workflowId);
  workflowIdRef.current = workflowId;

  // Fresh processor per workflow — avoids "surface already exists" when switching orders
  const processorRef = useRef<MessageProcessor | null>(null);

  const [surfaces, setSurfaces] = useState<SurfaceModel<ReactComponentImplementation>[]>([]);
  const [status, setStatus] = useState<StreamStatus>('idle');
  const [messages, setMessages] = useState<MessageLogEntry[]>([]);
  const esRef = useRef<EventSource | null>(null);

  const sendSignal = useCallback(
    async (signalName: string, payload?: unknown) => {
      if (!workflowId) return;
      await fetch(`/api/sessions/${workflowId}/signal/${signalName}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: payload !== undefined ? JSON.stringify(payload) : undefined,
      });
    },
    [workflowId],
  );

  // Simulate disconnect for durability demo
  const simulateDisconnect = useCallback(() => {
    if (esRef.current) {
      console.log('[SSE] Simulating disconnect');
      esRef.current.close();
      esRef.current = null;
      setStatus('disconnected');

      // Reconnect after 2 seconds
      setTimeout(() => {
        const wfId = workflowIdRef.current;
        const processor = processorRef.current;
        if (!wfId || !processor) return;

        console.log('[SSE] Reconnecting...');
        setStatus('reconnecting');

        // Reconnect from offset 0 — the processor handles duplicates gracefully
        const es = new EventSource(`/api/sessions/${wfId}/stream`);

        es.onopen = () => {
          console.log('[SSE] Reconnected!');
          setStatus('connected');
        };

        es.onmessage = (event) => {
          const msg = JSON.parse(event.data) as A2uiMessage;
          const { type, summary } = classifyMessage(msg);
          console.log('[SSE] Replay:', event.lastEventId, type);
          setMessages((prev) => {
            // Deduplicate by event ID
            if (prev.some((m) => m.id === event.lastEventId)) return prev;
            return [...prev, { id: event.lastEventId, timestamp: Date.now(), type, summary, data: msg }];
          });
          safeProcess(processor, msg);
        };

        es.addEventListener('done', (event) => {
          console.log('[SSE] Workflow completed:', event.data);
          setStatus('done');
          es.close();
        });

        es.onerror = () => setStatus('reconnecting');
        esRef.current = es;
      }, 2000);
    }
  }, []);

  useEffect(() => {
    if (!workflowId) {
      setStatus('idle');
      setSurfaces([]);
      setMessages([]);
      return;
    }

    // Create fresh processor for this workflow
    const processor = createProcessor(workflowIdRef);
    processorRef.current = processor;
    setMessages([]);
    setSurfaces([]);

    const sub1 = processor.onSurfaceCreated((surface) => {
      console.log('[A2UI] Surface created:', surface.id);
      setSurfaces((prev) => [...prev, surface]);
    });
    const sub2 = processor.onSurfaceDeleted((id) => {
      console.log('[A2UI] Surface deleted:', id);
      setSurfaces((prev) => prev.filter((s) => s.id !== id));
    });

    const es = new EventSource(`/api/sessions/${workflowId}/stream`);
    esRef.current = es;

    es.onopen = () => {
      console.log('[SSE] Connected');
      setStatus('connected');
    };

    es.onmessage = (event) => {
      const msg = JSON.parse(event.data) as A2uiMessage;
      const { type, summary } = classifyMessage(msg);
      console.log('[SSE] Message:', event.lastEventId, type);
      setMessages((prev) => [
        ...prev,
        { id: event.lastEventId, timestamp: Date.now(), type, summary, data: msg },
      ]);
      safeProcess(processor, msg);
    };

    es.addEventListener('done', (event) => {
      console.log('[SSE] Workflow completed:', event.data);
      setStatus('done');
      es.close();
    });

    es.onerror = () => setStatus('reconnecting');

    return () => {
      console.log('[SSE] Closing connection');
      es.close();
      esRef.current = null;
      sub1.unsubscribe();
      sub2.unsubscribe();
    };
  }, [workflowId]);

  return { surfaces, status, sendSignal, messages, simulateDisconnect };
}
