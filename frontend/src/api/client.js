/* Client for the FastAPI backend (see ../../app/api/main.py and ../../app/schemas/api.py).
   POST /chat  { session_id?, message, action? } -> ChatResponse
   GET  /health                                  -> { status: "ok" } */

const BASE = import.meta.env.VITE_API_BASE || '/api';
const CUSTOMER_ID = import.meta.env.VITE_DEMO_CUSTOMER_ID || 'CUST-1001'; // AUTH STUB, replace with a session token

let sessionId = null;

async function request(path, init = {}) {
  const res = await fetch(BASE + path, {
    ...init,
    headers: { 'Content-Type': 'application/json', 'X-Customer-Id': CUSTOMER_ID, ...(init.headers || {}) },
  });
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch {}
    throw new Error(`${res.status}: ${detail}`);
  }
  return res.json();
}

export const health = () => request('/health');

/** Send a typed message, or a clicked suggested action ({label, action, payload}). Keeps the session id between turns. */
export async function chat(message, action = null) {
  const body = { session_id: sessionId, message: message || '', action };
  const data = await request('/chat', { method: 'POST', body: JSON.stringify(body) });
  sessionId = data.session_id;
  return data; // { reply, active_agent:{id,label}, contributing_agents[], avatar_mood, suggested_actions[], escalated, handoff, session_id, turn_id }
}

/** Same turn as chat(), streamed: onEvent gets {type:'routed'|'agent_start'|'agent_done'|'handoff'|'composing', ...}
    as the backend makes progress. Resolves with the final ChatResponse. */
export async function chatStream(message, action = null, onEvent = () => {}) {
  const res = await fetch(BASE + '/chat/stream', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Customer-Id': CUSTOMER_ID },
    body: JSON.stringify({ session_id: sessionId, message: message || '', action }),
  });
  if (!res.ok || !res.body) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch {}
    throw new Error(`${res.status}: ${detail}`);
  }
  const reader = res.body.getReader(), dec = new TextDecoder();
  let buf = '', final = null;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i;
    while ((i = buf.indexOf('\n\n')) >= 0) {
      const chunk = buf.slice(0, i); buf = buf.slice(i + 2);
      for (const line of chunk.split('\n')) {
        if (!line.startsWith('data: ')) continue;
        const ev = JSON.parse(line.slice(6));
        if (ev.type === 'error') throw new Error(ev.detail);
        if (ev.type === 'final') { final = ev.response; sessionId = final.session_id; }
        else onEvent(ev);
      }
    }
  }
  if (!final) throw new Error('the connection closed before the answer arrived');
  return final;
}

export const resetSession = () => { sessionId = null; };
