#!/usr/bin/env python3
"""Set dateModified and sitemap lastmod for the pages that really changed.

Reads `git diff --name-only HEAD` (plus untracked files given on the command
line), writes today's date into the Recipe `dateModified` of each changed
recipe page, and copies each page's own dateModified into its `sitemap.xml`
entry. Pages that are not in the diff are left alone, and `datePublished` is
never touched.

Usage:
    python tools/update-dates.py --date 2026-12-10 --check
    python tools/update-dates.py --date 2026-12-10
    python tools/update-dates.py --date 2026-12-10 index.html about.html
"""

import datetime
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = 'https://hearth-and-harvest.xyz'
DATE_RE = re.compile(r'"dateModified":\s*"(\d{4}-\d{2}-\d{2})"')


def read(path):
    with open(path, encoding='utf-8') as handle:
        return handle.read()


def write(path, text):
    with open(path, 'w', encoding='utf-8', newline='') as handle:
        handle.write(text)


def changed_files(extra):
    try:
        out = subprocess.run(['git', 'diff', '--name-only', 'HEAD'], cwd=ROOT,
                             capture_output=True, text=True, check=True).stdout
    except subprocess.CalledProcessError:
        out = ''
    names = [line.strip() for line in out.splitlines() if line.strip()]
    names += extra
    return sorted({name for name in names if name.endswith('.html')
                   and '/' not in name})


def main():
    args = sys.argv[1:]
    check = '--check' in args
    date = datetime.date.today().isoformat()
    for index, arg in enumerate(args):
        if arg == '--date' and index + 1 < len(args):
            date = args[index + 1]
    names = changed_files([a for a in args if a.endswith('.html')])
    if not names:
        print('no changed pages')
        return 0

    sitemap_path = os.path.join(ROOT, 'sitemap.xml')
    sitemap = read(sitemap_path)
    touched = []
    for name in names:
        path = os.path.join(ROOT, name)
        body = read(path)
        if DATE_RE.search(body):
            if check:
                if DATE_RE.search(body).group(1) != date:
                    touched.append('%s (dateModified is not %s)' % (name, date))
                continue
            body = DATE_RE.sub('"dateModified": "%s"' % date, body, count=1)
            write(path, body)
            touched.append(name)

    for name in names:
        path = os.path.join(ROOT, name)
        body = read(path)
        match = DATE_RE.search(body)
        stamp = match.group(1) if match else date
        pattern = re.compile(r'(<loc>%s/%s</loc>\s*<lastmod>)([^<]*)(</lastmod>)'
                             % (re.escape(BASE), re.escape(name)))
        if not pattern.search(sitemap):
            if check:
                touched.append('%s (no sitemap entry)' % name)
            continue
        sitemap = pattern.sub(lambda m: m.group(1) + stamp + m.group(3),
                              sitemap, count=1)

    if not check:
        write(sitemap_path, sitemap)
    print('pages dated %s: %d' % (date, len(names)))
    if check:
        print('problems:', len(touched))
        for item in touched:
            print('  -', item)
        return 1 if touched else 0
    for name in touched:
        print('  -', name)
    return 0


if __name__ == '__main__':
    sys.exit(main())
