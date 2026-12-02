#!/usr/bin/env python3
"""Wire the language layer into every page (idempotent).

Adds the three i18n scripts just before </body> on every page, with the correct
relative prefix for pages inside sub folders such as blog/.
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_PAGES = {'googled689e5fb78af45db.html', 'recipe-template.html'}
VERSION = '20261205'


def pages():
    out = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if not d.startswith('.') and d not in
                   ('node_modules', 'i18n', 'es', 'fr', 'de', 'pt', 'it', 'nl', 'ja', 'ko', 'ar')]
        for name in files:
            if name.endswith('.html') and name not in SKIP_PAGES:
                out.append(os.path.relpath(os.path.join(base, name), ROOT).replace(os.sep, '/'))
    return sorted(out)


def main():
    changed = already = 0
    for rel in pages():
        path = os.path.join(ROOT, rel)
        source = open(path, encoding='utf-8', errors='replace').read()
        if 'site-i18n.js' in source:
            already += 1
            continue
        prefix = '../' * rel.count('/')
        snippet = (
            '<script src="%si18n-languages.js?v=%s"></script>\n'
            '<script src="%si18n-chrome.js?v=%s"></script>\n'
            '<script src="%ssite-i18n.js?v=%s"></script>\n'
            % (prefix, VERSION, prefix, VERSION, prefix, VERSION))
        if '</body>' not in source:
            print('WARNING: no </body> in', rel)
            continue
        with open(path, 'w', encoding='utf-8', newline='') as handle:
            handle.write(source.replace('</body>', snippet + '</body>', 1))
        changed += 1
    print('wired: %d pages | already wired: %d' % (changed, already))
    return 0


if __name__ == '__main__':
    sys.exit(main())
