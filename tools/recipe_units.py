#!/usr/bin/env python3
"""Parse recipe ingredient quantities and convert them to metric.

The converter is used once, at build time, to store a metric value on every
ingredient that has one. The recipe pages then switch between US and metric
without any density table in the browser, and still show the original US
amount when JavaScript is off.

Weights come from standard US cup weights: a cup of all-purpose flour is
120 g, a cup of granulated sugar 200 g, a cup of butter 227 g, and so on.
Anything without a known cup weight falls back to its volume in ml, which is
exact. Counts (cloves, cans, eggs) are left alone.
"""

import math
import re

QTY_RE = re.compile(r'^(?:(?P<whole>\d+)\s+(?P<frac>\d+/\d+)'
                    r'|(?P<frac2>\d+/\d+)'
                    r'|(?P<dec>\d+(?:\.\d+)?))(?![\d/])')
UNIT_RE = re.compile(r'^\s*(?P<unit>cups?|tablespoons?|tbsp|teaspoons?|tsp|'
                     r'ounces?|oz|pounds?|lbs?|grams?|g|kg|millilit(?:er|re)s?|ml|'
                     r'lit(?:er|re)s?|l)\b', re.I)

CUP_ML = 240.0
TABLESPOON_ML = 15.0
TEASPOON_ML = 5.0
OUNCE_G = 28.35
POUND_G = 453.6

# Grams in one US cup. Most specific first: "peanut butter" before "butter".
CUP_GRAMS = [
    ('peanut butter', 256), ('almond butter', 256), ('cookie butter', 256),
    ('buttermilk', 245), ('butter', 227), ('melted butter', 227),
    ('powdered sugar', 120), ('confectioners', 120),
    ('packed brown sugar', 220), ('brown sugar', 220),
    ('granulated sugar', 200), ('sugar', 200),
    ('all-purpose flour', 120), ('bread flour', 127), ('whole wheat flour', 113),
    ('flour', 120), ('cornstarch', 120),
    ('cocoa', 85), ('cornmeal', 140), ('semolina', 167),
    ('rolled oats', 90), ('oats', 90), ('quinoa', 170), ('barley', 200),
    ('farro', 170), ('arborio', 200), ('rice', 185), ('orzo', 175),
    ('pasta', 100), ('noodles', 100),
    ('breadcrumbs', 110), ('bread cubes', 60), ('day-old bread', 60),
    ('croutons', 60), ('panko', 60),
    ('chocolate chips', 170), ('chocolate', 170),
    ('parmesan', 100), ('pecorino', 100), ('feta', 150), ('mozzarella', 112),
    ('cheddar', 113), ('monterey jack', 113), ('gruyere', 100), ('gruyère', 100),
    ('cheese', 110),
    ('honey', 340), ('molasses', 340), ('maple syrup', 320), ('syrup', 320),
    ('jam', 320), ('marmalade', 320), ('pesto', 240), ('tahini', 240),
    ('mayonnaise', 220), ('yogurt', 245), ('sour cream', 240),
    ('marinara', 245), ('tomato sauce', 245), ('salsa', 240),
    ('pumpkin puree', 245), ('applesauce', 250),
    ('olives', 135), ('capers', 120), ('pickles', 150),
    ('sun-dried tomatoes', 110), ('cherry tomatoes', 150), ('tomatoes', 180),
    ('cucumber', 130), ('bell pepper', 150), ('onion', 160), ('celery', 120),
    ('carrot', 110), ('broccoli', 90), ('cauliflower', 100), ('potato', 150),
    ('spinach', 30), ('kale', 20), ('lettuce', 47), ('romaine', 47),
    ('basil', 25), ('parsley', 60), ('cilantro', 60), ('dill', 55),
    ('mint', 60), ('thyme', 40), ('rosemary', 50), ('sage', 40),
    ('scallions', 60), ('green onion', 60), ('shallot', 160), ('garlic', 136),
    ('peas', 145), ('corn', 165), ('chickpeas', 164), ('beans', 180),
    ('lentils', 192), ('berries', 150), ('blueberries', 150),
    ('strawberries', 150), ('cranberries', 100), ('raisins', 150),
    ('almonds', 120), ('walnuts', 120), ('pecans', 110), ('hazelnuts', 120),
    ('pine nuts', 135), ('pepitas', 130), ('nuts', 120), ('sesame seeds', 145),
    ('candy canes', 100), ('coconut oil', 218), ('coconut milk', 240),
    ('coconut', 80), ('ice', 180), ('salt', 290),
    ('baking powder', 192), ('baking soda', 190), ('cinnamon', 130),
    ('oregano', 100), ('cumin', 100), ('paprika', 100), ('turmeric', 100),
    ('chili powder', 100), ('curry powder', 100), ('pepper', 100),
    ('spice', 100), ('seasoning', 100), ('zest', 100), ('yeast', 150),
    ('water', 240), ('milk', 240), ('cream', 240), ('half-and-half', 240),
    ('broth', 240), ('stock', 240), ('wine', 240), ('juice', 240),
    ('vinegar', 240), ('soy sauce', 240), ('oil', 218),
]

METRIC_UNITS = {'g', 'gram', 'grams', 'kg', 'ml', 'milliliter', 'millilitre',
                'milliliters', 'millilitres', 'l', 'liter', 'litre', 'liters',
                'litres'}

VOLUME_ML = {'cup': CUP_ML, 'cups': CUP_ML, 'tbsp': TABLESPOON_ML,
             'tablespoon': TABLESPOON_ML, 'tablespoons': TABLESPOON_ML,
             'tsp': TEASPOON_ML, 'teaspoon': TEASPOON_ML,
             'teaspoons': TEASPOON_ML}


def parse_quantity(text):
    """Return (value, rest) for an ingredient line, or (None, text)."""
    match = QTY_RE.match(text.strip())
    if not match:
        return None, text
    if match.group('whole'):
        value = int(match.group('whole')) + eval_fraction(match.group('frac'))
    elif match.group('frac2'):
        value = eval_fraction(match.group('frac2'))
    else:
        value = float(match.group('dec'))
    return value, text.strip()[match.end():]


def eval_fraction(text):
    num, den = text.split('/')
    return int(num) / int(den)


def grams_per_cup(item):
    """Grams in one cup of `item`, or None when the volume is the best answer."""
    lowered = item.lower()
    for keyword, grams in CUP_GRAMS:
        if keyword in lowered:
            return grams
    return None


def round_metric(value, unit):
    def half_up(number):
        return int(math.floor(number + 0.5))

    if unit == 'ml':
        return half_up(value)
    if value >= 100:
        return half_up(value / 5.0) * 5
    if value >= 20:
        return half_up(value)
    return half_up(value * 2) / 2.0


def format_number(value):
    """Format a metric amount: no trailing .0, at most one decimal."""
    if float(value).is_integer():
        return str(int(value))
    return ('%.1f' % value).rstrip('0').rstrip('.')


def metric(quantity, unit, item):
    """Return (amount, unit) in metric for a US measure, or None."""
    unit = (unit or '').lower()
    if not quantity:
        return None
    if unit in ('oz', 'ounce', 'ounces'):
        return round_metric(quantity * OUNCE_G, 'g'), 'g'
    if unit in ('lb', 'lbs', 'pound', 'pounds'):
        return round_metric(quantity * POUND_G, 'g'), 'g'
    if unit in VOLUME_ML:
        grams = grams_per_cup(item)
        if grams is not None:
            per_cup = grams
            return round_metric(quantity * per_cup * VOLUME_ML[unit] / CUP_ML,
                                'g'), 'g'
        return round_metric(quantity * VOLUME_ML[unit], 'ml'), 'ml'
    return None


def split_line(text):
    """Split an ingredient line into (quantity, unit, item).

    `quantity` is a float or None, `unit` the measure word as written (may be
    ''), and `item` the rest of the line. Anything already metric or a count
    comes back with no conversion.
    """
    quantity, rest = parse_quantity(text)
    if quantity is None:
        return None, '', text.strip()
    match = UNIT_RE.match(rest)
    if not match:
        return quantity, '', rest.strip()
    return quantity, match.group('unit'), rest[match.end():].strip()
