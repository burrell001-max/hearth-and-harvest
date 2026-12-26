#!/usr/bin/env python3
"""Collect recipe metadata for the announcement workflow.

Usage: python newsletter/collect_recipes.py recipe-one.html recipe-two.html

Prints JSON for the Worker admin endpoint. Reads only the named pages; prints
no secrets and no subscriber data.
"""

import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LD_RE = re.compile(r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>', re.S | re.I)
PATH_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9-]{0,120}\.html$')


def clean(value):
    value = re.sub(r'<[^>]+>', ' ', str(value or ''))
    value = value.replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>')
    value = value.replace('&#39;', "'").replace('&quot;', '"').replace('&nbsp;', ' ')
    return re.sub(r'\s+', ' ', value).strip()


def h1_from(html):
    m = re.search(r'<h1\b[^>]*>(.*?)</h1>', html, re.S | re.I)
    if not m:
        return ''
    text = clean(m.group(1))
    text = re.sub(r'\s*\|\s*Hearth & Harvest\s*$', '', text)
    text = re.sub(r'\s+(Recipe|Receta)$', '', text, flags=re.I)
    return text.strip()


def recipe_from(path):
    with open(path, encoding='utf-8') as handle:
        html = handle.read()
    heading = h1_from(html)
    for block in LD_RE.findall(html):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        items = data.get('@graph') if isinstance(data, dict) and '@graph' in data else [data]
        if isinstance(items, dict):
            items = [items]
        for item in items or []:
            if isinstance(item, dict) and item.get('@type') == 'Recipe':
                name = heading or clean(item.get('name'))
                return name, clean(item.get('description'))
    return heading or None, None


def main(argv):
    if not argv:
        print('Give at least one recipe page, for example: garlic-oil-pasta.html', file=sys.stderr)
        return 2
    out = []
    for raw in argv:
        page = raw.strip().lstrip('/')
        if not PATH_RE.match(page):
            print('Not a recipe page file name: %s' % raw, file=sys.stderr)
            return 2
        en_path = os.path.join(ROOT, page)
        if not os.path.isfile(en_path):
            print('No such page: %s' % raw, file=sys.stderr)
            return 2
        title, description = recipe_from(en_path)
        if not title:
            print('No Recipe data on: %s' % raw, file=sys.stderr)
            return 2
        item = {'path': page, 'title': title, 'description': description[:500]}
        es_path = os.path.join(ROOT, 'es', page)
        if os.path.isfile(es_path):
            es_title, es_desc = recipe_from(es_path)
            if es_title:
                item['path_es'] = page
                item['title_es'] = es_title
                item['description_es'] = (es_desc or '')[:500]
        out.append(item)
    print(json.dumps({'recipes': out}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
