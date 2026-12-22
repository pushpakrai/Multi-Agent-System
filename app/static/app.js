// Modified for TripDesk AI: authentication, persistence, testing and workflow updates (2026).
const $ = id => document.getElementById(id);
let busy = false;
let pending = null;
let authenticated = false;

function add(parent, tag, value, cls) {
  const el = document.createElement(tag);
  el.textContent = value ?? '';
  if (cls) el.className = cls;
  parent.append(el);
  return el;
}
function scrollChat() { $('messages').scrollTop = $('messages').scrollHeight; }
function setBusy(value) {
  busy = value;
  for (const id of ['login', 'register', 'logout']) $(id).disabled = value;
  $('send').disabled = value || Boolean(pending);
}
async function request(path, body) {
  const options = body === undefined ? {} : {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
  };
  const res = await fetch(path, {...options, credentials: 'same-origin', cache: 'no-store'});
  const json = await res.json();
  if (!res.ok) {
    const err = new Error(typeof json.detail === 'string' ? json.detail : 'Please check your input.');
    err.status = res.status;
    throw err;
  }
  return json;
}
function clearWorkspace() {
  pending = null;
  authenticated = false;
  $('messages').replaceChildren();
  $('trace').textContent = 'Choose a question to inspect the workflow.';
  $('sources').replaceChildren();
  $('tokens').replaceChildren();
  $('workspace').hidden = true;
  $('auth-panel').hidden = false;
  $('account').textContent = 'Travel support';
  $('mode').hidden = true;
  $('password').value = '';
}
function displayMode(mode) {
  $('mode').hidden = false;
  $('mode').textContent = mode === 'demo'
    ? 'Offline demo • Rule-based routing and sample guidance'
    : 'Live AI mode • External services may incur API charges';
  $('compare-label').hidden = mode === 'demo';
  if (mode === 'demo') $('compare').checked = false;
}
function showActivity(reply) {
  $('trace').replaceChildren(); $('sources').replaceChildren(); $('tokens').replaceChildren();
  add($('trace'), 'p', 'Route: ' + reply.route);
  if (reply.guardrails) add($('trace'), 'p', 'Safety: ' + reply.guardrails);
  if (reply.memory_status) add($('trace'), 'p', 'Memory: ' + reply.memory_status);
  if (reply.policy_mode) add($('trace'), 'p', 'Policy retrieval: ' + reply.policy_mode);
  if (reply.elapsed_ms !== undefined) add($('trace'), 'p', 'Processing time: ' + reply.elapsed_ms + ' ms');
  for (const source of reply.sources || []) {
    const item = add($('sources'), 'div', '', 'source');
    add(item, 'strong', '[' + source.id + '] ' + source.title);
    if (source.published) add(item, 'div', 'Published: ' + source.published);
    try {
      const url = new URL(source.url);
      if (url.protocol === 'https:' || url.protocol === 'http:') {
        const link = add(item, 'a', 'Open source');
        link.href = url.href; link.target = '_blank'; link.rel = 'noopener noreferrer';
      }
    } catch (_) {}
  }
  for (const policy of reply.policy_sources || []) {
    add($('sources'), 'div', '[' + policy.id + '] ' + policy.title, 'source');
  }
  if (reply.usage?.input_tokens !== undefined) {
    add($('tokens'), 'p', 'Input tokens: ' + reply.usage.input_tokens);
  }
  if (reply.comparison) {
    const c = reply.comparison, a = c.highlights_usage?.input_tokens, b = c.full_usage?.input_tokens;
    add($('tokens'), 'h2', 'Token comparison');
    add($('tokens'), 'p', 'Highlights: ' + (a ?? 'Unavailable') + ' | Full text: ' + (b ?? 'Unavailable'));
    if (Number.isFinite(a) && b > 0) add($('tokens'), 'p', 'Input token difference: ' + (100 * (b-a)/b).toFixed(1) + '%');
    add($('tokens'), 'p', c.full_answer, 'message');
  }
}
function showReply(reply) {
  if (reply.decision_audit) {
    const audit = reply.decision_audit;
    add($('messages'), 'div', 'Decision audit · Route: ' + audit.route + ' · Sources: ' + audit.source_count + (audit.confidence >= 0 ? ' · Model confidence: ' + audit.confidence.toFixed(2) : ''), 'message');
  }
  add($('messages'), 'div', reply.answer || 'No answer returned.', 'message');
  showActivity(reply);
  scrollChat();
}
function showPending(reply) {
  pending = reply;
  const content = add($('messages'), 'div', reply.approval.notice + '\n' + reply.approval.operation, 'message');
  const actions = add(content, 'div', '', 'approval-actions');
  for (const decision of (reply.approval.kind === "uncertain" ? [false] : [true, false])) {
    const button = add(actions, 'button', decision ? 'Approve' : (reply.approval.kind === 'uncertain' ? 'Close review' : 'Reject'), decision ? '' : 'secondary');
    button.addEventListener('click', async () => {
      if (busy) return;
      setBusy(true);
      for (const b of actions.children) b.disabled = true;
      try {
        const result = await request('/api/approve', {approval_id: reply.approval_id, approved: decision});
        pending = null;
        actions.remove(); showReply(result);
      } catch (err) {
        if (err.status === 401) clearWorkspace();
        else if (err.status === 409) {
          try { await loadSession(); } catch (refreshError) {
            add($('messages'), 'div', refreshError.message, 'error');
          }
        } else {
          add($('messages'), 'div', err.message, 'error');
          for (const b of actions.children) b.disabled = false;
        }
      } finally { setBusy(false); scrollChat(); }
    });
  }
  $('send').disabled = true;
  showActivity(reply);
  scrollChat();
}
async function loadSession() {
  const session = await request('/api/session');
  pending = null;
  authenticated = true;
  $('messages').replaceChildren();
  $('auth-panel').hidden = true;
  $('workspace').hidden = false;
  $('account').textContent = session.username;
  $('user-label').textContent = 'Signed in as ' + session.username;
  displayMode(session.mode);
  for (const turn of session.history || []) {
    add($('messages'), 'div', turn.question, 'message user');
    showReply(turn.reply);
  }
  if (session.pending) showPending(session.pending);
  scrollChat();
}
async function authenticate(endpoint) {
  if (busy || !$('auth-form').reportValidity()) return;
  setBusy(true); $('auth-error').textContent = '';
  try {
    await request(endpoint, {username: $('username').value.trim(), password: $('password').value});
    $('password').value = '';
    await loadSession();
  } catch (err) { $('auth-error').textContent = err.message; }
  finally { setBusy(false); }
}
$('auth-form').addEventListener('submit', e => { e.preventDefault(); authenticate('/api/login'); });
$('register').addEventListener('click', () => authenticate('/api/register'));
$('logout').addEventListener('click', async () => {
  if (busy) return;
  setBusy(true);
  try { await request('/api/logout', {}); clearWorkspace(); }
  catch (err) { if (err.status === 401) clearWorkspace(); else add($('messages'), 'p', err.message, 'error'); }
  finally { setBusy(false); }
});
$('chat').addEventListener('submit', async e => {
  e.preventDefault();
  const q = $('question').value.trim();
  if (!authenticated || busy || pending || !q) return;
  setBusy(true); $('question').value = '';
  add($('messages'), 'div', q, 'message user');
  const waiting = add($('messages'), 'div', 'Agents are working…', 'message');
  scrollChat();
  try {
    const reply = await request('/api/chat', {question: q, compare: $('compare').checked});
    waiting.remove();
    if (reply.approval) showPending(reply); else showReply(reply);
  } catch (err) {
    waiting.remove();
    if (err.status === 401) clearWorkspace();
    else if (err.status === 409) {
      try { await loadSession(); } catch (refreshError) {
        add($('messages'), 'div', refreshError.message, 'error');
      }
    } else add($('messages'), 'div', err.message, 'error');
  } finally { setBusy(false); scrollChat(); }
});
loadSession().catch(err => {
  clearWorkspace();
  if (err.status !== 401) $('auth-error').textContent = err.message;
}).finally(() => setBusy(false));
