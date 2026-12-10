#!/usr/bin/env python3
"""Keep the AdSense loader script directly before the closing </head> tag.

The Google snippet must sit "just before the closing </head> tag". This tool
moves an existing loader to the last item in <head>, and merges duplicate
copies into one. It never adds a loader to a page that has none, so pages where
the loader was taken out stay as they are. It is safe to run again: a page that
already has the loader in the right place is left alone.

    python tools/adsense_loader_head.py            # move the loader
    python tools/adsense_loader_head.py --check    # report only, change nothing
    python tools/adsense_loader_head.py --prune    # drop loaders the last
                                                   # commit does not have

Pages without a <head> tag are skipped, as are node_modules, the tools folder
and test fixtures. Nothing else in the page is touched.

Pages that carry a `<meta name="robots" content="noindex">` tag are skipped too.
tools/translations-toggle.py puts that tag on the nine language folders and
takes the loader off them, so adding the loader back here would put AdSense on
pages the review should not see.
"""

import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LOADER = ('<script async src="https://pagead2.googlesyndication.com/pagead/'
          'js/adsbygoogle.js?client=ca-pub-5783852883880667" '
          'crossorigin="anonymous"></script>')

LOADER_RE = re.compile(r'[ \t]*<script\b[^>]*src="[^"]*pagead2\.'
                       r'googlesyndication\.com[^"]*"[^>]*>\s*</script>[ \t]*'
                       r'\r?\n?', re.I)

SKIP_DIRS = {'node_modules', '.git', 'tools', 'test', 'tests', 'fixtures',
             'assets'}

NOINDEX = re.compile(r'<meta\s+name="robots"[^>]*noindex', re.I)


def pages():
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = sorted(d for d in dirs
                         if d not in SKIP_DIRS and not d.startswith('.'))
        for name in sorted(files):
            if name.endswith('.html'):
                yield os.path.join(base, name)


def load(path):
    with open(path, encoding='utf-8', newline='') as handle:
        return handle.read()


def save(path, text):
    with open(path, 'w', encoding='utf-8', newline='') as handle:
        handle.write(text)


def rel(path):
    return os.path.relpath(path, ROOT).replace(os.sep, '/')


def fix(text):
    """Return (text, changed). One loader, as the last thing in <head>.

    A page with no loader is returned untouched.
    """
    if '<head' not in text.lower() or '</head>' not in text.lower():
        return text, False
    if not LOADER_RE.search(text):
        return text, False
    nl = '\r\n' if '\r\n' in text else '\n'
    current = text
    body = LOADER_RE.sub('', current)
    idx = body.lower().index('</head>')
    before, after = body[:idx], body[idx:]
    before = before.rstrip(' \t')
    if not before.endswith('\n'):
        before += nl
    updated = before + LOADER + nl + after
    return updated, updated != current


def check(text):
    """Return a list of problems with the loader position."""
    if '<head' not in text.lower() or '</head>' not in text.lower():
        return []
    problems = []
    count = LOADER_RE.findall(text)
    if not count:
        return []
    if len(count) != 1:
        problems.append('%d loader scripts (want 1)' % len(count))
    idx = text.lower().index('</head>')
    tail = text[:idx].rstrip(' \t\r\n')
    if not tail.endswith('</script>') or 'adsbygoogle.js' not in tail[-400:]:
        problems.append('loader is not the last item in <head>')
    return problems


def head_text(path):
    """The committed version of a page, or '' when it is not committed."""
    result = subprocess.run(['git', 'show', 'HEAD:%s' % rel(path)], cwd=ROOT,
                            capture_output=True, text=True)
    return result.stdout if result.returncode == 0 else ''


def prune():
    """Remove loaders from pages whose committed version has none."""
    dropped = 0
    for path in pages():
        text = load(path)
        if not LOADER_RE.search(text):
            continue
        if LOADER_RE.search(head_text(path)):
            continue
        save(path, LOADER_RE.sub('', text))
        dropped += 1
    print('loaders dropped from pages that had none: %d' % dropped)


def main(argv):
    if '--prune' in argv:
        prune()
        return 0
    only_check = '--check' in argv
    moved = 0
    problems = 0
    checked = 0
    skipped = 0
    for path in pages():
        text = load(path)
        if '<head' not in text.lower():
            continue
        if NOINDEX.search(text):
            skipped += 1
            continue
        checked += 1
        if only_check:
            found = check(text)
            if found:
                problems += 1
                print('%s: %s' % (rel(path), '; '.join(found)))
            continue
        updated, changed = fix(text)
        if changed:
            save(path, updated)
            moved += 1
    if only_check:
        print('pages checked: %d | problems: %d | noindex pages skipped: %d'
              % (checked, problems, skipped))
        return 1 if problems else 0
    print('pages checked: %d | loader moved: %d | noindex pages skipped: %d'
          % (checked, moved, skipped))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
