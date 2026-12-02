/* ============================================================
   SITE LANGUAGE LAYER (10 languages)
     - English markup in every page is the source, never translated in storage.
     - i18n/pages/<page>.<lang>.json  one pack per page and language
       (translated header/main/top sections/footer regions + page metadata).
     - i18n-chrome.js                 shared UI labels for [data-i18n].
   A pack is fetched only for the page and language actually selected, and
   nothing is fetched for English. ?lang= and a saved choice keep the language
   across reloads and internal links. Arabic switches the page to dir="rtl".
   ============================================================ */
(function () {
  'use strict';

  var KEY = 'hh_lang';
  var VERSION = '20261205';
  var RTL = 'ar';
  var BOUND = 'data-lang-bound';

  var ALL = [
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

  /* i18n-languages.js lists the languages with a complete pack set, so a
     half-translated language is never offered. */
  function offered() {
    var ready = window.I18N_AVAILABLE;
    if (ready && ready.length) {
      var kept = [];
      for (var i = 0; i < ALL.length; i++) {
        if (ready.indexOf(ALL[i].code) >= 0) kept.push(ALL[i]);
      }
      if (kept.length) return kept;
    }
    return ALL;
  }

  var LANGS = offered();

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

  /* Work out the pack name from the path. A directory URL (blog/, /) uses
     index for its page name, so blog/ resolves to the blog-index pack. */
  var rawPath = location.pathname || '/';
  var isDir = /\/$/.test(rawPath) || !/\.html?$/i.test(rawPath);
  var segments = rawPath.replace(/\/+$/, '').split('/');
  segments = segments.filter(function (part) { return !!part; });
  if (isDir || !segments.length) segments.push('index');
  var fileName = segments.pop() || 'index';
  var pageName = fileName.replace(/\.html?$/i, '') || 'index';
  var slug = segments.concat([pageName]).join('-') || 'index';
  var packBase = '';
  for (var d = 0; d < segments.length; d++) packBase += '../';

  var select = null;
  var packs = {};
  var ticket = 0;
  var captured = [];
  var metaEN = null;
  var canonicalEN = '';
  var changed = false;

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
    /* Take the switcher out before capturing, so restoring English never
       destroys the one element that carries the change handler. */
    if (select && select.parentNode) select.parentNode.removeChild(select);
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
    captured = [];
    function add(selector, el) {
      captured.push({ sel: selector, el: el, html: el.innerHTML, touched: false });
    }
    var header = document.querySelector('header');
    if (header) add('header', header);
    var main = document.querySelector('main');
    if (main) add('main', main);
    var sections = document.querySelectorAll('body > section');
    for (var i = 0; i < sections.length; i++) add('body>section', sections[i]);
    var infos = document.querySelectorAll('.info-block');
    for (var j = 0; j < infos.length; j++) add('.info-block', infos[j]);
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
    function add(code) {
      var href = langUrl(code);
      if (!href) return;
      var link = document.createElement('link');
      link.rel = 'alternate';
      link.hreflang = code;
      link.href = href;
      head.appendChild(link);
    }
    for (var j = 0; j < LANGS.length; j++) add(LANGS[j].code);
    add('x-default');
  }

  function applyJsonLd(meta) {
    var nodes = document.querySelectorAll('script[type="application/ld+json"]');
    if (!nodes.length) return;
    var map = {};
    if (meta && metaEN) {
      for (var key in metaEN) {
        if (Object.prototype.hasOwnProperty.call(metaEN, key) && metaEN[key] && meta[key]) {
          map[metaEN[key]] = meta[key];
        }
      }
    }
    function walk(node) {
      if (!node || typeof node !== 'object') return node;
      if (Object.prototype.toString.call(node) === '[object Array]') {
        for (var i = 0; i < node.length; i++) node[i] = walk(node[i]);
        return node;
      }
      for (var name in node) {
        if (!Object.prototype.hasOwnProperty.call(node, name)) continue;
        if (name === 'inLanguage') node[name] = lang;
        else node[name] = walk(node[name]);
      }
      return node;
    }
    function swap(node) {
      if (typeof node === 'string') {
        return Object.prototype.hasOwnProperty.call(map, node) ? map[node] : node;
      }
      if (!node || typeof node !== 'object') return node;
      if (Object.prototype.toString.call(node) === '[object Array]') {
        for (var i = 0; i < node.length; i++) node[i] = swap(node[i]);
        return node;
      }
      for (var name in node) {
        if (Object.prototype.hasOwnProperty.call(node, name)) node[name] = swap(node[name]);
      }
      return node;
    }
    for (var i = 0; i < nodes.length; i++) {
      var data;
      try { data = JSON.parse(nodes[i].textContent); } catch (e) { continue; }
      var next = swap(walk(data));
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

  function chromeFor(code) {
    return (window.I18NC && window.I18NC.chrome && window.I18NC.chrome[code]) || null;
  }

  function applyChrome() {
    var chrome = chromeFor(lang);
    if (!chrome) return;
    var nodes = document.querySelectorAll('[data-i18n]');
    for (var i = 0; i < nodes.length; i++) {
      var value = chrome[nodes[i].getAttribute('data-i18n')];
      if (value != null && nodes[i].textContent !== value) nodes[i].textContent = value;
    }
    var holders = document.querySelectorAll('[data-i18n-placeholder]');
    for (var j = 0; j < holders.length; j++) {
      var caption = chrome[holders[j].getAttribute('data-i18n-placeholder')];
      if (caption != null) holders[j].setAttribute('placeholder', caption);
    }
    var labels = document.querySelectorAll('[data-i18n-aria]');
    for (var k = 0; k < labels.length; k++) {
      var aria = chrome[labels[k].getAttribute('data-i18n-aria')];
      if (aria != null) labels[k].setAttribute('aria-label', aria);
    }
  }

  function replace(selector, html, used) {
    if (typeof html !== 'string') return;
    for (var i = 0; i < captured.length; i++) {
      var item = captured[i];
      if (item.sel !== selector || (used && used[i])) continue;
      if (used) used[i] = true;
      item.el.innerHTML = html;
      item.touched = true;
      changed = true;
      return;
    }
  }

  function restore() {
    changed = false;
    for (var i = 0; i < captured.length; i++) {
      var item = captured[i];
      if (!item.touched) continue;
      item.el.innerHTML = item.html;
      item.touched = false;
      changed = true;
    }
  }

  function placeSelect() {
    if (!select) {
      select = document.getElementById('langSelect') || document.getElementById('siteLang');
      if (!select) {
        var header = document.querySelector('header');
        if (!header) return null;
        select = document.createElement('select');
        select.id = 'siteLang';
        select.className = 'lang-select site-lang';
        header.appendChild(select);
      }
    }
    if (!select.options.length || select.options.length !== LANGS.length) {
      select.innerHTML = '';
      for (var i = 0; i < LANGS.length; i++) {
        var option = document.createElement('option');
        option.value = LANGS[i].code;
        option.textContent = LANGS[i].name;
        select.appendChild(option);
      }
    }
    var host = document.querySelector('header');
    if (host && select.parentNode !== host) host.appendChild(select);
    var copies = document.querySelectorAll('select#langSelect,select#siteLang,select.site-lang');
    for (var c = 0; c < copies.length; c++) {
      if (copies[c] !== select && copies[c].parentNode) {
        copies[c].parentNode.removeChild(copies[c]);
      }
    }
    var chrome = chromeFor(lang);
    select.setAttribute('aria-label', (chrome && chrome.language) || 'Language');
    select.value = lang;
    return select;
  }

  function internalHref(href) {
    if (!href || href.charAt(0) === '#' || /^(mailto:|tel:|javascript:)/i.test(href)) return null;
    var url;
    try { url = new URL(href, location.href); } catch (e) { return null; }
    if (url.origin !== location.origin) return null;
    if (!/\.html$/i.test(url.pathname) && !/\/$/.test(url.pathname)) return null;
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

  function decorateLinks() {
    var links = document.querySelectorAll('a[href]');
    for (var i = 0; i < links.length; i++) {
      var raw = links[i].getAttribute('href');
      if (!internalHref(raw)) continue;
      var next = withLang(raw);
      if (next !== raw) links[i].setAttribute('href', next);
    }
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

  function rebind() {
    /* The page's own inline scripts held listeners on elements that the pack
       replacement removed, so run them again against the new markup. */
    var scripts = document.querySelectorAll('body script:not([src])');
    for (var i = 0; i < scripts.length; i++) {
      var old = scripts[i];
      var type = old.getAttribute('type') || '';
      if (type.indexOf('json') >= 0) continue;
      var fresh = document.createElement('script');
      for (var a = 0; a < old.attributes.length; a++) {
        fresh.setAttribute(old.attributes[a].name, old.attributes[a].value);
      }
      fresh.text = old.text;
      old.parentNode.replaceChild(fresh, old);
    }
  }

  function apply() {
    setDoc();
    var pack = lang === 'en' ? null : packs[lang];
    if (!pack) {
      restore();
      applyMeta(null);
    } else {
      changed = false;
      var sections = pack.sections || [];
      var used = {};
      for (var i = 0; i < sections.length; i++) {
        replace(sections[i].sel, sections[i].html, used);
      }
      applyMeta(pack.meta);
    }
    applyChrome();
    placeSelect();
    applyAlt();
    applyJsonLd(pack && pack.meta);
    decorateLinks();
    if (changed) rebind();
    try { localStorage.setItem(KEY, lang); } catch (e) { /* private mode */ }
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

  function addStyle() {
    if (document.getElementById('site-lang-style')) return;
    var style = document.createElement('style');
    style.id = 'site-lang-style';
    style.textContent =
      'header select#langSelect,header select.lang-select,header select.site-lang{' +
      'font:inherit;font-size:.82rem;color:var(--text-dark,#2f2a26);background:#fff;' +
      'border:1px solid #e6ded3;border-radius:8px;padding:6px 8px;cursor:pointer;' +
      'max-width:11rem;margin-left:20px;align-self:center;line-height:1.4;}' +
      'header select#langSelect:focus,header select.lang-select:focus{' +
      'outline:2px solid var(--primary,#e67e22);outline-offset:2px;}' +
      'header select#langSelect:focus-visible,header select.lang-select:focus-visible{' +
      'outline:2px solid var(--primary,#b5651d);outline-offset:2px;}' +
      'html[dir="rtl"] body{direction:rtl;}' +
      'html[dir="rtl"] header select#langSelect,html[dir="rtl"] header select.lang-select{' +
      'margin-left:0;margin-right:20px;}' +
      'html[dir="rtl"] header nav a{margin-left:0;margin-right:20px;}' +
      'html[dir="rtl"] footer .footer-social a{margin-left:0;margin-right:10px;}' +
      'html[dir="rtl"] th,html[dir="rtl"] td{text-align:right;}';
    (document.head || document.documentElement).appendChild(style);
  }

  function refresh() {
    placeSelect();
    decorateLinks();
    applyChrome();
    setDoc();
  }

  /* One delegated listener, so a select that any replacement re-creates keeps
     working. */
  document.addEventListener('change', function (event) {
    var node = event.target;
    if (!node || node.tagName !== 'SELECT') return;
    var mark = ' ' + (node.className || '') + ' ';
    if (node.id !== 'langSelect' && node.id !== 'siteLang' &&
        mark.indexOf(' lang-select ') < 0 && mark.indexOf(' site-lang ') < 0) return;
    choose(node.value);
  }, true);

  document.addEventListener('click', function (event) {
    var node = event.target;
    while (node && node.nodeType === 1 && node.tagName !== 'A') node = node.parentNode;
    if (!node || node.tagName !== 'A') return;
    var raw = node.getAttribute('href');
    if (!internalHref(raw)) return;
    node.setAttribute('href', withLang(raw));
  }, true);

  snapshot();
  addStyle();
  setDoc();
  placeSelect();
  try { localStorage.setItem(KEY, lang); } catch (e) { /* private mode */ }
  syncUrl();
  if (lang !== 'en') load(lang, function () { apply(); });
  else apply();

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', refresh);
  } else {
    refresh();
  }
  window.addEventListener('load', refresh);
  window.addEventListener('pageshow', function (event) {
    if (event.persisted) refresh();
  });
})();
