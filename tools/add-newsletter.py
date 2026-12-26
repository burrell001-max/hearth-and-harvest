#!/usr/bin/env python3
"""Add the email sign-up slot, menu link, stylesheet and script to English and Spanish pages.

Idempotent: running it twice changes nothing. It never touches robots, ads,
canonical links, hreflang links, sitemap.xml or existing page text.

Placements:
  - footer slot on every English and Spanish page (except 404.html)
  - inline slot on the home page and on every recipe page (English and Spanish)
  - a "Get recipe updates" / "Novedades de recetas" link in the top menu that
    goes to the form on that page
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STYLE = '<link rel="stylesheet" href="/newsletter.css">'
SCRIPT = '<script src="/newsletter.js" defer></script>'
FOOTER_SLOT = '<div id="newsletter-footer" class="newsletter-slot" data-newsletter data-placement="footer"></div>'
INLINE_SLOT = '<div id="newsletter" class="newsletter-slot" data-newsletter data-placement="inline"></div>'
RECIPE_RE = re.compile(r'"@type"\s*:\s*"Recipe"')

HEAD_END = re.compile(r'([ \t]*)</head>', re.I)
BODY_END = re.compile(r'([ \t]*)</body>', re.I)
FOOTER_CLOSE = re.compile(r'([ \t]*)</footer>', re.I)
MAIN_CLOSE = re.compile(r'([ \t]*)</main>', re.I)
OLD_FOOTER = '<div class="newsletter-slot" data-newsletter data-placement="footer"></div>'
OLD_INLINE = '<div class="newsletter-slot" data-newsletter data-placement="inline"></div>'
NAV_RE = re.compile(r'(<nav\b[^>]*>)(.*?)([ \t]*</nav>)', re.S | re.I)

LINK_TEXT = {'en': 'Get recipe updates', 'es': 'Novedades de recetas'}


def read(path):
    with open(path, encoding='utf-8', newline='') as handle:
        return handle.read()


def write(path, text):
    with open(path, 'w', encoding='utf-8', newline='') as handle:
        handle.write(text)


def newline_of(text):
    return '\r\n' if '\r\n' in text else '\n'


def pages():
    out = []
    for name in sorted(os.listdir(ROOT)):
        if name.endswith('.html') and name != '404.html':
            out.append(os.path.join(ROOT, name))
    blog = os.path.join(ROOT, 'blog')
    if os.path.isdir(blog):
        for name in sorted(os.listdir(blog)):
            if name.endswith('.html'):
                out.append(os.path.join(blog, name))
    es = os.path.join(ROOT, 'es')
    for base, dirs, files in os.walk(es):
        dirs[:] = sorted(d for d in dirs if not d.startswith('.'))
        for name in sorted(files):
            if name.endswith('.html') and name != '404.html':
                out.append(os.path.join(base, name))
    return out


def is_home(path):
    return os.path.basename(path) == 'index.html' and os.path.dirname(path) in (
        ROOT, os.path.join(ROOT, 'es'))


def is_recipe(path, text):
    return os.path.dirname(path) in (ROOT, os.path.join(ROOT, 'es')) and bool(RECIPE_RE.search(text))


def is_spanish(path):
    es_dir = os.path.join(ROOT, 'es')
    return path == es_dir or path.startswith(es_dir + os.sep)


def patch(path):
    text = read(path)
    nl = newline_of(text)
    original = text
    changed = []

    if 'name="viewport"' not in text and 'viewport' not in text:
        return changed

    if STYLE not in text and '</head>' in text:
        text = HEAD_END.sub(lambda m: m.group(1) + STYLE + nl + m.group(0), text, count=1)
        changed.append('style')

    if OLD_FOOTER in text:
        text = text.replace(OLD_FOOTER, FOOTER_SLOT, 1)
        changed.append('footer-id')
    if OLD_INLINE in text:
        text = text.replace(OLD_INLINE, INLINE_SLOT, 1)
        changed.append('inline-id')

    if 'data-placement="footer"' not in text and '</footer>' in text:
        text = FOOTER_CLOSE.sub(
            lambda m: m.group(1) + '    ' + FOOTER_SLOT + nl + m.group(0), text, count=1)
        changed.append('footer')

    inline_wanted = is_home(path) or is_recipe(path, text)
    if inline_wanted and 'data-placement="inline"' not in text and '</main>' in text:
        text = MAIN_CLOSE.sub(
            lambda m: m.group(1) + '    ' + INLINE_SLOT + nl + m.group(0), text, count=1)
        changed.append('inline')

    if 'nav-newsletter' not in text and '<nav' in text:
        lang = 'es' if is_spanish(path) else 'en'
        has_inline = inline_wanted or 'data-placement="inline"' in text
        href = '#newsletter' if has_inline else '#newsletter-footer'
        link = '<a class="nav-newsletter" href="%s">%s</a>' % (href, LINK_TEXT[lang])

        def add_link(m):
            open_tag, body, close = m.group(1), m.group(2), m.group(3)
            # Match the indentation of the existing menu links.
            last = re.search(r'\r?\n([ \t]*)<a\b[^>]*>[^<]*</a>\s*$', body)
            indent = last.group(1) if last else '            '
            sep = '' if body.endswith(('\n', '\r')) else nl
            return open_tag + body + sep + indent + link + nl + close

        new_text, count = NAV_RE.subn(add_link, text, count=1)
        if count:
            text = new_text
            changed.append('menu')

    # Remove a blank line before the menu link if an earlier run left one.
    cleaned = re.sub(r'(\r?\n)[ \t]*\r?\n([ \t]*<a class="nav-newsletter"[^>]*>)', r'\1\2', text)
    if cleaned != text:
        text = cleaned
        changed.append('menu-cleanup')

    if SCRIPT not in text and '</body>' in text:
        text = BODY_END.sub(lambda m: m.group(1) + SCRIPT + nl + m.group(0), text, count=1)
        changed.append('script')

    if text != original:
        write(path, text)
    return changed


def main():
    total = 0
    details = []
    for path in pages():
        changed = patch(path)
        if changed:
            total += 1
            details.append((os.path.relpath(path, ROOT).replace(os.sep, '/'), changed))
    print('pages updated: %d' % total)
    for rel, changed in details[:30]:
        print('  %s: %s' % (rel, ', '.join(changed)))
    if len(details) > 30:
        print('  ... and %d more' % (len(details) - 30))
    return 0


if __name__ == '__main__':
    sys.exit(main())
