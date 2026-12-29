// Spirit-Filled Proclamation — public JS
(function () {
  'use strict';

  // Register service worker
  if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
      navigator.serviceWorker.register('/service-worker.js').catch(() => {});
    });
  }

  // Scroll-reveal: fade-and-rise any element with [data-reveal] when in view
  function initRevealObserver() {
    window.revealReady = true;   // base.html un-hides the fade-ins if this never runs
    const els = document.querySelectorAll('[data-reveal]');
    if (!els.length) return;
    if (!('IntersectionObserver' in window)) {
      els.forEach(el => el.classList.add('is-visible'));
      return;
    }
    // Pre-set --delay from data attribute
    els.forEach(el => {
      const d = el.getAttribute('data-delay');
      if (d) el.style.setProperty('--delay', d);
    });
    const io = new IntersectionObserver((entries) => {
      entries.forEach(e => {
        if (e.isIntersecting) {
          e.target.classList.add('is-visible');
          io.unobserve(e.target);
        }
      });
    }, { threshold: 0.12, rootMargin: '0px 0px -8% 0px' });
    els.forEach(el => io.observe(el));
  }
  if (document.readyState !== 'loading') initRevealObserver();
  else document.addEventListener('DOMContentLoaded', initRevealObserver);

  // Scroll-linked motion on the home page. One requestAnimationFrame update per
  // scroll frame drives everything; only translate and opacity change, and the
  // page scrolls natively. With reduced motion none of it runs.
  //  - daylight: the dawn sky fades to the page's ivory as the hero leaves
  //  - three speeds: sky + glow slow, text normal, crowd faster
  //  - pin: the readings section holds for one screen while its lines come in
  function initScrollMotion() {
    const hero = document.querySelector('.hero-x');
    if (!hero || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const day = hero.querySelector('.hero-x__day');
    const slow = hero.querySelectorAll('.hero-x__sky, .hero-x__glow');
    const fast = hero.querySelector('.hero-x__people img');
    const pin = document.querySelector('.pin');
    const sec = pin && pin.firstElementChild;
    // The readings card's lines, in every version of the card (Tamil, server-side,
    // or filled in later by universalis.js inside [data-universalis]).
    const steps = sec ? [...sec.lastElementChild.querySelectorAll(
      'article > :not(header, script, [data-universalis]), [data-universalis] > *')] : [];
    let queued = false, pinStart = 0, pinLength = 1;
    // Own compositor layers for the moving parts: no repaint per scroll frame
    [...slow, fast].forEach(el => { if (el) el.style.willChange = 'translate'; });
    day.style.willChange = 'opacity';

    function layout() {   // pin only when the whole section fits under the header
      if (!pin) return;
      pin.classList.add('is-pinned');
      const top = parseFloat(getComputedStyle(sec).top);
      if (sec.offsetHeight + top > innerHeight) return pin.classList.remove('is-pinned');
      const mt = parseFloat(getComputedStyle(sec).marginTop);
      pinStart = top - mt;                                  // the pin's top when holding starts
      pinLength = pin.offsetHeight - sec.offsetHeight - mt; // the extra screen (::after)
    }

    function update() {
      queued = false;
      const H = hero.offsetHeight, s = Math.min(scrollY, H);
      const q = pin && pin.classList.contains('is-pinned')
        ? Math.min(Math.max((pinStart - pin.getBoundingClientRect().top) / pinLength, 0), 1) : 1;
      const p = Math.min(s / (H * 0.8), 1);
      day.style.opacity = p * p * (3 - 2 * p);            // smoothstep: no hard start or stop
      slow.forEach(el => { el.style.translate = `0 ${s * 0.4}px`; });
      if (fast) fast.style.translate = `0 ${s * -0.12}px`;
      const shown = steps.filter(el => el.offsetParent);  // skip hidden placeholders
      shown.forEach((el, i) => {                          // all in by 70% of the pin, then hold
        const t = Math.min(Math.max(q / 0.7 * shown.length - i, 0), 1);
        el.style.opacity = t;
        el.style.translate = `0 ${(1 - t) * 16}px`;
      });
    }

    const queue = () => { if (!queued) { queued = true; requestAnimationFrame(update); } };
    addEventListener('scroll', queue, { passive: true });
    addEventListener('resize', () => { layout(); queue(); });
    layout();
    update();
  }
  if (document.readyState !== 'loading') initScrollMotion();
  else document.addEventListener('DOMContentLoaded', initScrollMotion);

  // Arrows in links and buttons get their own span, so CSS can move them 2px
  // on hover. Runtime, because many arrows sit inside translated strings.
  function wrapArrows() {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, {
      acceptNode: n => /[→←]/.test(n.data) && n.parentElement.closest('a, button') &&
        !n.parentElement.classList.contains('arrow') ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP,
    });
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    nodes.forEach(n => {
      const frag = document.createDocumentFragment();
      n.data.split(/([→←])/).forEach(part => {
        if (part !== '→' && part !== '←') { if (part) frag.append(part); return; }
        const s = frag.appendChild(document.createElement('span'));
        s.className = part === '→' ? 'arrow' : 'arrow arrow--back';
        s.textContent = part;
      });
      n.replaceWith(frag);
    });
  }
  if (document.readyState !== 'loading') wrapArrows();
  else document.addEventListener('DOMContentLoaded', wrapArrows);

  // iOS shows :active (the press) only once a touch listener exists
  document.addEventListener('touchstart', () => {}, { passive: true });

  // Forms that post to the server: the submit button shows it is working until
  // the next page loads; that page shows the result, as before.
  document.addEventListener('submit', e => {
    const form = e.target, btn = e.submitter || form.querySelector('[type="submit"]');
    if (e.defaultPrevented || !btn || form.method !== 'post') return;
    // Already sending: a second Enter or tap must not post it twice
    if (form.querySelector('[data-state="loading"]')) return e.preventDefault();
    btn.dataset.state = 'loading';
    btn.setAttribute('aria-busy', 'true');
  });
  // Back button: the browser may restore the page with the button still busy
  addEventListener('pageshow', e => {
    if (!e.persisted) return;
    document.querySelectorAll('[data-state="loading"]').forEach(b => { delete b.dataset.state; b.removeAttribute('aria-busy'); });
  });

  function urlBase64ToUint8Array(base64) {
    const padding = '='.repeat((4 - base64.length % 4) % 4);
    const b64 = (base64 + padding).replace(/-/g, '+').replace(/_/g, '/');
    const raw = atob(b64);
    return Uint8Array.from([...raw].map(c => c.charCodeAt(0)));
  }

  // Live banner Alpine component
  window.liveBanner = function () {
    return {
      visible: false, url: '#', title: '',
      async poll() {
        try {
          const r = await fetch('/api/live-status');
          const d = await r.json();
          if (d.is_live && d.video_id) {
            this.visible = true;
            this.url = 'https://www.youtube.com/watch?v=' + d.video_id;
            this.title = d.title || 'Live now';
          } else {
            this.visible = false;
          }
        } catch (e) {}
        setTimeout(() => this.poll(), 60_000);
      }
    };
  };

  // Push prompt Alpine component
  window.pushPrompt = function () {
    return {
      visible: false,
      state: 'idle',   // idle | loading | success | error, shown in the button
      maybeShow() {
        if (!('Notification' in window) || !('serviceWorker' in navigator)) return;
        if (Notification.permission !== 'default') return;
        if (localStorage.getItem('sfp-push-dismissed')) return;
        this.visible = true;
      },
      dismiss() {
        this.visible = false;
        localStorage.setItem('sfp-push-dismissed', '1');
      },
      async subscribe() {
        if (this.state === 'loading') return;
        if (!window.SFP || !window.SFP.vapidPublicKey) { this.dismiss(); return; }
        this.state = 'loading';
        try {
          const reg = await navigator.serviceWorker.ready;
          const sub = await reg.pushManager.subscribe({
            userVisibleOnly: true,
            applicationServerKey: urlBase64ToUint8Array(window.SFP.vapidPublicKey)
          });
          const r = await fetch('/api/push/subscribe', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ subscription: sub.toJSON(), lang: window.SFP.lang })
          });
          if (!r.ok) throw new Error('HTTP ' + r.status);
          this.state = 'success';
          setTimeout(() => this.dismiss(), 1200);
        } catch (e) {
          console.warn('Push subscribe failed', e);
          // The visitor said no in the browser's own dialog: close, as before
          if (Notification.permission === 'denied') { this.state = 'idle'; this.dismiss(); return; }
          this.state = 'error';                      // stays open so they can try again
          setTimeout(() => { this.state = 'idle'; }, 2500);
        }
      }
    };
  };
})();
