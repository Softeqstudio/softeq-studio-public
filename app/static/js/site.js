/* SofTeq Studio public site: mobile menu, gallery lightbox, form safety. */
(function () {
  'use strict';

  // Mobile navigation
  var toggle = document.querySelector('[data-nav-toggle]');
  var nav = document.getElementById('site-nav');
  if (toggle && nav) {
    toggle.addEventListener('click', function () {
      var open = nav.classList.toggle('open');
      toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
  }

  // Lightbox for project galleries
  var links = Array.prototype.slice.call(document.querySelectorAll('a[data-lightbox]'));
  if (links.length) {
    var box = document.createElement('div');
    box.className = 'lightbox';
    box.setAttribute('role', 'dialog');
    box.setAttribute('aria-modal', 'true');
    box.setAttribute('aria-label', 'Image viewer');
    var img = document.createElement('img');
    var caption = document.createElement('div');
    caption.className = 'lightbox-caption';
    function mk(cls, label, text) {
      var b = document.createElement('button');
      b.type = 'button';
      b.className = cls;
      b.setAttribute('aria-label', label);
      b.textContent = text;
      return b;
    }
    var closeBtn = mk('lb-close', 'Close', '×');
    var prevBtn = mk('lb-prev', 'Previous image', '‹');
    var nextBtn = mk('lb-next', 'Next image', '›');
    [closeBtn, prevBtn, nextBtn, img, caption].forEach(function (el) { box.appendChild(el); });
    document.body.appendChild(box);

    var index = 0;
    var lastFocus = null;
    function show(i) {
      index = (i + links.length) % links.length;
      var a = links[index];
      img.src = a.getAttribute('href');
      img.alt = (a.querySelector('img') || {}).alt || '';
      caption.textContent = a.getAttribute('data-caption') || '';
    }
    function open(i) {
      lastFocus = document.activeElement;
      show(i);
      box.classList.add('open');
      document.body.style.overflow = 'hidden';
      closeBtn.focus();
    }
    function close() {
      box.classList.remove('open');
      document.body.style.overflow = '';
      img.removeAttribute('src');
      if (lastFocus && lastFocus.focus) lastFocus.focus();
    }
    links.forEach(function (a, i) {
      a.addEventListener('click', function (e) { e.preventDefault(); open(i); });
    });
    closeBtn.addEventListener('click', close);
    prevBtn.addEventListener('click', function () { show(index - 1); });
    nextBtn.addEventListener('click', function () { show(index + 1); });
    box.addEventListener('click', function (e) { if (e.target === box) close(); });
    document.addEventListener('keydown', function (e) {
      if (!box.classList.contains('open')) return;
      if (e.key === 'Escape') close();
      else if (e.key === 'ArrowLeft') show(index - 1);
      else if (e.key === 'ArrowRight') show(index + 1);
    });
  }

  // Prevent double submission of the inquiry form
  var form = document.querySelector('form.form');
  if (form) {
    form.addEventListener('submit', function () {
      var btn = form.querySelector('button[type="submit"]');
      if (btn) {
        btn.disabled = true;
        btn.textContent = 'Sending…';
      }
    });
  }

  // Analytics consent. External scripts load only after an explicit accept,
  // and each platform is loaded at most once.
  var configEl = document.getElementById('analytics-config');
  var consentEl = document.getElementById('consent');
  var CONSENT_KEY = 'softeq_consent';
  var loaded = { ga4: false, pixel: false };

  function loadScript(src) {
    if (document.querySelector('script[src="' + src + '"]')) return;
    var s = document.createElement('script');
    s.async = true;
    s.src = src;
    document.head.appendChild(s);
  }

  function enableAnalytics() {
    if (!configEl || window.__softeqAnalytics) return;
    window.__softeqAnalytics = true;
    var ga4 = configEl.getAttribute('data-ga4') || '';
    var pixel = configEl.getAttribute('data-pixel') || '';
    var lead = configEl.getAttribute('data-lead') === '1';
    if (ga4 && /^G-[A-Z0-9]{6,12}$/.test(ga4) && !loaded.ga4) {
      loaded.ga4 = true;
      window.dataLayer = window.dataLayer || [];
      window.gtag = function () { window.dataLayer.push(arguments); };
      window.gtag('js', new Date());
      window.gtag('config', ga4);
      loadScript('https://www.googletagmanager.com/gtag/js?id=' + encodeURIComponent(ga4));
      if (lead && !sessionStorage.getItem('softeq_lead')) {
        window.gtag('event', 'generate_lead');
        sessionStorage.setItem('softeq_lead', '1');
      }
    }
    if (pixel && /^\d{5,20}$/.test(pixel) && !loaded.pixel) {
      loaded.pixel = true;
      !function (f, b, e, v, n, t, s) {
        if (f.fbq) return; n = f.fbq = function () {
          n.callMethod ? n.callMethod.apply(n, arguments) : n.queue.push(arguments);
        };
        if (!f._fbq) f._fbq = n; n.push = n; n.loaded = true; n.version = '2.0'; n.queue = [];
        t = b.createElement(e); t.async = true; t.src = v; s = b.getElementsByTagName(e)[0];
        s.parentNode.insertBefore(t, s);
      }(window, document, 'script', 'https://connect.facebook.net/en_US/fbevents.js');
      window.fbq('init', pixel);
      window.fbq('track', 'PageView');
      if (lead && !sessionStorage.getItem('softeq_pixel_lead')) {
        window.fbq('track', 'Lead');
        sessionStorage.setItem('softeq_pixel_lead', '1');
      }
    }
  }

  function setConsent(value) {
    try { localStorage.setItem(CONSENT_KEY, value); } catch (e) { /* private mode */ }
    if (consentEl) consentEl.hidden = true;
    if (value === 'accepted') enableAnalytics();
  }

  if (consentEl) {
    var choice = '';
    try { choice = localStorage.getItem(CONSENT_KEY) || ''; } catch (e) { choice = ''; }
    if (choice === 'accepted') enableAnalytics();
    else if (choice !== 'declined') consentEl.hidden = false;
    consentEl.addEventListener('click', function (e) {
      var value = e.target.getAttribute('data-consent');
      if (value) setConsent(value);
    });
  }
})();
