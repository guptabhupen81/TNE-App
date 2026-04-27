import AsyncStorage from '@react-native-async-storage/async-storage';

const QUEUE_KEY = 'offline_queue_v1';

export type QueuedOp = {
  id: string;
  // Tasks
  kind: 'task_create' | 'task_toggle' | 'task_delete' | 'expense_create' | 'expense_toggle' | 'expense_delete';
  endpoint: string;        // e.g. '/tasks', '/tasks/toggle', '/tasks/{id}'
  method: 'POST' | 'PUT' | 'DELETE';
  body?: any;
  optimisticId?: string;   // tmp_xxx (for creates)
  realIdOnce?: string;     // real id for toggle/delete (once known after a sync)
  created_at: number;
  attempts: number;
};

export async function loadQueue(): Promise<QueuedOp[]> {
  try {
    const raw = await AsyncStorage.getItem(QUEUE_KEY);
    return raw ? JSON.parse(raw) as QueuedOp[] : [];
  } catch { return []; }
}

export async function saveQueue(ops: QueuedOp[]): Promise<void> {
  try { await AsyncStorage.setItem(QUEUE_KEY, JSON.stringify(ops)); } catch { /* ignore */ }
}

export async function enqueue(op: Omit<QueuedOp, 'id' | 'created_at' | 'attempts'>): Promise<QueuedOp> {
  const full: QueuedOp = { ...op, id: `q_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`, created_at: Date.now(), attempts: 0 };
  const list = await loadQueue();
  list.push(full);
  await saveQueue(list);
  return full;
}

export async function dequeue(opId: string): Promise<void> {
  const list = await loadQueue();
  const next = list.filter(o => o.id !== opId);
  await saveQueue(next);
}

export async function queueLength(): Promise<number> {
  const list = await loadQueue();
  return list.length;
}

type ApiFetch = (path: string, opts?: any) => Promise<Response>;

/**
 * Replay queued operations against the backend. Handles tmp-id → real-id mapping
 * so that toggle/delete ops on optimistically-created items work.
 * Returns synced/failed counts and a map from optimisticId → realId.
 */
export async function drainQueue(apiFetch: ApiFetch): Promise<{ synced: number; failed: number; idMap: Record<string, string> }> {
  const list = await loadQueue();
  if (list.length === 0) return { synced: 0, failed: 0, idMap: {} };

  const idMap: Record<string, string> = {};
  const remaining: QueuedOp[] = [];
  let synced = 0; let failed = 0;

  for (const op of list) {
    try {
      let endpoint = op.endpoint;
      let body = op.body ? { ...op.body } : undefined;
      // Resolve any optimistic ids in body / endpoint
      if (body) {
        for (const k of ['task_id', 'expense_id', 'id']) {
          if (body[k] && idMap[body[k]]) body[k] = idMap[body[k]];
        }
      }
      // Replace tmp-ids in endpoint path placeholders {tmpId}
      Object.keys(idMap).forEach(tmp => { if (endpoint.includes(tmp)) endpoint = endpoint.replace(tmp, idMap[tmp]); });

      const res = await apiFetch(endpoint, { method: op.method, body: body ? JSON.stringify(body) : undefined });
      if (!res.ok) {
        op.attempts = (op.attempts || 0) + 1;
        if (op.attempts < 5) remaining.push(op); else failed += 1;
        continue;
      }
      const data = await res.json().catch(() => null);
      // Map optimistic -> real id
      if (op.optimisticId && data) {
        const real = data.task_id || data.expense_id || data.id;
        if (real) idMap[op.optimisticId] = real;
      }
      synced += 1;
    } catch {
      op.attempts = (op.attempts || 0) + 1;
      if (op.attempts < 5) remaining.push(op); else failed += 1;
    }
  }
  await saveQueue(remaining);
  return { synced, failed, idMap };
}
