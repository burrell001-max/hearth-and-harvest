#!/usr/bin/env python3
"""Render the nine translated language trees as static, indexable pages.

The English pages stay the source. For every page and every translated
language this writes `<lang>/<page>` from the existing i18n page packs, and
gives each page:

  - its own canonical URL (no more canonical pointing at English),
  - reciprocal hreflang links in the served HTML (x-default -> English),
  - <html lang> and dir="rtl" for Arabic,
  - the translated header/main/footer, with asset paths made root-absolute,
  - the same analytics, consent and page scripts as the English page.

English pages also get the hreflang cluster and a path-based switcher.
Run from the repository root:

    python tools/i18n-static.py          # build
    python tools/i18n-static.py --check  # verify
"""

import datetime
import html
import json
import os
import re
import sys
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from adsense_infeed import insert_ads  # noqa: E402
import titles as title_rules  # noqa: E402

BASE = 'https://hearth-and-harvest.xyz'
LANGS = ['es', 'fr', 'de', 'pt', 'it', 'nl', 'ja', 'ko', 'ar']
RTL = {'ar'}
SKIP = {'404.html', 'googled689e5fb78af45db.html', 'recipe-template.html'}
VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link',
        'meta', 'param', 'source', 'track', 'wbr'}
LAST_MOD = datetime.date.today().isoformat()

NAMES = {'en': 'English', 'es': 'Español', 'fr': 'Français', 'de': 'Deutsch',
         'pt': 'Português', 'it': 'Italiano', 'nl': 'Nederlands',
         'ja': '日本語', 'ko': '한국어', 'ar': 'العربية'}

SWITCHER_RE = re.compile(
    r'\s*<select\b[^>]*(?:id="langSelect"|class="[^"]*lang-select[^"]*")[^>]*>.*?</select>',
    re.S | re.I)
I18N_SCRIPT_RE = re.compile(
    r'\s*<script\b[^>]*src="[^"]*(?:i18n-languages|i18n-chrome|site-i18n)\.js[^"]*"[^>]*>\s*</script>',
    re.I)
ALT_RE = re.compile(r'\s*<link\b[^>]*rel="alternate"[^>]*hreflang="[^"]*"[^>]*>', re.I)
REDIRECT = (
    '<script data-lang-redirect>(function(){var m=/[?&]lang=(en|es|fr|de|pt|it|nl|ja|ko|ar)(?:&|#|$)/'
    '.exec(location.search);if(!m)return;var c=m[1];var p=location.pathname.split("/");'
    'if(p[1]&&["es","fr","de","pt","it","nl","ja","ko","ar"].indexOf(p[1])>=0){p.splice(1,1);}'
    'p=p.join("/")||"/";location.replace((c==="en"?"":"/"+c)+p+location.hash);})();</script>')


def read(path):
    return open(path, encoding='utf-8', errors='replace').read()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, 'w', encoding='utf-8', newline='').write(text)


def pages():
    out = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if not d.startswith('.') and d not in ('node_modules', 'i18n') and d not in LANGS]
        for name in files:
            if not name.endswith('.html') or name in SKIP:
                continue
            rel = os.path.relpath(os.path.join(base, name), ROOT).replace(os.sep, '/')
            if rel in ('404.html', 'googled689e5fb78af45db.html', 'recipe-template.html'):
                continue
            out.append(rel)
    return sorted(out)


def slug(rel):
    return rel[:-5].replace('/', '-')


def page_url(rel, lang='en'):
    """Canonical URL: directory URLs for index pages, file URLs otherwise."""
    tail = rel
    if tail.endswith('index.html'):
        tail = tail[:-len('index.html')]
    if lang == 'en':
        return BASE + '/' + tail
    return BASE + '/' + lang + '/' + tail


def output_rel(rel, lang):
    return lang + '/' + rel


def to_text(value):
    if not value:
        return ''
    text = html.unescape(html.unescape(value))
    text = text.replace('【B】', 'Hearth & Harvest').replace('[[B]]', 'Hearth & Harvest')
    text = text.replace('[[L]]', 'HearthHarvest')
    text = re.sub(r'\[\[\s*\d+\s*\]\]', '', text)
    return text


def esc_text(value):
    return html.escape(to_text(value), quote=False)


def esc_attr(value):
    return html.escape(to_text(value), quote=True)


def fix_entities(fragment):
    """Repair double-escaped entities produced by the translation pipeline."""
    previous = None
    while previous != fragment:
        previous = fragment
        fragment = re.sub(r'&amp;(amp|quot|apos|lt|gt|nbsp|#\d+|#x[0-9a-fA-F]+);',
                          r'&\1;', fragment)
    return fragment.replace('【B】', 'Hearth &amp; Harvest')


def hreflang_block(rel):
    rows = ['<link rel="alternate" hreflang="en" href="%s">' % page_url(rel)]
    for lang in LANGS:
        rows.append('<link rel="alternate" hreflang="%s" href="%s">' % (lang, page_url(rel, lang)))
    rows.append('<link rel="alternate" hreflang="x-default" href="%s">' % page_url(rel))
    return '\n'.join(rows)


def select_html(lang):
    options = []
    for code in ['en'] + LANGS:
        selected = ' selected' if code == lang else ''
        options.append('<option value="%s"%s>%s</option>' % (code, selected, NAMES[code]))
    return ('\n<select id="langSelect" class="lang-select" aria-label="Language">'
            + ''.join(options) + '</select>\n')


def replace_section(document, selector, fragment):
    pattern = re.compile(r'(<%s\b[^>]*>)(.*?)(</%s>)' % (selector, selector), re.S | re.I)
    return pattern.sub(lambda m: m.group(1) + fragment + m.group(3), document, count=1)


def root_paths(document):
    document = re.sub(r'(src|href)="(?:\.\./)*(?:assets)/', r'\1="/assets/', document)
    document = re.sub(r'(src|href)="(?:\.\./)*favicon\.svg"', r'\1="/favicon.svg"', document)
    return document


def add_switcher(document):
    document = I18N_SCRIPT_RE.sub('', document)
    if '/lang-switch.js' not in document:
        document = document.replace('</body>', '<script src="/lang-switch.js"></script>\n</body>')
    return document


def strip_redirect(document):
    document = re.sub(r'\s*<script data-lang-redirect>.*?</script>', '', document, flags=re.S)
    # also remove the pre-static-build variant, including a double insertion
    return re.sub(r'\s*<script>\(function\(\)\{var m=/\[\?&\]lang=.*?</script>',
                  '', document, flags=re.S)


def english_page(rel):
    document = read(os.path.join(ROOT, rel))
    document = strip_redirect(document)
    document = ALT_RE.sub('', document)
    document = re.sub(r'(<link rel="canonical"[^>]*>)', r'\1\n' + hreflang_block(rel), document, count=1)
    document = add_switcher(document)
    document = document.replace('<head>', '<head>\n' + REDIRECT, 1)
    document = title_rules.sync_head(document, title_rules.extract_title(document))
    write(os.path.join(ROOT, rel), insert_ads(document))


def localized_page(rel, lang, pack):
    source = strip_redirect(read(os.path.join(ROOT, rel)))
    document = source
    meta = pack.get('meta') or {}
    translated = {s['sel']: s['html'] for s in pack.get('sections', [])}

    source_title = title_rules.extract_title(source)
    title = title_rules.plain_title(meta.get('title') or '')
    if not title or title == source_title:
        title = title_rules.title_override(lang, slug(rel))
    if not title or title == source_title:
        raise SystemExit('%s/%s: translated title is missing or still English'
                         % (rel, lang))
    description = meta.get('description') or ''
    og_title = title
    og_description = meta.get('ogDescription') or description

    document = re.sub(r'<html lang="en">', '<html lang="%s" dir="%s">'
                      % (lang, 'rtl' if lang in RTL else 'ltr'), document, count=1)
    document = re.sub(r'<title>.*?</title>', '<title>%s</title>' % esc_text(title),
                      document, count=1, flags=re.S)
    document = re.sub(r'(<meta name="description" content=")[^"]*(")',
                      lambda m: m.group(1) + esc_attr(description) + m.group(2), document, count=1)
    document = re.sub(r'(<meta property="og:title" content=")[^"]*(")',
                      lambda m: m.group(1) + esc_attr(og_title) + m.group(2), document, count=1)
    document = re.sub(r'(<meta property="og:description" content=")[^"]*(")',
                      lambda m: m.group(1) + esc_attr(og_description) + m.group(2), document, count=1)
    document = re.sub(r'(<meta property="og:url" content=")[^"]*(")',
                      lambda m: m.group(1) + esc_attr(page_url(rel, lang)) + m.group(2), document, count=1)
    document = re.sub(r'(<link rel="canonical" href=")[^"]*(")',
                      lambda m: m.group(1) + esc_attr(page_url(rel, lang)) + m.group(2), document, count=1)
    document = ALT_RE.sub('', document)
    document = re.sub(r'(<link rel="canonical"[^>]*>)', r'\1\n' + hreflang_block(rel), document, count=1)

    for selector in ('header', 'main', 'footer'):
        if selector in translated:
            document = replace_section(document, selector, fix_entities(translated[selector]))
    if rel == 'index.html':
        hero = next((s for s in pack.get('sections', []) if s['sel'] == 'body>section'), None)
        if hero:
            document = re.sub(r'<section\b[^>]*>.*?</section>',
                              fix_entities(hero['html']), document, count=1, flags=re.S)
    document = re.sub(r'</header>', select_html(lang) + '</header>', document, count=1, flags=re.I)

    document = root_paths(document)
    document = add_switcher(document)
    document = document.replace('<head>', '<head>\n' + REDIRECT, 1)
    document = insert_ads(document)

    # Keep structured data pointing at the page that carries it.
    document = re.sub(r'("mainEntityOfPage":\s*")[^"]*(")',
                      lambda m: m.group(1) + page_url(rel, lang) + m.group(2), document)
    document = re.sub(r'("@id":\s*")%s(")' % re.escape(page_url(rel)),
                      lambda m: m.group(1) + page_url(rel, lang) + m.group(2), document)
    document = re.sub(r'("item":\s*")%s(")' % re.escape(page_url(rel)),
                      lambda m: m.group(1) + page_url(rel, lang) + m.group(2), document)
    document = re.sub(r'("item":\s*")%s/(")' % re.escape(BASE),
                      lambda m: m.group(1) + BASE + '/' + lang + '/"', document)
    document = document.replace('"inLanguage": "en"', '"inLanguage": "%s"' % lang)
    if '"@type": "Recipe"' in document and '"inLanguage"' not in document:
        document = document.replace('"@type": "Recipe",',
                                    '"@type": "Recipe",\n  "inLanguage": "%s",' % lang, 1)
    document = title_rules.sync_head(document, title)

    write(os.path.join(ROOT, output_rel(rel, lang)), document)


def sitemap(rels):
    path = os.path.join(ROOT, 'sitemap.xml')
    xml = read(path)
    for rel in rels:
        for lang in ['en'] + LANGS:
            url = page_url(rel, lang)
            if '<loc>%s</loc>' % url in xml:
                continue
            entry = ('  <url>\n    <loc>%s</loc>\n    <lastmod>%s</lastmod>\n'
                     '    <changefreq>monthly</changefreq>\n    <priority>0.5</priority>\n  </url>\n'
                     % (url, LAST_MOD))
            xml = xml.replace('</urlset>', entry + '</urlset>')
    write(path, xml)


def manual_tool():
    """tools/i18n-manual.py, loaded from the repository."""
    import importlib.util
    path = os.path.join(ROOT, 'tools', 'i18n-manual.py')
    spec = importlib.util.spec_from_file_location('i18n_manual', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sync_special_pages():
    """Keep the title and head metadata in step on pages outside the build list."""
    for rel in ('404.html',):
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            continue
        document = read(path)
        new = title_rules.sync_head(document, title_rules.extract_title(document))
        if new != document:
            write(path, new)


def build():
    rels = pages()
    for rel in rels:
        english_page(rel)
    hand = manual_tool()
    hand.ALL_PUBLISHED = hand.published()
    count = 0
    hand_count = 0
    for rel in rels:
        for lang in LANGS:
            if hand.complete(rel, lang):
                problems = []
                hand.render(rel, lang, hand.ALL_PUBLISHED.get(rel, []), problems)
                hand_count += 1
                continue
            pack_path = os.path.join(ROOT, 'i18n', 'pages', '%s.%s.json' % (slug(rel), lang))
            if not os.path.exists(pack_path):
                raise SystemExit('missing pack: %s' % pack_path)
            pack = json.load(open(pack_path, encoding='utf-8'))
            localized_page(rel, lang, pack)
            count += 1
    sync_special_pages()
    sitemap(rels)
    print('english pages: %d | translated pages: %d | hand pages: %d'
          % (len(rels), count, hand_count))
    print('run python tools/translations-toggle.py apply next, so only the '
          'pages in i18n/published.txt stay indexable')


class Balance(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.errors = []

    def handle_starttag(self, tag, attrs):
        if tag not in VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if self.stack and self.stack[-1] == tag:
            self.stack.pop()
        elif tag in self.stack:
            self.errors.append('closed over %s' % tag)
            self.stack = self.stack[:self.stack.index(tag)]
        else:
            self.errors.append('stray </%s>' % tag)


def check():
    rels = pages()
    hand = manual_tool()
    pub = hand.published()
    hand.ALL_PUBLISHED = pub
    problems = []
    checked = 0
    for rel in rels:
        source = read(os.path.join(ROOT, rel))
        live = [lang for lang in pub.get(rel, []) if hand.complete(rel, lang)]
        if 'rel="alternate"' not in source:
            problems.append('%s: no hreflang' % rel)
        if 'hreflang="x-default" href="%s"' % page_url(rel) not in source:
            problems.append('%s: x-default is not the English URL' % rel)
        if 'site-i18n.js' in source:
            problems.append('%s: old runtime i18n still wired' % rel)
        if live and '/lang-switch.js' not in source:
            problems.append('%s: switcher missing' % rel)

        for lang in live:
            out = output_rel(rel, lang)
            path = os.path.join(ROOT, out)
            if not os.path.exists(path):
                problems.append('%s: missing' % out)
                continue
            checked += 1
            page = read(path)
            if '<html lang="%s"' % lang not in page:
                problems.append('%s: wrong html lang' % out)
            if '<link rel="canonical" href="%s">' % page_url(rel, lang) not in page:
                problems.append('%s: canonical not self-referencing' % out)
            if 'hreflang="x-default" href="%s"' % page_url(rel) not in page:
                problems.append('%s: x-default is not the English URL' % out)
            if '?lang=' in page:
                problems.append('%s: still links ?lang=' % out)
            if 'site-i18n.js' in page:
                problems.append('%s: old runtime i18n still wired' % out)
            if ('"@type": "Recipe"' in page or '"@type": "Article"' in page) \
                    and '"inLanguage": "%s"' % lang not in page:
                problems.append('%s: structured data has no inLanguage' % out)
            for src in re.findall(r'(?:src|href)="(/assets/[^"]+)"', page):
                if not os.path.exists(os.path.join(ROOT, src.lstrip('/'))):
                    problems.append('%s: missing asset %s' % (out, src))
            balance = Balance()
            balance.feed(page)
            if balance.errors or balance.stack:
                problems.append('%s: unbalanced HTML %s' % (out, balance.errors[:3]))

    # every hreflang target must be a real file
    for rel in rels:
        live = [lang for lang in pub.get(rel, []) if hand.complete(rel, lang)]
        for lang in ['en'] + live:
            url = page_url(rel, lang)
            target = url[len(BASE) + 1:]
            if not target or target.endswith('/'):
                target = target + 'index.html'
            if not os.path.exists(os.path.join(ROOT, target)):
                problems.append('hreflang target missing: %s' % url)

    xml = read(os.path.join(ROOT, 'sitemap.xml'))
    for rel in rels:
        live = [lang for lang in pub.get(rel, []) if hand.complete(rel, lang)]
        for lang in ['en'] + live:
            if '<loc>%s</loc>' % page_url(rel, lang) not in xml:
                problems.append('sitemap missing %s' % page_url(rel, lang))

    print('english pages: %d | translated pages checked: %d | problems: %d'
          % (len(rels), checked, len(problems)))
    for problem in problems[:40]:
        print('  -', problem)
    return 1 if problems else 0


if __name__ == '__main__':
    if '--check' in sys.argv:
        sys.exit(check())
    build()
    sys.exit(check())
