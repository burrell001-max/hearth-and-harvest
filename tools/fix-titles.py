#!/usr/bin/env python3
"""Write the curated page titles into the i18n page packs and check them.

The translated page packs in i18n/pages/ carry a meta.title that the static
builder writes into <title>, og:title, twitter:title and the page JSON-LD.
This tool applies i18n/titles.json to every pack, sets ogTitle and twitterTitle
to the same value, and fails if a title is empty, longer than 65 characters,
missing the brand, equal to its English page's title, or shared with another
page.

Usage: python tools/fix-titles.py [--check]
"""
import glob
import html
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from titles import (BRAND, LANGS, MAX_LEN, SUFFIX, extract_title,
                    load_overrides, plain_title)  # noqa: E402


def read(path):
    with open(path, encoding='utf-8') as handle:
        return handle.read()


def english_titles():
    titles = {}
    names = [n for n in sorted(os.listdir(ROOT)) if n.endswith('.html')]
    blog = os.path.join(ROOT, 'blog')
    if os.path.isdir(blog):
        names += ['blog/' + n for n in sorted(os.listdir(blog))
                  if n.endswith('.html')]
    for rel in names:
        if rel.startswith('google') and rel.endswith('.html'):
            continue
        titles[rel[:-5].replace('/', '-')] = extract_title(read(os.path.join(ROOT, rel)))
    return titles


def main():
    check = '--check' in sys.argv[1:]
    overrides = load_overrides()
    en = english_titles()
    problems = []
    titles = {}
    changed = 0

    for lang in LANGS:
        for path in sorted(glob.glob(os.path.join(
                ROOT, 'i18n', 'pages', '*.%s.json' % lang))):
            base = os.path.basename(path)
            slug = base[:-len('.%s.json' % lang)]
            with open(path, encoding='utf-8') as handle:
                pack = json.load(handle)
            meta = pack.setdefault('meta', {})
            current = plain_title(meta.get('title', ''))
            override = plain_title(overrides.get(lang, {}).get(slug, ''))
            wanted = override or current
            if not wanted:
                problems.append('%s/%s: empty title' % (lang, slug))
                continue
            if override:
                if not override.endswith(SUFFIX):
                    problems.append('%s/%s: override has no brand suffix: %r'
                                    % (lang, slug, override))
                if override.count(BRAND) != 1:
                    problems.append('%s/%s: override must name the brand once: %r'
                                    % (lang, slug, override))
            stored = html.escape(wanted, quote=False)
            before = (meta.get('title'), meta.get('ogTitle'),
                      meta.get('twitterTitle'))
            after = (stored, stored, stored)
            if before != after:
                meta['title'], meta['ogTitle'], meta['twitterTitle'] = after
                changed += 1
                if not check:
                    with open(path, 'w', encoding='utf-8', newline='\n') as handle:
                        json.dump(pack, handle, ensure_ascii=False,
                                  separators=(',', ':'))
            key = (lang, slug)
            titles.setdefault(wanted, []).append('%s/%s' % (lang, slug))
            if len(wanted) > MAX_LEN:
                problems.append('%s/%s: %d characters: %r'
                                % (lang, slug, len(wanted), wanted))
            if len(wanted) < 20:
                problems.append('%s/%s: too short (%d): %r'
                                % (lang, slug, len(wanted), wanted))
            if BRAND not in wanted:
                problems.append('%s/%s: no brand: %r' % (lang, slug, wanted))
            if wanted == en.get(slug):
                problems.append('%s/%s: still the English title: %r'
                                % (lang, slug, wanted))

    # English titles use the same uniqueness rule.
    all_titles = dict(titles)
    for slug, title in en.items():
        if title:
            all_titles.setdefault(title, []).append('en/' + slug)
    for title, where in sorted(all_titles.items()):
        if len(where) > 1:
            problems.append('duplicate title %r on %s'
                            % (title, ', '.join(sorted(where))))

    print('packs updated: %d' % changed)
    print('problems: %d' % len(problems))
    for problem in problems[:60]:
        print('  -', problem)
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
