const chat = document.querySelector('.chat');
const log = document.querySelector('.log');
const typing = document.querySelector('.typing');
const form = document.querySelector('.write');
const box = form.querySelector('textarea');
const send = form.querySelector('.main');
const error = form.querySelector('[role=alert]');
const clock = new Intl.DateTimeFormat([], { hour: '2-digit', minute: '2-digit' });
const preview = form.querySelector('.preview');
const image = preview.querySelector('img');
const picker = form.querySelector('input');
const pictures = new Map();
const retries = new WeakMap();
let warningRow = null;
let warningId = null;
let edits = 0;
let picture = null;
let checking = null;
let attempt = null;
let pending = null;

box.oninput = () => edits++;

function warn(reason, row = null, turn = null) {
  warningId = turn?.id;
  warningRow = row;
  error.textContent = reason;
  error.hidden = false;
}

function clearPreview() {
  picture = null;
  URL.revokeObjectURL(image.src);
  image.removeAttribute('src');
  preview.hidden = true;
}

async function attach(file) {
  if (!file || form.hidden || box.disabled) return;
  checking = null;
  error.hidden = true;
  if (file.size > 10485760) {
    refresh();
    return warn('The screenshot is larger than 10 MB.');
  }
  checking = file;
  refresh();
  const header = await file.slice(0, 8).arrayBuffer().catch(() => null);
  if (checking !== file) return;
  checking = null;
  refresh();
  const bytes = header ? new Uint8Array(header).toHex() : '';
  const type = bytes === '89504e470d0a1a0a' ? 'image/png'
    : bytes.startsWith('ffd8ff') ? 'image/jpeg' : '';
  if (!type) return warn('Add a PNG or JPEG image.');
  clearPreview();
  picture = file.slice(0, file.size, type);
  image.src = URL.createObjectURL(picture);
  preview.hidden = false;
}

form.querySelector('.clip').onclick = () => picker.click();
picker.onchange = () => {
  attach(picker.files[0]);
  picker.value = '';
};
preview.querySelector('button').onclick = () => {
  checking = null;
  clearPreview();
  error.hidden = true;
  refresh();
  box.focus();
};
chat.onpaste = event => {
  if (!event.clipboardData.files.length) return;
  event.preventDefault();
  attach(event.clipboardData.files[0]);
};
chat.ondragover = event => event.preventDefault();
chat.ondrop = event => {
  event.preventDefault();
  attach(event.dataTransfer.files[0]);
};

function confirmed() {
  if (edits === attempt.edits) box.value = '';
  if (attempt.picture && picture === attempt.picture) clearPreview();
  if (attempt.picture) pictures.set(attempt.id, attempt.picture);
  if (warningId === attempt.id) error.hidden = true;
  attempt = null;
}

function acceptRetry(row, retryId) {
  const files = retries.get(row);
  const file = files?.get(retryId);
  if (!file) return;
  files.delete(retryId);
  pictures.set(row.id.slice(2), file);
  if (picture === file) clearPreview();
}

function delivered(turn) {
  // A retry replaces the failed row. Other turns add a new message.
  return turn.row ? !turn.row.isConnected : document.getElementById('m-' + turn.id);
}

let followReplies = true;
log.onscroll = () => {
  followReplies = log.scrollHeight - log.scrollTop - log.clientHeight <= 1;
};
log.addEventListener('load', () => {
  if (followReplies) log.scrollTop = log.scrollHeight;
}, true);

function refresh() {
  if (warningRow && !warningRow.isConnected) error.hidden = true;
  for (const time of log.querySelectorAll('time:empty')) {
    time.textContent = clock.format(new Date(time.dateTime));
  }
  if (log.querySelector('.stub')) {
    form.hidden = true;
    box.value = '';
    checking = attempt = pending = null;
    clearPreview();
    pictures.clear();
    log.querySelectorAll('.them .asks:has(button), .failed button').forEach(el => el.remove());
    log.querySelector('#restart button').focus();
  }
  typing.hidden = !log.querySelector('[data-state=waiting]');
  if (attempt && document.getElementById('m-' + attempt.id)) confirmed();
  if (pending && delivered(pending)) pending = null;
  for (const id of pictures.keys()) {
    if (document.getElementById('m-' + id)?.dataset.state === 'answered') pictures.delete(id);
  }
  send.disabled = box.disabled || !!pending || !typing.hidden || !!checking;
  for (const button of log.querySelectorAll('[value=again], [value=ticket]')) {
    button.disabled = send.disabled || button.closest('.asks').hasAttribute('aria-busy');
  }
  followReplies = true;
  log.scrollTop = log.scrollHeight;
}

document.querySelector('.shut').onclick = () => parent.postMessage('close', location.origin);
window.addEventListener('message', event => {
  if (event.origin !== location.origin || event.source !== parent || event.data !== 'show') return;
  if (form.hidden) {
    events.close();
    location.reload();
  } else {
    box.focus();
    refresh();
  }
});

const params = new URLSearchParams({ chat_id: chat.dataset.chat, after: chat.dataset.after });
const events = new EventSource('/chat/events?' + params);
const fresh = document.querySelector('header form');

function switching(active) {
  for (const field of form.elements) field.disabled = active;
  fresh.querySelector('button').disabled = active;
  log.inert = active;
}

fresh.onsubmit = async event => {
  event.preventDefault();
  switching(true);
  const response = await fetch(fresh.action, { method: 'POST', redirect: 'manual' }).catch(() => null);
  if (response?.status === 401) top.location.href = '/sign-in';
  else if (response?.type === 'opaqueredirect') {
    events.close();
    location.replace('/chat');
  } else {
    switching(false);
    refresh();
    warn('Not saved. Try again in a moment.');
  }
};
window.addEventListener('pagehide', () => events.close());
events.onmessage = event => {
  const template = document.createElement('template');
  template.innerHTML = JSON.parse(event.data);
  for (const message of [...template.content.children]) {
    const old = document.getElementById(message.id);
    if (old) {
      acceptRetry(old, message.dataset.retry);
      old.replaceWith(message);
    } else typing.before(message);
  }
  refresh();
};
events.onerror = () => {
  if (events.readyState === EventSource.CLOSED) top.location.href = '/sign-in';
};

function newId() {
  return crypto.getRandomValues(new Uint8Array(16)).toHex();
}

function fields(values, file) {
  if (!file) return new URLSearchParams(values);
  const data = new FormData();
  for (const [key, value] of Object.entries(values)) data.set(key, value);
  data.set('screenshot', file, file.type === 'image/png' ? 'screenshot.png' : 'screenshot.jpg');
  return data;
}

async function post(path, body, row, turn) {
  const current = () => row ? row.isConnected : attempt === turn;
  error.hidden = true;
  try {
    const response = await fetch('/chat/messages' + path, { method: 'POST', body });
    if (response.status === 401) top.location.href = '/sign-in';
    if (response.ok) return true;
    if (response.status === 400) {
      const reason = await response.text();
      if (current()) warn(reason, row, turn);
      return false;
    }
    if (response.status === 404 && path) return false;
  } catch {
    // A live event can confirm a write even if its HTTP response was lost.
  }
  if (current()) warn('Not saved. Try again in a moment.', row, turn);
  return null;
}

box.onkeydown = event => {
  if (event.key !== 'Enter' || event.shiftKey || event.isComposing) return;
  event.preventDefault();
  if (!send.disabled) form.requestSubmit();
};

form.onsubmit = async event => {
  event.preventDefault();
  if (send.disabled) return;
  const text = box.value;
  if (attempt?.text !== text || attempt.picture !== picture) {
    attempt = { text, picture, id: newId() };
  }
  attempt.edits = edits;
  const turn = attempt;
  pending = turn;
  refresh();
  const { id } = turn;
  const body = fields({ chat_id: chat.dataset.chat, message_id: id, text }, picture);
  const ok = await post('', body, null, turn);
  if (pending !== turn) return;
  if (ok) confirmed();
  else pending = null;
  refresh();
  box.focus();
};

log.onclick = async event => {
  const button = event.target.closest('.asks button');
  if (!button || button.disabled) return;
  const row = button.closest('.said');
  const id = row.id.slice(2);
  const action = button.value;
  const again = action === 'again';
  const ticket = action === 'ticket';
  const file = again && row.querySelector('.shot') ? pictures.get(id) || picture : null;
  const route = again || ticket ? action : 'rating';
  const turn = again || ticket ? { id: newId(), row: again ? row : null } : null;
  let data;
  if (again) data = { retry_id: turn.id, change: row.dataset.change };
  else if (ticket) data = { message_id: turn.id };
  else data = { rating: action };
  const group = button.closest('.asks');
  group.setAttribute('aria-busy', 'true');
  for (const choice of group.querySelectorAll('button')) choice.disabled = true;
  if (turn) pending = turn;
  if (file) {
    if (!retries.has(row)) retries.set(row, new Map());
    retries.get(row).set(turn.id, file);
  }
  refresh();
  const ok = await post('/' + id + '/' + route, fields(data, file), row, turn);
  if (ok && file && !form.hidden) acceptRetry(row, turn.id);
  if (!ok) {
    if (pending === turn) pending = null;
    if (file && ok === false) retries.get(row).delete(turn.id);
    group.removeAttribute('aria-busy');
    for (const choice of group.querySelectorAll('button')) choice.disabled = false;
  }
  refresh();
};
refresh();
box.focus();
