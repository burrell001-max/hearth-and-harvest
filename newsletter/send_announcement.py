#!/usr/bin/env python3
"""Call the Worker admin announcement endpoint from GitHub Actions.

Reads NEWSLETTER_API_URL and NEWSLETTER_ADMIN_TOKEN from the environment and
never prints the token. In send mode it repeats the call until no subscribers
remain, because the Worker sends a small batch per request to stay inside the
Cloudflare free plan CPU limit.
"""

import json
import os
import sys
import urllib.error
import urllib.request

MAX_ROUNDS = 200


def call(base, token, payload):
    req = urllib.request.Request(
        base.rstrip('/') + '/admin/announce',
        data=json.dumps(payload).encode('utf-8'),
        headers={
            'Authorization': 'Bearer ' + token,
            'Content-Type': 'application/json',
            'User-Agent': 'hearth-harvest-announce-workflow',
        },
        method='POST',
    )
    with urllib.request.urlopen(req, timeout=60) as res:
        return json.loads(res.read().decode('utf-8'))


def main():
    base = os.environ.get('NEWSLETTER_API_URL', '').strip()
    token = os.environ.get('NEWSLETTER_ADMIN_TOKEN', '').strip()
    mode = os.environ.get('MODE', 'preview').strip()
    lang = os.environ.get('TEST_LANG', 'en').strip()
    test_email = os.environ.get('TEST_EMAIL', '').strip()
    recipes_raw = os.environ.get('RECIPES_JSON', '').strip()
    if not base or not token:
        print('Missing NEWSLETTER_API_URL or NEWSLETTER_ADMIN_TOKEN secret.', file=sys.stderr)
        return 2
    try:
        recipes = json.loads(recipes_raw)['recipes']
    except Exception:
        print('Invalid recipe list.', file=sys.stderr)
        return 2
    if not recipes:
        print('No recipes selected.', file=sys.stderr)
        return 2

    payload = {'mode': mode, 'recipes': recipes, 'lang': lang}
    if test_email:
        payload['test_email'] = test_email
    try:
        if mode == 'preview':
            result = call(base, token, payload)
            print('Preview')
            print('  Announcement key: %s' % result.get('announcement_key', ''))
            rec = result.get('recipients', {})
            print('  Confirmed subscribers: %s (English %s, Spanish %s)' % (
                rec.get('total', 0), rec.get('en', 0), rec.get('es', 0)))
            for code in ('en', 'es'):
                preview = result.get('previews', {}).get(code, {})
                print('  --- %s preview ---' % code)
                print('  Subject: %s' % preview.get('subject', ''))
                print('  Text:')
                for line in preview.get('text', '').splitlines():
                    print('    ' + line)
            return 0
        if mode == 'test':
            result = call(base, token, payload)
            print('Test email sent: %s language(s): %s' % (
                result.get('sent', 0), ', '.join(result.get('lang', []))))
            return 0
        if mode != 'send':
            print('Unknown mode: %s' % mode, file=sys.stderr)
            return 2
        total_sent = 0
        for _ in range(MAX_ROUNDS):
            result = call(base, token, payload)
            if not result.get('ok'):
                print('Send failed: %s' % result.get('error', 'unknown'), file=sys.stderr)
                return 1
            total_sent += int(result.get('sent', 0))
            remaining = int(result.get('remaining', 0))
            print('Sent %d, remaining %d' % (total_sent, remaining))
            if remaining <= 0:
                print('Done. Total sent: %d' % total_sent)
                return 0
        print('Stopped after too many rounds. Run send again to finish.', file=sys.stderr)
        return 1
    except urllib.error.HTTPError as err:
        body = err.read().decode('utf-8', 'replace')[:300]
        print('Request failed with HTTP %s: %s' % (err.code, body), file=sys.stderr)
        return 1
    except Exception as err:
        print('Request failed: %s' % type(err).__name__, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
