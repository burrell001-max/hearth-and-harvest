#!/usr/bin/env python3
"""Build the five category landing pages and their language packs.

Each page reuses the recipe-page shell (header, footer, styles, language
switcher) and lists that category's recipe cards. The translated packs are
generated from the repaired homepage packs and the shared string cache, then
tools/i18n-static.py renders the nine language versions.

Usage: python tools/build-category-pages.py [--check]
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
from adsense_infeed import insert_ads  # noqa: E402
from adsense_loader_head import fix as loader_last  # noqa: E402

BASE = 'https://hearth-and-harvest.xyz'
TARGETS = ['es', 'fr', 'de', 'pt', 'it', 'nl', 'ja', 'ko', 'ar']
LANGS = ['en'] + TARGETS
SHELL = 'garlic-oil-pasta.html'

CATS = [
    {
        'key': 'dinner',
        'slug': 'dinner-recipes.html',
        'label': 'Dinner',
        'title': 'Dinner Recipes',
        'intro': ('Weeknight dinners that earn a spot in the rotation: pasta, '
                  'traybakes, skillet mains and a few things worth turning '
                  'the oven on for.'),
        'image': 'assets/images/recipes/garlic-oil-pasta.webp',
    },
    {
        'key': 'breakfast',
        'slug': 'breakfast-recipes.html',
        'label': 'Breakfast',
        'title': 'Breakfast Recipes',
        'intro': ('Slow mornings and fast ones: pancakes, waffles, eggs, oats '
                  'and smoothies that make the first meal count.'),
        'image': 'assets/images/recipes/buttermilk-waffles.webp',
    },
    {
        'key': 'dessert',
        'slug': 'dessert-recipes.html',
        'label': 'Dessert',
        'title': 'Dessert Recipes',
        'intro': ('Cakes, crisps, cookies and cold-set bars — the things we '
                  'bake when the meal is over and everyone stays at the table.'),
        'image': 'assets/images/recipes/chocolate-cake.webp',
    },
    {
        'key': 'healthy',
        'slug': 'healthy-recipes.html',
        'label': 'Healthy',
        'title': 'Healthy Recipes',
        'intro': ('Vegetable-forward plates, grain bowls and lighter mains '
                  'that still taste like dinner, not a compromise.'),
        'image': 'assets/images/recipes/greek-salad.webp',
    },
    {
        'key': 'quick meals',
        'slug': 'quick-meals-recipes.html',
        'label': 'Quick Meals',
        'title': 'Quick Meals',
        'intro': ('On the table in about half an hour: pastas, stir-fries, '
                  'tacos and breakfast-for-dinner for the nights nobody '
                  'wants to cook.'),
        'image': 'assets/images/recipes/one-pan-pasta.webp',
    },
]

TITLES = {
    'dinner': {'es': 'Recetas de cena', 'fr': 'Recettes de dîner',
               'de': 'Abendessen-Rezepte', 'pt': 'Receitas de jantar',
               'it': 'Ricette per la cena', 'nl': 'Dinerrecepten',
               'ja': 'ディナーレシピ', 'ko': '저녁 레시피', 'ar': 'وصفات العشاء'},
    'breakfast': {'es': 'Recetas de desayuno',
                  'fr': 'Recettes de petit-déjeuner',
                  'de': 'Frühstücksrezepte', 'pt': 'Receitas de café da manhã',
                  'it': 'Ricette per la colazione', 'nl': 'Ontbijtrecepten',
                  'ja': '朝食レシピ', 'ko': '아침 레시피', 'ar': 'وصفات الإفطار'},
    'dessert': {'es': 'Recetas de postres', 'fr': 'Recettes de dessert',
                'de': 'Dessert-Rezepte', 'pt': 'Receitas de sobremesa',
                'it': 'Ricette di dolci', 'nl': 'Dessertrecepten',
                'ja': 'デザートレシピ', 'ko': '디저트 레시피',
                'ar': 'وصفات الحلوى'},
    'healthy': {'es': 'Recetas saludables', 'fr': 'Recettes saines',
                'de': 'Gesunde Rezepte', 'pt': 'Receitas saudáveis',
                'it': 'Ricette salutari', 'nl': 'Gezonde recepten',
                'ja': 'ヘルシーレシピ', 'ko': '건강 레시피', 'ar': 'وصفات صحية'},
    'quick meals': {'es': 'Recetas rápidas', 'fr': 'Recettes rapides',
                    'de': 'Schnelle Rezepte', 'pt': 'Receitas rápidas',
                    'it': 'Ricette veloci', 'nl': 'Snelle recepten',
                    'ja': '時短レシピ', 'ko': '간단 레시피',
                    'ar': 'وصفات سريعة'},
}

LABELS = {
    'dinner': {'es': 'Cena', 'fr': 'Dîner', 'de': 'Abendessen', 'pt': 'Jantar',
               'it': 'Cena', 'nl': 'Diner', 'ja': 'ディナー', 'ko': '저녁',
               'ar': 'العشاء'},
    'breakfast': {'es': 'Desayuno', 'fr': 'Petit-déjeuner', 'de': 'Frühstück',
                  'pt': 'Café da manhã', 'it': 'Colazione', 'nl': 'Ontbijt',
                  'ja': '朝食', 'ko': '아침', 'ar': 'الإفطار'},
    'dessert': {'es': 'Postre', 'fr': 'Dessert', 'de': 'Dessert',
                'pt': 'Sobremesa', 'it': 'Dolce', 'nl': 'Dessert',
                'ja': 'デザート', 'ko': '디저트', 'ar': 'الحلوى'},
    'healthy': {'es': 'Saludable', 'fr': 'Saines', 'de': 'Gesund',
                'pt': 'Saudável', 'it': 'Salutare', 'nl': 'Gezond',
                'ja': 'ヘルシー', 'ko': '건강식', 'ar': 'صحي'},
    'quick meals': {'es': 'Comidas rápidas', 'fr': 'Repas rapides',
                    'de': 'Schnelle Gerichte', 'pt': 'Refeições rápidas',
                    'it': 'Pasti veloci', 'nl': 'Snelle maaltijden',
                    'ja': '時短料理', 'ko': '간단 요리', 'ar': 'وجبات سريعة'},
}

CARD = re.compile(r'(?is)<a href="([a-z0-9-]+)\.html"[^>]*>\s*'
                  r'<article class="recipe-card">.*?</article>\s*</a>')
CHIPS = re.compile(r'(?is)(<div id="categoryChips"[^>]*>.*?</div>)')
MARKER = 'data-category-pages'
JSONLD = re.compile(r'(?is)<script type="application/ld\+json">.*?</script>')


def read(rel):
    with open(os.path.join(ROOT, rel), encoding='utf-8') as handle:
        return handle.read()


def write(rel, text):
    with open(os.path.join(ROOT, rel), 'w', encoding='utf-8',
              newline='\n') as handle:
        handle.write(text)


def plain(value):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', '', value))).strip()


def english_cards():
    """category key -> [original card markup], preserving site card HTML."""
    grouped = collections.defaultdict(list)
    for match in CARD.finditer(read('index.html')):
        block = match.group(0)
        span = re.search(r'<span style="color: var\(--primary\)[^>]*>(.*?)</span>',
                         block, re.S)
        if not span:
            continue
        grouped[plain(span.group(1)).lower()].append(block)
    return grouped


def hreflang(slug):
    links = []
    for lang in LANGS:
        path = '/' + lang + '/' + slug if lang != 'en' else '/' + slug
        links.append('<link rel="alternate" hreflang="%s" href="%s%s">'
                     % (lang, BASE, path))
    links.append('<link rel="alternate" hreflang="x-default" href="%s/%s">'
                 % (BASE, slug))
    return '\n'.join(links)


def meta_block(page, cards, english_names, is_en=True):
    url = BASE + '/' + page['slug']
    items = [{'@type': 'ListItem', 'position': i,
              'url': BASE + '/' + slug + '.html', 'name': name}
             for i, (slug, name) in enumerate(english_names, 1)]
    collection = {
        '@context': 'https://schema.org',
        '@type': 'CollectionPage',
        'name': page['title'],
        'description': page['intro'],
        'url': url,
        'inLanguage': 'en',
        'isPartOf': {'@type': 'WebSite', 'name': 'Hearth & Harvest',
                     'url': BASE + '/'},
        'mainEntity': {'@type': 'ItemList', 'numberOfItems': len(items),
                       'itemListElement': items},
    }
    breadcrumb = {
        '@context': 'https://schema.org',
        '@type': 'BreadcrumbList',
        'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'Home',
             'item': BASE + '/'},
            {'@type': 'ListItem', 'position': 2, 'name': page['label'],
             'item': url},
        ],
    }
    return ('<script type="application/ld+json">\n%s\n</script>\n'
            '<script type="application/ld+json">\n%s\n</script>'
            % (json.dumps(collection, ensure_ascii=False, indent=2),
               json.dumps(breadcrumb, ensure_ascii=False, indent=2)))


def head(page, cards, english_names):
    shell = read(SHELL)
    head = shell.split('</head>')[0]
    head = re.sub(r'(?is)<title>.*?</title>',
                  '<title>%s | Hearth &amp; Harvest</title>'
                  % html.escape(page['title'], quote=False), head)
    head = re.sub(r'(?is)<meta name="description" content="[^"]*">',
                  '<meta name="description" content="%s">'
                  % escape_attr(page['intro']), head)
    head = re.sub(r'(?is)<link rel="canonical" href="[^"]*">',
                  '<link rel="canonical" href="%s/%s">'
                  % (BASE, page['slug']), head)
    head = re.sub(r'(?is)<link rel="alternate" hreflang="[^"]*" href="[^"]*">',
                  '', head)
    head = head.replace('<meta property="og:title"',
                        '%s\n<meta property="og:title"' % hreflang(page['slug']),
                        1)
    head = re.sub(r'(?is)<meta property="og:title" content="[^"]*">',
                  '<meta property="og:title" content="%s | Hearth &amp; Harvest">'
                  % escape_attr(page['title']), head)
    head = re.sub(r'(?is)<meta property="og:description" content="[^"]*">',
                  '<meta property="og:description" content="%s">'
                  % escape_attr(page['intro']), head)
    head = re.sub(r'(?is)<meta property="og:type" content="[^"]*">',
                  '<meta property="og:type" content="website">', head)
    head = re.sub(r'(?is)<meta property="og:url" content="[^"]*">',
                  '<meta property="og:url" content="%s/%s">'
                  % (BASE, page['slug']), head)
    head = re.sub(r'(?is)<meta property="og:image" content="[^"]*">',
                  '<meta property="og:image" content="%s/%s">'
                  % (BASE, page['image']), head)
    head = re.sub(r'(?is)<meta name="twitter:title" content="[^"]*">',
                  '<meta name="twitter:title" content="%s | Hearth &amp; Harvest">'
                  % escape_attr(page['title']), head)
    head = re.sub(r'(?is)<meta name="twitter:description" content="[^"]*">',
                  '<meta name="twitter:description" content="%s">'
                  % escape_attr(page['intro']), head)
    head = JSONLD.sub('', head)
    head = head.replace('</head>', meta_block(page, cards, english_names)
                        + '\n</head>', 1)
    extra = """
<style>
.category-intro {max-width: 820px; margin: 12px auto 30px; padding: 0 20px;
  color: var(--text-muted); font-size: 1.12rem; line-height: 1.6;}
.category-pages {max-width: 900px; margin: 18px auto 0; padding: 0 20px;
  color: var(--text-muted); font-size: 0.95rem;}
.category-links {max-width: 1100px; margin: 34px auto 0; padding: 0 20px;
  color: var(--text-muted); font-size: 0.95rem;}
.recipe-grid {display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 28px; max-width: 1200px; margin: 0 auto; padding: 0 20px;}
.recipe-card {background: #fff; border-radius: 12px; overflow: hidden;
  box-shadow: 0 4px 15px rgba(0,0,0,0.06); height: 100%;}
.recipe-card img {width: 100%; height: 220px; object-fit: cover;}
</style>
"""
    head = head.replace('</head>', extra + '</head>', 1)
    # the AdSense loader must stay the last item in <head>
    return loader_last(head)[0]


def page_html(page, cards, english_names):
    shell = read(SHELL)
    body = shell.split('</head>', 1)[1]
    body = re.sub(r'(?is)<main\b[^>]*>.*?</main>', '', body)
    links = ' &middot; '.join(
        '<a href="%s">%s</a>' % (other['slug'], other['label'])
        for other in CATS if other['slug'] != page['slug'])
    main = """
<main>
    <a href="index.html#recipes" class="back-link">&larr; All recipes</a>
    <h1>%s</h1>
    <p class="category-intro">%s</p>
    <div class="recipe-grid">
%s
    </div>
    <p class="category-links"><strong>Browse categories:</strong> %s</p>
</main>
""" % (html.escape(page['title'], quote=False),
       html.escape(page['intro'], quote=False), '\n'.join(cards), links)
    return head(page, cards, english_names) + '</head>' + body.replace(
        '<footer>', main + '<footer>', 1)


def pack_cards(lang):
    """translated homepage card data: slug -> (name, description)."""
    path = os.path.join(ROOT, 'i18n', 'pages', 'index.%s.json' % lang)
    cards = {}
    if os.path.exists(path):
        with open(path, encoding='utf-8') as handle:
            main = next(s['html'] for s in json.load(handle)['sections']
                        if s['sel'] == 'main')
        for match in CARD.finditer(main):
            block = match.group(0)
            h3 = re.search(r'(?is)<h3[^>]*>(.*?)</h3>', block)
            desc = re.search(r'<p style="color: var\(--text-muted\)[^>]*>(.*?)</p>',
                             block, re.S)
            if h3:
                cards[match.group(1)] = (
                    plain(h3.group(1)), plain(desc.group(1)) if desc else '')
    return cards


def translated_main(page, lang, data, cards, english_blocks, back, browse):
    label = LABELS[page['key']][lang]
    blocks = []
    for slug in cards:
        name, desc = data.get(slug, (slug.replace('-', ' '), ''))
        block = english_blocks[slug]
        block = block.replace('src="assets/', 'src="/assets/')
        block = re.sub(r'(?is)(<h3[^>]*>).*?(</h3>)',
                       lambda m: m.group(1) + escape_attr(name) + m.group(2),
                       block, count=1)
        block = re.sub(r'(?is)(<p style="color: var\(--text-muted\)[^>]*>).*?(</p>)',
                       lambda m: m.group(1) + escape_attr(desc) + m.group(2),
                       block, count=1)
        block = re.sub(r'(?is)(<span style="color: var\(--primary\)[^>]*>).*?(</span>)',
                       lambda m: m.group(1) + label + m.group(2),
                       block, count=1)
        block = re.sub(r'alt="[^"]*"',
                       'alt="%s"' % escape_attr(name), block, count=1)
        blocks.append(block)
    links = ' &middot; '.join(
        '<a href="%s">%s</a>' % (other['slug'], LABELS[other['key']][lang])
        for other in CATS if other['slug'] != page['slug'])
    return """
    <a href="../index.html#recipes" class="back-link">&larr; %s</a>
    <h1>%s</h1>
    <p class="category-intro">%s</p>
    <div class="recipe-grid">
%s
    </div>
    <p class="category-links"><strong>%s</strong> %s</p>
""" % (back, escape_attr(page['title_tr'][lang]),
       escape_attr(page['intro_tr'][lang]), '\n'.join(blocks), browse, links)


def homepage_links(lang):
    label = {'en': 'Browse all:', 'es': 'Ver todas:', 'fr': 'Voir toutes :',
             'de': 'Alle ansehen:', 'pt': 'Ver todas:', 'it': 'Sfoglia tutte:',
             'nl': 'Bekijk alles:', 'ja': 'すべて見る:', 'ko': '전체 보기:',
             'ar': 'تصفح الكل:'}[lang]
    links = ' &middot; '.join(
        '<a href="%s">%s</a>'
        % (page['slug'], page['label'] if lang == 'en' else LABELS[page['key']][lang])
        for page in CATS)
    return ('<p class="category-pages" %s style="max-width:900px;margin:18px '
            'auto 0;padding:0 20px;color:var(--text-muted);font-size:0.95rem;">'
            '%s %s</p>' % (MARKER, label, links))


def patch_homepage(lang, check):
    if lang == 'en':
        rel = 'index.html'
        text = read(rel)
    else:
        rel = os.path.join('i18n', 'pages', 'index.%s.json' % lang)
        if not os.path.exists(os.path.join(ROOT, rel)):
            return False
        with open(os.path.join(ROOT, rel), encoding='utf-8') as handle:
            pack = json.load(handle)
        main_index = next((i for i, s in enumerate(pack['sections'])
                           if s['sel'] == 'main'), None)
        if main_index is None:
            return False
        text = pack['sections'][main_index]['html']
        if MARKER in text:
            return False
        match = CHIPS.search(text)
        if not match:
            return False
        text = text[:match.end(1)] + '\n' + homepage_links(lang) + text[match.end(1):]
        if not check:
            pack['sections'][main_index]['html'] = text
            with open(os.path.join(ROOT, rel), 'w', encoding='utf-8',
                      newline='\n') as handle:
                json.dump(pack, handle, ensure_ascii=False,
                          separators=(',', ':'))
        return True

    if MARKER in text:
        return False
    match = CHIPS.search(text)
    if not match:
        return False
    text = text[:match.end(1)] + '\n' + homepage_links('en') + text[match.end(1):]
    if not check:
        write(rel, text)
    return True


def sitemap(check):
    rel = 'sitemap.xml'
    text = read(rel)
    added = 0
    for page in CATS:
        for lang in LANGS:
            url = BASE + ('/' + lang if lang != 'en' else '') + '/' + page['slug']
            if '<loc>%s</loc>' % url in text:
                continue
            entry = """  <url>
    <loc>%s</loc>
    <lastmod>2026-12-02</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.7</priority>
  </url>
""" % url
            text = text.replace('</urlset>', entry + '</urlset>', 1)
            added += 1
    if added and not check:
        write(rel, text)
    return added


def main():
    check = '--check' in sys.argv[1:]
    grouped = english_cards()
    english = {}
    problems = []
    for page in CATS:
        cards = grouped.get(page['key'], [])
        if not cards:
            problems.append('%s: no cards' % page['key'])
            continue
        names = []
        for block in cards:
            h3 = re.search(r'(?is)<h3[^>]*>(.*?)</h3>', block)
            href = re.search(r'href="([^"]+)\.html"', block)
            names.append((href.group(1), plain(h3.group(1))))
        english[page['slug']] = (page, cards, names)
        if not page['intro']:
            problems.append('%s: no intro' % page['key'])

    cache = load_cache()
    for page, cards, names in english.values():
        page['title_tr'] = {}
        page['intro_tr'] = {}
    for lang in TARGETS:
        titles = [TITLES[p['key']][lang] for p in CATS]
        intros = translate_lines([p['intro'] for p in CATS], lang, cache)
        browse = translate_lines(['Browse categories:'], lang, cache)[0]
        for page, title, intro in zip(CATS, titles, intros):
            page['title_tr'][lang] = title
            page['intro_tr'][lang] = intro
        data = pack_cards(lang)
        for page in CATS:
            slug = page['slug'][:-5]
            pack_path = os.path.join('i18n', 'pages', '%s.%s.json' % (slug, lang))
            cards = [slug for slug, _ in english[page['slug']][2]]
            blocks = {slug: block for slug, block in zip(
                cards, english[page['slug']][1])}
            main = translated_main(page, lang, data, cards, blocks,
                                   *_back_link(lang), browse)
            target = os.path.join(ROOT, pack_path)
            shell_pack = os.path.join(ROOT, 'i18n', 'pages',
                                      '%s.%s.json' % (SHELL[:-5], lang))
            with open(shell_pack, encoding='utf-8') as handle:
                shell = json.load(handle)
            header = next(s['html'] for s in shell['sections']
                           if s['sel'] == 'header')
            footer = next(s['html'] for s in shell['sections']
                          if s['sel'] == 'footer')
            pack = {
                'v': 1,
                'meta': {
                    'title': '%s | Hearth &amp; Harvest'
                             % escape_attr(page['title_tr'][lang]),
                    'description': escape_attr(page['intro_tr'][lang]),
                    'ogTitle': escape_attr(page['title_tr'][lang]),
                    'ogDescription': escape_attr(page['intro_tr'][lang]),
                },
                'sections': [
                    {'sel': 'header', 'html': header},
                    {'sel': 'main', 'html': main},
                    {'sel': 'footer', 'html': footer},
                ],
            }
            if not check:
                with open(target, 'w', encoding='utf-8', newline='\n') as handle:
                    json.dump(pack, handle, ensure_ascii=False,
                              separators=(',', ':'))

    if not check:
        for page, cards, names in english.values():
            write(page['slug'], insert_ads(page_html(page, cards, names)))
        for lang in LANGS:
            patch_homepage(lang, check)
    sitemap_added = sitemap(check)

    print('category pages:', len(english), '| cards:',
          {p['key']: len(c) for p, c, _ in english.values()})
    print('packs:', len(english) * len(TARGETS),
          '| sitemap entries added:', sitemap_added)
    if check:
        for page in CATS:
            if not os.path.exists(os.path.join(ROOT, page['slug'])):
                problems.append('%s page missing' % page['slug'])
            for lang in TARGETS:
                path = os.path.join(ROOT, 'i18n', 'pages',
                                    '%s.%s.json' % (page['slug'][:-5], lang))
                if not os.path.exists(path):
                    problems.append('%s pack missing (%s)'
                                    % (page['slug'], lang))
        print('problems:', problems or 'none')
        return 1 if problems else 0
    return 0


def _back_link(lang):
    path = os.path.join(ROOT, 'i18n', 'pages', '%s.%s.json' % (SHELL[:-5], lang))
    with open(path, encoding='utf-8') as handle:
        main = next(s['html'] for s in json.load(handle)['sections']
                    if s['sel'] == 'main')
    match = re.search(r'class="back-link">(.*?)</a>', main, re.S)
    label = plain(match.group(1)) if match else ''
    label = label.lstrip('← ').strip()
    return (label or 'All recipes',)


if __name__ == '__main__':
    sys.exit(main())
