#!/usr/bin/env python3
"""Shared page-title rules for the generators and the title check.

Every page title is plain text in the form "<Page Name> | Hearth &amp; Harvest".
The brand is never translated. The override map in i18n/titles.json holds the
curated translated titles that replace the machine titles which were too long,
still in English, missing the brand or colliding with another page.
"""

import html
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OVERRIDES_PATH = os.path.join(ROOT, 'i18n', 'titles.json')
BRAND = 'Hearth & Harvest'
SUFFIX = ' | ' + BRAND
MAX_LEN = 65
LANGS = ('ar', 'de', 'es', 'fr', 'it', 'ja', 'ko', 'nl', 'pt')

TITLE_RE = re.compile(r'(<title\b[^>]*>)(.*?)(</title>)', re.I | re.S)
OG_RE = re.compile(r'(<meta\s+property="og:title"\s+content=")([^"]*)(")', re.I)
TW_RE = re.compile(r'(<meta\s+name="twitter:title"\s+content=")([^"]*)(")', re.I)
JSONLD_RE = re.compile(
    r'(<script\s+type="application/ld\+json">)(.*?)(</script>)', re.I | re.S)
PAGE_TYPES = {
    'Recipe', 'Article', 'BlogPosting', 'NewsArticle', 'WebSite', 'Blog',
    'CollectionPage', 'WebPage', 'AboutPage', 'ContactPage', 'ItemPage',
}


def load_overrides():
    if not os.path.exists(OVERRIDES_PATH):
        return {}
    with open(OVERRIDES_PATH, encoding='utf-8') as handle:
        return json.load(handle)


def plain_title(value):
    """Decode entities, drop leaked translation tokens, collapse whitespace."""
    if not value:
        return ''
    text = html.unescape(html.unescape(str(value)))
    text = text.replace('\u3010B\u3011', BRAND).replace('[[B]]', BRAND)
    text = text.replace('[[L]]', 'HearthHarvest')
    text = re.sub(r'\[\[\s*\d+\s*\]\]', '', text)
    return re.sub(r'\s+', ' ', text).strip()


def title_override(lang, slug):
    return plain_title(load_overrides().get(lang, {}).get(slug, ''))


def extract_title(document):
    match = TITLE_RE.search(document)
    return plain_title(match.group(2)) if match else ''


def sync_head(document, title):
    """Make <title>, og:title, twitter:title and the JSON-LD page name agree."""
    plain = plain_title(title)
    text_value = html.escape(plain, quote=False)
    attr_value = html.escape(plain, quote=True)

    if TITLE_RE.search(document):
        document = TITLE_RE.sub(
            lambda m: m.group(1) + text_value + m.group(3),
            document, count=1)
    if OG_RE.search(document):
        document = OG_RE.sub(
            lambda m: m.group(1) + attr_value + m.group(3),
            document, count=1)
    if TW_RE.search(document):
        document = TW_RE.sub(
            lambda m: m.group(1) + attr_value + m.group(3),
            document, count=1)
    else:
        tag = '<meta name="twitter:title" content="%s">' % attr_value
        anchor = OG_RE.search(document) or TITLE_RE.search(document)
        if anchor:
            line_start = document.rfind('\n', 0, anchor.start())
            indent = ''
            if line_start != -1:
                prefix = document[line_start + 1:anchor.start()]
                if not prefix.strip():
                    indent = prefix
            document = (document[:anchor.end()] + '\n' + indent + tag
                        + document[anchor.end():])
        elif '</head>' in document:
            document = document.replace('</head>', tag + '\n</head>', 1)

    def fix_jsonld(match):
        raw = match.group(2)
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return match.group(0)
        if not isinstance(data, dict):
            return match.group(0)
        kind = data.get('@type')
        changed = False
        if isinstance(data.get('headline'), str):
            data['headline'] = plain
            changed = True
        elif isinstance(data.get('name'), str) and kind in PAGE_TYPES:
            data['name'] = plain
            changed = True
        if not changed:
            return match.group(0)
        pretty = json.dumps(data, ensure_ascii=False, indent=2)
        return match.group(1) + '\n' + pretty + '\n' + match.group(3)

    return JSONLD_RE.sub(fix_jsonld, document)
