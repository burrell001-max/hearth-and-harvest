#!/usr/bin/env python3
"""Shared Google Translate helper for the language tools.

Caches every (language, English string) pair in tools/i18n-string-cache.json so a
re-run never asks for the same string twice, and waits out rate limits instead of
silently leaving English behind.
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_PATH = os.path.join(ROOT, 'tools', 'i18n-string-cache.json')
ENDPOINT = 'https://translate.googleapis.com/translate_a/single'
CHUNK = 20


def load_cache():
    if not os.path.exists(CACHE_PATH):
        return {}
    with open(CACHE_PATH, encoding='utf-8') as handle:
        return json.load(handle)


def save_cache(cache):
    tmp = CACHE_PATH + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='\n') as handle:
        json.dump(cache, handle, ensure_ascii=False, indent=1, sort_keys=True)
        handle.write('\n')
    os.replace(tmp, CACHE_PATH)


def _request(lines, lang, cache):
    """Translate one batch, splitting the response back into matching lines."""
    query = '\n'.join(lines)
    url = (ENDPOINT + '?' + urllib.parse.urlencode([
        ('client', 'gtx'), ('sl', 'en'), ('tl', lang), ('dt', 't'),
        ('q', query)]))
    wait = 15
    for attempt in range(6):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                data = json.load(response)
            text = ''.join(part[0] for part in data[0])
            parts = text.rstrip('\n').split('\n')
            if len(parts) == len(lines):
                return [part.strip() for part in parts]
            print('  [%s] batch shape %d != %d, retrying singly'
                  % (lang, len(parts), len(lines)), flush=True)
            single = []
            for line in lines:
                single.extend(_request([line], lang, cache))
            return single
        except Exception as error:
            code = getattr(error, 'code', None)
            if code in (429, 500, 502, 503, 504) and attempt < 5:
                print('  [%s] HTTP %s, waiting %ds' % (lang, code, wait),
                      flush=True)
                time.sleep(wait)
                wait = min(wait * 2, 120)
                continue
            raise
    raise RuntimeError('translation failed for %s' % lang)


def _clean(line, english):
    line = (line or '').strip()
    if not line:
        return english
    for bad in ('【', '】', '[[', ']]', '&amp;'):
        if bad in line:
            return english
    return line


def translate_lines(lines, lang, cache):
    """Return translations for lines, using and filling the cache."""
    table = cache.setdefault(lang, {})
    missing = [line for line in dict.fromkeys(lines) if line not in table]
    for start in range(0, len(missing), CHUNK):
        batch = missing[start:start + CHUNK]
        translated = _request(batch, lang, cache)
        for english, value in zip(batch, translated):
            table[english] = _clean(value, english)
            if table[english] == english:
                print('  [%s] could not translate: %r' % (lang, english),
                      flush=True)
        save_cache(cache)
        print('  [%s] %d/%d unique strings cached'
              % (lang, len(table), len(missing) + len(table)), flush=True)
    return [table.get(line) or line for line in lines]


def escape_attr(value):
    return (value.replace('&', '&amp;').replace('"', '&quot;')
            .replace('<', '&lt;').replace('>', '&gt;'))
