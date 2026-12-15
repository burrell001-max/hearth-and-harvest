#!/usr/bin/env python3
"""Build the hand-translated pages that i18n/published.txt lists.

The English page is the template. A hand pack holds only text, never markup:

    i18n/manual/<lang>/<slug>.json

    {
      "meta": {"title": "...", "description": "..."},
      "text": {"English text": "translated text"}
    }

The builder walks the text nodes and the alt, placeholder, aria-label and title
attributes of the header, main and footer of the English page and replaces each
one with its translation. A text node with no translation is reported as a
problem, so nothing is left in English by accident.

Commands, from the repository root:

    python tools/i18n-manual.py extract <lang>   # add new keys to the packs
    python tools/i18n-manual.py build [<lang>]   # write <lang>/<page>
    python tools/i18n-manual.py check [<lang>]   # report problems, no writes

The pages written here carry no AdSense code and no noindex tag. Run
`python tools/translations-toggle.py apply` after the build to set what is
indexable and which pages carry advertising.
"""

import html
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import titles as title_rules  # noqa: E402
BASE = 'https://hearth-and-harvest.xyz'
LANGS = ['es', 'fr', 'de', 'pt', 'it', 'nl', 'ja', 'ko', 'ar']
RTL = {'ar'}
NAMES = {'en': 'English', 'es': 'Español', 'fr': 'Français', 'de': 'Deutsch',
         'pt': 'Português', 'it': 'Italiano', 'nl': 'Nederlands',
         'ja': '日本語', 'ko': '한국어', 'ar': 'العربية'}
MANUAL_META = '<meta name="translation" content="manual">'
ATTRS = ('alt', 'placeholder', 'aria-label', 'title')
SKIP_TAGS = ('script', 'style')

TAG_SPLIT = re.compile(r'(<[^>]*>)', re.S)
ATTR_RE = re.compile(r'\b(%s)="([^"]*)"' % '|'.join(ATTRS))
HREFLANG_RE = re.compile(r'[ \t]*<link\b[^>]*rel="alternate"[^>]*>[ \t]*\r?\n?', re.I)
SELECT_RE = re.compile(r'[ \t]*<select\b[^>]*id="langSelect"[^>]*>.*?</select>[ \t]*\r?\n?',
                       re.S | re.I)
LANGSWITCH_RE = re.compile(r'[ \t]*<script\b[^>]*lang-switch\.js[^>]*>\s*</script>[ \t]*\r?\n?', re.I)
REDIRECT_RE = re.compile(r'[ \t]*<script\s+data-lang-redirect\b[^>]*>.*?</script>[ \t]*\r?\n?',
                         re.S | re.I)
# page parts that live outside <header>, <main> and <footer>
EXTRA_RE = re.compile(r'<section class="hero-section"[^>]*>.*?</section>', re.S | re.I)


ALL_PUBLISHED = {}
COMPLETE = {}


# --------------------------------------------------------------------------
# published set
# --------------------------------------------------------------------------

def read(path):
    with open(path, encoding='utf-8', newline='') as handle:
        return handle.read()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='') as handle:
        handle.write(text)


def published():
    """{page: [lang, ...]} from i18n/published.txt, in file order."""
    path = os.path.join(ROOT, 'i18n', 'published.txt')
    out = {}
    if not os.path.exists(path):
        return out
    for line in read(path).splitlines():
        line = line.split('#', 1)[0].strip()
        if not line:
            continue
        parts = line.replace(',', ' ').split()
        page = parts[0]
        if not page.endswith('.html'):
            page += '.html'
        langs = [p for p in parts[1:] if p in LANGS]
        out.setdefault(page, [])
        for lang in langs:
            if lang not in out[page]:
                out[page].append(lang)
    return out


def pack_path(lang, page):
    slug = page[:-5].replace('/', '-')
    return os.path.join(ROOT, 'i18n', 'manual', lang, slug + '.json')


def glossary_path(lang):
    return os.path.join(ROOT, 'i18n', 'manual', lang, 'glossary.json')


def load_glossary(lang):
    """Text shared by many pages: recipe card titles, header, footer, buttons."""
    path = glossary_path(lang)
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8') as handle:
        return json.load(handle).get('text') or {}


def load_pack(lang, page):
    path = pack_path(lang, page)
    if not os.path.exists(path):
        return None
    with open(path, encoding='utf-8') as handle:
        return json.load(handle)


def load_text(lang, page):
    """Page text on top of the glossary, so shared strings are written once."""
    merged = dict(load_glossary(lang))
    pack = load_pack(lang, page) or {}
    merged.update(pack.get('text') or {})
    return merged


# --------------------------------------------------------------------------
# text helpers
# --------------------------------------------------------------------------

def norm(value):
    """Compare form: single spaces, entities decoded, trimmed."""
    value = html.unescape(value)
    return re.sub(r'\s+', ' ', value).strip()


def has_letters(value):
    return re.search(r'[^\W\d_]', value, re.UNICODE) is not None


def esc(value):
    return (value.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;'))


def translate_fragment(fragment, mapping, missing):
    """Replace text nodes and translatable attributes of one HTML fragment."""
    parts = TAG_SPLIT.split(fragment)
    out = []
    skip = None
    for part in parts:
        if part.startswith('<') and part.endswith('>'):
            lowered = part.lower()
            if skip:
                if lowered.startswith('</%s' % skip):
                    skip = None
                out.append(part)
                continue
            for tag in SKIP_TAGS:
                if re.match(r'<%s\b' % tag, lowered) and not lowered.startswith('</'):
                    skip = tag
            if re.match(r'<(?:meta|link)\b', lowered):
                out.append(part)
                continue

            def repl(match):
                name, value = match.group(1), match.group(2)
                key = norm(value)
                if not key or not has_letters(key):
                    return match.group(0)
                if key in mapping and mapping[key].strip():
                    return '%s="%s"' % (name, esc(mapping[key].strip()).replace('"', '&quot;'))
                missing.add(key)
                return match.group(0)

            out.append(ATTR_RE.sub(repl, part))
            continue
        key = norm(part)
        if not key or not has_letters(key) or skip:
            out.append(part)
            continue
        value = mapping.get(key, '')
        if not value.strip():
            missing.add(key)
            out.append(part)
            continue
        lead = re.match(r'\s*', part).group(0)
        tail = re.search(r'\s*$', part).group(0)
        out.append(lead + esc(value.strip()) + tail)
    return ''.join(out)


def section(document, tag):
    match = re.search(r'<(%s)\b[^>]*>.*?</\1>' % tag, document, re.S | re.I)
    return match


def page_url(page, lang='en'):
    tail = page
    if tail.endswith('index.html'):
        tail = tail[:-len('index.html')]
    if lang == 'en':
        return BASE + '/' + tail
    return BASE + '/' + lang + '/' + tail


LABEL = {'en': 'Language', 'es': 'Idioma', 'fr': 'Langue', 'de': 'Sprache',
         'pt': 'Idioma', 'it': 'Lingua', 'nl': 'Taal', 'ja': '言語', 'ko': '언어',
         'ar': 'اللغة'}


def selector(page, lang, langs):
    codes = ['en'] + [code for code in LANGS if code in langs]
    options = ''.join('<option value="%s"%s>%s</option>'
                      % (code, ' selected' if code == lang else '', NAMES[code])
                      for code in codes)
    return ('\n  <select id="langSelect" class="lang-select" aria-label="%s">'
            % LABEL[lang] + options + '</select>\n')


def hreflang_block(page, langs):
    rows = ['<link rel="alternate" hreflang="en" href="%s">' % page_url(page)]
    for code in LANGS:
        if code in langs:
            rows.append('<link rel="alternate" hreflang="%s" href="%s">'
                        % (code, page_url(page, code)))
    rows.append('<link rel="alternate" hreflang="x-default" href="%s">' % page_url(page))
    return '\n'.join(rows)


# --------------------------------------------------------------------------
# extract
# --------------------------------------------------------------------------

def source_texts(page):
    """Every translatable text node and attribute value in header, main, footer."""
    document = SELECT_RE.sub('', read(os.path.join(ROOT, page)))
    found = []
    seen = set()
    regions = [m.group(0) for m in
               re.finditer(r'<(header|main|footer)\b[^>]*>.*?</\1>', document, re.S | re.I)]
    regions += [m.group(0) for m in EXTRA_RE.finditer(document)]
    for fragment in regions:
        skip = None
        for part in TAG_SPLIT.split(fragment):
            if part.startswith('<') and part.endswith('>'):
                lowered = part.lower()
                if skip:
                    if lowered.startswith('</%s' % skip):
                        skip = None
                    continue
                for tag in SKIP_TAGS:
                    if re.match(r'<%s\b' % tag, lowered) and not lowered.startswith('</'):
                        skip = tag
                if re.match(r'<(?:meta|link)\b|</', lowered) or skip:
                    continue
                for value in ATTR_RE.findall(part):
                    key = norm(value[1])
                    if key and has_letters(key) and key not in seen:
                        seen.add(key)
                        found.append(key)
                continue
            if skip:
                continue
            key = norm(part)
            if key and has_letters(key) and key not in seen:
                seen.add(key)
                found.append(key)
    return found


def extract(lang):
    """Add missing keys. A key used on two or more pages goes to the glossary."""
    pages = published()
    if not pages:
        print('i18n/published.txt lists no page')
        return 1
    texts = {page: source_texts(page) for page in pages}
    counts = {}
    for keys in texts.values():
        for key in keys:
            counts[key] = counts.get(key, 0) + 1

    shared = [k for k in texts[sorted(pages)[0]] if counts[k] > 1] \
        if pages else []
    for keys in texts.values():
        for key in keys:
            if counts[key] > 1 and key not in shared:
                shared.append(key)

    glossary_file = glossary_path(lang)
    glossary = {'text': {}}
    if os.path.exists(glossary_file):
        with open(glossary_file, encoding='utf-8') as handle:
            glossary = json.load(handle)
    glossary.setdefault('text', {})
    added = 0
    for key in shared:
        if key not in glossary['text']:
            glossary['text'][key] = ''
            added += 1
    write(glossary_file, json.dumps(glossary, ensure_ascii=False, indent=1) + '\n')
    print('glossary keys: %d' % len(glossary['text']))

    for page in pages:
        path = pack_path(lang, page)
        pack = load_pack(lang, page) or {'meta': {'title': '', 'description': ''},
                                         'text': {}}
        pack.setdefault('meta', {'title': '', 'description': ''})
        text = pack.setdefault('text', {})
        for key in texts[page]:
            if counts[key] > 1:
                continue
            if key not in text:
                text[key] = ''
                added += 1
        write(path, json.dumps(pack, ensure_ascii=False, indent=1) + '\n')
        print('%-24s own keys: %d' % (page, len(text)))
    print('added keys: %d' % added)
    return 0


# --------------------------------------------------------------------------
# build
# --------------------------------------------------------------------------

def complete(page, lang):
    """True when the hand text for this page and language is ready."""
    key = (page, lang)
    if key in COMPLETE:
        return COMPLETE[key]
    pack = load_pack(lang, page)
    ready = bool(pack) and bool((pack.get('meta') or {}).get('title'))
    if ready:
        mapping = load_text(lang, page)
        ready = all(mapping.get(k, '').strip() for k in source_texts(page))
    COMPLETE[key] = ready
    return ready


def ready_langs(page, langs):
    return [l for l in langs if complete(page, l)]


def render(page, lang, langs, problems):
    pack = load_pack(lang, page)
    if pack is None:
        problems.append('%s/%s: no hand pack (i18n/manual/%s/%s.json)'
                        % (lang, page, lang, page[:-5].replace('/', '-')))
        return None
    mapping = load_text(lang, page)
    meta = pack.get('meta') or {}
    missing = set()

    langs = ready_langs(page, langs)
    document = read(os.path.join(ROOT, page))
    document = REDIRECT_RE.sub('', document)
    document = HREFLANG_RE.sub('', document)
    document = SELECT_RE.sub('', document)
    document = LANGSWITCH_RE.sub('', document)

    document = re.sub(r'<html lang="en">',
                      '<html lang="%s" dir="%s">' % (lang, 'rtl' if lang in RTL else 'ltr'),
                      document, count=1)
    # marker so the toggle only publishes pages that carry hand text
    if MANUAL_META not in document:
        document = re.sub(r'(<meta name="viewport"[^>]*>)',
                          r'\1\n' + MANUAL_META, document, count=1)

    title = (meta.get('title') or '').strip()
    description = (meta.get('description') or '').strip()
    if not title:
        problems.append('%s/%s: meta.title is empty' % (lang, page))
    if not description:
        problems.append('%s/%s: meta.description is empty' % (lang, page))

    document = re.sub(r'<title>.*?</title>',
                      '<title>%s</title>' % esc(title), document, count=1, flags=re.S)
    document = re.sub(r'(<meta name="description" content=")[^"]*(")',
                      lambda m: m.group(1) + esc(description) + m.group(2),
                      document, count=1)
    document = re.sub(r'(<meta property="og:title" content=")[^"]*(")',
                      lambda m: m.group(1) + esc(title) + m.group(2), document, count=1)
    document = re.sub(r'(<meta property="og:description" content=")[^"]*(")',
                      lambda m: m.group(1) + esc(description) + m.group(2), document, count=1)
    document = re.sub(r'(<meta property="og:url" content=")[^"]*(")',
                      lambda m: m.group(1) + page_url(page, lang) + m.group(2), document, count=1)
    document = re.sub(r'(<link rel="canonical" href=")[^"]*(")',
                      lambda m: m.group(1) + page_url(page, lang) + m.group(2), document, count=1)

    for tag in ('header', 'main', 'footer', 'hero'):
        match = EXTRA_RE.search(document) if tag == 'hero' else section(document, tag)
        if not match:
            if tag != 'hero':
                problems.append('%s/%s: no <%s>' % (lang, page, tag))
            continue
        fragment = translate_fragment(match.group(0), mapping, missing)
        if tag == 'header':
            fragment = fragment.replace('</header>', selector(page, lang, langs) + '</header>', 1)
        document = document[:match.start()] + fragment + document[match.end():]

    for key in sorted(missing):
        problems.append('%s/%s: untranslated: %s' % (lang, page, key[:90]))

    document = re.sub(r'(<link rel="canonical"[^>]*>)',
                      lambda m: m.group(1) + '\n' + hreflang_block(page, langs),
                      document, count=1)
    document = re.sub(r'(src|href)="(?:\.\./)*(assets)/', r'\1="/assets/', document)
    document = re.sub(r'(src|href)="(?:\.\./)*favicon\.svg"', r'\1="/favicon.svg"', document)

    # links to pages that are not published in this language go to English
    def relink(match):
        target = match.group(2)
        if re.match(r'^[a-z]+:|^//|^#|^/', target, re.I):
            return match.group(0)
        name = target.split('#', 1)[0].split('?', 1)[0]
        if name.endswith('.html') and lang in ready_langs(name, ALL_PUBLISHED.get(name, [])):
            return match.group(0)
        return 'href="/%s"' % target

    document = re.sub(r'\b(href)="([^"]+)"', relink, document)

    if 'lang-switch.js' not in document:
        document = document.replace('</body>', '<script src="/lang-switch.js"></script>\n</body>', 1)

    document = document.replace('"inLanguage": "en"', '"inLanguage": "%s"' % lang)
    document = title_rules.sync_head(document, title)
    write(os.path.join(ROOT, lang + '/' + page), document)
    return document


def build(langs):
    global ALL_PUBLISHED
    pages = published()
    ALL_PUBLISHED = pages
    problems = []
    count = 0
    for page, page_langs in pages.items():
        for lang in page_langs:
            if langs and lang not in langs:
                continue
            if render(page, lang, page_langs, problems) is not None:
                count += 1
    print('hand pages written: %d' % count)
    print('problems: %d' % len(problems))
    for problem in problems[:60]:
        print('  -', problem)
    return 1 if problems else 0


def check(langs):
    global ALL_PUBLISHED
    ALL_PUBLISHED = published()
    problems = []
    for page, page_langs in ALL_PUBLISHED.items():
        for lang in page_langs:
            if langs and lang not in langs:
                continue
            pack = load_pack(lang, page)
            if pack is None:
                problems.append('%s/%s: no hand pack' % (lang, page))
                continue
            if not (pack.get('meta') or {}).get('title'):
                problems.append('%s/%s: empty meta title' % (lang, page))
            mapping = load_text(lang, page)
            for key in source_texts(page):
                if not mapping.get(key, '').strip():
                    problems.append('%s/%s: no text for: %s' % (lang, page, key[:90]))
            path = os.path.join(ROOT, lang + '/' + page)
            if not os.path.exists(path):
                problems.append('%s/%s: page not built' % (lang, page))
    print('problems: %d' % len(problems))
    for problem in problems[:60]:
        print('  -', problem)
    return 1 if problems else 0


def main(argv):
    if not argv:
        print(__doc__.strip().splitlines()[0])
        return 2
    mode = argv[0]
    rest = [a for a in argv[1:] if a in LANGS]
    if mode == 'extract':
        if not rest:
            print('extract needs a language: %s' % ', '.join(LANGS))
            return 2
        return extract(rest[0])
    if mode == 'build':
        return build(rest)
    if mode == 'check':
        return check(rest)
    print('usage: python tools/i18n-manual.py extract|build|check [lang]')
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
