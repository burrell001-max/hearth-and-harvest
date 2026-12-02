"""Translate the site with Argos Translate (offline, no API quota).

The builder in i18n-build.py talks to Google's web endpoint, which
rate-limits this IP after roughly 240 units per language. This wrapper
reuses all of that builder's extraction, pack, chrome and app.js logic but
translates with locally installed Argos models, falling back to Google for a
short try first so already-good Google output wins when it is available.

Usage:
    python tools/i18n-argos.py [lang ...]
"""

import importlib.util
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC = importlib.util.spec_from_file_location(
    'i18nbuild', os.path.join(HERE, 'i18n-build.py'))
build = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build)

from argostranslate import translate as argos  # noqa: E402

try:
    import argostranslate.settings as _settings
    _settings.intra_threads = int(os.environ.get('I18N_THREADS', '1'))
    _settings.inter_threads = 1
except Exception as _error:
    print('thread settings not applied:', _error, flush=True)

GOOGLE_TRIES = int(os.environ.get('I18N_GOOGLE_TRIES', '0'))


def google_batch(lines, lang):
    """Try Google briefly; return None so Argos can take over."""
    delay = 8
    for _ in range(GOOGLE_TRIES):
        try:
            text = build.gtx_text(build.gtx_request(lines, lang))
            parts = text.split('\n')
            if len(parts) == len(lines) + 1 and not parts[-1].strip():
                parts.pop()
            if len(parts) == len(lines):
                return [build.norm(build.unprotect_brand(part)) for part in parts]
        except Exception:
            pass
        time.sleep(delay)
        delay *= 2
    return None


def argos_batch(lines, lang):
    """Translate a whole batch in one call: roughly four times faster."""
    joined = '\n'.join(build.protect_brand(line) for line in lines)
    try:
        text = argos.translate(joined, 'en', lang)
    except Exception as error:
        print('argos batch failed for %s: %s' % (lang, error), flush=True)
        text = None
    if text:
        parts = text.split('\n')
        if len(parts) == len(lines) + 1 and not parts[-1].strip():
            parts.pop()
        if len(parts) == len(lines):
            return [build.norm(build.unprotect_brand(part)) for part in parts]
        print('  [%s] batch alignment lost, splitting' % lang, flush=True)
    out = []
    for line in lines:
        guarded = build.protect_brand(line)
        try:
            value = argos.translate(guarded, 'en', lang)
        except Exception as error:
            print('argos failed for %s: %s' % (lang, error), flush=True)
            value = None
        out.append(build.norm(build.unprotect_brand(value)) if value else None)
    return out


def hybrid(lines, lang, depth=0):
    result = google_batch(lines, lang)
    if result and all(result):
        print('  [%s] google batch of %d' % (lang, len(lines)), flush=True)
        return result
    print('  [%s] argos batch of %d' % (lang, len(lines)), flush=True)
    return argos_batch(lines, lang)


# Batch size and the pause between batches are tunable: Google needs the
# small batches and the pause, offline models do not.
MAX_CHARS = int(os.environ.get('I18N_MAX_CHARS', '1500'))
MAX_UNITS = int(os.environ.get('I18N_MAX_UNITS', '60'))
ORIGINAL_BATCHES = build.make_batches


def sized_batches(units, max_chars=MAX_CHARS, max_units=MAX_UNITS):
    return ORIGINAL_BATCHES(units, max_chars, max_units)


class NoSleep:
    """Stand-in for the time module that skips the rate-limit pause."""

    def __getattr__(self, name):
        return getattr(time, name)

    def sleep(self, seconds):
        return None


def main():
    build.make_batches = sized_batches
    if os.environ.get('I18N_SLEEP', '1') == '0':
        build.time = NoSleep()
    build.translate_batch = hybrid
    sys.argv = ['i18n-build.py'] + sys.argv[1:]
    return build.main()


if __name__ == '__main__':
    sys.exit(main())
