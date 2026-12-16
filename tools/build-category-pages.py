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
        'guide': (
            '      <h2>On the table in about half an hour</h2>\n'
            '      <p>Four of these are quick enough for a weeknight and need one pan plus, at most, a pot of pasta. <a href="garlic-oil-pasta.html">Garlic and oil pasta</a> takes 25 minutes and uses little more than pasta, oil and garlic, so it is the one to cook when the cupboard is bare. <a href="Tuscan-garlic-shrimp.html">Tuscan garlic shrimp</a> is the same length but tastes like a restaurant dinner. <a href="beef-broccoli-stir-fry.html">Beef and broccoli</a> and <a href="creamy-tomato-pasta.html">creamy tomato pasta</a> each take about 30 minutes and reward a hot pan.</p>\n'
            '      <h2>When the oven does the work</h2>\n'
            '      <p><a href="sheet-pan-sausage-peppers.html">Sheet-pan sausage and peppers</a> is 45 minutes and almost nothing to wash. <a href="dutch-oven-beef-chili.html">Dutch oven beef chili</a> wants an hour and fifty minutes and is better the next day, so it suits a Sunday. <a href="herb-roasted-turkey-breast.html">Herb roasted turkey breast</a> takes over two hours and feeds eight, which makes it the choice for a gathering rather than a supper.</p>\n'
            '      <h2>When you want to cook properly</h2>\n'
            '      <p><a href="homemade-lasagna.html">Homemade lasagna</a> takes about an hour and twenty minutes at the oven and is worth the washing up. <a href="rosemary-focaccia.html">Rosemary focaccia</a> is the most forgiving bread here: a wet dough, no kneading, and about an hour from mixing to a warm loaf.</p>\n'
            '      <h2>Sides that hold their own</h2>\n'
            '      <p>For a roast, <a href="greek-lemon-potatoes.html">Greek lemon potatoes</a> cook in the oven alongside it, and <a href="classic-sage-stuffing.html">sage stuffing</a>, <a href="garlic-herb-mashed-potatoes.html">mashed potatoes</a> and <a href="maple-roasted-carrots.html">maple roasted carrots</a> all take under an hour. The <a href="cranberry-orange-sauce.html">cranberry orange sauce</a> is the only one of these that can be made days ahead.</p>'
        ),
        'image': 'assets/images/recipes/garlic-oil-pasta.webp',
    },
    {
        'key': 'breakfast',
        'slug': 'breakfast-recipes.html',
        'label': 'Breakfast',
        'title': 'Breakfast Recipes',
        'intro': ('Slow mornings and fast ones: pancakes, waffles, eggs, oats '
                  'and smoothies that make the first meal count.'),
        'guide': (
            '      <h2>Ten minutes or less</h2>\n'
            '      <p><a href="loaded-avocado-toast.html">Loaded avocado toast</a> is the fastest cooked thing here at ten minutes, and <a href="strawberry-smoothie.html">strawberry smoothie</a> takes less. <a href="overnight-oats.html">Overnight oats</a> are five minutes of work the night before and nothing in the morning, which makes them the practical choice on a work day.</p>\n'
            '      <h2>For a table full of people</h2>\n'
            '      <p><a href="classic-fluffy-pancakes.html">Fluffy pancakes</a> take 25 minutes for a batch of about twelve, and <a href="buttermilk-waffles.html">buttermilk waffles</a> need 30 because the batter is cooked one at a time. For a crowd with no one standing at the stove, <a href="cinnamon-french-toast-casserole.html">cinnamon french toast casserole</a> is assembled the night before and baked in one dish.</p>\n'
            '      <h2>When you want something savoury</h2>\n'
            '      <p><a href="chickpea-shakshuka.html">Chickpea shakshuka</a> cooks eggs in a spiced tomato sauce in one pan and takes about 40 minutes. <a href="veggie-egg-muffin-cups.html">Veggie egg muffin cups</a> bake a week of breakfasts at once and reheat in a minute.</p>'
        ),
        'image': 'assets/images/recipes/buttermilk-waffles.webp',
    },
    {
        'key': 'dessert',
        'slug': 'dessert-recipes.html',
        'label': 'Dessert',
        'title': 'Dessert Recipes',
        'intro': ('Cakes, crisps, cookies and cold-set bars — the things we '
                  'bake when the meal is over and everyone stays at the table.'),
        'guide': (
            '      <h2>Nothing to bake</h2>\n'
            '      <p><a href="peppermint-bark.html">Peppermint bark</a> is melted chocolate and crushed candy, set in the fridge in about an hour. <a href="no-bake-chocolate-oat-bars.html">No-bake chocolate oat bars</a> need 20 minutes of work and two hours chilling. Both are good for a tin that has to travel.</p>\n'
            '      <h2>An hour in the oven or less</h2>\n'
            '      <p><a href="fudgy-brownies.html">Fudgy brownies</a> take 45 minutes including cooling, and <a href="apple-crisp.html">apple crisp</a> is the one to make when you want fruit rather than chocolate. <a href="brown-butter-chocolate-chip-cookies.html">Brown butter chocolate chip cookies</a> need the dough chilled first, so add that time to the total.</p>\n'
            '      <h2>For a birthday or a holiday</h2>\n'
            '      <p><a href="chocolate-cake.html">Fudge chocolate cake</a> is a two-layer cake with a cocoa buttercream, made in about an hour plus cooling time. <a href="classic-pumpkin-pie.html">Classic pumpkin pie</a> is the longer bake at roughly an hour and a half, and needs to cool and chill before it is cut. <a href="classic-sugar-cookies.html">Cut-out sugar cookies</a> and <a href="soft-gingerbread-cookies.html">soft gingerbread cookies</a> are the ones to decorate.</p>\n'
            '      <h2>Sharp rather than sweet</h2>\n'
            '      <p><a href="lemon-bars.html">Lemon bars</a> are the counterweight to all the chocolate above: a shortbread base and a filling that is closer to sour than to sweet.</p>'
        ),
        'image': 'assets/images/recipes/chocolate-cake.webp',
    },
    {
        'key': 'healthy',
        'slug': 'healthy-recipes.html',
        'label': 'Healthy',
        'title': 'Healthy Recipes',
        'intro': ('Vegetable-forward plates, grain bowls and lighter mains '
                  'that still taste like dinner, not a compromise.'),
        'guide': (
            '      <h2>A main in half an hour</h2>\n'
            '      <p><a href="garlic-herb-salmon.html">Garlic herb grilled salmon</a> takes about 20 minutes and is the quickest way to put fish on the table here. <a href="lemon-garlic-baked-cod.html">Lemon garlic baked cod</a> takes 25 and needs no grill.</p>\n'
            '      <h2>Plates and bowls</h2>\n'
            '      <p><a href="quinoa-chickpea-salad.html">Lemony quinoa chickpea salad</a> is 30 minutes and keeps well for lunch the next day. <a href="farro-roasted-vegetable-bowl.html">Farro and roasted vegetable bowl</a> takes 50 because the vegetables roast, and it is the heartier of the two.</p>\n'
            '      <h2>Warm and meat-free</h2>\n'
            '      <p><a href="vegetable-curry.html">Vegetable curry</a> is the one hot dish in this group, built on coconut milk and simmered until the potatoes and cauliflower are tender.</p>\n'
            '      <h2>Salads and sides</h2>\n'
            '      <p><a href="greek-salad.html">Greek salad</a> is tomato, cucumber, onion, pepper and olives under a slab of feta, with no lettuce. <a href="mediterranean-salad.html">Mediterranean salad</a> adds chickpeas, which makes it a lunch on its own. <a href="classic-caesar-salad.html">Caesar salad</a> and the two roasted vegetable sides, <a href="roasted-brussels-sprouts.html">brussels sprouts</a> and <a href="roasted-delicata-squash.html">delicata squash</a>, are the ones to serve next to something else.</p>'
        ),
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
        'guide': (
            '      <h2>Fifteen to twenty minutes</h2>\n'
            '      <p><a href="egg-fried-rice.html">Egg fried rice</a> is the fastest at 15 minutes, and it works best with rice that was cooked the day before. <a href="sesame-noodles.html">Sesame noodles</a> and <a href="chicken-quesadillas.html">chicken quesadillas</a> take 20, as does a <a href="caprese-grilled-cheese.html">caprese grilled cheese</a> if you want something hot and meat-free.</p>\n'
            '      <h2>About half an hour</h2>\n'
            '      <p><a href="street-style-beef-tacos.html">Street-style beef tacos</a> take 25 minutes and are built on corn tortillas warmed in a dry pan. <a href="korean-beef-rice-bowls.html">Korean-style beef rice bowls</a> take 27 and need rice already cooked. <a href="chicken-caesar-wrap.html">Chicken caesar wraps</a> need cooked chicken, so they are fastest with leftovers.</p>\n'
            '      <h2>One pan, no draining</h2>\n'
            '      <p><a href="one-pan-pasta.html">One-pan pasta</a> cooks the pasta in its sauce rather than in a separate pot, which saves the colander and a pan. It is the tidiest dinner in this group.</p>'
        ),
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
        'name': '%s | Hearth & Harvest' % page['title'],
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
    if 'name="twitter:title"' in head:
        head = re.sub(r'(?is)<meta name="twitter:title" content="[^"]*">',
                      '<meta name="twitter:title" content="%s | Hearth &amp; Harvest">'
                      % escape_attr(page['title']), head)
    else:
        tag = ('<meta name="twitter:title" content="%s | Hearth &amp; Harvest">'
               % escape_attr(page['title']))
        card = '<meta name="twitter:card" content="summary_large_image">'
        if card in head:
            head = head.replace(card, card + '\n' + tag, 1)
        else:
            head = head + tag + '\n'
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
.category-guide {max-width: 900px; margin: 0 auto 34px; padding: 0 20px;
  color: var(--text-muted); font-size: 1rem; line-height: 1.65;}
.category-guide h2 {color: var(--text-dark); font-size: 1.15rem;
  margin: 24px 0 8px; border-left: 0; padding-left: 0;}
.category-guide p {margin: 0 0 10px;}
.category-guide a {color: var(--primary);}
.category-pages {max-width: 900px; margin: 18px auto 0; padding: 0 20px;
  color: var(--text-muted); font-size: 0.95rem;}
.category-links {max-width: 1100px; margin: 34px auto 0; padding: 0 20px;
  color: var(--text-muted); font-size: 0.95rem;}
.recipe-grid {display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 28px; max-width: 1200px; margin: 0 auto; padding: 0 20px;}
.recipe-grid > a {text-decoration: none; color: inherit;}
.recipe-card {background: #fff; border-radius: 12px; overflow: hidden;
  box-shadow: 0 4px 15px rgba(0,0,0,0.06); height: 100%;}
.recipe-card img {width: 100%; height: 220px; object-fit: cover; display: block;}
@media (max-width: 620px) {
  .recipe-grid {grid-template-columns: 1fr; gap: 20px;}
  .recipe-card img {height: 200px;}
}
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
    <div class="category-guide">
%s
    </div>
    <div class="recipe-grid">
%s
    </div>
    <p class="category-links"><strong>Browse categories:</strong> %s</p>
</main>
""" % (html.escape(page['title'], quote=False),
       html.escape(page['intro'], quote=False), page['guide'],
       '\n'.join(cards), links)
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
            full_title = ('%s | Hearth &amp; Harvest'
                          % escape_attr(page['title_tr'][lang]))
            pack = {
                'v': 1,
                'meta': {
                    'title': full_title,
                    'description': escape_attr(page['intro_tr'][lang]),
                    'ogTitle': full_title,
                    'twitterTitle': full_title,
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
