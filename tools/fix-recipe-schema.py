#!/usr/bin/env python3
"""Correct Recipe structured data on every recipe page.

- totalTime = prepTime + cookTime (recipes with no cook step use prepTime).
- Every Recipe gets datePublished (first git commit) and dateModified (today).

Run from the repository root:

    python tools/fix-recipe-schema.py [--check]
"""

import datetime
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LD_RE = re.compile(r'(<script type="application/ld\+json">\s*)(\{.*?\})(\s*</script>)', re.S)
RECIPE_HINT = '"@type": "Recipe"'
MODIFIED = datetime.date.today().isoformat()


def minutes(value):
    if not value:
        return 0
    match = re.fullmatch(r'PT(?:(\d+)H)?(?:(\d+)M)?', value)
    if not match:
        raise ValueError('bad duration %r' % value)
    return int(match.group(1) or 0) * 60 + int(match.group(2) or 0)


def duration(total):
    hours, mins = divmod(total, 60)
    if hours and mins:
        return 'PT%dH%dM' % (hours, mins)
    if hours:
        return 'PT%dH' % hours
    return 'PT%dM' % mins


def published_date(path):
    try:
        out = subprocess.run(
            ['git', 'log', '--diff-filter=A', '--format=%as', '--', path],
            cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
        return out[-1] if out else MODIFIED
    except Exception:
        return MODIFIED


def page_files():
    out = []
    for name in sorted(os.listdir(ROOT)):
        if name.endswith('.html'):
            out.append(name)
    return out


def recipe_block(html):
    for match in LD_RE.finditer(html):
        if RECIPE_HINT not in match.group(2):
            continue
        try:
            data = json.loads(match.group(2))
        except json.JSONDecodeError:
            continue
        if data.get('@type') == 'Recipe':
            return match, data
    return None, None


def patch(block, data, published):
    prep = minutes(data.get('prepTime'))
    cook = minutes(data.get('cookTime'))
    total = duration(prep + cook)

    if '"totalTime"' in block:
        block = re.sub(r'"totalTime":\s*"[^"]*"', '"totalTime": "%s"' % total, block)
    elif '"cookTime"' in block:
        block = re.sub(r'("cookTime":\s*"[^"]*")',
                       r'\1,\n  "totalTime": "%s"' % total, block, count=1)
    else:
        block = re.sub(r'("prepTime":\s*"[^"]*")',
                       r'\1,\n  "totalTime": "%s"' % total, block, count=1)

    if '"datePublished"' not in block:
        block = re.sub(r'("totalTime":\s*"[^"]*")',
                       r'\1,\n  "datePublished": "%s",\n  "dateModified": "%s"'
                       % (published, MODIFIED), block, count=1)
    return block, total, prep, cook


def check_only():
    problems = []
    count = 0
    for name in page_files():
        path = os.path.join(ROOT, name)
        html = open(path, encoding='utf-8', errors='replace').read()
        match, data = recipe_block(html)
        if not data:
            continue
        count += 1
        prep = minutes(data.get('prepTime'))
        cook = minutes(data.get('cookTime'))
        total = minutes(data.get('totalTime'))
        if total != prep + cook:
            problems.append('%s: totalTime %s != prep %s + cook %s'
                            % (name, data.get('totalTime'), data.get('prepTime'),
                               data.get('cookTime')))
        for field in ('datePublished', 'dateModified'):
            value = data.get(field)
            if not value:
                problems.append('%s: missing %s' % (name, field))
            else:
                try:
                    datetime.date.fromisoformat(value)
                except ValueError:
                    problems.append('%s: bad %s %r' % (name, field, value))
        if data.get('datePublished') and data.get('dateModified') \
                and data['datePublished'] > data['dateModified']:
            problems.append('%s: published after modified' % name)
    print('recipes checked: %d | problems: %d' % (count, len(problems)))
    for problem in problems[:40]:
        print('  -', problem)
    return 1 if problems else 0


def main():
    if '--check' in sys.argv:
        return check_only()
    changed = 0
    for name in page_files():
        path = os.path.join(ROOT, name)
        html = open(path, encoding='utf-8', errors='replace').read()
        match, data = recipe_block(html)
        if not data:
            continue
        if data.get('datePublished') and data.get('dateModified') \
                and minutes(data.get('totalTime')) == minutes(data.get('prepTime')) \
                + minutes(data.get('cookTime')):
            continue
        block, total, prep, cook = patch(match.group(2), data, published_date(name))
        html = html[:match.start(2)] + block + html[match.end(2):]
        open(path, 'w', encoding='utf-8', newline='').write(html)
        changed += 1
        print('%-46s prep %-6s cook %-6s total %s' % (name, data.get('prepTime'),
                                                      data.get('cookTime', '-'), total))
    print('pages updated: %d' % changed)
    return check_only()


if __name__ == '__main__':
    sys.exit(main())
