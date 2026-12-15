#!/usr/bin/env python3
"""Take the machine-translated pages out of the AdSense review, or put them back.

Usage:

    python tools/translations-toggle.py apply
    python tools/translations-toggle.py disable
    python tools/translations-toggle.py enable
    python tools/translations-toggle.py status

`apply` is the per-page mode. It reads i18n/published.txt, which lists each
hand-translated page and the languages it is published in, and makes those pages
indexable with their ads, while every other page keeps the noindex tag and no
ads. It also trims the language selector and the hreflang links of an English
page to the languages that page is really published in, and puts the ?lang=
redirect back on the pages that stay published. Run it after
`python tools/i18n-manual.py build`, or after `disable` or `enable`.

`disable` does five things:

  1. adds <meta name="robots" content="noindex, nofollow"> to every page in the
     nine language folders (ar, de, es, fr, it, ja, ko, nl, pt);
  2. removes the AdSense elements from those pages: the adsbygoogle.js script in
     <head>, the google-adsense-account meta tag, and every in-feed ad unit
     (<ins class="adsbygoogle"> with its push script) together with its .ad-slot
     wrapper;
  3. removes every translated URL from sitemap.xml and keeps the English ones;
  4. removes the translated hreflang links, the <select id="langSelect"> block,
     the lang-switch.js include and the ?lang= redirect from every English page;
  5. leaves robots.txt alone, because a Disallow rule would stop the crawler
     from ever reading the noindex tag.

`enable` reverses all of that and publishes every machine page again; use `apply`
when only the hand-translated pages should be visible. The language folders are
never moved or deleted, and every mode is idempotent, so running one twice
changes nothing the second time.

The sitemap and the hreflang links are rebuilt from the files on disk. The
in-feed ad units are rebuilt with tools/adsense_infeed.py, the same code the
page generators use, so a re-enabled page gets the units back in the same
places.

Use `status` to print what is currently on or off. Nothing in this script
touches recipe text, images, ads.txt or robots.txt.
"""

import importlib.util
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANGS = ('ar', 'de', 'es', 'fr', 'it', 'ja', 'ko', 'nl', 'pt')
BASE = 'https://hearth-and-harvest.xyz'

ADSENSE_META = ('<meta name="google-adsense-account" '
                'content="ca-pub-5783852883880667">')
ADSENSE_SCRIPT = ('<script async src="https://pagead2.googlesyndication.com/'
                  'pagead/js/adsbygoogle.js?client=ca-pub-5783852883880667" '
                  'crossorigin="anonymous"></script>')
NOINDEX = '<meta name="robots" content="noindex, nofollow">'

SWITCHER = ('<select id="langSelect" class="lang-select" aria-label="Language">'
            '\n    <option value="en">English</option>'
            '\n    <option value="es">Espa\u00f1ol</option>'
            '\n    <option value="fr">Fran\u00e7ais</option>'
            '\n    <option value="de">Deutsch</option>'
            '\n    <option value="pt">Portugu\u00eas</option>'
            '\n    <option value="it">Italiano</option>'
            '\n    <option value="nl">Nederlands</option>'
            '\n    <option value="ja">\u65e5\u672c\u8a9e</option>'
            '\n    <option value="ko">\ud55c\uad6d\uc5b4</option>'
            '\n    <option value="ar">\u0627\u0644\u0639\u0631\u0628\u064a\u0629</option>'
            '\n  </select>')

REDIRECT = ('<script data-lang-redirect>(function(){var '
            'm=/[?&]lang=(en|es|fr|de|pt|it|nl|ja|ko|ar)(?:&|#|$)/.exec('
            'location.search);if(!m)return;var c=m[1];var '
            'p=location.pathname.split("/");if(p[1]&&["es","fr","de","pt","it",'
            '"nl","ja","ko","ar"].indexOf(p[1])>=0){p.splice(1,1);}p=p.join("/")'
            '||"/";location.replace((c==="en"?"":"/"+c)+p+location.hash);})();'
            '</script>')

ADSENSE_ORDER = ('es', 'fr', 'de', 'pt', 'it', 'nl', 'ja', 'ko', 'ar')

INS = re.compile(r'<ins\b[^>]*class="adsbygoogle"[^>]*>.*?</ins>', re.S)
PUSH = re.compile(r'\s*<script(?:\s[^>]*)?>\s*\(adsbygoogle\s*=\s*window\.'
                  r'adsbygoogle\s*\|\|\s*\[\]\)\.push\(\{\}\);\s*</script>')
WRAP_OPEN = re.compile(r'<(div|li)\b[^>]*class="ad-slot"[^>]*>\s*$')
HREFLANG = re.compile(r'[ \t]*<link\s+rel="alternate"\s+hreflang="'
                      r'(?:es|fr|de|pt|it|nl|ja|ko|ar)"[^>]*>[ \t]*\r?\n?', re.I)
LANGSELECT = re.compile(r'[ \t]*<select\b[^>]*\bid="langSelect"[^>]*>.*?'
                        r'</select>[ \t]*\r?\n?', re.S | re.I)
LANGSWITCH = re.compile(r'[ \t]*<script\b[^>]*\bsrc="[^"]*lang-switch\.js"'
                        r'[^>]*>\s*</script>[ \t]*\r?\n?', re.I)
REDIRECT_RE = re.compile(r'[ \t]*<script\s+data-lang-redirect\b[^>]*>.*?'
                         r'</script>[ \t]*\r?\n?', re.S | re.I)
ADSENSE_META_RE = re.compile(r'[ \t]*' + re.escape(ADSENSE_META) +
                             r'[ \t]*\r?\n?')
ADSENSE_SCRIPT_RE = re.compile(r'[ \t]*<script\b[^>]*src="[^"]*pagead2\.'
                               r'googlesyndication\.com[^"]*"[^>]*>\s*'
                               r'</script>[ \t]*\r?\n?', re.I)
NOINDEX_RE = re.compile(r'[ \t]*' + re.escape(NOINDEX) + r'[ \t]*\r?\n?')
TITLE_RE = re.compile(r'[ \t]*<title\b', re.I)
GTAG_LINE = re.compile(r'[ \t]*<script>window\.dataLayer=window\.dataLayer'
                       r'\|\|\[\];function gtag\(\).*?</script>[ \t]*\r?\n?',
                       re.S)
URL_ENTRY = re.compile(r'[ \t]*<url>\s*<loc>([^<]+)</loc>.*?</url>[ \t]*\r?\n?',
                       re.S)
CANONICAL = re.compile(r'<link\s+rel="canonical"\s+href="([^"]+)"[^>]*>\s*'
                       r'\r?\n?', re.I)
HREFLANG_EN = re.compile(r'<link\s+rel="alternate"\s+hreflang="en"[^>]*>[ \t]*'
                         r'\r?\n?', re.I)


# --------------------------------------------------------------------------
# file helpers
# --------------------------------------------------------------------------

def load(path):
    with open(path, encoding='utf-8', newline='') as handle:
        text = handle.read()
    return text, ('\r\n' if '\r\n' in text else '\n')


def save(path, text):
    with open(path, 'w', encoding='utf-8', newline='') as handle:
        handle.write(text)


def rel(path):
    return os.path.relpath(path, ROOT).replace(os.sep, '/')


def language_pages():
    for lang in LANGS:
        for base, dirs, files in os.walk(os.path.join(ROOT, lang)):
            dirs[:] = sorted(d for d in dirs if not d.startswith('.'))
            for name in sorted(files):
                if name.endswith('.html'):
                    yield os.path.join(base, name)


def english_pages():
    paths = []
    for name in sorted(os.listdir(ROOT)):
        if name.endswith('.html'):
            paths.append(os.path.join(ROOT, name))
    blog = os.path.join(ROOT, 'blog')
    if os.path.isdir(blog):
        for name in sorted(os.listdir(blog)):
            if name.endswith('.html'):
                paths.append(os.path.join(blog, name))
    return paths


def is_html(text):
    return '<html' in text.lower() and '<head' in text.lower()


def uses_infeed():
    """tools/adsense_infeed.py, loaded from the repository."""
    path = os.path.join(ROOT, 'tools', 'adsense_infeed.py')
    spec = importlib.util.spec_from_file_location('adsense_infeed', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --------------------------------------------------------------------------
# language pages
# --------------------------------------------------------------------------

def strip_ad_units(text):
    """Remove every <ins class="adsbygoogle"> unit and its .ad-slot wrapper."""
    while True:
        match = INS.search(text)
        if not match:
            return text
        start, end = match.start(), match.end()
        pushed = PUSH.match(text, end)
        if pushed:
            end = pushed.end()

        # the .ad-slot wrapper around the unit, if there is one
        window = max(0, start - 400)
        opener = None
        for opener in WRAP_OPEN.finditer(text[window:start]):
            pass
        if opener:
            start = window + opener.start()
            closer = re.compile(r'\s*</%s>' % opener.group(1)).match(text, end)
            if closer:
                end = closer.end()

        # take the unit's own line with it, keep one newline before it
        line_start = text.rfind('\n', 0, start)
        if line_start != -1 and not text[line_start + 1:start].strip():
            start = line_start
        while end < len(text) and text[end] in ' \t':
            end += 1
        if text[end:end + 2] == '\r\n':
            end += 2
        elif text[end:end + 1] == '\n':
            end += 1
        text = text[:start] + text[end:]


def disable_language_page(text, nl):
    text = ADSENSE_META_RE.sub('', text)
    text = ADSENSE_SCRIPT_RE.sub('', text)
    text = strip_ad_units(text)
    if not re.search(r'<meta\s+name="robots"[^>]*noindex', text, re.I):
        anchor = re.search(r'<meta\s+name="viewport"[^>]*>', text, re.I)
        if anchor:
            text = text[:anchor.end()] + nl + NOINDEX + text[anchor.end():]
        else:
            pos = text.lower().find('<head>') + len('<head>')
            text = text[:pos] + nl + NOINDEX + text[pos:]
    return text


def enable_language_page(text, nl, infeed):
    text = NOINDEX_RE.sub('', text)
    if ADSENSE_META not in text:
        title = TITLE_RE.search(text)
        if title:
            text = (text[:title.start()] + ADSENSE_META + nl
                    + text[title.start():])
        else:
            text = text.replace('</head>', ADSENSE_META + nl + '</head>', 1)
    if ADSENSE_SCRIPT not in text:
        text = text.replace('</head>', ADSENSE_SCRIPT + nl + '</head>', 1)
    text = infeed.insert_ads(text)
    return text


# --------------------------------------------------------------------------
# sitemap
# --------------------------------------------------------------------------

def has_lang_prefix(url):
    rest = url.split('://', 1)[-1]
    parts = rest.split('/')
    return len(parts) > 1 and parts[1] in LANGS


def sitemap_lastmods(text):
    found = {}
    for match in URL_ENTRY.finditer(text):
        url = match.group(1).strip()
        lastmod = re.search(r'<lastmod>([^<]+)</lastmod>', match.group(0))
        if lastmod:
            found[url] = lastmod.group(1).strip()
    return found


def disable_sitemap(text):
    return URL_ENTRY.sub(
        lambda m: '' if has_lang_prefix(m.group(1).strip()) else m.group(0), text)


def enable_sitemap(text):
    lastmods = sitemap_lastmods(text)
    fallback = max(lastmods.values()) if lastmods else ''
    present = set(lastmods)
    added = 0
    for path in language_pages():
        name = rel(path)
        if name.endswith('index.html'):
            name = name[:-len('index.html')]
        url = BASE + '/' + name
        if url in present:
            continue
        english = BASE + '/' + name.split('/', 1)[1]
        stamp = lastmods.get(english, fallback)
        entry = '  <url>\n    <loc>%s</loc>\n' % url
        if stamp:
            entry += '    <lastmod>%s</lastmod>\n' % stamp
        entry += ('    <changefreq>monthly</changefreq>\n'
                  '    <priority>0.5</priority>\n  </url>\n')
        text = text.replace('</urlset>', entry + '</urlset>', 1)
        added += 1
    return text, added


# --------------------------------------------------------------------------
# english pages
# --------------------------------------------------------------------------

def disable_english_page(text):
    text = HREFLANG.sub('', text)
    text = LANGSELECT.sub('', text)
    text = LANGSWITCH.sub('', text)
    text = REDIRECT_RE.sub('', text)
    return text


def enable_english_page(text, nl):
    if 'id="langSelect"' not in text:
        pos = text.find('</header>')
        if pos >= 0:
            block = '      ' + SWITCHER.replace('\n', nl + '    ') + nl
            text = text[:pos] + block + text[pos:]
    else:
        full = SWITCHER.replace('\n', nl + '    ')
        text = re.sub(r'<select\b[^>]*\bid="langSelect"[^>]*>.*?</select>',
                      lambda m: full, text, count=1, flags=re.S | re.I)
    if 'lang-switch.js' not in text:
        pos = text.rfind('</body>')
        if pos >= 0:
            text = (text[:pos] + '<script src="/lang-switch.js"></script>' + nl
                    + text[pos:])
    if 'data-lang-redirect' not in text:
        pos = text.lower().find('<head>')
        if pos >= 0:
            pos += len('<head>')
            text = text[:pos] + nl + REDIRECT + text[pos:]
    if not re.search(r'hreflang="(?:es|fr|de|pt|it|nl|ja|ko|ar)"', text):
        canonical = CANONICAL.search(text)
        if canonical:
            href = canonical.group(1).strip()
            path = '/' + href.split('://', 1)[-1].split('/', 1)[1] \
                if '://' in href else href.lstrip('.')
            links = ''.join(
                '<link rel="alternate" hreflang="%s" href="%s/%s%s">%s'
                % (lang, BASE, lang, path, nl) for lang in ADSENSE_ORDER)
            anchor = HREFLANG_EN.search(text)
            pos = anchor.end() if anchor else canonical.end()
            text = text[:pos] + links + text[pos:]
    return text


# --------------------------------------------------------------------------
# modes
# --------------------------------------------------------------------------

def run(mode):
    infeed = uses_infeed()
    changed = []
    for path in language_pages():
        text, nl = load(path)
        if not is_html(text):
            continue
        new = (disable_language_page(text, nl) if mode == 'disable'
               else enable_language_page(text, nl, infeed))
        if new != text:
            save(path, new)
            changed.append(rel(path))

    sitemap_path = os.path.join(ROOT, 'sitemap.xml')
    text, _ = load(sitemap_path)
    if mode == 'disable':
        new = disable_sitemap(text)
        added = 0
    else:
        new, added = enable_sitemap(text)
    if new != text:
        save(sitemap_path, new)
        changed.append('sitemap.xml')

    for path in english_pages():
        text, nl = load(path)
        if not is_html(text):
            continue
        new = (disable_english_page(text) if mode == 'disable'
               else enable_english_page(text, nl))
        if new != text:
            save(path, new)
            changed.append(rel(path))

    print('mode: %s' % mode)
    print('files changed: %d' % len(changed))
    if added:
        print('sitemap entries added: %d' % added)
    for name in changed:
        print('  -', name)
    return 0


def status():
    pub = published()
    if pub:
        print('published pages (i18n/published.txt):')
        for page, langs in pub.items():
            marks = []
            for lang in langs:
                stats = language_stats(page, lang)
                if not stats or not stats['hand']:
                    marks.append('%s: no hand text yet' % lang)
                elif stats['noindex']:
                    marks.append('%s: built but hidden' % lang)
                else:
                    marks.append('%s: live' % lang)
            print('  %-24s %s' % (page, ', '.join(marks)))
        print()
    lang_files = 0
    lang_noindex = 0
    lang_ads = 0
    lang_units = 0
    live = set((lang, page) for page, langs in pub.items() for lang in langs
               if (language_stats(page, lang) or {}).get('hand'))
    for path in language_pages():
        text, _ = load(path)
        lang_files += 1
        if rel(path).split('/', 1)[0:2] and tuple(rel(path).split('/', 1)) in live:
            continue
        if re.search(r'<meta\s+name="robots"[^>]*noindex', text, re.I):
            lang_noindex += 1
        if 'adsbygoogle' in text:
            lang_ads += 1
        if INS.search(text):
            lang_units += 1
    allowed = set()
    for page, langs in pub.items():
        tail = page[:-len('index.html')] if page.endswith('index.html') else page
        for lang in langs:
            allowed.add(lang + '/' + tail)
    sitemap_text, _ = load(os.path.join(ROOT, 'sitemap.xml'))
    translated_urls = [m.group(1).strip() for m in URL_ENTRY.finditer(sitemap_text)
                       if has_lang_prefix(m.group(1).strip())]
    lang_urls = sum(1 for url in translated_urls
                    if '/'.join(url.split('://', 1)[-1].split('/')[1:]) not in allowed)
    print('sitemap published translations: %d'
          % (len(translated_urls) - lang_urls))
    en_total = 0
    en_switcher = 0
    en_hreflang = 0
    for path in english_pages():
        text, _ = load(path)
        if not is_html(text):
            continue
        en_total += 1
        if 'id="langSelect"' in text:
            en_switcher += 1
        if re.search(r'hreflang="(?:es|fr|de|pt|it|nl|ja|ko|ar)"', text):
            en_hreflang += 1
    print('language pages: %d' % lang_files)
    print('  with noindex meta:      %d' % lang_noindex)
    print('  with adsbygoogle code:  %d' % lang_ads)
    print('  with in-feed ad units:  %d' % lang_units)
    print('sitemap translated URLs:  %d' % lang_urls)
    print('english pages: %d' % en_total)
    print('  with language selector: %d' % en_switcher)
    print('  with translated hreflang links: %d' % en_hreflang)
    if live:
        print('hand translations live: %d pages' % len(live))
    if lang_urls or lang_ads or en_switcher or en_hreflang:
        print('state: translations ON (visible to the review)')
    else:
        print('state: translations OFF for every page that is not listed '
              'in i18n/published.txt')
    return 0


# --------------------------------------------------------------------------
# apply: publish only what i18n/published.txt lists
# --------------------------------------------------------------------------

MANUAL_META = '<meta name="translation" content="manual">'
NAMES = {'en': 'English', 'es': 'Espa\u00f1ol', 'fr': 'Fran\u00e7ais',
         'de': 'Deutsch', 'pt': 'Portugu\u00eas', 'it': 'Italiano',
         'nl': 'Nederlands', 'ja': '\u65e5\u672c\u8a9e',
         'ko': '\ud55c\uad6d\uc5b4', 'ar': '\u0627\u0644\u0639\u0631\u0628\u064a\u0629'}
PUBLISHED_FILE = os.path.join(ROOT, 'i18n', 'published.txt')


def published():
    """{page: [lang, ...]} from i18n/published.txt."""
    out = {}
    if not os.path.exists(PUBLISHED_FILE):
        return out
    text, _ = load(PUBLISHED_FILE)
    for line in text.splitlines():
        line = line.split('#', 1)[0].strip()
        if not line:
            continue
        parts = line.replace(',', ' ').split()
        page = parts[0]
        if not page.endswith('.html'):
            page += '.html'
        out.setdefault(page, [])
        for lang in parts[1:]:
            if lang in LANGS and lang not in out[page]:
                out[page].append(lang)
    return out


def ready(page, lang, text):
    """A hand-built page, with the marker the builder writes."""
    return MANUAL_META in text


def language_stats(page, lang):
    path = os.path.join(ROOT, lang, page)
    if not os.path.exists(path):
        return None
    text, _ = load(path)
    return {
        'noindex': bool(re.search(r'<meta\s+name="robots"[^>]*noindex', text, re.I)),
        'ads': 'adsbygoogle' in text,
        'hand': MANUAL_META in text,
    }


def en_selector(langs):
    codes = ['en'] + [code for code in LANGS if code in langs]
    options = ''.join('<option value="%s">%s</option>' % (code, NAMES[code])
                      for code in codes)
    return ('<select id="langSelect" class="lang-select" aria-label="Language">'
            + options + '</select>')


def apply_english_page(text, nl, langs):
    """Language selector and hreflang for the languages this page is live in."""
    text = LANGSELECT.sub('', text)
    text = HREFLANG.sub('', text)
    if langs and 'id="langSelect"' not in text:
        pos = text.rfind('</header>')
        if pos >= 0:
            text = (text[:pos] + '      ' + en_selector(langs) + nl
                    + text[pos:])
    if langs:
        if 'lang-switch.js' not in text:
            pos = text.rfind('</body>')
            if pos >= 0:
                text = (text[:pos] + '<script src="/lang-switch.js"></script>' + nl
                        + text[pos:])
        if 'data-lang-redirect' not in text:
            pos = text.lower().find('<head>')
            if pos >= 0:
                pos += len('<head>')
                text = text[:pos] + nl + REDIRECT + text[pos:]
        if not re.search(r'hreflang="(?:es|fr|de|pt|it|nl|ja|ko|ar)"', text):
            canonical = CANONICAL.search(text)
            if canonical:
                href = canonical.group(1).strip()
                # keep the leading slash: /about.html and /, never esabout.html
                rest = href.split('://', 1)[-1]
                path = '/' + rest.split('/', 1)[1] if '/' in rest else '/'
                links = ''.join(
                    '<link rel="alternate" hreflang="%s" href="%s/%s%s">%s'
                    % (lang, BASE, lang, path, nl) for lang in LANGS if lang in langs)
                anchor = HREFLANG_EN.search(text)
                pos = anchor.end() if anchor else canonical.end()
                text = text[:pos] + links + text[pos:]
    else:
        text = LANGSWITCH.sub('', text)
        text = REDIRECT_RE.sub('', text)
    return text


def apply(mode='apply'):
    pub = published()
    infeed = uses_infeed()
    changed = []

    for path in language_pages():
        text, nl = load(path)
        if not is_html(text):
            continue
        lang, page = rel(path).split('/', 1)
        listed = page in pub and lang in pub[page] and ready(page, lang, text)
        new = (enable_language_page(text, nl, infeed) if listed
               else disable_language_page(text, nl))
        if new != text:
            save(path, new)
            changed.append(rel(path))

    sitemap_path = os.path.join(ROOT, 'sitemap.xml')
    text, nl = load(sitemap_path)
    text = disable_sitemap(text)
    lastmods = sitemap_lastmods(text)
    fallback = max(lastmods.values()) if lastmods else ''
    added = 0
    for page, langs in pub.items():
        for lang in langs:
            stats = language_stats(page, lang)
            if not stats or not stats['hand']:
                continue
            name = lang + '/' + page
            if page.endswith('index.html'):
                name = name[:-len('index.html')]
            url = BASE + '/' + name
            if '<loc>%s</loc>' % url in text:
                continue
            stamp = lastmods.get(BASE + '/' + page[:-len('index.html')]
                                 if page.endswith('index.html') else BASE + '/' + page,
                                 fallback)
            entry = '  <url>\n    <loc>%s</loc>\n' % url
            if stamp:
                entry += '    <lastmod>%s</lastmod>\n' % stamp
            entry += ('    <changefreq>monthly</changefreq>\n'
                      '    <priority>0.5</priority>\n  </url>\n')
            text = text.replace('</urlset>', entry + '</urlset>', 1)
            added += 1
    if True:
        save(sitemap_path, text)

    for path in english_pages():
        text, nl = load(path)
        if not is_html(text):
            continue
        page = rel(path)
        langs = [lang for lang in pub.get(page, [])
                 if (language_stats(page, lang) or {}).get('hand')]
        new = apply_english_page(text, nl, langs)
        if new != text:
            save(path, new)
            changed.append(page)

    print('mode: %s' % mode)
    print('files changed: %d' % len(changed))
    print('sitemap translated URLs added: %d' % added)
    for name in changed:
        print('  -', name)
    return 0


def main(argv):
    if len(argv) != 1 or argv[0] not in ('disable', 'enable', 'apply', 'status'):
        print(__doc__.strip().splitlines()[0])
        print('usage: python tools/translations-toggle.py disable|enable|apply|status')
        return 2
    if argv[0] == 'status':
        return status()
    if argv[0] == 'apply':
        return apply()
    return run(argv[0])


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
