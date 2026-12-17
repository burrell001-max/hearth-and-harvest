#!/usr/bin/env python3
"""Insert the AdSense in-feed unit into the site's content feeds.

A feed is a recipe grid (`div.recipe-grid`) or the blog post list
(`ul.post-list`). The block goes after every sixth feed item, at most three
times per page. A feed with fewer than four items gets one unit after its
last item.

Every unit sits in a wrapper with no height. In a grid the wrapper spans the
full row, so the unit is never squeezed into a card cell. No parent of a
wrapper sets a height, a max-height or overflow: hidden.

The function is idempotent: a page that already carries the ad slot is left
alone. The page generators (tools/build-category-pages.py and
tools/i18n-static.py) call `insert_ads` on the document they write, so the
units survive a rebuild.

Usage: python tools/adsense_infeed.py [--check] [--rewrap]
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

AD_BLOCK = '''<div class="ad-label">ADVERTISEMENT</div>
<div class="ad-box">
<script>
  atOptions = {
    'key' : '4c37316dfc102a43b9cc01b45111833c',
    'format' : 'iframe',
    'height' : 250,
    'width' : 300,
    'params' : {}
  };
</script>
<script data-cfasync="false" src="https://bicea.org/22/4c37316dfc102a43b9cc01b45111833c"></script>
</div>'''

SLOT = '4c37316dfc102a43b9cc01b45111833c'
STEP = 6
MAX_ADS = 3
FEEDS = (
    (re.compile(r'<div\b[^>]*class="[^"]*\brecipe-grid\b[^"]*"[^>]*>', re.I), 'div',
     re.compile(r'<a\b[^>]*>\s*<article class="recipe-card">.*?</article>\s*</a>'
                r'|<article class="recipe-card">.*?</article>', re.S)),
    (re.compile(r'<ul\b[^>]*class="[^"]*\bpost-list\b[^"]*"[^>]*>', re.I), 'ul',
     re.compile(r'<li\b[^>]*>.*?</li>', re.S)),
)


def close_of(text, start, tag):
    """Index of the `</tag>` that closes the tag opened just before `start`."""
    pattern = re.compile(r'</?%s\b' % tag, re.I)
    depth = 1
    pos = start
    while True:
        match = pattern.search(text, pos)
        if not match:
            return -1
        if text.startswith('</', match.start()):
            depth -= 1
            if depth == 0:
                return match.start()
        else:
            depth += 1
        pos = match.end()


def ad_for(kind):
    """The block in a height-free wrapper (full-row in a grid feed)."""
    if kind == 'ul':
        return '\n<li class="ad-slot" style="width:100%%">\n%s\n</li>\n' % AD_BLOCK
    return ('\n<div class="ad-slot" style="width:100%;grid-column:1 / -1">\n'
            + AD_BLOCK + '\n</div>\n')


def rewrap(document):
    """Replace bare units from an older run with wrapped ones."""
    for old in ('\n<li>\n%s\n</li>\n' % AD_BLOCK, '\n%s\n' % AD_BLOCK):
        document = document.replace(old, '')
    return insert_ads(document)


def insert_ads(document):
    """Return `document` with in-feed units in its feeds."""
    if SLOT in document:
        return document
    edits = []
    budget = MAX_ADS
    for opener, tag, item in FEEDS:
        for match in opener.finditer(document):
            opening = match.end()
            closing = close_of(document, opening, tag)
            if closing < 0:
                continue
            items = []
            for found in item.finditer(document, opening, closing):
                if found.end() > closing:
                    break
                items.append(found.end())
            if not items or budget <= 0:
                continue
            if len(items) < 4:
                spots = [items[-1]]
            else:
                spots = [items[i - 1] for i in range(STEP, len(items) + 1, STEP)]
            spots = spots[:budget]
            budget -= len(spots)
            for position in spots:
                edits.append((position, ad_for(tag)))
    for position, block in sorted(edits, reverse=True):
        document = document[:position] + block + document[position:]
    return document


def pages():
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if not d.startswith('.') and d != 'node_modules']
        for name in files:
            if name.endswith('.html'):
                path = os.path.join(base, name)
                yield os.path.relpath(path, ROOT).replace(os.sep, '/')


def main():
    check = '--check' in sys.argv[1:]
    changed = []
    problems = []
    for rel in sorted(pages()):
        path = os.path.join(ROOT, rel)
        with open(path, encoding='utf-8') as handle:
            source = handle.read()
        if '<head>' not in source:
            continue
        updated = rewrap(source) if '--rewrap' in sys.argv[1:] else insert_ads(source)
        if updated == source:
            continue
        if updated.count(SLOT) > MAX_ADS:
            problems.append('%s: more than %d units' % (rel, MAX_ADS))
        changed.append(rel)
        if not check:
            with open(path, 'w', encoding='utf-8', newline='') as handle:
                handle.write(updated)
    print('pages with in-feed units added: %d' % len(changed))
    for rel in changed:
        print('  -', rel)
    if problems:
        for problem in problems:
            print('problem:', problem)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
