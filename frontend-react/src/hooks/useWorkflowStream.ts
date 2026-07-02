import { useState, useEffect, useMemo, useCallback, useRef } from 'react';
import { MessageProcessor, SurfaceModel } from '@a2ui/web_core/v0_9';
import { basicCatalog } from '@a2ui/react/v0_9';
import type { ReactComponentImplementation } from '@a2ui/react/v0_9';
import type { A2uiMessage, A2uiClientAction } from '@a2ui/web_core/v0_9';

export function useWorkflowStream(workflowId: string | null) {
  // Use a ref for the workflowId so the action handler always has the latest value
  const workflowIdRef = useRef(workflowId);
  workflowIdRef.current = workflowId;

  const processor = useMemo(
    () =>
      new MessageProcessor([basicCatalog], (action: A2uiClientAction) => {
        const id = workflowIdRef.current;
        if (!id) return;
        console.log('User action:', action);
        fetch(`/api/sessions/${id}/signal/user_action`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(action),
        }).catch((err) => console.error('Failed to send action:', err));
      }),
    [],
  );

  const [surfaces, setSurfaces] = useState<SurfaceModel<ReactComponentImplementation>[]>([]);
  const [connected, setConnected] = useState(false);

  // Convenience wrapper for sending arbitrary signals (e.g. fast_forward)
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

  useEffect(() => {
    if (!workflowId) return;

    const es = new EventSource(`/api/sessions/${workflowId}/stream`);

    es.onopen = () => setConnected(true);

    es.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data) as A2uiMessage;
        processor.processMessages([msg]);
      } catch (err) {
        console.error('Failed to parse SSE message:', err);
      }
    };

    es.onerror = () => {
      setConnected(false);
      // EventSource auto-reconnects
    };

    // Subscribe to surface lifecycle
    const sync = () =>
      setSurfaces(Array.from(processor.model.surfacesMap.values()));

    const sub1 = processor.onSurfaceCreated(sync);
    const sub2 = processor.onSurfaceDeleted(sync);

    // Initial sync in case surfaces already exist
    sync();

    return () => {
      es.close();
      sub1.unsubscribe();
      sub2.unsubscribe();
    };
  }, [workflowId, processor]);

  return { surfaces, connected, sendSignal };
}
