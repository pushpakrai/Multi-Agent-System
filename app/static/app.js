// Modified for TripDesk AI: authentication, persistence, testing and workflow updates (2026).
const $ = id => document.getElementById(id);
let busy = false;
let pending = null;
let authenticated = false;
let guest = false;
let authMode = "login";
let capability = {};
let registrationEnabled = true;
function providerName() { return capability.provider === 'gemini' ? 'Gemini' : 'OpenAI'; }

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
  for (const id of ['login', 'login-tab', 'register-tab', 'logout', 'guest-preview', 'retry-service']) $(id).disabled = value;
  $('register-tab').disabled = value || !registrationEnabled;
  $('send').disabled = value || Boolean(pending);
  $('question').disabled = value || Boolean(pending);
}
async function request(path, body) {
  const options = body === undefined ? {} : {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
  };
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 150000);
  let res, json;
  try {
    res = await fetch(path, {...options, credentials: 'same-origin', cache: 'no-store', signal: controller.signal});
    try { json = await res.json(); } catch (_) { json = null; }
  } catch (_) {
    throw new Error('Could not reach TripDesk. The free server may be waking up. Please retry.');
  } finally { clearTimeout(timer); }
  if (!json || typeof json !== 'object' || Array.isArray(json)) {
    const err = new Error('The server is waking up or returned an unexpected response. Please retry.');
    err.status = res.ok ? 503 : res.status;
    throw err;
  }
  if (!res.ok) {
    const err = new Error(typeof json.detail === 'string' ? json.detail : (res.status >= 500 ? 'Service temporarily unavailable. Please try again.' : 'Please check your input.'));
    err.status = res.status;
    throw err;
  }
  return json;
}
function clearWorkspace() {
  pending = null;
  authenticated = false;
  guest = false;
  $('question').maxLength = 4000;
  $('logout').textContent = 'Sign out ↗';
  $('messages').replaceChildren();
  $('trace').textContent = 'Choose a question to inspect the workflow.';
  $('sources').replaceChildren();
  $('tokens').replaceChildren();
  $('workspace').hidden = true;
  $('auth-panel').hidden = false;
  $('account').textContent = 'Travel support';
  $('mode').hidden = true;
  $('password').value = '';
  $('question').value = '';
  $('welcome').hidden = false;
  $('auth-error').textContent = '';
}
function displayMode(mode) {
  $('mode').hidden = false;
  $('mode').textContent = mode === 'demo'
    ? 'Offline preview · Local rules and sample guidance'
    : capability.web_search_configured ? providerName() + ' · Live AI · Web search configured · Simulated actions' : providerName() + ' · Live AI · Current travel facts require official sources';
  $('compare-label').hidden = mode === 'demo' || !capability.web_search_configured;
  if (mode === 'demo') $('compare').checked = false;
}
function showActivity(reply) {
  $('trace').replaceChildren(); $('sources').replaceChildren(); $('tokens').replaceChildren();
  add($('trace'), 'p', 'Route: ' + reply.route);
  if (reply.search_status) add($('trace'), 'p', 'Web search unavailable');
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
  $('welcome').hidden = true;
  if (reply.decision_audit) {
    const audit = reply.decision_audit;
    add($('messages'), 'div', 'Decision audit · Route: ' + audit.route + ' · Sources: ' + audit.source_count + (audit.confidence >= 0 ? ' · Model confidence: ' + audit.confidence.toFixed(2) : ''), 'message audit');
  }
  add($('messages'), 'div', reply.answer || 'No answer returned.', 'message');
  showActivity(reply);
  scrollChat();
}
function showPending(reply) {
  pending = reply;
  $('welcome').hidden = true;
  const content = add($('messages'), 'div', reply.approval.notice + '\n' + reply.approval.operation, 'message approval');
  const actions = add(content, 'div', '', 'approval-actions');
  for (const decision of (reply.approval.kind === "uncertain" ? [false] : [true, false])) {
    const button = add(actions, 'button', decision ? 'Approve' : (reply.approval.kind === 'uncertain' ? 'Close review' : 'Reject'), decision ? '' : 'secondary');
    button.addEventListener('click', async () => {
      if (busy) return;
      setBusy(true);
      for (const b of actions.children) b.disabled = true;
      try {
        const result = guest
          ? await request('/api/preview', {question: reply.approval.operation, approved: decision})
          : await request('/api/approve', {approval_id: reply.approval_id, approved: decision});
        pending = null;
        actions.remove(); showReply(result);
      } catch (err) {
        if (err.status === 401 && !guest) clearWorkspace();
        else if (err.status === 409 && !guest) {
          try { await loadSession(); } catch (refreshError) {
            add($('messages'), 'div', refreshError.message, 'error');
            for (const b of actions.children) b.disabled = false;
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
  guest = false;
  $('question').maxLength = 4000;
  $('logout').textContent = 'Sign out ↗';
  $('messages').replaceChildren();
  $('welcome').hidden = Boolean(session.history?.length || session.pending);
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
function startPreview() {
  if (busy) return;
  clearWorkspace();
  guest = true;
  $('auth-panel').hidden = true;
  $('workspace').hidden = false;
  $('user-label').textContent = 'Offline workspace · No account or saved history';
  $('account').textContent = 'Guest preview';
  $('logout').textContent = 'Exit preview';
  $('question').maxLength = 1000;
  displayMode('demo');
  setBusy(false);
  $('question').focus();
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
function setAuthMode(mode) {
  if (busy || (mode === 'register' && !registrationEnabled)) return;
  authMode = mode;
  const isRegister = mode === 'register';
  $('login-tab').classList.toggle('selected', !isRegister);
  $('register-tab').classList.toggle('selected', isRegister);
  $('login-tab').setAttribute('aria-pressed', String(!isRegister));
  $('register-tab').setAttribute('aria-pressed', String(isRegister));
  $('auth-title').textContent = isRegister ? 'Create your account' : 'Welcome back';
  $('auth-subtitle').textContent = isRegister ? 'Start your own travel workspace.' : 'Sign in to access your personal workspace.';
  $('login').textContent = isRegister ? 'Create account →' : 'Sign in →';
  $('password').autocomplete = isRegister ? 'new-password' : 'current-password';
  $('auth-error').textContent = '';
}
$('guest-preview').addEventListener('click', startPreview);
$('retry-service').addEventListener('click', initialize);
$('auth-form').addEventListener('submit', e => { e.preventDefault(); authenticate('/api/' + authMode); });
$('login-tab').addEventListener('click', () => setAuthMode('login'));
$('register-tab').addEventListener('click', () => setAuthMode('register'));
$('toggle-password').addEventListener('click', () => {
  const show = $('password').type === 'password';
  $('password').type = show ? 'text' : 'password';
  $('toggle-password').textContent = show ? 'Hide' : 'Show';
  $('toggle-password').setAttribute('aria-label', show ? 'Hide password' : 'Show password');
});
for (const button of document.querySelectorAll('.prompt')) {
  button.addEventListener('click', () => {
    if (!busy && !pending) {
      $('question').value = button.dataset.question;
      $('question').focus();
    }
  });
}
$('logout').addEventListener('click', async () => {
  if (busy) return;
  if (guest) { clearWorkspace(); setBusy(false); return; }
  setBusy(true);
  try { await request('/api/logout', {}); clearWorkspace(); }
  catch (err) { if (err.status === 401) clearWorkspace(); else add($('messages'), 'p', err.message, 'error'); }
  finally { setBusy(false); }
});
$('chat').addEventListener('submit', async e => {
  e.preventDefault();
  const q = $('question').value.trim();
  if ((!authenticated && !guest) || busy || pending || !q) return;
  setBusy(true); $('question').value = ''; $('welcome').hidden = true;
  add($('messages'), 'div', q, 'message user');
  const waiting = add($('messages'), 'div', 'Agents are working…', 'message waiting');
  scrollChat();
  try {
    const reply = guest
      ? await request('/api/preview', {question: q})
      : await request('/api/chat', {question: q, compare: $('compare').checked});
    waiting.remove();
    if (reply.approval) showPending(reply); else showReply(reply);
  } catch (err) {
    waiting.remove();
    if (err.status === 401 && !guest) clearWorkspace();
    else if (err.status === 409 && !guest) {
      try { await loadSession(); } catch (refreshError) {
        add($('messages'), 'div', refreshError.message, 'error');
      }
    } else {
      $('question').value = q;
      add($('messages'), 'div', err.message + ' Your draft has been restored. You can use offline preview without AI calls.', 'error');
    }
  } finally { setBusy(false); scrollChat(); }
});
async function initialize() {
  setBusy(true);
  $('retry-service').hidden = true;
  $('status').classList.remove('online', 'offline');
  try {
    const health = await request('/health');
    capability = health.capabilities || {};
    registrationEnabled = health.registration_enabled !== false;
    $('status').classList.add('online');
    $('status').lastChild.textContent = health.mode === 'live' ? (capability.model_configured ? ' ' + providerName() + ' configured' : ' AI key missing') : ' Demo online';
    await loadSession();
  } catch (err) {
    clearWorkspace();
    if (err.status !== 401) {
      $('auth-error').textContent = err.message;
      $('status').classList.remove('online');
      $('status').classList.add('offline');
      $('retry-service').hidden = false;
      $('status').lastChild.textContent = ' Service check failed';
    }
  } finally { setBusy(false); }
}
initialize();
