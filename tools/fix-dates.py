#!/usr/bin/env python3
"""Make the publish dates on the English pages consistent.

SITE_LAUNCH_DATE below is the day this site first went public. If the real
first-publication date is different, change this one line and run the script
again.

Rules the script applies:

  - any datePublished earlier than SITE_LAUNCH_DATE becomes SITE_LAUNCH_DATE;
  - dateModified is never changed;
  - a visible "Published" or "Updated" date that contradicts the structured
    data is rewritten to match it. Visible text that already agrees is left
    alone and reported.

Usage:

    python tools/fix-dates.py            # apply
    python tools/fix-dates.py --check    # report only, change nothing
"""

import datetime
import json
import os
import re
import sys

# The site's first-publication date. Change this if the real date differs.
SITE_LAUNCH_DATE = "2026-11-26"

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LD_BLOCK = re.compile(r'(<script type="application/ld\+json">\s*)(.*?)'
                      r'(\s*</script>)', re.S)
PUBLISHED = re.compile(r'"datePublished":\s*"([^"]+)"')
MODIFIED = re.compile(r'"dateModified":\s*"([^"]+)"')
VISIBLE = re.compile(r'\b(Published|Updated)\b[:\s]*(\d{1,2} '
                     r'[A-Z][a-z]+ \d{4})')
MONTHS = ('January', 'February', 'March', 'April', 'May', 'June', 'July',
          'August', 'September', 'October', 'November', 'December')


def english_pages():
    paths = []
    for name in sorted(os.listdir(ROOT)):
        if name.endswith('.html'):
            paths.append(name)
    blog = os.path.join(ROOT, 'blog')
    if os.path.isdir(blog):
        for name in sorted(os.listdir(blog)):
            if name.endswith('.html'):
                paths.append('blog/' + name)
    return paths


def load(name):
    with open(os.path.join(ROOT, name), encoding='utf-8', newline='') as handle:
        return handle.read()


def save(name, text):
    with open(os.path.join(ROOT, name), 'w', encoding='utf-8',
              newline='') as handle:
        handle.write(text)


def visible_date(value):
    """'2026-11-26' -> '26 November 2026'."""
    day = datetime.date.fromisoformat(value)
    return '%d %s %d' % (day.day, MONTHS[day.month - 1], day.year)


def fix_block(block):
    """Return (block, published values, modified values) with the rules applied."""
    published = PUBLISHED.findall(block)
    modified = MODIFIED.findall(block)

    changed = False
    if published and max(published) < SITE_LAUNCH_DATE:
        block = PUBLISHED.sub('"datePublished": "%s"' % SITE_LAUNCH_DATE, block)
        published = [SITE_LAUNCH_DATE for _ in published]
        changed = True

    return block, published, modified, changed


def check_visible(name, text, published, modified, apply_fix):
    """Report visible Published/Updated dates; fix any that contradict JSON-LD."""
    notes = []
    want = {}
    if published:
        want['Published'] = visible_date(max(published))
    if modified:
        want['Updated'] = visible_date(max(modified))
    head, sep, body = text.partition('</head>')
    if not sep:
        return text, notes
    for match in VISIBLE.finditer(body):
        label, shown = match.group(1), match.group(2)
        expected = want.get(label)
        if expected is None:
            notes.append('%s: visible "%s %s" (no matching JSON-LD value)'
                         % (name, label, shown))
            continue
        if shown == expected:
            notes.append('%s: visible "%s %s" matches JSON-LD'
                         % (name, label, shown))
        else:
            notes.append('%s: visible "%s %s" contradicts JSON-LD %s'
                         % (name, label, shown, expected))
            if apply_fix:
                body = body.replace('%s %s' % (label, shown),
                                    '%s %s' % (label, expected))
    return head + sep + body, notes


def main(argv):
    apply_fix = '--check' not in argv
    changed = []
    scanned = 0
    fixed_pages = 0
    notes = []
    for name in english_pages():
        text = load(name)
        if '<script type="application/ld+json">' not in text:
            continue
        scanned += 1
        published, modified = [], []
        pieces = []
        last = 0
        touched = False
        for match in LD_BLOCK.finditer(text):
            body = match.group(2)
            try:
                json.loads(body)
            except json.JSONDecodeError as error:
                notes.append('%s: structured data not valid JSON (%s), skipped'
                             % (name, error))
                continue
            new_body, pub, mod, changed_block = fix_block(body)
            published += pub
            modified += mod
            if changed_block:
                touched = True
                pieces.append(text[last:match.start(2)])
                pieces.append(new_body)
                last = match.end(2)
        if touched:
            pieces.append(text[last:])
            text = ''.join(pieces)
            if apply_fix:
                save(name, text)
            changed.append(name)
            fixed_pages += 1
        text, page_notes = check_visible(name, text, published, modified,
                                         apply_fix)
        if page_notes and apply_fix:
            save(name, text)
        notes += page_notes

    print('launch date: %s' % SITE_LAUNCH_DATE)
    print('pages with structured data scanned: %d' % scanned)
    print('pages with datePublished moved to the launch date: %d'
          % fixed_pages)
    for name in changed:
        print('  -', name)
    print('visible date text found: %d' % len(notes))
    for note in notes:
        print('  -', note)
    if not apply_fix:
        print('check only: no file written')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
