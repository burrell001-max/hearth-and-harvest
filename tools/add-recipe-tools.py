#!/usr/bin/env python3
"""Give every English recipe page a servings scaler, a US/metric switch and a
print stylesheet.

What the script writes into a page:

  - one `<span class="qty">` around the measured amount of each ingredient,
    carrying the amount, the unit as written, and the metric equivalent worked
    out by tools/recipe_units.py. Without JavaScript the page still shows the
    recipe as written;
  - a `.recipe-tools` block under the recipe meta line: servings down/up, a
    US/Metric switch and a Print button;
  - a link to `print.css` (media="print") and `recipe-tools.js` (defer);
  - the styles for the tools, appended to the page's own <style>.

The script is idempotent: a page that already carries the tools is left alone.

The scaler starts at the first number in the Servings line, so "about 24
cookies" gives 24 and "1 loaf (10 slices)" gives 1. A page whose scaler and
Servings line disagree fails --check, so a re-run cannot ship a wrong base.

Usage:
    python tools/add-recipe-tools.py            # write
    python tools/add-recipe-tools.py --check    # report pages without the tools
"""

import html
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from recipe_units import metric, split_line  # noqa: E402

INGREDIENTS = re.compile(r'(<h2>Ingredients</h2>\s*<ul>)(.*?)(</ul>)', re.S)
LI = re.compile(r'<li>(.*?)</li>', re.S)
META = re.compile(r'<div class="recipe-meta">.*?</div>', re.S)
SERVINGS = re.compile(r'<strong>Servings:</strong>\s*([^<]*)</span>')
SERVINGS_NUMBER = re.compile(r'\d+(?:\.\d+)?')
SCALER = re.compile(r'<output data-servings[^>]*>([^<]*)</output>')
QTY_RAW = re.compile(r'^(?:(?:\d+\s+\d+/\d+)|(?:\d+/\d+)|(?:\d+(?:\.\d+)?))(?![\d/])')
UNIT_RAW = re.compile(r'^\s*(?:cups?|tablespoons?|tbsp|teaspoons?|tsp|ounces?|oz|'
                      r'pounds?|lbs?)\b', re.I)

TOOLS = """
        <div class="recipe-tools" data-recipe-tools>
            <div class="tool-group">
                <span class="tool-label" id="servings-label">Servings</span>
                <button type="button" data-scale-down aria-label="Fewer servings">&minus;</button>
                <output data-servings aria-live="polite" aria-labelledby="servings-label">%(servings)s</output>
                <button type="button" data-scale-up aria-label="More servings">+</button>
            </div>
            <div class="tool-group" role="group" aria-label="Units">
                <button type="button" data-units="us" aria-pressed="true">US</button>
                <button type="button" data-units="metric" aria-pressed="false">Metric</button>
            </div>
            <button type="button" class="print-button" data-print>Print recipe</button>
        </div>
        <p class="tool-note">Amounts are for the written recipe. Scaled amounts and metric weights are rounded.</p>"""

STYLE = """
        .recipe-tools { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin: -4px 0 6px; }
        .recipe-tools .tool-group { display: inline-flex; align-items: center; gap: 6px; padding: 3px 6px;
            border: 1px solid #e6ded3; border-radius: 10px; background: #fff; }
        .recipe-tools .tool-label { color: var(--text-muted); font-size: .85rem; }
        .recipe-tools output { min-width: 1.6em; text-align: center; font-weight: 600; }
        .recipe-tools button { font: inherit; font-size: .9rem; line-height: 1.2; padding: 5px 10px;
            border: 1px solid #e6ded3; border-radius: 8px; background: #fff; color: var(--text-dark);
            cursor: pointer; }
        .recipe-tools button:hover:not(:disabled) { border-color: var(--primary); color: var(--primary); }
        .recipe-tools button:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
        .recipe-tools button[aria-pressed="true"] { background: var(--primary); border-color: var(--primary);
            color: #fff; }
        .recipe-tools button:disabled { opacity: .45; cursor: default; }
        .recipe-tools .print-button { margin-left: auto; }
        .tool-note { margin: 0 0 26px; color: var(--text-muted); font-size: .8rem; }
        .qty { font-weight: 600; }
        @media (max-width:600px){ .recipe-tools .print-button { margin-left: 0; } }
"""


def read(path):
    with open(path, encoding='utf-8') as handle:
        return handle.read()


def write(path, text):
    with open(path, 'w', encoding='utf-8', newline='') as handle:
        handle.write(text)


def recipe_pages():
    out = []
    for name in sorted(os.listdir(ROOT)):
        if not name.endswith('.html'):
            continue
        text = read(os.path.join(ROOT, name))
        if '"@type": "Recipe"' not in text:
            continue
        out.append((name, text))
    return out


def wrap_item(inner):
    """Return `inner` with a .qty span around the measured amount."""
    if 'class="qty"' in inner:
        return inner, True
    quantity, unit, item = split_line(inner)
    if quantity is None:
        return inner, False
    lead = inner.lstrip()
    offset = len(inner) - len(lead)
    qty_match = QTY_RAW.match(lead)
    if not qty_match:
        return inner, False
    unit_match = UNIT_RAW.match(lead[qty_match.end():])
    unit_text = unit_match.group(0).strip() if unit_match else ''
    amount_text = (qty_match.group(0) + (' ' + unit_text if unit_text else '')).strip()
    end = qty_match.end() + (unit_match.end() if unit_match else 0)
    tail = lead[end:]
    converted = metric(quantity, unit_text, item)
    attributes = ['data-qty="%s"' % ('%g' % quantity),
                  'data-unit-text="%s"' % html.escape(unit_text, quote=True),
                  'data-us="%s"' % html.escape(amount_text, quote=True)]
    if converted:
        attributes.append('data-metric="%s"' % ('%g' % converted[0]))
        attributes.append('data-metric-unit="%s"' % converted[1])
    span = '<span class="qty" %s>%s</span>' % (' '.join(attributes), amount_text)
    return inner[:offset] + span + tail, True


def servings_number(text):
    """The first number in the Servings line: 'about 24 cookies' -> '24'."""
    line = SERVINGS.search(text)
    if not line:
        return None
    match = SERVINGS_NUMBER.search(line.group(1))
    return match.group(0) if match else None


def scaler_number(text):
    match = SCALER.search(text)
    return match.group(1).strip() if match else None


def servings_problem(name, text):
    """Return a message when the scaler does not start at the Servings line."""
    expected = servings_number(text)
    if expected is None:
        return '%s (no number in the Servings line)' % name
    got = scaler_number(text)
    if got is None:
        return '%s (no scaler value)' % name
    if got != expected:
        return '%s (Servings line says %s, scaler shows %s)' % (name, expected,
                                                                got)
    return None


def add_tools(name, text):
    if 'data-recipe-tools' in text:
        return text, False
    count = servings_number(text)
    if count is None:
        return text, False
    original = text

    def ingredients(match):
        body = match.group(2)
        items = []
        for inner in LI.findall(body):
            items.append((inner, wrap_item(inner)))
        for inner, (wrapped, changed) in items:
            if changed and wrapped != inner:
                body = body.replace('<li>%s</li>' % inner,
                                    '<li>%s</li>' % wrapped, 1)
        return match.group(1) + body + match.group(3)

    text = INGREDIENTS.sub(ingredients, text, count=1)

    meta = META.search(text)
    if meta:
        text = text[:meta.end()] + TOOLS % {'servings': count} + text[meta.end():]

    if 'recipe-tools.js' not in text:
        text = text.replace('</body>',
                            '<script src="recipe-tools.js" defer></script>\n</body>', 1)
    if 'href="print.css"' not in text:
        text = text.replace('</head>',
                            '<link rel="stylesheet" href="print.css" media="print">\n</head>', 1)
    if '.recipe-tools {' not in text:
        text = text.replace('</style>', STYLE + '    </style>', 1)
    return text, text != original


def main():
    check = '--check' in sys.argv[1:]
    changed = []
    missing = []
    problems = []
    for name, text in recipe_pages():
        if 'data-recipe-tools' in text:
            problem = servings_problem(name, text)
            if problem:
                problems.append(problem)
            elif 'data-metric' not in text:
                missing.append('%s (no metric data)' % name)
            continue
        if check:
            missing.append(name)
            continue
        if servings_number(text) is None:
            problems.append('%s (no number in the Servings line)' % name)
            continue
        updated, did = add_tools(name, text)
        if did:
            write(os.path.join(ROOT, name), updated)
            changed.append(name)
    if check:
        print('recipe pages:', len(recipe_pages()), '| without tools:', len(missing))
        for item in missing[:20]:
            print('  -', item)
    else:
        print('pages updated:', len(changed))
        for name in changed:
            print('  -', name)
    print('problems:', len(problems))
    for item in problems:
        print('  -', item)
    return 1 if missing or problems else 0


if __name__ == '__main__':
    sys.exit(main())
