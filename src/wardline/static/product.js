document.querySelector('#info').onclick = () => {
  document.querySelector('.menu').open = false;
  document.querySelector('summary').focus();
  document.querySelector('.about').showModal();
};
