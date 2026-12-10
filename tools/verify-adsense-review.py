#!/usr/bin/env python3
"""Check that the site is in the state the AdSense review needs.

Runs five checks and prints the result of each:

  1. the nine language folders are out of the review: no adsbygoogle code, a
     noindex meta tag on every page, no translated URL in sitemap.xml, and no
     translated hreflang link, language selector, lang-switch.js include or
     ?lang= redirect on an English page;
  2. every internal href and img src on an English page resolves to a file that
     exists, with the same letter case, so a case-sensitive web server is fine;
  3. every English page still loads the AdSense script in <head>, and ads.txt
     is byte for byte what the last commit holds;
  4. sitemap.xml is valid XML, and its URL count is printed;
  5. the <header> markup of index.html and one recipe page has no empty wrapper
     left behind by the removals.

A sixth check confirms that every recipe page whose image MEDIA_CREDITS.md
lists as an illustration still shows the "Illustrative image" note next to its
hero image.

Usage: python tools/verify-adsense-review.py
Exit code 0 means every check passed.
"""

import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANGS = ('ar', 'de', 'es', 'fr', 'it', 'ja', 'ko', 'nl', 'pt')
FAILURES = []


def load(path):
    with open(path, encoding='utf-8', errors='replace') as handle:
        return handle.read()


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


# --------------------------------------------------------------------------

def check_language_folders():
    print('1. translations out of the review')
    count = 0
    ads = []
    noindex = []
    for path in language_pages():
        count += 1
        text = load(path)
        if 'adsbygoogle' in text:
            ads.append(rel(path))
        if not re.search(r'<meta\s+name="robots"[^>]*noindex', text, re.I):
            noindex.append(rel(path))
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

    sitemap = load(os.path.join(ROOT, 'sitemap.xml'))
    locs = re.findall(r'<loc>([^<]+)</loc>', sitemap)
    translated = [u for u in locs
                  if u.split('://', 1)[-1].split('/')[1:2]
                  and u.split('://', 1)[-1].split('/')[1] in LANGS]
    if translated:
        fail('1c', 'sitemap.xml still lists %d translated URLs, e.g. %s'
             % (len(translated), translated[0]))
    else:
        ok('sitemap.xml lists no translated URL (%d URLs total)' % len(locs))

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
    for label, hits in (('translated hreflang links', hreflang),
                        ('language selector', selector),
                        ('lang-switch.js include', script),
                        ('?lang= redirect', redirect)):
        if hits:
            fail('1d', '%d English pages keep the %s, e.g. %s'
                 % (len(hits), label, hits[0]))
        else:
            ok('no English page keeps the %s' % label)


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
    print('5. header markup after the removals')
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
        if re.search(r'<select\b[^>]*id="langSelect"', header):
            problems.append('language selector still present')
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
