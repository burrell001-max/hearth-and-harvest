#!/usr/bin/env python3
"""Insert the language dropdown and the footer social row into every page.

The dropdown markup is static so it is visible before any script runs; the
language engine repopulates the options with the languages that have packs.
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_PAGES = {'googled689e5fb78af45db.html', 'recipe-template.html'}

LANGS = [('en', 'English'), ('es', 'Espa\u00f1ol'), ('fr', 'Fran\u00e7ais'),
         ('de', 'Deutsch'), ('pt', 'Portugu\u00eas'), ('it', 'Italiano'),
         ('nl', 'Nederlands'), ('ja', '\u65e5\u672c\u8a9e'),
         ('ko', '\ud55c\uad6d\uc5b4'), ('ar', '\u0627\u0644\u0639\u0631\u0628\u064a\u0629')]

SELECT = ('  <select id="langSelect" class="lang-select" aria-label="Language">\n' +
          ''.join('    <option value="%s">%s</option>\n' % (code, label) for code, label in LANGS) +
          '  </select>\n')

SOCIAL = ('      <nav class="footer-social" aria-label="Hearth &amp; Harvest on social media">\n'
          '        <a href="https://www.facebook.com/AmazeCentral1" target="_blank" rel="noopener noreferrer" aria-label="Hearth &amp; Harvest on Facebook (opens in a new tab)">Facebook</a>\n'
          '        <a href="https://www.pinterest.com/FashionTrendsforward/" target="_blank" rel="noopener noreferrer" aria-label="Hearth &amp; Harvest on Pinterest (opens in a new tab)">Pinterest</a>\n'
          '        <a href="https://www.instagram.com/amazing_top_deals/" target="_blank" rel="noopener noreferrer" aria-label="Hearth &amp; Harvest on Instagram (opens in a new tab)">Instagram</a>\n'
          '      </nav>\n')

CSS = ('        header select.lang-select { margin-left: 20px; border: 1px solid #e6ded3; background: #fff;\n'
       '            color: var(--text-dark, #2f2a26); border-radius: 8px; padding: 6px 8px; font: inherit;\n'
       '            font-size: .82rem; cursor: pointer; }\n'
       '        header select.lang-select:focus-visible { outline: 2px solid var(--primary, #b5651d); outline-offset: 2px; }\n'
       '        footer .footer-social { margin-top: 14px; }\n'
       '        footer .footer-social a { margin: 0 10px; }\n'
       '        html[dir="rtl"] body { direction: rtl; }\n'
       '        html[dir="rtl"] header nav a { margin-left: 0; margin-right: 20px; }\n')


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
    changed = 0
    for rel in pages():
        path = os.path.join(ROOT, rel)
        source = open(path, encoding='utf-8', errors='replace').read()
        updated = source
        if 'id="langSelect"' not in updated and '</header>' in updated:
            updated = updated.replace('</header>', SELECT + '</header>', 1)
        if 'lang-select' not in source and '</style>' in updated:
            updated = updated.replace('</style>', CSS + '    </style>', 1)
        if 'footer-social' not in updated and '</footer>' in updated:
            updated = updated.replace('</footer>', SOCIAL + '    </footer>', 1)
        if updated != source:
            with open(path, 'w', encoding='utf-8', newline='') as handle:
                handle.write(updated)
            changed += 1
    print('pages updated:', changed)
    return 0


if __name__ == '__main__':
    sys.exit(main())
