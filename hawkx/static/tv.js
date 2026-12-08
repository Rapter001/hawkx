let slides = [...document.querySelectorAll('.tv-slide')];
let current = 0;
let paused = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const pause = document.querySelector('#pause-rotation');
function updatePause() { pause.setAttribute('aria-pressed', String(paused)); pause.textContent = paused ? 'Resume rotation' : 'Pause rotation'; }
updatePause();
pause.addEventListener('click', () => { paused = !paused; updatePause(); });
setInterval(() => {
  if (paused || slides.length < 2) return;
  slides[current].hidden = true;
  current = (current + 1) % slides.length;
  slides[current].hidden = false;
}, 15000);
function clock() {
  document.querySelector('#tv-clock').textContent = new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', weekday: 'short', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }).format(new Date());
}
clock(); setInterval(clock, 15000);
setInterval(async () => {
  try {
    const response = await fetch('/tv', {cache: 'no-store'});
    if (!response.ok) throw new Error('Unavailable');
    const incoming = new DOMParser().parseFromString(await response.text(), 'text/html');
    const main = incoming.querySelector('.tv-main');
    if (!main) throw new Error('Invalid display');
    // Replace only the display content so fullscreen and pause state survive refresh.
    document.querySelector('.tv-main').replaceWith(main);
    slides = [...document.querySelectorAll('.tv-slide')];
    current = 0;
    document.querySelector('#refresh-status').textContent = 'Updated now';
  }
  catch { document.querySelector('#refresh-status').textContent = 'Offline · showing last loaded information'; }
}, 300000);
document.querySelector('#fullscreen').addEventListener('click', async () => {
  try { if (document.fullscreenElement) await document.exitFullscreen(); else await document.documentElement.requestFullscreen(); }
  catch { document.querySelector('#refresh-status').textContent = 'Use your browser’s full screen option'; }
});
