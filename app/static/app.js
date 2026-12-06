// After Argument's little bit of script: play one stretch of a recording, and help the labeling form.
const clock = (s) => { s = Math.max(0, s); return Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0'); };

// The play buttons: one shared player that stops at the end of the stretch.
const shared = new Audio();
let stopAt = null;
shared.addEventListener('timeupdate', () => { if (stopAt !== null && shared.currentTime >= stopAt) { shared.pause(); stopAt = null; } });
shared.addEventListener('pause', () => document.querySelectorAll('button.play.playing').forEach((x) => x.classList.remove('playing')));
document.addEventListener('click', (e) => {
  const b = e.target.closest('button.play');
  if (!b) return;
  const src = new URL(b.dataset.src, location.href).href;
  if (shared.src === src && !shared.paused && b.classList.contains('playing')) { shared.pause(); return; }
  document.querySelectorAll('button.play.playing').forEach((x) => x.classList.remove('playing'));
  if (shared.src !== src) shared.src = src;
  shared.currentTime = parseFloat(b.dataset.start);
  stopAt = parseFloat(b.dataset.end);
  b.classList.add('playing');
  shared.play().catch(() => b.classList.remove('playing'));   // a file that will not play leaves no button marked playing
});

// The labeling player: playback stays inside the part, the slider shows where you are in it.
let lastAudio = null;                          // a page with two players: Space works the one last played, and one plays at a time
document.querySelectorAll('.player').forEach((p) => {
  const a = p.querySelector('audio'), toggle = p.querySelector('.player-toggle'), seek = p.querySelector('.player-seek'), now = p.querySelector('.player-now');
  const start = parseFloat(p.dataset.start), end = parseFloat(p.dataset.end);
  const skips = p.parentElement.querySelectorAll('[data-skip]');
  const bars = [...p.querySelectorAll('.wave rect')];
  let heard = start;                           // the furthest point played: a slice shows its shape only once it has been heard
  const paint = () => {
    const t = Math.min(Math.max(a.currentTime, start), end);
    if (!a.paused) heard = Math.max(heard, t);
    skips.forEach((b) => { b.disabled = t <= start + 0.05; });   // nothing to go back to at the start of the part
    seek.value = t;
    seek.style.setProperty('--p', ((t - start) / (end - start) * 100).toFixed(2) + '%');
    const f = (t - start) / (end - start), h = (heard - start) / (end - start);
    const full = p.dataset.wave === 'full';         // the review queue draws the whole shape; the label pages wait until it is heard
    bars.forEach((r, i) => { const x = (i + 0.5) / bars.length; r.classList.toggle('heard', full || x <= h); r.classList.toggle('past', x <= f); });
    now.textContent = clock(t - start);
  };
  a.addEventListener('loadedmetadata', () => { if (a.currentTime < start || a.currentTime > end) a.currentTime = start; paint(); });
  a.addEventListener('timeupdate', () => { if (a.currentTime >= end) { a.pause(); a.currentTime = end; } paint(); });
  a.addEventListener('play', () => { if (a.currentTime >= end - 0.1) a.currentTime = start; p.classList.add('is-playing');
    lastAudio = a; document.querySelectorAll('.player audio').forEach((o) => { if (o !== a) o.pause(); }); toggle.setAttribute('aria-label', 'Pause'); });
  a.addEventListener('pause', () => { p.classList.remove('is-playing'); toggle.setAttribute('aria-label', 'Play this part'); });
  toggle.addEventListener('click', () => (a.paused ? a.play() : a.pause()));
  seek.addEventListener('input', () => { a.currentTime = parseFloat(seek.value); paint(); });
  skips.forEach((b) => b.addEventListener('click', () => {
    a.currentTime = b.dataset.skip === 'restart' ? start : Math.max(start, a.currentTime + parseFloat(b.dataset.skip));
    paint();
  }));
  // Space plays and pauses, unless you are typing a note
  document.addEventListener('keydown', (e) => {
    if (e.code !== 'Space' || e.target.closest('textarea, select, input:not([type="radio"]), input[type="radio"]:not(:checked), button, a')) return;
    if ((lastAudio || document.querySelector('.player audio')) !== a) return;
    e.preventDefault();
    a.paused ? a.play() : a.pause();
  });
  paint();
});

// The questions as a stack: the one to answer now is open, answered ones fold to a line with the answer, the ones still to
// come stay readable below so one listen covers them. Without script every question is simply shown.
document.querySelectorAll('form.label-form').forEach((form) => {
  const cards = [...form.querySelectorAll('.q')];
  if (!cards.length) return;
  form.classList.add('stack');
  const picked = (c) => { const i = c.querySelector('input[type="radio"]:checked'); return i && i.nextElementSibling.textContent; };
  cards.forEach((c) => {
    const s = document.createElement('button');
    s.type = 'button'; s.className = 'q-picked';
    s.addEventListener('click', () => open(c));
    c.append(s);
  });
  const decide = form.querySelector('.decide');
  const paint = (current) => {
    cards.forEach((c) => {
      const p = picked(c);
      c.classList.toggle('is-done', !!p && c !== current);
      c.classList.toggle('is-current', c === current);
      c.classList.toggle('is-next', !p && c !== current);
      const s = c.querySelector('.q-picked');
      s.textContent = p || ''; s.setAttribute('aria-label', 'Change this answer: ' + (p || ''));
    });
    if (decide) decide.classList.toggle('is-current', !current);
  };
  const open = (c) => { paint(c); (c.querySelector('input[type="radio"]:checked') || c.querySelector('input[type="radio"]')).focus({ preventScroll: true }); c.scrollIntoView({ block: 'nearest', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }); };
  const next = (after) => cards.slice(cards.indexOf(after) + 1).concat(cards).find((c) => !picked(c));
  form.addEventListener('change', (e) => {
    const c = e.target.closest('.q');
    if (!c) return;
    const n = next(c);
    if (n) open(n); else { paint(null); if (decide) decide.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); }
  });
  form.addEventListener('invalid', (e) => {          // saving with one open: unfold the first unanswered question
    const c = e.target.closest('.q');
    if (c && !form.dataset.unfolded) { form.dataset.unfolded = '1'; paint(c); setTimeout(() => delete form.dataset.unfolded, 300); }
  }, true);
  paint(cards.find((c) => !picked(c)) || null);
});

// Saving with a question unanswered: mark the questions still open and bring the first one into view.
document.querySelectorAll('form.label-form').forEach((form) => {
  const error = form.querySelector('.form-error');
  form.addEventListener('invalid', (e) => {
    const q = e.target.closest('.q, .decide');
    if (q) q.classList.add('missing');
    if (error) error.hidden = false;
    if (!form.dataset.scrolled) {
      form.dataset.scrolled = '1';
      (q || e.target).scrollIntoView({ block: 'center' });
      setTimeout(() => delete form.dataset.scrolled, 300);
    }
  }, true);
  form.addEventListener('change', (e) => {
    const q = e.target.closest('.missing');
    if (q) q.classList.remove('missing');
    if (error && !form.querySelector('.missing')) error.hidden = true;
  });
});

// A plain confirm before finishing, when every scored answer is saved.
document.querySelectorAll('form[data-confirm]').forEach((f) => f.addEventListener('submit', (e) => { if (!confirm(f.dataset.confirm)) e.preventDefault(); }));

// Upload and ask: after the press the button says the recording is being worked on, so nobody presses twice while a long file converts.
document.querySelectorAll('form.ask-form').forEach((f) => {
  const b = f.querySelector('button[type=submit]'), wait = f.querySelector('.ask-wait'), status = f.querySelector('.ask-status'), label = b.textContent;
  const busy = (on) => { b.disabled = on; b.textContent = on ? 'Working…' : label; wait.hidden = !on; status.hidden = on; };   // the wait line takes the status line's place, so nothing moves
  f.addEventListener('submit', () => setTimeout(() => busy(true), 0));
  window.addEventListener('pageshow', () => busy(false));
  f.addEventListener('change', () => busy(false));   // a visitor who stopped the upload and picks a file again gets the button back
});

// Scored-exchange dots that would touch are stacked in rows, so each one can be pressed.
document.querySelectorAll('.lane-dots').forEach((track) => {
  const dots = [...track.querySelectorAll('.lane-dot')].sort((a, b) => parseFloat(a.style.left) - parseFloat(b.style.left));
  const stack = () => {
    const w = track.clientWidth, ends = [];
    dots.forEach((d) => {
      const x = parseFloat(d.style.left) / 100 * w;
      let lv = ends.findIndex((e) => x - e >= 16);
      if (lv < 0) lv = ends.length;
      ends[lv] = x;
      d.style.top = (2 + lv * 15) + 'px';
    });
    track.style.height = (3 + Math.max(1, ends.length) * 15) + 'px';
  };
  stack();
  addEventListener('resize', stack);
});

// The exchange heard first: the justice's line is lit while the justice speaks, then counsel's (switch time from the cut).
document.querySelectorAll('.ex-lines[data-switch]').forEach((q) => {
  const a = q.closest('.ex-main') && q.closest('.ex-main').querySelector('audio');
  const [j, c] = q.querySelectorAll('p');
  if (!a || !c) return;
  const at = Number(q.dataset.switch);
  const lit = () => { const on = a.currentTime > 0; j.classList.toggle('is-lit', on && a.currentTime < at); c.classList.toggle('is-lit', on && a.currentTime >= at); };
  ['timeupdate', 'play', 'pause', 'seeked'].forEach((e) => a.addEventListener(e, lit));
});

// Switching the "judged by" view loads the page again: put the reader back where they were, not at the top.
const KEPT = 'aa-keep-scroll';
try {
  const kept = JSON.parse(sessionStorage.getItem(KEPT) || 'null');
  sessionStorage.removeItem(KEPT);
  if (kept && kept.path === location.pathname) window.scrollTo({ top: kept.y, behavior: 'instant' });
} catch (e) { /* no session storage: the page opens at the top */ }
document.addEventListener('click', (e) => {
  if (!e.target.closest('.method-switch a')) return;
  try { sessionStorage.setItem(KEPT, JSON.stringify({ path: location.pathname, y: window.scrollY })); } catch (err) { /* same */ }
});
