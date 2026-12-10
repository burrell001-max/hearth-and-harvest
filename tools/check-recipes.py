#!/usr/bin/env python3
"""Check every English recipe page for the problems the AdSense review found.

Each recipe is checked for:

  1. valid Recipe, FAQPage and BreadcrumbList JSON-LD;
  2. numbered steps that read like actions, with the JSON-LD steps equal to
     the visible ones, and no advice or variation text inside the method;
  3. FAQ questions that match the visible questions one for one, in order;
  4. ingredients that match `recipeIngredient`;
  5. the serving scaler, unit switch, print stylesheet and metric amounts;
  6. no stray markdown asterisks left in the copy.

Usage: python tools/check-recipes.py
Exit code 0 means every check passed.
"""

import importlib.machinery
import importlib.util
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, 'tools')


def load_module(name, filename):
    path = os.path.join(TOOLS, filename)
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


instructions = load_module('fix_recipe_instructions',
                           'fix-recipe-instructions.py')

PROBLEMS = []
FAQ = re.compile(r'<h2>Frequently asked questions</h2>(.*?)(?:<div class="related"|</main>)', re.S)
FAQ_Q = re.compile(r'<h3>(.*?)</h3>\s*<p>(.*?)</p>', re.S)
INGREDIENTS = re.compile(r'<h2>Ingredients</h2>\s*<ul>(.*?)</ul>', re.S)
LI = re.compile(r'<li>(.*?)</li>', re.S)
LD = re.compile(r'<script type="application/ld\+json">\s*(\{.*?\})\s*</script>', re.S)


def read(path):
    with open(path, encoding='utf-8') as handle:
        return handle.read()


def text_of(fragment):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', fragment)).strip()


def recipes():
    for name in sorted(os.listdir(ROOT)):
        if not name.endswith('.html'):
            continue
        body = read(os.path.join(ROOT, name))
        if '"@type": "Recipe"' not in body:
            continue
        yield name, body


def fail(name, message):
    PROBLEMS.append('%s: %s' % (name, message))


def check_jsonld(name, body):
    blocks = []
    for raw in LD.findall(body):
        try:
            blocks.append(json.loads(raw))
        except json.JSONDecodeError as error:
            fail(name, 'bad JSON-LD (%s)' % error)
            return None, []
    recipe = next((b for b in blocks if b.get('@type') == 'Recipe'), None)
    faq = next((b for b in blocks if b.get('@type') == 'FAQPage'), None)
    if not any(b.get('@type') == 'BreadcrumbList' for b in blocks):
        fail(name, 'no BreadcrumbList')
    if not recipe:
        fail(name, 'no Recipe block')
        return None, blocks
    for field in ('name', 'image', 'recipeYield', 'prepTime', 'datePublished',
                  'dateModified', 'author', 'recipeIngredient'):
        if not recipe.get(field):
            fail(name, 'Recipe has no %s' % field)
    return recipe, blocks


def check_steps(name, body):
    steps = instructions.steps_of(body)
    if steps is None:
        fail(name, 'no Instructions list')
        return
    if not 3 <= len(steps) <= 12:
        fail(name, '%d steps is outside 3 to 12' % len(steps))
    for index, step in enumerate(steps):
        if instructions.advice(step):
            fail(name, 'step %d reads like advice: %s' % (index + 1, step[:70]))
    match, data = instructions.ld_recipe(body)
    if not data:
        return
    written = instructions.ld_steps(data)
    if [s.strip() for s in written] != steps:
        fail(name, 'JSON-LD steps differ from the visible steps')


def check_faq(name, body, blocks):
    section = FAQ.search(body)
    visible = [(text_of(q), text_of(a)) for q, a in
               FAQ_Q.findall(section.group(1))] if section else []
    faq = next((b for b in blocks if b.get('@type') == 'FAQPage'), None)
    if faq is None:
        if visible:
            fail(name, 'visible FAQ with no FAQPage schema')
        return
    questions = [(item.get('name', ''),
                  item.get('acceptedAnswer', {}).get('text', ''))
                 for item in faq.get('mainEntity', [])]
    if len(questions) != len(visible):
        fail(name, '%d FAQ schema questions, %d visible'
             % (len(questions), len(visible)))
        return
    for (vq, va), (sq, sa) in zip(visible, questions):
        if vq.strip() != sq.strip():
            fail(name, 'FAQ question mismatch: %r vs %r' % (vq, sq))
        if va.strip() != sa.strip():
            fail(name, 'FAQ answer mismatch for %r' % vq)


def check_ingredients(name, body, recipe):
    match = INGREDIENTS.search(body)
    if not match:
        fail(name, 'no ingredients list')
        return
    visible = [text_of(item) for item in LI.findall(match.group(1))]
    schema = [item.strip() for item in recipe.get('recipeIngredient', [])]
    if len(visible) != len(schema):
        fail(name, '%d ingredients visible, %d in schema'
             % (len(visible), len(schema)))
        return
    for shown, written in zip(visible, schema):
        if re.sub(r'\s+', ' ', shown).strip() != re.sub(r'\s+', ' ', written).strip():
            fail(name, 'ingredient differs: %r vs %r' % (shown, written))


def check_tools(name, body):
    if 'data-recipe-tools' not in body:
        fail(name, 'no serving scaler or unit switch')
    if 'href="print.css"' not in body:
        fail(name, 'no print stylesheet link')
    if 'recipe-tools.js' not in body:
        fail(name, 'no recipe-tools.js include')
    match = INGREDIENTS.search(body)
    if match and 'data-metric' not in match.group(1):
        fail(name, 'no metric amounts on the ingredients')


def check_copy(name, body):
    main = re.search(r'<main\b.*?</main>', body, re.S)
    if main and re.search(r'\*[A-Za-z]', text_of(main.group(0))):
        fail(name, 'markdown asterisks in the visible copy')


def main():
    pages = 0
    for name, body in recipes():
        pages += 1
        recipe, blocks = check_jsonld(name, body)
        if recipe:
            check_steps(name, body)
            check_faq(name, body, blocks)
            check_ingredients(name, body, recipe)
        check_tools(name, body)
        check_copy(name, body)
    print('recipes checked:', pages, '| problems:', len(PROBLEMS))
    for problem in PROBLEMS[:80]:
        print('  -', problem)
    return 1 if PROBLEMS else 0


if __name__ == '__main__':
    sys.exit(main())
