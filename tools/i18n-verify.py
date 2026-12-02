#!/usr/bin/env python3
"""Verify the generated language layer (run after tools/i18n-build.py)."""

import json
import os
import re
import sys
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
        "meta", "param", "source", "track", "wbr"}
SKIP_PAGES = {'googled689e5fb78af45db.html', 'recipe-template.html', '404.html'}
LANGS = ['es', 'fr', 'de', 'pt', 'it', 'nl', 'ja', 'ko', 'ar']
SWITCHER_RE = re.compile(r'(?is)\s*<select\b[^>]*langSelect[^>]*>.*?</select>')


class Balance(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.errors = []

    def handle_starttag(self, tag, attrs):
        if tag in VOID:
            return
        self.stack.append((tag, self.getpos()[0]))

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if not self.stack:
            self.errors.append('stray </%s> line %d' % (tag, self.getpos()[0]))
            return
        if self.stack[-1][0] == tag:
            self.stack.pop()
            return
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                self.errors.append('</%s> line %d closed over %s'
                                   % (tag, self.getpos()[0],
                                      [t for t, _ in self.stack[i + 1:]]))
                del self.stack[i:]
                return
        self.errors.append('unmatched </%s> line %d' % (tag, self.getpos()[0]))


def skeleton(fragment):
    out = []
    for tag in re.findall(r'(?s)<[^>]+>', fragment):
        name = re.match(r'</?\s*([a-zA-Z0-9:-]+)', tag)
        attrs = sorted(a.lower() for a in re.findall(r'([\w:-]+)\s*=\s*"', tag))
        out.append((name.group(1).lower() if name else '?', tuple(attrs)))
    return out


def pages():
    out = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if not d.startswith('.') and d not in
                   ('node_modules', 'i18n', 'es', 'fr', 'de', 'pt', 'it', 'nl', 'ja', 'ko', 'ar')]
        for name in files:
            if not name.endswith('.html') or name in SKIP_PAGES:
                continue
            out.append(os.path.relpath(os.path.join(base, name), ROOT).replace(os.sep, '/'))
    return sorted(out)


def slug_of(name):
    return name[:-5].replace('/', '-')


def page_sections(source):
    source = SWITCHER_RE.sub('', source)
    out = []
    head = re.search(r'(?is)<header\b[^>]*>(.*?)</header>', source)
    if head:
        out.append(('header', head.group(1)))
    main = re.search(r'(?is)<main\b[^>]*>(.*?)</main>', source)
    if main:
        out.append(('main', main.group(1)))
    foot = re.search(r'(?is)<footer\b[^>]*>(.*?)</footer>', source)
    if foot:
        out.append(('footer', foot.group(1)))
    return out


def main():
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    problems = []
    checked = 0
    names = pages()
    for name in names:
        source = open(os.path.join(ROOT, name), encoding='utf-8', errors='replace').read()
        if 'lang-switch.js' not in source:
            problems.append('%s: language switcher not wired' % name)
        if 'id="langSelect"' not in source:
            problems.append('%s: no language dropdown' % name)
        balance = Balance()
        balance.feed(source)
        balance.close()
        if balance.errors or balance.stack:
            problems.append('%s: HTML not balanced %s %s'
                            % (name, balance.errors, [t for t, _ in balance.stack]))

        sections = page_sections(source)
        expected = {sel: skeleton(fragment) for sel, fragment in sections}
        english = dict(sections)
        for lang in LANGS:
            path = os.path.join(ROOT, 'i18n', 'pages', '%s.%s.json' % (slug_of(name), lang))
            if not os.path.exists(path):
                problems.append('%s: missing pack %s' % (name, lang))
                continue
            try:
                pack = json.load(open(path, encoding='utf-8'))
            except Exception as error:
                problems.append('%s.%s: bad JSON (%s)' % (name, lang, error))
                continue
            checked += 1
            if not pack.get('meta') or not pack.get('sections'):
                problems.append('%s.%s: pack missing meta or sections' % (name, lang))
            for section in pack.get('sections', []):
                sel, body = section.get('sel'), section.get('html', '')
                if re.search(r'\[\[\s*\d+\s*\]\]', body):
                    problems.append('%s.%s: token leaked in %s' % (name, lang, sel))
                if sel in expected and skeleton(body) != expected[sel]:
                    problems.append('%s.%s: tag skeleton changed in %s' % (name, lang, sel))
                if sel in english and body.strip() == english[sel].strip():
                    problems.append('%s.%s: %s not translated' % (name, lang, sel))

    print('pages checked: %d | packs checked: %d' % (len(names), checked))
    print('problems: %d' % len(problems))
    for problem in problems[:60]:
        print('  -', problem)
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
