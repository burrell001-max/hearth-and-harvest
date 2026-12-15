#!/usr/bin/env python3
"""Normalise internal links and hreflang URLs (one-time maintenance script).

1. An <a> that points at ``index.html`` (``index.html``, ``../index.html``,
   ``index.html#recipes`` ...) becomes the folder URL: ``/``, ``/es/``,
   ``/blog/``. A folder URL is the address the page's canonical tag names, so
   the link skips the duplicate ``/index.html`` document.
2. A translated hreflang that was built by joining the language code to the
   page name (``/esabout.html``) becomes ``/es/about.html``.

Safe to run twice: the second run changes nothing.
"""

import os
import posixpath
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANCHOR = re.compile(r'(<a\b[^>]*?\bhref=)(["\'])([^"\']*)\2', re.I)
CANON = re.compile(r'(<link\b[^>]*\brel=["\']alternate["\'][^>]*\bhref=)(["\'])([^"\']*)\2', re.I)
LANG_CODE = re.compile(r'^https://hearth-and-harvest\.xyz/(es|fr|de|pt|it|nl|ja|ko|ar)'
                       r'([a-z0-9-]+\.html)$', re.I)
INDEX = re.compile(r'^(?P<pre>(?:\.{1,2}/)*)index\.html(?P<hash>#[^"\']*)?$', re.I)

changed = []


def page_files():
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in ('.git', 'tools', 'scripts',
                                               'node_modules', '.github')]
        for name in files:
            if name.endswith('.html'):
                yield os.path.join(base, name)


def folder_url(folder, hash_part):
    """root-relative URL of the folder index"""
    clean = posixpath.normpath(folder) if folder not in ('', '.') else '.'
    if clean in ('.', '/'):
        return '/' + hash_part
    return '/' + clean.strip('/') + '/' + hash_part


def fix_links(html, page_dir):
    def anchor(match):
        head, quote, href = match.groups()
        m = INDEX.match(href)
        if not m:
            return match.group(0)
        folder = posixpath.join(page_dir, m.group('pre') or '.')
        return '%s%s%s%s' % (head, quote, folder_url(folder, m.group('hash') or ''), quote)
    return ANCHOR.sub(anchor, html)


def fix_hreflang(html):
    def link(match):
        head, quote, href = match.groups()
        m = LANG_CODE.match(href)
        if not m:
            return match.group(0)
        # only a glued prefix (esabout.html): the page without the code must
        # exist, or the code is just the first letters of the name (dessert)
        if not os.path.isfile(os.path.join(ROOT, m.group(2))):
            return match.group(0)
        return '%s%shttps://hearth-and-harvest.xyz/%s/%s%s' % (
            head, quote, m.group(1), m.group(2), quote)
    return CANON.sub(link, html)


def main():
    for path in sorted(page_files()):
        rel = os.path.relpath(path, ROOT).replace(os.sep, '/')
        page_dir = posixpath.dirname(rel)
        text = open(path, encoding='utf-8', newline='').read()
        new = fix_hreflang(fix_links(text, page_dir))
        new = new.replace('href="https://hearth-and-harvest.xyz/es"',
                          'href="https://hearth-and-harvest.xyz/es/"')
        if new != text:
            open(path, 'w', encoding='utf-8', newline='').write(new)
            changed.append(rel)
    print('updated %d file(s)' % len(changed))
    for rel in changed:
        print('  ' + rel)
    return 0


if __name__ == '__main__':
    sys.exit(main())
