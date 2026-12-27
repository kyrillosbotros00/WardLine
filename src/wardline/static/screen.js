document.querySelector('#info').onclick = () => {
  document.querySelector('.menu').open = false;
  document.querySelector('summary').focus();
  document.querySelector('.about').showModal();
};

const frame = document.createElement('iframe');
frame.title = 'Live chat';
frame.src = '/chat';

document.querySelector('#open').onclick = () => {
  document.querySelector('.menu').open = false;
  frame.hidden = false;
  if (frame.isConnected) frame.contentWindow.postMessage('show', location.origin);
  else document.querySelector('.body').append(frame);
};

window.addEventListener('message', event => {
  if (event.origin !== location.origin || event.source !== frame.contentWindow) return;
  if (event.data === 'close') {
    frame.hidden = true;
    document.querySelector('summary').focus();
  }
});
