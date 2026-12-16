#!/usr/bin/env python3
"""Repair the broken strings in the nine translated page packs.

The packs were built with recipe names, timing labels and card headings left in
English, plus double-escaped entities, leaked brand tokens and a few outright
mistranslations ("Petroleo Pasta"). This tool rewrites the packs in place:

  * recipe names (h1, homepage card headings) in the page languages
  * Prep Time / Cook Time / Servings / Category labels and "mins"
  * titles rebuilt as "<local recipe name> <local Recipe> | Hearth & Harvest"
  * double-escaped entities, leaked 【...】 / [[...]] tokens, Petroleo
  * category chips and card labels in the page languages

Usage: python tools/i18n-fix-strings.py [--check]
"""
import glob
import html
import json
import os
import re
import sys
import collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from i18n_gtx import escape_attr, load_cache, translate_lines  # noqa: E402
from titles import (BRAND, MAX_LEN, SUFFIX, load_overrides, plain_title)  # noqa: E402

BASE = 'https://hearth-and-harvest.xyz'
VERSION = '20261202'
TARGETS = ['es', 'fr', 'de', 'pt', 'it', 'nl', 'ja', 'ko', 'ar']

NON_RECIPE = {
    'index.html', '404.html', 'about.html', 'contact.html',
    'privacy-policy.html', 'cookie-policy.html', 'terms.html',
    'blog/index.html', 'googled689e5fb78af45db.html',
    'recipe-template.html',
}

RECIPE_WORD = {
    'es': 'Receta', 'fr': 'Recette', 'de': 'Rezept', 'pt': 'Receita',
    'it': 'Ricetta', 'nl': 'Recept', 'ja': 'レシピ', 'ko': '레시피',
    'ar': 'وصفة',
}

UI = {
    'prep': {'es': 'Tiempo de preparación:', 'fr': 'Temps de préparation :',
             'de': 'Vorbereitungszeit:', 'pt': 'Tempo de preparo:',
             'it': 'Tempo di preparazione:', 'nl': 'Voorbereidingstijd:',
             'ja': '準備時間:', 'ko': '준비 시간:', 'ar': 'وقت التحضير:'},
    'cook': {'es': 'Tiempo de cocción:', 'fr': 'Temps de cuisson :',
             'de': 'Kochzeit:', 'pt': 'Tempo de cozimento:',
             'it': 'Tempo di cottura:', 'nl': 'Bereidingstijd:',
             'ja': '調理時間:', 'ko': '조리 시간:', 'ar': 'وقت الطهي:'},
    'servings': {'es': 'Porciones:', 'fr': 'Portions :', 'de': 'Portionen:',
                 'pt': 'Porções:', 'it': 'Porzioni:', 'nl': 'Porties:',
                 'ja': '人数:', 'ko': '인분:', 'ar': 'الحصص:'},
    'category': {'es': 'Categoría:', 'fr': 'Catégorie :', 'de': 'Kategorie:',
                 'pt': 'Categoria:', 'it': 'Categoria:', 'nl': 'Categorie:',
                 'ja': 'カテゴリー:', 'ko': '카테고리:', 'ar': 'الفئة:'},
}

MINS = {'es': 'min', 'fr': 'min', 'de': 'Min.', 'pt': 'min', 'it': 'min',
        'nl': 'min', 'ja': '分', 'ko': '분', 'ar': 'دقيقة'}

CATEGORIES = {
    'dinner': {'label': {'es': 'Cena', 'fr': 'Dîner', 'de': 'Abendessen',
                         'pt': 'Jantar', 'it': 'Cena', 'nl': 'Diner',
                         'ja': 'ディナー', 'ko': '저녁', 'ar': 'العشاء'}},
    'breakfast': {'label': {'es': 'Desayuno', 'fr': 'Petit-déjeuner',
                            'de': 'Frühstück', 'pt': 'Café da manhã',
                            'it': 'Colazione', 'nl': 'Ontbijt',
                            'ja': '朝食', 'ko': '아침', 'ar': 'الإفطار'}},
    'dessert': {'label': {'es': 'Postre', 'fr': 'Dessert', 'de': 'Dessert',
                          'pt': 'Sobremesa', 'it': 'Dolce', 'nl': 'Dessert',
                          'ja': 'デザート', 'ko': '디저트', 'ar': 'الحلوى'}},
    'healthy': {'label': {'es': 'Saludable', 'fr': 'Saines', 'de': 'Gesund',
                          'pt': 'Saudável', 'it': 'Salutare',
                          'nl': 'Gezond', 'ja': 'ヘルシー', 'ko': '건강식',
                          'ar': 'صحي'}},
    'quick meals': {'label': {'es': 'Comidas rápidas', 'fr': 'Repas rapides',
                              'de': 'Schnelle Gerichte',
                              'pt': 'Refeições rápidas', 'it': 'Pasti veloci',
                              'nl': 'Snelle maaltijden', 'ja': '時短料理',
                              'ko': '간단 요리', 'ar': 'وجبات سريعة'}},
}

ALL_LABEL = {'es': 'Todos', 'fr': 'Toutes', 'de': 'Alle', 'pt': 'Todos',
             'it': 'Tutti', 'nl': 'Alle', 'ja': 'すべて', 'ko': '전체',
             'ar': 'الكل'}

ENTITY_PAIRS = [
    ('&amp;amp;', '&amp;'), ('&amp;quot;', '&quot;'),
    ('&amp;lt;', '&lt;'), ('&amp;gt;', '&gt;'),
    ('&amp;#39;', '&#39;'), ('&amp;nbsp;', '&nbsp;'),
]

TOKEN = re.compile(r'【[^】]{0,16}】|\[\[[^\]]{0,16}\]\]')
CARD = re.compile(r'(?is)<a href="([a-z0-9-]+)\.html"[^>]*>\s*'
                  r'<article class="recipe-card">.*?</article>\s*</a>')
CHIP = re.compile(r'(?is)(<button class="category-chip" '
                  r'data-category="([^"]+)"[^>]*>)(.*?)(</button>)')
CHIPS_BLOCK = re.compile(r'(?is)(<div id="categoryChips"[^>]*>.*?</div>)')
PETROLEO = re.compile(r'[Pp]etróleo')

# Names the service returns unchanged because the dish keeps its English name.
NAME_FIXUPS = {
    ('de', 'Chicken Caesar Wrap'): 'Hähnchen-Caesar-Wrap',
    ('de', 'Dutch Oven Beef Chili'): 'Rindereintopf im Bräter',
}


def norm(value):
    return re.sub(r'\s+', ' ', value).strip()


def plain(value):
    return norm(html.unescape(re.sub(r'<[^>]+>', '', value)))


def escape(value):
    return html.escape(value, quote=False)


def pages():
    out = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if not d.startswith('.') and
                   d not in ('node_modules', 'i18n', 'es', 'fr', 'de', 'pt',
                             'it', 'nl', 'ja', 'ko', 'ar')]
        for name in files:
            if not name.endswith('.html') or name in ('recipe-template.html',
                                                      'googled689e5fb78af45db.html'):
                continue
            out.append(os.path.relpath(os.path.join(base, name), ROOT)
                       .replace(os.sep, '/'))
    return sorted(out)


def slug_of(rel):
    return rel[:-5].replace('/', '-')


def read(path):
    with open(os.path.join(ROOT, path), encoding='utf-8') as handle:
        return handle.read()


def write(path, text):
    with open(os.path.join(ROOT, path), 'w', encoding='utf-8',
              newline='\n') as handle:
        handle.write(text)


def card_categories():
    """slug -> the English category shown on its homepage card."""
    found = {}
    for match in CARD.finditer(read('index.html')):
        block = match.group(0)
        label = re.search(r'<span style="color: var\(--primary\)[^>]*>(.*?)</span>',
                          block, re.S)
        if label:
            found[match.group(1)] = plain(label.group(1)).lower()
    return found


def english_recipes():
    """slug -> (English h1, category)."""
    categories = card_categories()
    out = {}
    for rel in pages():
        if rel in NON_RECIPE:
            continue
        body = read(rel)
        if '"@type": "Recipe"' not in body:
            continue
        h1 = re.search(r'(?is)<h1[^>]*>(.*?)</h1>', body)
        slug = slug_of(rel)
        if not h1 or slug not in categories:
            continue
        out[slug] = (plain(h1.group(1)), categories[slug])
    return out


def clean(text):
    for _ in range(3):
        before = text
        for old, new in ENTITY_PAIRS:
            text = text.replace(old, new)
        if text == before:
            break
    text = TOKEN.sub('Hearth & Harvest', text)
    text = text.replace('HearthHarvestについて', 'Hearth & Harvestについて')
    return text


def fix_homepage(main, lang, names, labels, check, problems):
    def repl_card(match):
        block, slug = match.group(0), match.group(1)
        if slug not in names:
            return block
        block = re.sub(r'(?is)(<h3[^>]*>).*?(</h3>)',
                       lambda m: m.group(1) + escape(names[slug]) + m.group(2),
                       block, count=1)
        if slug in labels:
            block = re.sub(r'(?is)(<span style="color: var\(--primary\)[^>]*>).*?(</span>)',
                           lambda m: m.group(1) + labels[slug] + m.group(2),
                           block, count=1)
        return block

    main = CARD.sub(repl_card, main)

    def repl_chip(match):
        key = match.group(2)
        if key == 'all':
            label = ALL_LABEL[lang]
        elif key in CATEGORIES:
            label = CATEGORIES[key]['label'][lang]
        else:
            return match.group(0)
        return match.group(1) + label + match.group(4)

    main = CHIP.sub(repl_chip, main)
    if check:
        allowed = {CATEGORIES[key]['label'][lang].lower()
                   for key in CATEGORIES}
        for match in CARD.finditer(main):
            block = match.group(0)
            span = re.search(r'<span style="color: var\(--primary\)[^>]*>(.*?)</span>',
                             block, re.S)
            if span and plain(span.group(1)).lower() not in allowed:
                problems['category labels'] += 1
    return main


def fix_recipe(main, meta, lang, slug, english_h1, category, name,
               problems, check):
    cat_label = CATEGORIES[category]['label'][lang]

    main = re.sub(r'(?is)(<h1[^>]*>).*?(</h1>)',
                  lambda m: m.group(1) + escape(name) + m.group(2),
                  main, count=1)

    main = re.sub(r'(?is)<strong>\s*prep time\s*:\s*</strong>',
                  '<strong>%s</strong>' % UI['prep'][lang], main)
    main = re.sub(r'(?is)<strong>\s*cook time\s*:\s*</strong>',
                  '<strong>%s</strong>' % UI['cook'][lang], main)
    main = re.sub(r'(?is)<strong>\s*servings\s*:\s*</strong>',
                  '<strong>%s</strong>' % UI['servings'][lang], main)
    main = re.sub(r'(?is)<strong>\s*category\s*:\s*</strong>\s*[^<]*',
                  '<strong>%s</strong> %s' % (UI['category'][lang], cat_label),
                  main)

    def mins(match):
        gap = '' if lang in ('ja', 'ko') else ' '
        return match.group(1) + gap + MINS[lang]

    main = re.sub(r'\b(\d+)\s*mins\b', mins, main)
    main = clean(main)

    title = '%s %s | Hearth & Harvest' % (name, RECIPE_WORD[lang])
    if len(plain_title(title)) > MAX_LEN:
        title = '%s | Hearth & Harvest' % name
    if len(plain_title(title)) > MAX_LEN:
        room = MAX_LEN - len(SUFFIX)
        words = name.split()
        while len(words) > 1 and len(' '.join(words)) > room:
            words.pop()
        title = (' '.join(words) or name[:room]) + SUFFIX
    meta['title'] = escape(title)
    meta['ogTitle'] = escape(title)
    meta['twitterTitle'] = escape(title)
    meta['ogDescription'] = escape(meta.get('description', ''))

    if check:
        if re.search(r'(?is)<strong>\s*(prep|cook) time\s*:|'
                     r'<strong>\s*servings\s*:', main):
            problems['timing labels'] += 1
        if re.search(r'\b\d+\s*mins\b', main):
            problems['mins'] += 1
        h1 = re.search(r'(?is)<h1[^>]*>(.*?)</h1>', main)
        if h1 and plain(h1.group(1)) == english_h1 and lang != 'it':
            problems['h1 left in English'] += 1
        if lang != 'it' and english_h1 in html.unescape(meta.get('title', '')):
            problems['title left in English'] += 1
        allowed = {CATEGORIES[key]['label'][lang].lower()
                   for key in CATEGORIES}
        label = HTML_LABEL.search(main)
        if label and label.group(1).lower() not in allowed:
            problems['category labels'] += 1
    return main, meta


HTML_LABEL = re.compile(r'>\s*(Dinner|Breakfast|Dessert|Healthy|Quick Meals)\s*<')


def main():
    check = '--check' in sys.argv[1:]
    problems = collections.Counter()
    cache = load_cache()
    overrides = load_overrides()
    recipes = english_recipes()
    if not recipes:
        raise SystemExit('no English recipe pages found')
    cats = card_categories()
    print('recipe pages:', len(recipes), '| categories:',
          collections.Counter(c for _, c in recipes.values()))
    names = {slug: h1 for slug, (h1, _) in recipes.items()}
    unique_names = sorted(set(names.values()))

    translated = {}
    for lang in TARGETS:
        values = translate_lines(unique_names, lang, cache)
        table = dict(zip(unique_names, values))
        translated[lang] = {
            slug: NAME_FIXUPS.get((lang, table[name]), table[name])
            for slug, name in names.items()}

    changed_files = 0
    for lang in TARGETS:
        for path in sorted(glob.glob(os.path.join(
                ROOT, 'i18n', 'pages', '*.%s.json' % lang))):
            rel = os.path.basename(path)
            slug = rel[:-(len(lang) + 6)]
            with open(path, encoding='utf-8') as handle:
                pack = json.load(handle)
            before = json.dumps(pack, ensure_ascii=False, sort_keys=True)
            meta = pack.setdefault('meta', {})
            for key, value in list(meta.items()):
                if isinstance(value, str):
                    meta[key] = clean(value)
            for section in pack.get('sections', []):
                section['html'] = clean(section.get('html', ''))

            main_index = next((i for i, s in enumerate(pack['sections'])
                               if s['sel'] == 'main'), None)
            if main_index is not None:
                main = pack['sections'][main_index]['html']
                if slug == 'index':
                    labels = {slug: CATEGORIES[cat]['label'][lang]
                              for slug, (_, cat) in recipes.items()}
                    main = fix_homepage(main, lang, translated[lang], labels,
                                        check, problems)
                elif slug in recipes:
                    english_h1, category = recipes[slug]
                    main, meta = fix_recipe(
                        main, meta, lang, slug, english_h1, category,
                        translated[lang][slug], problems, check)
                else:
                    main = re.sub(r'(?is)<strong>\s*prep time\s*:\s*</strong>',
                                  '<strong>%s</strong>' % UI['prep'][lang], main)
                    main = re.sub(r'petróleo', 'aceite', main) if lang == 'es' else main
                pack['sections'][main_index]['html'] = main

            override = plain_title(overrides.get(lang, {}).get(slug, ''))
            if override:
                fixed = escape(override)
                meta['title'] = fixed
                meta['ogTitle'] = fixed
                meta['twitterTitle'] = fixed

            if lang == 'es':
                for key, value in list(meta.items()):
                    if isinstance(value, str):
                        meta[key] = PETROLEO.sub('Aceite', value)
                for section in pack['sections']:
                    section['html'] = PETROLEO.sub('Aceite', section['html'])

            after = json.dumps(pack, ensure_ascii=False, sort_keys=True)
            if after != before:
                changed_files += 1
                if not check:
                    with open(path, 'w', encoding='utf-8', newline='\n') as handle:
                        json.dump(pack, handle, ensure_ascii=False,
                                  separators=(',', ':'))

    print('changed packs:', changed_files)
    if check:
        print('problems:', dict(problems) or 'none')
        return 1 if problems else 0
    return 0


if __name__ == '__main__':
    sys.exit(main())
