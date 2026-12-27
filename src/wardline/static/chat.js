const chat = document.querySelector('.chat');
const log = document.querySelector('.log');
const typing = document.querySelector('.typing');
const form = document.querySelector('.write');
const box = form.querySelector('textarea');
const send = form.querySelector('button');
const error = form.querySelector('[role=alert]');
const clock = new Intl.DateTimeFormat([], { hour: '2-digit', minute: '2-digit' });
let submitting = false;
let pending = '';

function refresh() {
  for (const time of log.querySelectorAll('time:empty')) {
    time.textContent = clock.format(new Date(time.dateTime));
  }
  typing.hidden = !log.querySelector('[data-state=waiting]');
  if (pending && document.getElementById('m-' + pending)) pending = '';
  send.disabled = submitting || !!pending || !typing.hidden;
  log.scrollTop = log.scrollHeight;
}

document.querySelector('.shut').onclick = () => parent.postMessage('close', location.origin);
window.addEventListener('message', event => {
  if (event.origin !== location.origin || event.source !== parent || event.data !== 'show') return;
  if (chat.dataset.ticket || log.querySelector('[data-kind=ticket]')) location.reload();
  else {
    box.focus();
    refresh();
  }
});

const params = new URLSearchParams({ chat_id: chat.dataset.chat, after: chat.dataset.after });
const events = new EventSource('/chat/events?' + params);
document.querySelector('header form').onsubmit = async event => {
  event.preventDefault();
  const response = await fetch(event.target.action, { method: 'POST', redirect: 'manual' });
  if (response.status === 401) top.location.href = '/sign-in';
  if (response.type === 'opaqueredirect') {
    events.close();
    location.replace('/chat');
  }
};
window.addEventListener('pagehide', () => events.close());
events.onmessage = event => {
  const template = document.createElement('template');
  template.innerHTML = JSON.parse(event.data);
  for (const message of [...template.content.children]) {
    const old = document.getElementById(message.id);
    if (old) old.replaceWith(message);
    else typing.before(message);
  }
  refresh();
};
events.onerror = () => {
  if (events.readyState === EventSource.CLOSED) top.location.href = '/sign-in';
};

box.onkeydown = event => {
  if (event.key !== 'Enter' || event.shiftKey || event.isComposing) return;
  event.preventDefault();
  if (!send.disabled) form.requestSubmit();
};

form.onsubmit = async event => {
  event.preventDefault();
  if (send.disabled) return;
  submitting = send.disabled = true;
  error.hidden = true;
  const text = box.value;
  const id = crypto.getRandomValues(new Uint8Array(16)).toHex();
  const body = new URLSearchParams({ chat_id: chat.dataset.chat, message_id: id, text });
  try {
    const response = await fetch('/chat/messages', { method: 'POST', body });
    if (response.status === 401) top.location.href = '/sign-in';
    else if (response.ok) {
      pending = id;
      if (box.value === text) box.value = '';
    } else {
      error.textContent = await response.text();
      error.hidden = false;
    }
  } catch {
    error.textContent = 'Not saved. Try again in a moment.';
    error.hidden = false;
  } finally {
    submitting = false;
    refresh();
    box.focus();
  }
};

refresh();
box.focus();
