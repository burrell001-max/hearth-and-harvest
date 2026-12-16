#!/usr/bin/env python3
"""Build the 10-language layer for this site.

English stays the source in every HTML file. This script reads the English
markup and writes:

  i18n/pages/<page>.<lang>.json   translated page regions + metadata
  i18n-chrome.js                  shared UI labels for [data-i18n]
  app.js                          five generated locales (pt, it, ja, ko, ar)
                                  injected between i18n:generated markers

Ported from the YesNoWheel i18n build: same page-pack model, same
"fetch only the pack you need" runtime, same language set (with Dutch in
place of Chinese, because this site ships Dutch).

Text is translated a whole inline run at a time: a paragraph, list item or
table cell is sent as one string with its inline tags replaced by [[0]]-style
tokens, so the sentence is translated in context and the markup is restored
exactly. If tokens do not survive, that run falls back to per-fragment
translation. Results are cached in the system temp folder, so re-runs only
translate new or changed strings.

Run from the repository root:

    python tools/i18n-build.py
"""

import hashlib
import html
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import titles as title_rules  # noqa: E402
CACHE_PATH = (os.environ.get('I18N_CACHE') or
              os.path.join(tempfile.gettempdir(), 'sp-i18n-cache.json'))
ENDPOINT = 'https://translate.googleapis.com/translate_a/single'
VERSION = '20261201'

LANGS = [
    ('en', 'English'), ('es', 'Español'), ('fr', 'Français'), ('de', 'Deutsch'),
    ('pt', 'Português'), ('it', 'Italiano'), ('nl', 'Nederlands'),
    ('ja', '日本語'), ('ko', '한국어'), ('ar', 'العربية'),
]
TARGETS = [code for code, _ in LANGS if code != 'en']

SKIP_PAGES = {
    'googled689e5fb78af45db.html',
    'recipe-template.html',
}

ATTRS = ('title', 'placeholder', 'aria-label', 'alt')
INLINE = {
    'a', 'abbr', 'b', 'bdi', 'bdo', 'br', 'cite', 'code', 'data', 'dfn', 'em',
    'i', 'kbd', 'mark', 'q', 's', 'samp', 'small', 'span', 'strong', 'sub',
    'sup', 'time', 'u', 'var', 'wbr',
}
PROTECT = re.compile(r'(?is)<(script|style|noscript|template)\b.*?</\1>')
TOKEN_RE = re.compile(r'\[\[\s*(\d+)\s*\]\]')
SWITCHER_RE = re.compile(
    r'(?is)\s*<select\b[^>]*langSelect[^>]*>.*?</select>')
TOKEN_ANY = re.compile(r'\[\[\s*\d+\s*\]\]')
BRAND = 'Hearth & Harvest'
BRAND_ALT = 'HearthHarvest'
BRAND_TOKEN = '[[B]]'
LOGO_TOKEN = '[[L]]'
CACHE_SALT = 'hh-v1'


def pages():
    """Every page, root and sub folders (the blog), as repo-relative paths."""
    out = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if not d.startswith('.') and d not in
                   ('node_modules', 'i18n', 'es', 'fr', 'de', 'pt', 'it', 'nl', 'ja', 'ko', 'ar')]
        for name in files:
            if not name.endswith('.html') or name in SKIP_PAGES:
                continue
            rel = os.path.relpath(os.path.join(base, name), ROOT).replace(os.sep, '/')
            out.append(rel)
    return sorted(out)


def slug_of(name):
    """blog/index.html -> blog-index, about.html -> about."""
    return name[:-5].replace('/', '-')


def norm(text):
    return re.sub(r'\s+', ' ', text).strip()


def brand_only(text):
    stripped = text.replace(BRAND, '')
    stripped = re.sub(r'[0-9©|·•—–\-\s:.,!?()\[\]]', '', stripped)
    return stripped == ''


def ok_unit(text):
    if len(text) < 2:
        return False
    if not re.search(r'[A-Za-zÀ-ÖØ-öø-ÿ]', text):
        return False
    return not brand_only(text)


REGION_RE = {
    'header': r'(?is)<header\b[^>]*>(.*?)</header>',
    'main': r'(?is)<main\b[^>]*>(.*?)</main>',
    'footer': r'(?is)<footer\b[^>]*>(.*?)</footer>',
    'info': r'(?is)<section\b[^>]*\binfo-block\b[^>]*>(.*?)</section>',
}


def region(html_text, kind):
    match = re.search(REGION_RE[kind], html_text)
    return match.group(1) if match else None


SECTION_TAG = re.compile(r'(?is)<(/?)section\b[^>]*>')
BODY_RE = re.compile(r'(?is)<body\b[^>]*>(.*)</body>')


def body_of(html_text):
    match = BODY_RE.search(html_text)
    return match.group(1) if match else ''


def top_sections(body):
    """(start, end) for every <section> that is not inside <main>."""
    match = re.search(REGION_RE['main'], body)
    if match:
        parts = [body[:match.start()], body[match.end():]]
    else:
        parts = [body]
    out = []
    for part in parts:
        depth, start = 0, 0
        for tag in SECTION_TAG.finditer(part):
            if not tag.group(1):
                if depth == 0:
                    start = tag.start()
                depth += 1
            elif depth:
                depth -= 1
                if depth == 0:
                    out.append((start, tag.end()))
    return out


def page_sections(html_text):
    """[(selector, English inner HTML)] for the translatable regions."""
    out = []
    html_text = SWITCHER_RE.sub("", html_text)
    body = body_of(html_text)
    head = region(body, 'header')
    if head is not None:
        out.append(('header', head))
    main = region(body, 'main')
    if main is not None:
        out.append(('main', main))
    for start, end in top_sections(body):
        out.append(('body>section', body[start:end]))
    foot = region(body, 'footer')
    if foot is not None:
        out.append(('footer', foot))
    return out


LD_KEYS = {'name', 'headline', 'description', 'text'}


def ld_unit(text):
    """True for JSON-LD values worth translating (not URLs or dates)."""
    text = norm(text)
    if not ok_unit(text):
        return False
    if re.match(r'^(https?://|mailto:|[\w.+-]+@)', text):
        return False
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}', text):
        return False
    return True


def page_ld(html_text):
    """English name/headline/description/text strings from the JSON-LD blocks."""
    found = []
    for match in re.finditer(r'(?is)<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', html_text):
        try:
            data = json.loads(match.group(1))
        except Exception:
            continue

        def walk(node):
            if isinstance(node, list):
                for item in node:
                    walk(item)
            elif isinstance(node, dict):
                for key, value in node.items():
                    if key in LD_KEYS and isinstance(value, str):
                        text = norm(value)
                        if ld_unit(text) and text not in found:
                            found.append(text)
                    else:
                        walk(value)

        walk(data)
    return found


def page_meta(html_text):
    metas = {}
    for match in re.finditer(r'(?is)<meta\b([^>]*)>', html_text):
        attrs = dict(re.findall(r'([\w:.-]+)\s*=\s*"([^"]*)"', match.group(1)))
        key = attrs.get('name') or attrs.get('property')
        if key and 'content' in attrs:
            metas[key.lower()] = html.unescape(attrs['content'])
    title = re.search(r'(?is)<title>(.*?)</title>', html_text)
    return {
        'title': html.unescape(norm(title.group(1))) if title else '',
        'description': metas.get('description', ''),
        'ogTitle': metas.get('og:title', ''),
        'ogDescription': metas.get('og:description', ''),
        'twitterTitle': metas.get('twitter:title', ''),
        'twitterDescription': metas.get('twitter:description', ''),
    }


def tag_name(tag):
    match = re.match(r'</?\s*([a-zA-Z0-9:-]+)', tag)
    return match.group(1).lower() if match else ''


def pieces_of(english):
    saved = []

    def keep(match):
        saved.append(match.group(0))
        return '\x00%d\x00' % (len(saved) - 1)

    text = PROTECT.sub(keep, english)
    pieces = []
    for part in re.split(r'(<[^>]+>)', text):
        if not part:
            continue
        if part.startswith('<'):
            pieces.append(('tag', part))
        elif re.fullmatch(r'\x00\d+\x00', part):
            pieces.append(('raw', saved[int(part[1:-1])]))
        else:
            pieces.append(('text', part))
    return pieces


def split_runs(pieces):
    runs, current = [], []
    for kind, value in pieces:
        if kind == 'tag':
            if tag_name(value) in INLINE:
                current.append((kind, value))
                continue
            if current:
                runs.append(current)
                current = []
            runs.append([(kind, value)])
        else:
            current.append((kind, value))
    if current:
        runs.append(current)
    return runs


def unit_of(run):
    """('text with [[n]] tokens', [tag, ...], has_letters)."""
    tags, parts, letters = [], [], False
    for kind, value in run:
        if kind == 'text':
            decoded = html.unescape(value)
            if re.search(r'[A-Za-zÀ-ÖØ-öø-ÿ]', decoded):
                letters = True
            parts.append(decoded)
        else:
            parts.append('[[%d]]' % len(tags))
            tags.append(value)
    return ''.join(parts), tags, letters


def attr_units(tag_text, attrs):
    if tag_text.startswith('</'):
        return
    for name, value in re.findall(r'([\w:-]+)\s*=\s*"([^"]*)"', tag_text):
        if name.lower() in ATTRS:
            key = norm(html.unescape(value))
            if ok_unit(key):
                attrs.add(key)


POST_META = re.compile(r'(?is)<p\b[^>]*class="[^"]*post-meta[^"]*"[^>]*>(.*?)</p>')
SPAN_TEXT = re.compile(r'(?is)<span\b[^>]*>(.*?)</span>')


def meta_units(english):
    """The byline spans of a post, which merge into one untranslatable run."""
    out = []
    for block in POST_META.finditer(english):
        for span in SPAN_TEXT.finditer(block.group(1)):
            text = norm(html.unescape(re.sub(r'<[^>]+>', '', span.group(1))))
            if ok_unit(text):
                out.append(text)
    return out


def collect(english, texts, attrs):
    for unit in meta_units(english):
        texts.add(unit)
    for run in split_runs(pieces_of(english)):
        unit, tags, letters = unit_of(run)
        for tag in tags:
            attr_units(tag, attrs)
        if not letters:
            continue
        key = norm(unit)
        if ok_unit(norm(TOKEN_ANY.sub(' ', key))):
            texts.add(key)


def esc_attr(value):
    return (value.replace('&', '&amp;').replace('"', '&quot;')
            .replace('<', '&lt;').replace('>', '&gt;'))


def rewrite_tag(tag_text, trans):
    if tag_text.startswith('</'):
        return tag_text

    def repl(match):
        name, raw = match.group(1), match.group(2)
        key = norm(html.unescape(raw))
        if not ok_unit(key):
            return match.group(0)
        translated = trans.get(key)
        if not translated:
            return match.group(0)
        return '%s="%s"' % (name, esc_attr(translated))

    return re.sub(r'(?i)\b(title|placeholder|aria-label|alt)\s*=\s*"([^"]*)"', repl, tag_text)


SKIP_BLOCKS = re.compile(r'(?is)<(script|style|noscript|template)\b.*?</\1>')
SQUARE_RUN = re.compile(r'[\[\]]+')
DOUBLE_SPACE = re.compile(r'[ \t]{2,}')


def tidy_segment(segment):
    """Drop bracket leftovers from text, leaving every tag as it is."""
    out = []
    for piece in re.split(r'(<[^>]*>)', segment):
        if piece.startswith('<'):
            out.append(piece)
        else:
            out.append(DOUBLE_SPACE.sub(' ', SQUARE_RUN.sub('', piece)))
    return ''.join(out)


def tidy_brackets(html_text):
    """Clean translated markup, never touching scripts or styles."""
    out, pos = [], 0
    for match in SKIP_BLOCKS.finditer(html_text):
        out.append(tidy_segment(html_text[pos:match.start()]))
        out.append(match.group(0))
        pos = match.end()
    out.append(tidy_segment(html_text[pos:]))
    return ''.join(out)


NAV = {
    'es': {'#recipes': 'Recetas', '#categories': 'Categorías',
           'blog/': 'Blog', 'about.html': 'Sobre nosotros'},
    'fr': {'#recipes': 'Recettes', '#categories': 'Catégories',
           'blog/': 'Blog', 'about.html': 'À propos'},
    'de': {'#recipes': 'Rezepte', '#categories': 'Kategorien',
           'blog/': 'Blog', 'about.html': 'Über uns'},
    'pt': {'#recipes': 'Receitas', '#categories': 'Categorias',
           'blog/': 'Blog', 'about.html': 'Sobre nós'},
    'it': {'#recipes': 'Ricette', '#categories': 'Categorie',
           'blog/': 'Blog', 'about.html': 'Chi siamo'},
    'nl': {'#recipes': 'Recepten', '#categories': 'Categorieën',
           'blog/': 'Blog', 'about.html': 'Over ons'},
    'ja': {'#recipes': 'レシピ', '#categories': 'カテゴリ',
           'blog/': 'ブログ', 'about.html': '概要'},
    'ko': {'#recipes': '레시피', '#categories': '카테고리',
           'blog/': '블로그', 'about.html': '소개'},
    'ar': {'#recipes': 'وصفات', '#categories': 'فئات',
           'blog/': 'مدونة', 'about.html': 'حول'},
}
NAV_LINK = re.compile(r'(?is)<a\b[^>]*href="([^"]*)"[^>]*>(.*?)</a>')


def apply_nav(html_text, lang):
    """Name the four header links in the page language."""
    labels = NAV.get(lang)
    if not labels:
        return html_text

    def repl(match):
        href = match.group(1)
        for suffix, label in labels.items():
            if href.endswith(suffix):
                opening = match.group(0)[:match.start(2) - match.start(0)]
                return opening + label + '</a>'
        if 'class="active"' in match.group(0) and href.endswith('index.html'):
            opening = match.group(0)[:match.start(2) - match.start(0)]
            return opening + labels['blog/'] + '</a>'
        return match.group(0)

    return NAV_LINK.sub(repl, html_text)


ANCHOR_ANY = re.compile(r'(?is)(<a\b[^>]*>)(.*?)</a>')


def restore_empty_links(english, translated):
    """Put the English label back on a link a translator emptied."""
    english_texts = [m.group(2) for m in ANCHOR_ANY.finditer(english)]
    out, pos = [], 0
    for index, match in enumerate(ANCHOR_ANY.finditer(translated)):
        out.append(translated[pos:match.start()])
        text = match.group(2)
        if not text.strip() and index < len(english_texts):
            text = english_texts[index]
        out.append(match.group(1) + text + '</a>')
        pos = match.end()
    out.append(translated[pos:])
    return ''.join(out)


def tokens_ok(text, count):
    found = [int(x) for x in TOKEN_RE.findall(text)]
    return len(found) == count and found == list(range(count))


def restore(translated, tags, trans):
    escaped = html.escape(translated, quote=False)
    return TOKEN_RE.sub(lambda m: rewrite_tag(tags[int(m.group(1))], trans), escaped)


def build_html(english, trans):
    """Translate a region, keeping every tag and attribute in place."""
    out = []
    for run in split_runs(pieces_of(english)):
        unit, tags, letters = unit_of(run)
        key = norm(unit)
        translated = None
        if letters and ok_unit(norm(TOKEN_ANY.sub(' ', key))):
            candidate = trans.get(key)
            if candidate and tokens_ok(candidate, len(tags)):
                translated = restore(candidate, tags, trans)
        if translated is not None:
            out.append(translated)
            continue
        for kind, value in run:
            if kind == 'text':
                single = norm(html.unescape(value))
                hit = trans.get(single) if ok_unit(single) else None
                out.append(html.escape(hit, quote=False) if hit else value)
            elif kind == 'tag':
                out.append(rewrite_tag(value, trans))
            else:
                out.append(value)
    return ''.join(out)


def appjs_dicts(source):
    """Parse the en/es/fr/de/nl dictionaries out of app.js."""
    result = {}
    for code in ('en', 'es', 'fr', 'de', 'nl'):
        match = re.search(
            r'(?s)\b%s:\s*\{(.*?)\}\s*,?\s*\r?\n\s*(?:[a-z]{2}\s*:\s*\{|};)' % code, source)
        if not match:
            continue
        pairs = []
        for key, raw in re.findall(r'(\w+)\s*:\s*"((?:[^"\\]|\\.)*)"', match.group(1)):
            value = re.sub(r'\\(.)',
                           lambda m: {'n': '\n', 't': '\t', '"': '"', '\\': '\\'}.get(m.group(1), m.group(1)),
                           raw)
            pairs.append((key, value))
        result[code] = pairs
    return result


def protect_brand(text):
    return text.replace(BRAND, BRAND_TOKEN).replace(BRAND_ALT, LOGO_TOKEN)


def unprotect_brand(text):
    text = re.sub(r'\[\[\s*B\s*\]\]', BRAND, text)
    return re.sub(r'\[\[\s*L\s*\]\]', BRAND_ALT, text)


def gtx_request(lines, lang):
    """One request with several lines joined by newlines.

    Uses the GET form of the endpoint: it answers up to roughly four thousand
    characters per request, while the POST form now redirects and is refused.
    """
    query = '\n'.join(protect_brand(line) for line in lines)
    url = (ENDPOINT + '?client=at&sl=en&dt=t&tl=' + lang +
           '&q=' + urllib.parse.quote(query))
    request = urllib.request.Request(url, headers={
        'User-Agent': 'Mozilla/5.0',
        'Referer': 'https://translate.google.com/',
        'Accept': 'application/json',
    })
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode('utf-8'))


def gtx_text(payload):
    segments = payload[0] if payload else []
    return ''.join(seg[0] for seg in segments if seg and seg[0] is not None)


class RateLimited(Exception):
    """Raised when the translation endpoint keeps refusing for too long."""


def translate_batch(lines, lang, depth=0):
    """Translate newline-joined lines; bisect only when alignment is lost.

    Rate limiting is waited out with exponential backoff instead of being
    split into smaller batches, which would only make the throttling worse.
    """
    delay = 10
    for attempt in range(6):
        try:
            text = gtx_text(gtx_request(lines, lang))
            parts = text.split('\n')
            if len(parts) == len(lines) + 1 and parts[-1].strip() == '':
                parts.pop()
            if len(parts) == len(lines):
                return [norm(unprotect_brand(part)) for part in parts]
            break
        except urllib.error.HTTPError as error:
            if error.code == 429 or error.code >= 500:
                if attempt == 5:
                    raise RateLimited('HTTP %d from the translation endpoint' % error.code)
                print('  [%s] HTTP %d, backing off %ds' % (lang, error.code, delay), flush=True)
                time.sleep(delay)
                delay = min(delay * 2, 120)
                continue
            time.sleep(2)
        except Exception:
            time.sleep(2)
    if len(lines) == 1:
        try:
            return [norm(unprotect_brand(gtx_text(gtx_request(lines, lang))))]
        except Exception:
            return [None]
    if depth > 5:
        return [None] * len(lines)
    middle = len(lines) // 2
    return (translate_batch(lines[:middle], lang, depth + 1) +
            translate_batch(lines[middle:], lang, depth + 1))


def make_batches(units, max_chars=1500, max_units=60):
    batch, size = [], 0
    for unit in units:
        if batch and (size + len(unit) + 1 > max_chars or len(batch) >= max_units):
            yield batch
            batch, size = [], 0
        batch.append(unit)
        size += len(unit) + 1
    if batch:
        yield batch


def cache_key(lang, text):
    return hashlib.sha1((CACHE_SALT + '\x00' + lang + '\x00' + text).encode('utf-8')).hexdigest()


TOKEN_LEFTOVER = re.compile(r'\[\[?([^\[\]]{0,12})\]\]?')
STRAY_AFTER = re.compile(r'(Hearth & Harvest|HearthHarvest)\s*\]+')
STRAY_BEFORE = re.compile(r'\[+(?=\s*(?:Hearth & Harvest|HearthHarvest))')
STRAY_PIPE = re.compile(r'\]\s*(Hearth & Harvest|HearthHarvest)')


def fix_brand(text):
    """Repair brand tokens a translator split apart or half deleted."""

    def repl(match):
        inner = match.group(1).strip()
        if inner.upper() == 'B':
            return BRAND
        if inner.upper() == 'L':
            return BRAND_ALT
        return ''

    text = TOKEN_LEFTOVER.sub(repl, text)
    text = STRAY_AFTER.sub(r'\1', text)
    text = STRAY_PIPE.sub(r'| \1', text)
    return STRAY_BEFORE.sub('', text)


META_TAIL = {
    'es': {'Home Cooking Recipes': 'Recetas de cocina casera', 'Home Recipe Site': 'Sitio de recetas'},
    'fr': {'Home Cooking Recipes': 'Recettes de cuisine maison', 'Home Recipe Site': 'Site de recettes'},
    'de': {'Home Cooking Recipes': 'Hausgemachte Rezepte', 'Home Recipe Site': 'Rezept-Website'},
    'pt': {'Home Cooking Recipes': 'Receitas caseiras', 'Home Recipe Site': 'Site de receitas'},
    'it': {'Home Cooking Recipes': 'Ricette fatte in casa', 'Home Recipe Site': 'Sito di ricette'},
    'nl': {'Home Cooking Recipes': 'Recepten uit eigen keuken', 'Home Recipe Site': 'Receptensite'},
    'ja': {'Home Cooking Recipes': '家庭のレシピ', 'Home Recipe Site': 'レシピサイト'},
    'ko': {'Home Cooking Recipes': '집에서 만드는 레시피', 'Home Recipe Site': '레시피 사이트'},
    'ar': {'Home Cooking Recipes': 'وصفات منزلية', 'Home Recipe Site': 'موقع وصفات'},
}


def heading_title(sections, fallback):
    """Build a title from the translated h1 when the model left it English."""
    for section in sections:
        if section['sel'] not in ('main', 'body>section'):
            continue
        match = re.search(r'(?is)<h1\b[^>]*>(.*?)</h1>', section['html'])
        if not match:
            continue
        raw = html.unescape(html.unescape(re.sub(r'<[^>]+>', '', match.group(1))))
        text = norm(raw.replace('&quot;', '&')).replace(' " ', ' & ')
        if text and ok_unit(text):
            return text + ' | ' + BRAND
    return fallback


def meta_title(translated, english, lang):
    """Keep the pipe-separated part of a title the translator dropped."""
    value = fix_brand(translated or '').replace('&quot;', '&').strip()
    source = fix_brand(english or '').strip()
    if '&' in source:
        value = value.replace(' " ', ' & ')
    if '|' in source and '|' not in value:
        tail = source.split('|')[-1].strip()
        local = META_TAIL.get(lang, {}).get(tail)
        if local:
            return (value + ' | ' + local) if value else (BRAND + ' | ' + local)
    if len(value) < 6:
        return source
    return value


def translate_language(lang, units, cache, waits=24, pause=240):
    """Translate one language, waiting out rate limits instead of failing."""
    table = {}
    pending = []
    for unit in units:
        cached = cache.get(cache_key(lang, unit))
        if cached:
            table[unit] = fix_brand(cached)
        else:
            pending.append(unit)
    print('[%s] cached %d, to translate %d' % (lang, len(table), len(pending)), flush=True)
    for attempt in range(waits):
        try:
            for batch in make_batches([unit for unit in pending if unit not in table]):
                for unit, value in zip(batch, translate_batch(batch, lang)):
                    if value:
                        table[unit] = fix_brand(value)
                        cache[cache_key(lang, unit)] = table[unit]
                json.dump(cache, open(CACHE_PATH, 'w', encoding='utf-8'))
                print('  [%s] %d/%d' % (lang, len(table), len(units)), flush=True)
                time.sleep(1.2)
            break
        except RateLimited as error:
            print('[%s] %s - waiting %ds before resuming' % (lang, error, pause), flush=True)
            time.sleep(pause)
    else:
        print('[%s] gave up after %d waits' % (lang, waits), flush=True)
    json.dump(cache, open(CACHE_PATH, 'w', encoding='utf-8'))
    print('[%s] %d/%d units translated' % (lang, len(table), len(units)), flush=True)
    return table


def main():
    names = pages()
    sections, metas = {}, {}
    texts, attrs = set(), set()
    for name in names:
        source = open(os.path.join(ROOT, name), encoding='utf-8', errors='replace').read()
        sections[name] = page_sections(source)
        metas[name] = page_meta(source)
        for _, english in sections[name]:
            collect(english, texts, attrs)
        for value in metas[name].values():
            key = norm(value)
            if ok_unit(key):
                texts.add(key)

    texts.add('Language')
    units = sorted(texts | attrs)
    print('pages: %d | sections: %d | text units: %d | attr units: %d'
          % (len(names), sum(len(v) for v in sections.values()), len(texts), len(attrs)))

    cache = {}
    if os.path.exists(CACHE_PATH):
        try:
            cache = json.load(open(CACHE_PATH, encoding='utf-8'))
        except Exception:
            cache = {}

    wanted = [a for a in sys.argv[1:] if a in TARGETS] or TARGETS
    translations = {}
    for lang in wanted:
        table = translate_language(lang, units, cache)
        if len(table) < len(units):
            print('[%s] incomplete: %d/%d units, packs left untouched'
                  % (lang, len(table), len(units)))
            continue
        translations[lang] = table

    def cached_table(code):
        """Rebuild a language's table from the cache (used by incremental runs)."""
        if code in translations:
            return translations[code]
        out = {}
        for unit in units:
            value = cache.get(cache_key(code, unit))
            if value:
                out[unit] = fix_brand(value)
        return out

    out_dir = os.path.join(ROOT, 'i18n', 'pages')
    os.makedirs(out_dir, exist_ok=True)
    overrides = title_rules.load_overrides()
    written = 0
    for name in names:
        slug = slug_of(name)
        for lang in TARGETS:
            if lang not in translations:
                continue
            table = translations[lang]
            pack_sections = [{'sel': selector,
                              'html': restore_empty_links(english, apply_nav(
                                  tidy_brackets(build_html(english, table)), lang))}
                             for selector, english in sections[name]]
            meta = {}
            for key, value in metas[name].items():
                if not value:
                    continue
                plain = norm(value)
                meta[key] = table.get(plain, value) if ok_unit(plain) else value
                if key in ('title', 'ogTitle', 'twitterTitle'):
                    meta[key] = meta_title(meta[key], value, lang)
            if norm(html.unescape(meta.get('title', ''))) == norm(html.unescape(metas[name].get('title', ''))):
                meta['title'] = heading_title(pack_sections, meta['title'])
            override = title_rules.plain_title(
                overrides.get(lang, {}).get(slug, ''))
            if override:
                fixed = html.escape(override, quote=False)
                meta['title'] = fixed
                meta['ogTitle'] = fixed
                meta['twitterTitle'] = fixed
            pack = {'v': 1, 'meta': meta, 'sections': pack_sections}
            with open(os.path.join(out_dir, '%s.%s.json' % (slug, lang)),
                      'w', encoding='utf-8', newline='\n') as handle:
                json.dump(pack, handle, ensure_ascii=False, separators=(',', ':'))
            written += 1
    print('pack files written:', written)

    available = ['en']
    for code in TARGETS:
        if all(os.path.exists(os.path.join(out_dir, '%s.%s.json' % (slug_of(name), code)))
               for name in names):
            available.append(code)
    with open(os.path.join(ROOT, 'i18n-languages.js'), 'w', encoding='utf-8', newline='\n') as handle:
        handle.write('/* Languages with a complete page-pack set (generated by tools/i18n-build.py). */\n'
                     'window.I18N_AVAILABLE = %s;\n' % json.dumps(available))
    print('languages available:', available)

    lang_js = ',\n    '.join("{ code: '%s', name: '%s' }" % (code, label) for code, label in LANGS)
    chrome = {}
    for code, _ in LANGS:
        if code not in available:
            continue
        if code == 'en':
            chrome[code] = {'language': 'Language'}
        else:
            table = cached_table(code)
            chrome[code] = {'language': table.get('Language') or 'Language'}
    chrome_js = ('/* Shared UI strings for the site language layer (10 languages).\n'
                 '   Generated by tools/i18n-build.py. */\n'
                 'window.I18NC = {\n'
                 '  LANGS: [\n    ' + lang_js + '\n  ],\n'
                 '  chrome: ' + json.dumps(chrome, ensure_ascii=False, indent=2) + '\n};\n')
    with open(os.path.join(ROOT, 'i18n-chrome.js'), 'w', encoding='utf-8', newline='\n') as handle:
        handle.write(chrome_js)
    print('wrote i18n-chrome.js')
    return 0


if __name__ == '__main__':
    sys.exit(main())
