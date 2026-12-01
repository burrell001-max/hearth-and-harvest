/* ============================================================
   SITE LANGUAGE LAYER (10 languages)
   Ported from the YesNoWheel i18n architecture:
     - English markup in every page is the source, never translated in storage.
     - i18n/pages/<page>.<lang>.json  one pack per page and language
       (translated header/main/footer/info regions + page metadata).
     - i18n-chrome.js                 shared UI labels for [data-i18n].
   A pack is fetched only for the page and language actually selected, and
   nothing is fetched for English. ?lang= and a saved choice keep the language
   across reloads and internal links. Arabic switches the page to dir="rtl".
   Load this BEFORE app.js so app.js reads the saved language.
   ============================================================ */
(function () {
  'use strict';

  var KEY = 'hh_lang';
  var VERSION = '20261203';
  var RTL = 'ar';
  var REGIONS = ['header', 'main', 'footer', '.info-block'];

  var LANGS = [
    { code: 'en', name: 'English' },
    { code: 'es', name: 'Español' },
    { code: 'fr', name: 'Français' },
    { code: 'de', name: 'Deutsch' },
    { code: 'pt', name: 'Português' },
    { code: 'it', name: 'Italiano' },
    { code: 'nl', name: 'Nederlands' },
    { code: 'ja', name: '日本語' },
    { code: 'ko', name: '한국어' },
    { code: 'ar', name: 'العربية' }
  ];

  /* i18n-languages.js lists the languages that have a complete pack set. The
     switcher and the hreflang tags only offer those, so a half-translated
     language is never advertised. */
  if (window.I18N_AVAILABLE && window.I18N_AVAILABLE.length) {
    var ready = window.I18N_AVAILABLE;
    LANGS = LANGS.filter(function (item) { return ready.indexOf(item.code) >= 0; });
  }
  if (!LANGS.length) LANGS = [{ code: 'en', name: 'English' }];

  function has(code) {
    for (var i = 0; i < LANGS.length; i++) if (LANGS[i].code === code) return true;
    return false;
  }
  function isRtl(code) { return code === RTL; }

  function pick() {
    var q = null;
    try { q = new URLSearchParams(location.search).get('lang'); } catch (e) { /* old browser */ }
    if (q && has(q)) return q;
    try {
      var stored = localStorage.getItem(KEY);
      if (stored && has(stored)) return stored;
    } catch (e) { /* private mode */ }
    return 'en';
  }

  var lang = pick();
  var herePath = location.pathname.replace(/\/+$/, '');
  var fileName = herePath.split('/').pop() || '';
  var dirPart = herePath.slice(0, herePath.length - fileName.length).replace(/^\/+|\/+$/g, '');
  var dirs = dirPart ? dirPart.split('/') : [];
  var pageName = fileName.replace(/\.html$/, '') || 'index';
  var slug = dirs.concat([pageName]).join('-') || 'index';
  var packBase = '';
  for (var d = 0; d < dirs.length; d++) packBase += '../';
  var select = null;
  var packs = {};
  var ticket = 0;
  var captured = [];
  var metaEN = null;
  var canonicalEN = '';

  function metaContent(selector) {
    var el = document.querySelector(selector);
    return el ? el.getAttribute('content') || '' : '';
  }
  function setMeta(selector, value) {
    var el = document.querySelector(selector);
    if (el && value != null) el.setAttribute('content', value);
  }

  function snapshot() {
    select = document.getElementById('langSelect') || select;
    metaEN = {
      title: document.title,
      description: metaContent('meta[name="description"]'),
      ogTitle: metaContent('meta[property="og:title"]'),
      ogDescription: metaContent('meta[property="og:description"]'),
      twitterTitle: metaContent('meta[name="twitter:title"]'),
      twitterDescription: metaContent('meta[name="twitter:description"]')
    };
    var canonical = document.querySelector('link[rel="canonical"]');
    canonicalEN = canonical ? canonical.getAttribute('href') || '' : '';
    /* Capture the actual elements, in document order. The tool pages add more
       .info-block sections from app.js after this runs, so a selector lookup
       later would hit the wrong node. */
    captured = [];
    function add(selector, el) {
      captured.push({ sel: selector, el: el, html: el.innerHTML, touched: false });
    }
    var header = document.querySelector('header');
    if (header) add('header', header);
    var main = document.querySelector('main');
    if (main) add('main', main);
    var infos = document.querySelectorAll('.info-block');
    for (var i = 0; i < infos.length; i++) add('.info-block', infos[i]);
    var footer = document.querySelector('footer');
    if (footer) add('footer', footer);
  }

  function setDoc() {
    var root = document.documentElement;
    root.lang = lang;
    root.dir = isRtl(lang) ? 'rtl' : 'ltr';
  }

  function langUrl(code) {
    try {
      var base = new URL(canonicalEN || location.href);
      base.hash = '';
      var params = new URLSearchParams(base.search);
      params.delete('lang');
      if (code !== 'en') params.set('lang', code);
      var q = params.toString();
      return base.origin + base.pathname + (q ? '?' + q : '');
    } catch (e) { return null; }
  }

  function syncUrl() {
    var url = '';
    try {
      var here = new URL(location.href);
      here.hash = '';
      var params = new URLSearchParams(here.search);
      params.delete('lang');
      if (lang !== 'en') params.set('lang', lang);
      var q = params.toString();
      url = here.origin + here.pathname + (q ? '?' + q : '');
    } catch (e) { return; }
    try { history.replaceState(null, '', url + location.hash); } catch (e) { /* file:// */ }
  }

  function applyAlt() {
    var url = langUrl(lang);
    if (url) {
      var canonical = document.querySelector('link[rel="canonical"]');
      if (!canonical && document.head) {
        canonical = document.createElement('link');
        canonical.rel = 'canonical';
        document.head.appendChild(canonical);
      }
      if (canonical) canonical.setAttribute('href', url);
      setMeta('meta[property="og:url"]', url);
    }
    var head = document.head;
    if (!head) return;
    var old = document.querySelectorAll('link[rel="alternate"][hreflang]');
    for (var i = old.length - 1; i >= 0; i--) old[i].parentNode.removeChild(old[i]);
    function add(code, href) {
      if (!href) return;
      var link = document.createElement('link');
      link.rel = 'alternate';
      link.hreflang = code;
      link.href = href;
      head.appendChild(link);
    }
    for (var j = 0; j < LANGS.length; j++) add(LANGS[j].code, langUrl(LANGS[j].code));
    add('x-default', langUrl('en'));
  }

  function applyJsonLd(ld) {
    var nodes = document.querySelectorAll('script[type="application/ld+json"]');
    function walk(node) {
      if (node && typeof node === 'object') {
        if (Object.prototype.toString.call(node) === '[object Array]') {
          for (var i = 0; i < node.length; i++) node[i] = walk(node[i]);
          return node;
        }
        for (var key in node) {
          if (!Object.prototype.hasOwnProperty.call(node, key)) continue;
          if (key === 'inLanguage') node[key] = lang;
          else node[key] = walk(node[key]);
        }
        return node;
      }
      if (typeof node === 'string' && ld && ld[node]) return ld[node];
      return node;
    }
    for (var i = 0; i < nodes.length; i++) {
      var data;
      try { data = JSON.parse(nodes[i].textContent); } catch (e) { continue; }
      var next = walk(data);
      try { nodes[i].textContent = JSON.stringify(next); } catch (e) { /* keep original */ }
    }
  }

  function applyMeta(meta) {
    var m = meta || {};
    var src = metaEN || {};
    document.title = m.title || src.title || document.title;
    setMeta('meta[name="description"]', m.description || src.description);
    setMeta('meta[property="og:title"]', m.ogTitle || src.ogTitle);
    setMeta('meta[property="og:description"]', m.ogDescription || src.ogDescription);
    setMeta('meta[name="twitter:title"]', m.twitterTitle || src.twitterTitle);
    setMeta('meta[name="twitter:description"]', m.twitterDescription || src.twitterDescription);
  }

  function applyChrome() {
    var chrome = (window.I18NC && window.I18NC.chrome && window.I18NC.chrome[lang]) || null;
    if (!chrome) return;
    var nodes = document.querySelectorAll('[data-i18n]');
    for (var i = 0; i < nodes.length; i++) {
      var value = chrome[nodes[i].getAttribute('data-i18n')];
      if (value != null && nodes[i].textContent !== value) nodes[i].textContent = value;
    }
  }

  function replace(selector, html) {
    if (typeof html !== 'string') return;
    for (var i = 0; i < captured.length; i++) {
      var item = captured[i];
      if (item.sel !== selector) continue;
      item.el.innerHTML = html;
      if (selector === 'header' && select && !document.contains(select)) {
        item.el.appendChild(select);
      }
      item.touched = true;
      return;
    }
  }

  function restore() {
    for (var i = 0; i < captured.length; i++) {
      var item = captured[i];
      if (!item.touched) continue;
      item.el.innerHTML = item.html;
      if (item.sel === 'header' && select && !document.contains(select)) {
        item.el.appendChild(select);
      }
      item.touched = false;
    }
  }

  function apply() {
    setDoc();
    var pack = lang === 'en' ? null : packs[lang];
    if (!pack) {
      restore();
      applyMeta(null);
    } else {
      var sections = pack.sections || [];
      for (var i = 0; i < sections.length; i++) replace(sections[i].sel, sections[i].html);
      applyMeta(pack.meta);
    }
    applyChrome();
    ensureSelect();
    applyAlt();
    applyJsonLd(pack && pack.ld);
    decorateLinks();
    try { localStorage.setItem(KEY, lang); } catch (e) { /* private mode */ }
  }

  function internalHref(href) {
    if (!href || href.charAt(0) === '#' || /^(mailto:|tel:|javascript:)/i.test(href)) return null;
    var url;
    try { url = new URL(href, location.href); } catch (e) { return null; }
    if (url.origin !== location.origin) return null;
    if (!/\.html$/.test(url.pathname) && !/\/$/.test(url.pathname)) return null;
    return url;
  }

  function withLang(href) {
    if (!internalHref(href)) return href;
    var hashAt = href.indexOf('#');
    var hash = hashAt >= 0 ? href.slice(hashAt) : '';
    var base = hashAt >= 0 ? href.slice(0, hashAt) : href;
    var queryAt = base.indexOf('?');
    var path = queryAt >= 0 ? base.slice(0, queryAt) : base;
    var query = queryAt >= 0 ? base.slice(queryAt + 1) : '';
    var params = new URLSearchParams(query);
    params.delete('lang');
    if (lang !== 'en') params.set('lang', lang);
    var next = params.toString();
    return path + (next ? '?' + next : '') + hash;
  }

  /* Keep the chosen language on every internal page link, including the ones
     app.js rebuilds after this script runs. */
  function decorateLinks() {
    var links = document.querySelectorAll('a[href]');
    for (var i = 0; i < links.length; i++) {
      var raw = links[i].getAttribute('href');
      if (!internalHref(raw)) continue;
      var next = withLang(raw);
      if (next !== raw) links[i].setAttribute('href', next);
    }
  }

  document.addEventListener('click', function (event) {
    var node = event.target;
    while (node && node.nodeType === 1 && node.tagName !== 'A') node = node.parentNode;
    if (!node || node.tagName !== 'A') return;
    var raw = node.getAttribute('href');
    if (!internalHref(raw)) return;
    node.setAttribute('href', withLang(raw));
  }, true);

  function addStyle() {
    if (document.getElementById('site-lang-style')) return;
    var style = document.createElement('style');
    style.id = 'site-lang-style';
    style.textContent =
      'header select#langSelect,header select.site-lang{font:inherit;font-size:.82rem;' +
      'color:var(--text-dark,#2f2a26);background:#fff;border:1px solid #e6ded3;' +
      'border-radius:8px;padding:6px 8px;cursor:pointer;max-width:11rem;}' +
      'header select#langSelect:focus-visible,header select.site-lang:focus-visible{' +
      'outline:2px solid var(--accent,#1e6fa8);outline-offset:2px;}' +
      'html[dir="rtl"] body{direction:rtl;}' +
      'html[dir="rtl"] header nav a{margin-left:0;margin-right:20px;}' +
      'html[dir="rtl"] .footer-social a{margin-left:0;margin-right:10px;}' +
      'html[dir="rtl"] th,html[dir="rtl"] td{text-align:right;}';
    document.head.appendChild(style);
  }

  function populate(el) {
    el.innerHTML = '';
    for (var i = 0; i < LANGS.length; i++) {
      var option = document.createElement('option');
      option.value = LANGS[i].code;
      option.textContent = LANGS[i].name;
      el.appendChild(option);
    }
    el.addEventListener('change', function () { choose(this.value); });
  }

  function ensureSelect() {
    if (!select) {
      select = document.getElementById('langSelect') || document.getElementById('siteLang');
      if (!select) {
        var header = document.querySelector('header');
        if (!header) return null;
        select = document.createElement('select');
        select.id = 'siteLang';
        select.className = 'site-lang';
        select.setAttribute('aria-label', 'Language');
        header.appendChild(select);
      }
      populate(select);
    }
    if (!document.contains(select)) {
      var host = document.querySelector('header .header-actions') ||
                 document.querySelector('header') || document.body;
      host.appendChild(select);
    }
    /* A translated region carries its own copy of the markup; keep the one
       element that has the change listener and drop the copies. */
    var copies = document.querySelectorAll('select#langSelect,select#siteLang,select.site-lang');
    for (var c = 0; c < copies.length; c++) {
      if (copies[c] !== select && copies[c].parentNode) {
        copies[c].parentNode.removeChild(copies[c]);
      }
    }
    var chrome = (window.I18NC && window.I18NC.chrome && window.I18NC.chrome[lang]) || null;
    select.setAttribute('aria-label', (chrome && chrome.language) || 'Language');
    select.value = lang;
    return select;
  }

  function load(code, done) {
    if (packs[code] !== undefined) { done(); return; }
    var xhr = new XMLHttpRequest();
    xhr.open('GET', packBase + 'i18n/pages/' + slug + '.' + code + '.json?v=' + VERSION, true);
    xhr.onreadystatechange = function () {
      if (xhr.readyState !== 4) return;
      var data = null;
      if (xhr.status === 200) {
        try { data = JSON.parse(xhr.responseText); } catch (e) { data = null; }
      }
      packs[code] = data;
      done();
    };
    xhr.onerror = function () { packs[code] = null; done(); };
    xhr.send();
  }

  function choose(code) {
    if (!has(code)) return;
    lang = code;
    setDoc();
    try { localStorage.setItem(KEY, code); } catch (e) { /* private mode */ }
    syncUrl();
    if (window.goatcounter && typeof window.goatcounter.count === 'function') {
      window.goatcounter.count({ path: 'language_change', title: 'Language: ' + code, event: true });
    }
    if (code === 'en') { apply(); return; }
    var mine = ++ticket;
    load(code, function () {
      if (mine !== ticket || lang !== code) return;
      apply();
    });
  }

  snapshot();
  addStyle();
  setDoc();
  ensureSelect();
  try { localStorage.setItem(KEY, lang); } catch (e) { /* private mode */ }
  syncUrl();
  if (lang !== 'en') load(lang, function () { apply(); });
  else apply();

  /* app.js rebuilds the primary nav after this script runs, so put the saved
     language on those links once the page has finished loading too. */
  function refreshSelection() { if (select) select.value = lang; }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', refreshSelection);
  } else {
    refreshSelection();
  }
  window.addEventListener('load', refreshSelection);
})();
