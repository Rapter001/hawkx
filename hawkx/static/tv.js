let slides = [...document.querySelectorAll('.tv-slide')];
let current = 0;
setInterval(() => {
  if (slides.length < 2) return;
  slides[current].hidden = true;
  current = (current + 1) % slides.length;
  slides[current].hidden = false;
}, 20000);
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
    // Replace only the display content so the footer stays in place during refresh.
    document.querySelector('.tv-main').replaceWith(main);
    slides = [...document.querySelectorAll('.tv-slide')];
    current = 0;
    document.querySelector('#refresh-status').textContent = '';
  }
  catch { document.querySelector('#refresh-status').textContent = 'Offline Â· showing last loaded information'; }
}, 300000);

// Poll shared database-backed state without reloading the display or its rotation.
const liveBanner = document.querySelector('#live-announcement');
const liveMessage = document.querySelector('#live-announcement-message');
let liveId = null;
let liveExpires = null;
let liveRequestPending = false;
function clearLiveBanner() {
  liveBanner.hidden = true;
  liveMessage.textContent = '';
  liveId = null;
  liveExpires = null;
}
async function refreshLiveAnnouncement() {
  if (liveRequestPending) return;
  liveRequestPending = true;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 4000);
  try {
    const response = await fetch('/tv/announcement', {cache: 'no-store', signal: controller.signal});
    if (!response.ok) throw new Error('Announcement unavailable');
    const payload = await response.json();
    if (!Object.prototype.hasOwnProperty.call(payload, 'announcement')) throw new Error('Invalid announcement');
    const item = payload.announcement;
    if (!item) { clearLiveBanner(); return; }
    if (typeof item.message !== 'string' || item.message.length > 300 ||
        (item.remaining_seconds !== null && (typeof item.remaining_seconds !== 'number' || !Number.isFinite(item.remaining_seconds)))) {
      throw new Error('Invalid announcement');
    }
    if (item.id !== liveId || liveBanner.hidden) {
      liveMessage.textContent = item.message;
      liveId = item.id;
      liveBanner.hidden = false;
    }
    liveExpires = item.remaining_seconds === null ? null : performance.now() + item.remaining_seconds * 1000;
  } catch {
    document.querySelector('#refresh-status').textContent = 'Live connection interrupted · retrying';
  } finally {
    clearTimeout(timeout);
    liveRequestPending = false;
  }
}
refreshLiveAnnouncement();
setInterval(refreshLiveAnnouncement, 5000);
setInterval(() => {
  if (liveExpires !== null && performance.now() >= liveExpires) clearLiveBanner();
}, 1000);
