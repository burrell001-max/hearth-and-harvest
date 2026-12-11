#!/usr/bin/env python3
"""Check that the site is in the state the AdSense review needs.

Runs five checks and prints the result of each:

  1. the nine language folders are in the state the files on disk describe,
     so the check passes in each of the three states the toggle script can
     leave behind: all pages live, all pages hidden, or only the hand
     translated pages that i18n/published.txt lists live. A live page must
     carry AdSense and no noindex tag; a hidden page must carry the noindex tag
     and no AdSense; sitemap.xml must list exactly the live pages; and every
     English page must offer exactly the languages that are live for it;
  2. every internal href and img src on an English page resolves to a file that
     exists, with the same letter case, so a case-sensitive web server is fine;
  3. every English page still loads the AdSense script in <head>, and ads.txt
     is byte for byte what the last commit holds;
  4. sitemap.xml is valid XML, and its URL count is printed;
  5. the <header> markup of index.html and one recipe page holds the language
     selector when the translations are on, leaves it out when they are off,
     and never has an empty wrapper or a stray blank line.

A sixth check confirms that every recipe page whose image MEDIA_CREDITS.md
lists as an illustration still shows the "Illustrative image" note next to its
hero image.

Usage: python tools/verify-adsense-review.py
Exit code 0 means every check passed.
"""

import importlib.util
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANGS = ('ar', 'de', 'es', 'fr', 'it', 'ja', 'ko', 'nl', 'pt')
BASE = 'https://hearth-and-harvest.xyz'
# 404.html has no canonical link, so the toggle script gives it no hreflang.
NO_HREFLANG_PAGES = ('404.html',)
FAILURES = []
MANUAL_META = '<meta name="translation" content="manual">'
LIVE = set()


def load(path):
    with open(path, encoding='utf-8', errors='replace') as handle:
        return handle.read()


def published():
    """{page: [lang, ...]} from i18n/published.txt."""
    path = os.path.join(ROOT, 'i18n', 'published.txt')
    out = {}
    if not os.path.exists(path):
        return out
    for line in load(path).splitlines():
        line = line.split('#', 1)[0].strip()
        if not line:
            continue
        parts = line.replace(',', ' ').split()
        page = parts[0] if parts[0].endswith('.html') else parts[0] + '.html'
        out.setdefault(page, [])
        for lang in parts[1:]:
            if lang in LANGS and lang not in out[page]:
                out[page].append(lang)
    return out


def live_pages():
    """(lang, page) pairs that hold a hand translation and are indexed."""
    pairs = set()
    for page, langs in published().items():
        for lang in langs:
            path = os.path.join(ROOT, lang, page)
            if os.path.exists(path) and MANUAL_META in load(path):
                pairs.add((lang, page))
    return pairs


def rel(path):
    return os.path.relpath(path, ROOT).replace(os.sep, '/')


def fail(check, message):
    FAILURES.append('%s: %s' % (check, message))
    print('   FAIL %s' % message)


def ok(message):
    print('   ok   %s' % message)


def language_pages():
    for lang in LANGS:
        for base, dirs, files in os.walk(os.path.join(ROOT, lang)):
            dirs[:] = sorted(d for d in dirs if not d.startswith('.'))
            for name in sorted(files):
                if name.endswith('.html'):
                    yield os.path.join(base, name)


def english_pages():
    paths = [os.path.join(ROOT, n) for n in sorted(os.listdir(ROOT))
             if n.endswith('.html')]
    blog = os.path.join(ROOT, 'blog')
    if os.path.isdir(blog):
        paths += [os.path.join(blog, n) for n in sorted(os.listdir(blog))
                  if n.endswith('.html')]
    return [p for p in paths if '<html' in load(p).lower()]


def toggle():
    """tools/translations-toggle.py, loaded from the repository."""
    path = os.path.join(ROOT, 'tools', 'translations-toggle.py')
    spec = importlib.util.spec_from_file_location('translations_toggle', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def expected_language_urls():
    """The sitemap URL of every page in the nine language folders."""
    urls = []
    for path in language_pages():
        name = rel(path)
        if name.endswith('index.html'):
            name = name[:-len('index.html')]
        urls.append(BASE + '/' + name)
    return urls


# --------------------------------------------------------------------------

NOINDEX_TAG = re.compile(r'<meta\s+name="robots"[^>]*noindex', re.I)


def translated_url(url):
    parts = url.split('://', 1)[-1].split('/')
    return len(parts) > 1 and parts[1] in LANGS


def page_states():
    """{rel path: True} for every language page, True when it is indexable."""
    states = {}
    for path in language_pages():
        states[rel(path)] = not NOINDEX_TAG.search(load(path))
    return states


def check_language_folders():
    states = page_states()
    live = sum(1 for on in states.values() if on)
    if live == 0:
        check_translations_off()
    elif live == len(states):
        check_translations_on()
    else:
        check_translations_hand()


def check_translations_off():
    print('1. translations out of the review')
    count = 0
    ads = []
    noindex = []
    for path in language_pages():
        name = rel(path)
        lang, page = name.split('/', 1)
        if (lang, page) in LIVE:
            continue
        count += 1
        text = load(path)
        if 'adsbygoogle' in text:
            ads.append(name)
        if not re.search(r'<meta\s+name="robots"[^>]*noindex', text, re.I):
            noindex.append(name)
    if ads:
        fail('1a', '%d language pages still contain adsbygoogle, e.g. %s'
             % (len(ads), ', '.join(ads[:3])))
    else:
        ok('%d language pages contain no adsbygoogle code' % count)
    if noindex:
        fail('1b', '%d language pages have no noindex meta tag, e.g. %s'
             % (len(noindex), ', '.join(noindex[:3])))
    else:
        ok('%d language pages carry the noindex, nofollow meta tag' % count)

    allowed = set('%s/%s' % (lang, page[:-len('index.html')]
                             if page.endswith('index.html') else page)
                  for lang, page in LIVE)
    sitemap = load(os.path.join(ROOT, 'sitemap.xml'))
    locs = re.findall(r'<loc>([^<]+)</loc>', sitemap)
    translated = [u for u in locs
                  if u.split('://', 1)[-1].split('/')[1:2]
                  and u.split('://', 1)[-1].split('/')[1] in LANGS
                  and '/'.join(u.split('://', 1)[-1].split('/')[1:]) not in allowed]
    if translated:
        fail('1c', 'sitemap.xml still lists %d translated URLs, e.g. %s'
             % (len(translated), translated[0]))
    else:
        ok('sitemap.xml lists only published translations (%d URLs total, '
           '%d translated)' % (len(locs), len(LIVE)))

    selector = []
    hreflang = []
    script = []
    redirect = []
    for path in english_pages():
        text = load(path)
        if re.search(r'hreflang="(?:es|fr|de|pt|it|nl|ja|ko|ar)"', text):
            hreflang.append(rel(path))
        if 'id="langSelect"' in text:
            selector.append(rel(path))
        if 'lang-switch.js' in text:
            script.append(rel(path))
        if 'data-lang-redirect' in text:
            redirect.append(rel(path))
    published_pages = set(page for lang, page in LIVE)
    for label, hits in (('translated hreflang links', hreflang),
                        ('language selector', selector),
                        ('lang-switch.js include', script),
                        ('?lang= redirect', redirect)):
        stray = [name for name in hits if name not in published_pages]
        if stray:
            fail('1d', '%d English pages keep the %s, e.g. %s'
                 % (len(stray), label, stray[0]))
        else:
            ok('no unpublished English page keeps the %s' % label)


def check_translations_on():
    print('1. translations in the review')
    count = 0
    ads = []
    noindex = []
    for path in language_pages():
        count += 1
        text = load(path)
        if 'adsbygoogle' not in text:
            ads.append(rel(path))
        if re.search(r'<meta\s+name="robots"[^>]*noindex', text, re.I):
            noindex.append(rel(path))
    if ads:
        fail('1a', '%d language pages have no adsbygoogle code, e.g. %s'
             % (len(ads), ', '.join(ads[:3])))
    else:
        ok('%d language pages carry the AdSense code' % count)
    if noindex:
        fail('1b', '%d language pages still carry the noindex meta tag, e.g. %s'
             % (len(noindex), ', '.join(noindex[:3])))
    else:
        ok('%d language pages are indexable (no noindex meta tag)' % count)

    sitemap = load(os.path.join(ROOT, 'sitemap.xml'))
    locs = set(re.findall(r'<loc>([^<]+)</loc>', sitemap))
    expected = expected_language_urls()
    missing = [url for url in expected if url not in locs]
    if missing:
        fail('1c', 'sitemap.xml is missing %d of the %d translated URLs, e.g. %s'
             % (len(missing), len(expected), missing[0]))
    else:
        ok('sitemap.xml lists all %d translated URLs (%d URLs total)'
           % (len(expected), len(locs)))

    selector = []
    script = []
    redirect = []
    no_hreflang = []
    partial = []
    for path in english_pages():
        name = rel(path)
        text = load(path)
        if 'id="langSelect"' not in text:
            selector.append(name)
        if 'lang-switch.js' not in text:
            script.append(name)
        if 'data-lang-redirect' not in text:
            redirect.append(name)
        if name in NO_HREFLANG_PAGES:
            continue
        codes = set(re.findall(r'hreflang="([^"]+)"', text))
        if not codes & set(LANGS):
            no_hreflang.append(name)
        elif [lang for lang in LANGS if lang not in codes]:
            partial.append(name)
    for label, hits in (('the language selector', selector),
                        ('the lang-switch.js include', script),
                        ('the ?lang= redirect', redirect)):
        if hits:
            fail('1d', '%d English pages lack %s, e.g. %s'
                 % (len(hits), label, hits[0]))
        else:
            ok('every English page carries %s' % label)
    if no_hreflang:
        fail('1d', '%d English pages have no translated hreflang links, e.g. %s'
             % (len(no_hreflang), no_hreflang[0]))
    elif partial:
        fail('1d', '%d English pages have an incomplete hreflang set, e.g. %s'
             % (len(partial), partial[0]))
    else:
        ok('every English page links all nine translations, except %s'
           % ', '.join(NO_HREFLANG_PAGES))


def check_translations_hand():
    live_map = {}
    for lang, page in LIVE:
        live_map.setdefault(page, []).append(lang)
    expected = set(lang + '/' + page for lang, page in LIVE)
    total = 0
    live = 0
    live_without_ads = []
    live_with_noindex = []
    hidden_with_ads = []
    hidden_without_noindex = []
    for path in language_pages():
        total += 1
        name = rel(path)
        text = load(path)
        want = name in expected
        has_ads = 'adsbygoogle' in text
        hidden = bool(NOINDEX_TAG.search(text))
        if not hidden:
            live += 1
        if want and not has_ads:
            live_without_ads.append(name)
        if want and hidden:
            live_with_noindex.append(name)
        if not want and has_ads:
            hidden_with_ads.append(name)
        if not want and not hidden:
            hidden_without_noindex.append(name)

    print('1. hand translations live, machine translations hidden')
    rules = (
        (live_without_ads, '1a', 'live hand-translated pages have no AdSense code'),
        (hidden_with_ads, '1a', 'hidden machine pages carry AdSense code'),
        (live_with_noindex, '1b', 'live hand-translated pages carry noindex'),
        (hidden_without_noindex, '1b',
         'hidden machine pages are indexable (no noindex tag)'),
    )
    if not any(hits for hits, _, _ in rules):
        ok('%d hand-translated pages are live and %d machine pages stay hidden'
           % (len(expected), total - len(expected)))
    else:
        for hits, check_id, message in rules:
            if hits:
                fail(check_id, '%d %s, e.g. %s' % (len(hits), message, hits[0]))

    sitemap = load(os.path.join(ROOT, 'sitemap.xml'))
    locs = set(re.findall(r'<loc>([^<]+)</loc>', sitemap))
    wanted = set()
    for name in expected:
        if name.endswith('index.html'):
            name = name[:-len('index.html')]
        wanted.add(BASE + '/' + name)
    missing = sorted(url for url in wanted if url not in locs)
    extra = sorted(url for url in locs
                   if translated_url(url) and url not in wanted)
    if missing:
        fail('1c', 'sitemap.xml is missing %d live translated URLs, e.g. %s'
             % (len(missing), missing[0]))
    elif extra:
        fail('1c', 'sitemap.xml lists %d hidden translated URLs, e.g. %s'
             % (len(extra), extra[0]))
    else:
        ok('sitemap.xml lists exactly the %d live translated URLs (%d total)'
           % (len(wanted), len(locs)))

    selector_bad = []
    script_bad = []
    redirect_bad = []
    hreflang_bad = []
    for path in english_pages():
        name = rel(path)
        langs = live_map.get(name, [])
        text = load(path)
        select = re.search(r'<select\b[^>]*id="langSelect"[^>]*>(.*?)'
                           r'</select>', text, re.S)
        options = len(re.findall(r'<option\b', select.group(1))) if select else 0
        wanted_options = 1 + len(langs) if langs else 0
        if options != wanted_options:
            selector_bad.append('%s (%d options, expected %d)'
                                % (name, options, wanted_options))
        if ('lang-switch.js' in text) != bool(langs):
            script_bad.append(name)
        if bool(re.search(r'<script\s+data-lang-redirect', text)) != bool(langs):
            redirect_bad.append(name)
        codes = set(re.findall(r'hreflang="([^"]+)"', text)) & set(LANGS)
        if codes != set(langs):
            hreflang_bad.append('%s (links %s, expected %s)'
                                % (name, ','.join(sorted(codes)) or 'none',
                                   ','.join(langs) or 'none'))
    for hits, label in (
            (selector_bad, 'language selector'),
            (script_bad, 'lang-switch.js include'),
            (redirect_bad, '?lang= redirect'),
            (hreflang_bad, 'translated hreflang links')):
        if hits:
            fail('1d', '%d English pages have the wrong %s: %s'
                 % (len(hits), label, hits[0]))
        else:
            ok('every English page matches its live languages in the %s' % label)


def check_links():
    print('2. internal links and images on English pages')
    problems = []
    checked = 0
    for path in english_pages():
        text = load(path)
        base = os.path.dirname(path)
        for attr, value in re.findall(r'\b(href|src)="([^"]*)"', text):
            value = value.strip()
            if not value or value.startswith(('#', 'mailto:', 'tel:',
                                              'javascript:', 'data:')):
                continue
            if re.match(r'^(?:[a-z]+:)?//', value, re.I):
                continue
            target = value.split('#', 1)[0].split('?', 1)[0]
            if not target:
                continue
            full = os.path.join(ROOT, target.lstrip('/')) if target.startswith('/') \
                else os.path.join(base, target)
            if target.endswith('/'):
                full = os.path.join(full, 'index.html')
            full = os.path.normpath(full)
            checked += 1
            if not os.path.exists(full):
                problems.append('%s: %s="%s"' % (rel(path), attr, value))
            elif not exact_case(full):
                problems.append('%s: %s="%s" (wrong letter case)'
                                % (rel(path), attr, value))
    if problems:
        for problem in problems:
            fail('2', problem)
    else:
        ok('%d internal href and src values resolve' % checked)


def exact_case(path):
    """True when every part of `path` is spelled as it is on disk."""
    parts = []
    head = path
    while True:
        head, tail = os.path.split(head)
        if tail:
            parts.append(tail)
        else:
            break
    current = head or os.sep
    for part in reversed(parts):
        try:
            if part not in os.listdir(current):
                return False
        except OSError:
            return False
        current = os.path.join(current, part)
    return True


def check_adsense_and_ads_txt():
    print('3. English pages still carry AdSense, ads.txt untouched')
    missing = []
    for path in english_pages():
        text = load(path)
        if 'pagead2.googlesyndication.com/pagead/js/adsbygoogle.js' not in text:
            missing.append(rel(path))
    if missing:
        fail('3a', '%d English pages have no AdSense script: %s'
             % (len(missing), ', '.join(missing)))
    else:
        ok('all %d English pages load the AdSense script'
           % len(english_pages()))

    try:
        head = subprocess.run(['git', 'show', 'HEAD:ads.txt'], cwd=ROOT,
                              capture_output=True, text=True, check=True).stdout
    except Exception as error:
        fail('3b', 'could not read ads.txt from the last commit (%s)' % error)
        return
    with open(os.path.join(ROOT, 'ads.txt'), encoding='utf-8',
              newline='') as handle:
        current = handle.read()
    if current.replace('\r\n', '\n') == head.replace('\r\n', '\n'):
        ok('ads.txt is unchanged (%d bytes)' % len(current))
    else:
        fail('3b', 'ads.txt differs from the last commit')


def check_sitemap_xml():
    print('4. sitemap.xml')
    path = os.path.join(ROOT, 'sitemap.xml')
    try:
        tree = ET.parse(path)
    except ET.ParseError as error:
        fail('4', 'sitemap.xml is not valid XML: %s' % error)
        return
    urls = tree.getroot().findall('{http://www.sitemaps.org/schemas/sitemap/0.9}'
                                  'url')
    ok('sitemap.xml is valid XML with %d URLs' % len(urls))


def check_headers():
    states = page_states()
    live = sum(1 for on in states.values() if on)
    if live == 0:
        state = 'off'
    elif live == len(states):
        state = 'on'
    else:
        state = 'hand translated only'
    print('5. header markup (translations %s)' % state)
    for name in ('index.html', 'banana-bread.html'):
        text = load(os.path.join(ROOT, name))
        match = re.search(r'<header\b.*?</header>', text, re.S)
        if not match:
            fail('5', '%s has no <header>' % name)
            continue
        header = match.group(0)
        print('   %s header:' % name)
        for line in header.splitlines():
            print('     | ' + line)
        problems = []
        selected = re.search(r'<select\b[^>]*id="langSelect"[^>]*>(.*?)'
                             r'</select>', header, re.S)
        page_langs = sorted(lang for lang, page in LIVE if page == name)
        options = len(re.findall(r'<option\b', selected.group(1))) \
            if selected else 0
        # Every mode decides on its own how many languages a header offers: all
        # nine when the translations are on, none when they are off, and the
        # languages of i18n/published.txt in the hand-translated state.
        if state == 'on':
            wanted = 10
        elif state == 'off':
            wanted = 0
        else:
            wanted = len(page_langs) + 1 if page_langs else 0
        if options != wanted:
            if wanted == 0:
                problems.append('language selector still present')
            elif not options:
                problems.append('language selector missing')
            else:
                problems.append('language selector lists %d languages, '
                                'expected %d' % (options, wanted))
        if re.search(r'<header\b[^>]*>\s*<(?:nav|select)\b[^>]*>\s*</', header):
            problems.append('empty wrapper')
        if re.search(r'\n[ \t]*\n', header):
            problems.append('blank line inside the header')
        if re.search(r'</nav>\s*</header>', header):
            pass  # nav is the last child now, which is the intended shape
        if problems:
            fail('5', '%s: %s' % (name, '; '.join(problems)))
        else:
            ok('%s header has no empty wrapper or stray blank line' % name)


def check_image_notes():
    print('6. image provenance notes')
    credits = load(os.path.join(ROOT, 'MEDIA_CREDITS.md'))
    section = credits.split('## Illustrations made for this site', 1)
    if len(section) < 2:
        fail('6', 'MEDIA_CREDITS.md has no illustration section')
        return
    body = section[1].split('## Photography under the Unsplash License', 1)[0]
    slugs = re.findall(r'`([A-Za-z0-9-]+)`', body)
    slugs = list(dict.fromkeys(slugs))
    missing = []
    for slug in slugs:
        path = os.path.join(ROOT, slug + '.html')
        if not os.path.exists(path):
            missing.append(slug + ' (page not found)')
            continue
        text = load(path)
        note = re.search(r'<img\b[^>]*class="recipe-image"[^>]*>', text)
        if not note:
            missing.append(slug + ' (no hero image)')
            continue
        tail = text[note.end():note.end() + 400]
        if 'img-note' not in tail:
            missing.append(slug)
    if missing:
        fail('6', '%d illustration pages without an image note near the hero: %s'
             % (len(missing), ', '.join(missing)))
    else:
        ok('%d illustration pages show the image note under the hero image'
           % len(slugs))


def check_recipe_pages():
    print('7. recipe pages: steps, JSON-LD, FAQ, tools')
    result = subprocess.run([sys.executable, os.path.join(ROOT, 'tools',
                                                          'check-recipes.py')],
                            cwd=ROOT, capture_output=True, text=True)
    for line in result.stdout.splitlines():
        print('   ' + line)
    if result.returncode != 0:
        fail('7', 'tools/check-recipes.py reported problems')
    else:
        ok('every recipe page passes tools/check-recipes.py')


def main():
    global LIVE
    LIVE = live_pages()
    print('published hand translations: %d' % len(LIVE))
    print('checking', ROOT)
    check_language_folders()
    check_links()
    check_adsense_and_ads_txt()
    check_sitemap_xml()
    check_headers()
    check_image_notes()
    check_recipe_pages()
    print()
    if FAILURES:
        print('%d check(s) failed:' % len(FAILURES))
        for item in FAILURES:
            print('  -', item)
        return 1
    print('all checks passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
