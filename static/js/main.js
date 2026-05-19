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

  // Subtle parallax on hero (clouds drift slightly with scroll)
  function initHeroParallax() {
    const hero = document.querySelector('.hero-v3, .hero-v2');
    if (!hero) return;
    const clouds = hero.querySelectorAll('.cloud');
    if (!clouds.length) return;
    let raf = null;
    function update() {
      const y = window.scrollY;
      clouds.forEach((c, i) => {
        c.style.marginTop = `${y * (0.04 + i * 0.02)}px`;
      });
      raf = null;
    }
    window.addEventListener('scroll', () => {
      if (!raf) raf = requestAnimationFrame(update);
    }, { passive: true });
  }
  if (document.readyState !== 'loading') initHeroParallax();
  else document.addEventListener('DOMContentLoaded', initHeroParallax);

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
        try {
          if (!window.SFP || !window.SFP.vapidPublicKey) {
            this.dismiss(); return;
          }
          const reg = await navigator.serviceWorker.ready;
          const sub = await reg.pushManager.subscribe({
            userVisibleOnly: true,
            applicationServerKey: urlBase64ToUint8Array(window.SFP.vapidPublicKey)
          });
          await fetch('/api/push/subscribe', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ subscription: sub.toJSON(), lang: window.SFP.lang })
          });
        } catch (e) { console.warn('Push subscribe failed', e); }
        this.dismiss();
      }
    };
  };
})();
