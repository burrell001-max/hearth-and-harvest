#!/usr/bin/env python3
"""Check the crawlable surface of hearth-and-harvest.

Every indexable page must answer on one URL, and that URL must be the one its
canonical tag names. Internal links must go straight to that URL, without an
``index.html``, a ``www`` host, ``http``, or a missing trailing slash on a
folder. ``hreflang`` targets must exist, and ``sitemap.xml`` must list exactly
the indexable pages, no more and no less.

Run from anywhere:

    python tools/check-seo.py          # report problems, exit 1 on any
    python tools/check-seo.py --list   # also print the indexable page list
"""

import os
import re
import sys
from urllib.parse import urljoin, urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = 'https://hearth-and-harvest.xyz'
SKIP_FILES = {'404.html'}

CANONICAL = re.compile(r'<link\b[^>]*\brel=["\']canonical["\'][^>]*>', re.I)
ALTERNATE = re.compile(r'<link\b[^>]*\brel=["\']alternate["\'][^>]*>', re.I)
HREF = re.compile(r'\bhref=["\']([^"\']*)["\']', re.I)
ROBOTS = re.compile(r'<meta\b[^>]*\bname=["\']robots["\'][^>]*>', re.I)
CONTENT = re.compile(r'\bcontent=["\']([^"\']*)["\']', re.I)
LOC = re.compile(r'<loc>\s*([^<\s]+)\s*</loc>', re.I)

errors = []
notes = []


def fail(msg):
    errors.append(msg)


def page_files():
    """Every HTML file that is part of the public site."""
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in ('.git', 'tools', 'scripts',
                                               'node_modules', '.github')]
        for name in files:
            if not name.endswith('.html') or name in SKIP_FILES:
                continue
            if name.startswith('google') and name.endswith('.html'):
                continue
            full = os.path.join(base, name)
            yield full, os.path.relpath(full, ROOT).replace(os.sep, '/')


def page_url(rel):
    """The one URL a file must answer on."""
    if rel == 'index.html':
        return SITE + '/'
    if rel.endswith('/index.html'):
        return SITE + '/' + rel[:-len('index.html')]
    return SITE + '/' + rel


def url_to_rel(url):
    """Map a site URL back to the file that serves it, or None."""
    parts = urlsplit(url)
    if parts.scheme != 'https' or parts.netloc != 'hearth-and-harvest.xyz':
        return None
    path = parts.path
    if path in ('', '/'):
        return 'index.html'
    if path.endswith('/'):
        return path.lstrip('/') + 'index.html'
    return path.lstrip('/')


def attr(tag, name):
    m = re.search(r'\b%s=["\']([^"\']*)["\']' % name, tag, re.I)
    return m.group(1) if m else ''


def is_indexable(html):
    for tag in ROBOTS.findall(html):
        if 'noindex' in attr(tag, 'content').lower():
            return False
    return True


def check_page(full, rel, check_links):
    html = open(full, encoding='utf-8', errors='ignore').read()
    own = page_url(rel)

    canon = CANONICAL.findall(html)
    if not canon:
        fail('%s: no <link rel="canonical">' % rel)
        return None
    if len(canon) > 1:
        fail('%s: %d canonical tags' % (rel, len(canon)))
    href = attr(canon[0], 'href')
    if href != own:
        fail('%s: canonical is %s, must be %s' % (rel, href, own))
    for bad, why in (('index.html', 'names an index.html URL'),
                     ('www.', 'names the www host'),
                     ('http://', 'uses http')):
        if bad in href:
            fail('%s: canonical %s' % (rel, why))

    if check_links:
        for alt in ALTERNATE.findall(html):
            lang = attr(alt, 'hreflang')
            if not lang:
                continue
            target = attr(alt, 'href')
            if not target.startswith(SITE):
                fail('%s: hreflang=%s is not an absolute %s URL (%s)'
                     % (rel, lang, SITE, target))
                continue
            path = urlsplit(target).path
            if 'index.html' in path:
                fail('%s: hreflang=%s uses index.html (%s)' % (rel, lang, target))
            if path != '/' and not path.endswith('/') and not path.endswith('.html'):
                fail('%s: hreflang=%s has no trailing slash (%s)'
                     % (rel, lang, target))
            target_rel = url_to_rel(target)
            if target_rel is None or not os.path.isfile(os.path.join(ROOT, target_rel)):
                fail('%s: hreflang=%s points at a missing page (%s)'
                     % (rel, lang, target))
                continue
            if lang == 'x-default' or lang == 'en':
                pass
            if lang != 'x-default' and page_url(target_rel) != target:
                fail('%s: hreflang=%s is not the canonical URL (%s)'
                     % (rel, lang, target))

        own_langs = {attr(a, 'hreflang')
                     for a in ALTERNATE.findall(html) if attr(a, 'hreflang')}
        if own_langs and 'en' not in own_langs:
            fail('%s: hreflang list has no self reference' % rel)

        for link in re.findall(r'<a\b[^>]*>', html, re.I):
            raw = attr(link, 'href')
            if not raw or raw.startswith(('#', 'mailto:', 'tel:', 'javascript:')):
                continue
            if 'goatcounter' in raw or 'adsbygoogle' in raw:
                continue
            target = urljoin(own, raw)
            parts = urlsplit(target)
            if parts.netloc not in ('hearth-and-harvest.xyz', 'www.hearth-and-harvest.xyz'):
                continue
            path = parts.path
            if 'index.html' in path:
                fail('%s: link goes through index.html (%s)' % (rel, raw))
            if parts.netloc.startswith('www.'):
                fail('%s: link uses the www host (%s)' % (rel, raw))
            if parts.scheme != 'https':
                fail('%s: link uses http (%s)' % (rel, raw))
            if 'lang=' in parts.query:
                fail('%s: link carries ?lang= (%s)' % (rel, raw))
            if '//' in path:
                fail('%s: link has a double slash (%s)' % (rel, raw))
            norel = url_to_rel(target.split('#')[0])
            if norel and not os.path.isfile(os.path.join(ROOT, norel)):
                fail('%s: link target is missing (%s)' % (rel, raw))
    return href


def main():
    show_list = '--list' in sys.argv

    indexable = {}
    for full, rel in page_files():
        html = open(full, encoding='utf-8', errors='ignore').read()
        check_page(full, rel, check_links=is_indexable(html))
        if is_indexable(html):
            indexable[page_url(rel)] = rel

    sitemap_path = os.path.join(ROOT, 'sitemap.xml')
    sitemap = open(sitemap_path, encoding='utf-8').read()
    locs = LOC.findall(sitemap)
    seen = set()
    for loc in locs:
        if loc in seen:
            fail('sitemap.xml: duplicate entry %s' % loc)
        seen.add(loc)
        rel = url_to_rel(loc)
        if rel is None:
            fail('sitemap.xml: %s is not a %s URL' % (loc, SITE))
            continue
        full = os.path.join(ROOT, rel)
        if not os.path.isfile(full):
            fail('sitemap.xml: %s has no file' % loc)
            continue
        if not is_indexable(open(full, encoding='utf-8', errors='ignore').read()):
            fail('sitemap.xml: %s is marked noindex' % loc)
        if page_url(rel) != loc:
            fail('sitemap.xml: %s is not the canonical URL (%s)'
                 % (loc, page_url(rel)))
    for loc in sorted(set(indexable) - seen):
        fail('sitemap.xml: missing indexable page %s' % loc)
    for loc in sorted(seen - set(indexable)):
        notes.append('sitemap entry not indexable here: %s' % loc)

    robots = open(os.path.join(ROOT, 'robots.txt'), encoding='utf-8').read()
    if 'Sitemap: %s/sitemap.xml' % SITE not in robots:
        fail('robots.txt: no Sitemap line for %s/sitemap.xml' % SITE)
    if re.search(r'(?im)^\s*Disallow:\s*/\s*$', robots):
        fail('robots.txt: Disallow: / blocks every page')

    if show_list:
        print('indexable pages (%d):' % len(indexable))
        for url in sorted(indexable):
            print('  ' + url)
        print()

    for note in notes:
        print('note: ' + note)
    if errors:
        print('%d problem(s):' % len(errors))
        for msg in errors:
            print('  ' + msg)
        return 1
    print('OK: %d indexable pages, %d sitemap entries, canonicals and links agree.'
          % (len(indexable), len(locs)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
