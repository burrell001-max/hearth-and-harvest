#!/usr/bin/env python3
"""Keep recipe instructions to real cooking steps.

Some pages had the tips and variation ideas pasted on the end of the numbered
method, in both the visible <ol> and the Recipe JSON-LD. This script knows how
many steps each affected page really has, drops the rest, rebuilds
`recipeInstructions` from the visible steps so the two always agree, and moves
anything useful that the page does not already say into "Tips for success" or
"Substitutions that work".

Run from the repository root:

    python tools/fix-recipe-instructions.py          # repair
    python tools/fix-recipe-instructions.py --check  # report problems only

The check fails when the visible steps and the JSON-LD disagree, when a step
reads like advice rather than an action, or when a page listed below still has
extra steps.
"""

import difflib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Page -> number of steps that are really method steps.
STEP_COUNTS = {
    'Tuscan-garlic-shrimp.html': 5,
    'avocado-toast.html': 5,
    'buttermilk-waffles.html': 4,
    'caprese-grilled-cheese.html': 5,
    'chicken-quesadillas.html': 4,
    'chocolate-cake.html': 7,
    'cinnamon-french-toast-casserole.html': 5,
    'classic-pumpkin-pie.html': 6,
    'classic-sage-stuffing.html': 6,
    'classic-sugar-cookies.html': 6,
    'cranberry-orange-sauce.html': 5,
    'egg-fried-rice.html': 5,
    'garlic-herb-mashed-potatoes.html': 5,
    'green-bean-casserole.html': 5,
    'herb-roasted-turkey-breast.html': 5,
    'lemon-garlic-baked-cod.html': 5,
    'maple-roasted-carrots.html': 5,
    'peppermint-bark.html': 5,
    'quinoa-chickpea-salad.html': 4,
    'soft-gingerbread-cookies.html': 6,
    'veggie-egg-muffin-cups.html': 5,
}

OL = re.compile(r'(<h2>Instructions</h2>\s*<ol>)(.*?)(</ol>)', re.S)
LI = re.compile(r'\s*<li>(.*?)</li>', re.S)
LD = re.compile(r'<script type="application/ld\+json">\s*(\{.*?\})\s*</script>', re.S)
TIPS_HEAD = '<h2>Tips for success</h2>'
SUBS_HEAD = '<h2>Substitutions that work</h2>'
BULLETS = re.compile(r'(<ul>)(.*?)(</ul>)', re.S)

# Phrases that mark a sentence as advice or a variation rather than an action.
ADVICE = re.compile(
    r'^(?:do not|don\'t|never|always|keep\b|for the best|if the|if you\b|'
    r'a squeeze|a spoonful|store\b|freeze\b|refrigerate\b|leftovers|'
    r'the key|this is|that is|it is|you can|make sure)', re.I)
VARIATION = re.compile(
    r'\b(?:instead|in place of|swap|substitute|replace|or use|try)\b', re.I)


def read(path):
    with open(path, encoding='utf-8') as handle:
        return handle.read()


def write(path, text):
    with open(path, 'w', encoding='utf-8', newline='') as handle:
        handle.write(text)


def strip_tags(text):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', text)).strip()


def normalise(text):
    return re.sub(r'[^a-z0-9 ]', '', strip_tags(text).lower())


def steps_of(html):
    match = OL.search(html)
    if not match:
        return None
    return [strip_tags(item) for item in LI.findall(match.group(2))]


def ld_recipe(html):
    for match in LD.finditer(html):
        try:
            data = json.loads(match.group(1))
        except json.JSONDecodeError:
            continue
        if data.get('@type') == 'Recipe':
            return match, data
    return None, None


def ld_steps(data):
    out = []
    for step in data.get('recipeInstructions') or []:
        if isinstance(step, dict):
            out.append(step.get('text', ''))
        else:
            out.append(str(step))
    return out


def advice(text):
    """True when a step reads like advice or a variation, not an action."""
    if ADVICE.match(text):
        return True
    if VARIATION.search(text) and len(text.split()) < 30:
        return True
    return False


def rebuild_ld(html, steps):
    match, data = ld_recipe(html)
    if not match:
        return html
    payload = [{'@type': 'HowToStep', 'text': step} for step in steps]
    rendered = json.dumps(payload, indent=2, ensure_ascii=False)
    rendered = '\n'.join('  ' + line for line in rendered.splitlines())
    replacement = '"recipeInstructions": ' + rendered
    return re.sub(r'"recipeInstructions":\s*\[.*?\n  \]',
                  lambda _m: replacement, html, count=1, flags=re.S)


def existing_bullets(html):
    """Every bullet text already on the page, for de-duplication."""
    return [normalise(bullet) for bullet in
            re.findall(r'<li>(.*?)</li>', html, re.S)]


def duplicate(text, known):
    """True when the page already says this, or something very close."""
    words = set(normalise(text).split())
    for other in known:
        if not other:
            continue
        ratio = difflib.SequenceMatcher(None, normalise(text), other).ratio()
        if ratio > 0.6:
            return True
        other_words = set(other.split())
        if words and other_words:
            shared = len(words & other_words) / len(words | other_words)
            if shared > 0.35:
                return True
    return False


def add_bullet(html, heading, text):
    if heading not in html:
        return html
    start = html.index(heading)
    match = BULLETS.search(html, start)
    if not match:
        return html
    body = match.group(2).rstrip() + '\n            <li>%s</li>\n        ' % text
    return html[:match.start(2)] + body + html[match.end(2):]


def main():
    check = '--check' in sys.argv[1:]
    problems = []
    removed_total = 0
    moved = []
    for name in sorted(os.listdir(ROOT)):
        if not name.endswith('.html'):
            continue
        path = os.path.join(ROOT, name)
        text = read(path)
        if '"@type": "Recipe"' not in text:
            continue
        steps = steps_of(text)
        if steps is None:
            continue
        match, data = ld_recipe(text)
        written = ld_steps(data) if data else []
        keep = STEP_COUNTS.get(name)
        if check:
            if keep is not None and len(steps) != keep:
                problems.append('%s: %d steps, expected %d' % (name, len(steps), keep))
            if [s.strip() for s in written] != steps:
                problems.append('%s: JSON-LD steps differ from the visible steps' % name)
            for index, step in enumerate(steps):
                if advice(step):
                    problems.append('%s: step %d reads like advice: %s'
                                    % (name, index + 1, step[:70]))
            continue
        if keep is None:
            if [s.strip() for s in written] != steps:
                problems.append('%s: JSON-LD steps differ from the visible steps' % name)
                text = rebuild_ld(text, steps)
                write(path, text)
            continue

        extra = steps[keep:]
        steps = steps[:keep]
        removed_total += len(extra)

        # Rebuild the visible list, keeping any inline markup inside the steps.
        ol_match = OL.search(text)
        items = LI.findall(ol_match.group(2))
        kept = items[:keep]
        body = '\n' + '\n'.join('            <li>%s</li>' % item.strip()
                                for item in kept) + '\n        '
        text = text[:ol_match.start(2)] + body + text[ol_match.end(2):]
        text = rebuild_ld(text, [strip_tags(item) for item in kept])

        known = existing_bullets(text)
        for item in extra:
            plain = strip_tags(item)
            if len(plain.split()) < 4:
                continue
            if duplicate(plain, known):
                continue
            heading = SUBS_HEAD if VARIATION.search(plain) else TIPS_HEAD
            text = add_bullet(text, heading, plain)
            known.append(normalise(plain))
            moved.append('%s -> %s: %s' % (
                name, 'substitutions' if heading == SUBS_HEAD else 'tips', plain))
        write(path, text)

    if check:
        print('instruction problems:', len(problems))
        for problem in problems[:60]:
            print('  -', problem)
        return 1 if problems else 0

    print('steps removed:', removed_total)
    print('lines moved into tips or substitutions:', len(moved))
    for line in moved:
        print('  -', line)
    if problems:
        print('problems:')
        for problem in problems:
            print('  -', problem)
    return 0


if __name__ == '__main__':
    sys.exit(main())
