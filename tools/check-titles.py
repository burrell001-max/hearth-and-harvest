#!/usr/bin/env python3
"""Check that every page has a unique, useful <title>.

Walks the English pages at the repository root and in blog/, plus every page
in the nine language folders. It fails when:

  * two pages share the same title;
  * a page has no title or an empty title;
  * a title is longer than 65 characters;
  * a translated page still uses its English page's title;
  * a title lacks the brand "Hearth & Harvest";
  * <title>, og:title, twitter:title or the page JSON-LD name/headline differ.

Titles under 20 characters are reported as warnings.

Usage: python tools/check-titles.py
"""
import collections
import html
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from titles import (BRAND, LANGS, MAX_LEN, SUFFIX, PAGE_TYPES,
                    extract_title, plain_title)  # noqa: E402

TITLE_TAG = re.compile(r'<title\b[^>]*>(.*?)</title>', re.I | re.S)
OG_TITLE = re.compile(
    r'<meta\s+property="og:title"\s+content="([^"]*)"\s*/?>', re.I)
TW_TITLE = re.compile(
    r'<meta\s+name="twitter:title"\s+content="([^"]*)"\s*/?>', re.I)
JSONLD = re.compile(
    r'<script\s+type="application/ld\+json">(.*?)</script>', re.I | re.S)


def page_paths():
    out = []
    for name in sorted(os.listdir(ROOT)):
        if not name.endswith('.html'):
            continue
        if name.startswith('google') and name.endswith('.html'):
            continue
        out.append(name)
    blog = os.path.join(ROOT, 'blog')
    if os.path.isdir(blog):
        for name in sorted(os.listdir(blog)):
            if name.endswith('.html'):
                out.append('blog/' + name)
    for lang in LANGS:
        base_dir = os.path.join(ROOT, lang)
        for base, dirs, files in os.walk(base_dir):
            dirs[:] = sorted(d for d in dirs if not d.startswith('.'))
            for name in sorted(files):
                if name.endswith('.html'):
                    out.append(os.path.relpath(os.path.join(base, name), ROOT)
                               .replace(os.sep, '/'))
    return out


def jsonld_titles(text):
    names = []
    for raw in JSONLD.findall(text):
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            if item.get('@type') in PAGE_TYPES:
                if isinstance(item.get('headline'), str):
                    names.append(plain_title(item['headline']))
                elif isinstance(item.get('name'), str):
                    names.append(plain_title(item['name']))
    return names


def main():
    paths = page_paths()
    groups = collections.defaultdict(list)
    problems = []
    warnings = []
    untitled = 0
    for rel in paths:
        full = os.path.join(ROOT, rel)
        with open(full, encoding='utf-8', errors='replace') as handle:
            text = handle.read()
        match = TITLE_TAG.search(text)
        if not match:
            untitled += 1
            problems.append('%s: no <title>' % rel)
            continue
        raw = match.group(1)
        title = plain_title(raw)
        if not title:
            problems.append('%s: empty <title>' % rel)
            continue
        groups[title].append(rel)
        if len(title) > MAX_LEN:
            problems.append('%s: title is %d characters (>%d): %r'
                            % (rel, len(title), MAX_LEN, title))
        if len(title) < 20:
            warnings.append('%s: title is short (%d): %r'
                            % (rel, len(title), title))
        if BRAND not in title:
            problems.append('%s: title has no brand: %r' % (rel, title))
        for line in text.splitlines():
            stripped = line.strip().lower()
            if stripped.startswith('<meta') and (
                    not stripped.endswith('>') or stripped.endswith('>>')):
                problems.append('%s: malformed meta tag: %s'
                                % (rel, line.strip()[:100]))

        og = OG_TITLE.search(text)
        if not og or plain_title(og.group(1)) != title:
            problems.append('%s: og:title does not match <title>' % rel)
        tw = TW_TITLE.search(text)
        if not tw or plain_title(tw.group(1)) != title:
            problems.append('%s: twitter:title does not match <title>' % rel)
        ld_names = jsonld_titles(text)
        if ld_names and title not in ld_names:
            problems.append('%s: JSON-LD name/headline does not match <title>'
                            % rel)

    duplicates = {t: files for t, files in groups.items() if len(files) > 1}
    for title, files in sorted(duplicates.items()):
        problems.append('duplicate title %r on %s'
                        % (title, ', '.join(sorted(files))))

    # A translated page must never reuse its English page's title.
    english = {}
    for rel in paths:
        if '/' in rel:
            continue
        full = os.path.join(ROOT, rel)
        with open(full, encoding='utf-8', errors='replace') as handle:
            english[rel] = plain_title(extract_title(handle.read()))
    for rel in paths:
        if '/' not in rel:
            continue
        first, tail = rel.split('/', 1)
        if first not in LANGS:
            continue
        with open(os.path.join(ROOT, rel), encoding='utf-8',
                  errors='replace') as handle:
            title = plain_title(extract_title(handle.read()))
        if title and title == english.get(tail):
            problems.append('%s: reuses the English title %r' % (rel, title))
        if title and not title.endswith(SUFFIX):
            problems.append('%s: translated title has no brand suffix: %r'
                            % (rel, title))
        if title.count(BRAND) > 1:
            problems.append('%s: translated title repeats the brand: %r'
                            % (rel, title))

    print('pages checked: %d' % len(paths))
    print('distinct titles: %d' % len(groups))
    print('duplicate groups: %d' % len(duplicates))
    print('missing titles: %d' % untitled)
    print('empty titles: %d' % sum(1 for p in problems if 'empty <title>' in p))
    print('over-long titles: %d'
          % sum(1 for p in problems if 'title is ' in p and 'characters' in p))
    print('meta mismatches: %d'
          % sum(1 for p in problems if 'does not match' in p))
    print('short-title warnings: %d' % len(warnings))
    for warning in warnings[:20]:
        print('  warning:', warning)
    print('problems: %d' % len(problems))
    for problem in problems[:80]:
        print('  -', problem)
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
