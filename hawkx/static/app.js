document.querySelector('.menu-toggle')?.addEventListener('click', function () {
  const open = this.getAttribute('aria-expanded') !== 'true';
  this.setAttribute('aria-expanded', String(open));
  document.querySelector('#navigation').classList.toggle('open', open);
});
document.addEventListener('keydown', event => {
  if (event.key === '/' && !['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName) && !event.ctrlKey && !event.metaKey) {
    const input = document.querySelector('#home-search, #search-query');
    if (input) { event.preventDefault(); input.focus(); }
  }
});
document.querySelectorAll('form[data-confirm]').forEach(form => form.addEventListener('submit', event => {
  if (!confirm(form.dataset.confirm)) event.preventDefault();
}));
document.querySelectorAll('button[data-loading]').forEach(button => button.form.addEventListener('submit', () => {
  button.disabled = true;
  button.textContent = button.dataset.loading;
}));
