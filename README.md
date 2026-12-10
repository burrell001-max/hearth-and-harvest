# hearth-and-harvest

## Translations toggle

The machine-translated copies of the site live in nine folders: `ar`, `de`, `es`,
`fr`, `it`, `ja`, `ko`, `nl` and `pt`. Their quality is not good enough to put in
front of an AdSense reviewer, but they are worth keeping, so one script hides
them and puts them back:

```bash
python tools/translations-toggle.py disable   # hide the translations from the review
python tools/translations-toggle.py enable    # put them back
python tools/translations-toggle.py status    # print which way round it is
```

`disable` does this:

- adds `<meta name="robots" content="noindex, nofollow">` to every page in the
  nine language folders;
- removes the AdSense elements from those pages: the `adsbygoogle.js` script in
  `<head>`, the `google-adsense-account` meta tag, and every in-feed ad unit
  (`<ins class="adsbygoogle">` with its push script) plus its `.ad-slot` wrapper;
- removes every translated URL from `sitemap.xml` and keeps the English ones;
- removes the translated hreflang links, the `<select id="langSelect">` block,
  the `lang-switch.js` include and the `?lang=` redirect from the English pages.

`enable` reverses all of it. The sitemap entries and the hreflang links are
rebuilt from the files on disk, and the in-feed ad units are re-inserted with
`tools/adsense_infeed.py`, the same code the page generators use, so they come
back in the same places.

Both modes are safe to run twice: the second run changes nothing.

`robots.txt` is never touched. A `Disallow` line would stop crawlers from
reading the `noindex` tag, and the tag only works if the page can be fetched.

The page generators (`tools/i18n-static.py`, `tools/build-category-pages.py`)
still write the full translated pages, including ad units, hreflang links and
sitemap entries. Run `disable` again after a rebuild, or after adding pages to a
language folder.

The site is still one linear history: `git branch pre-adsense-fixes` holds the
tree as it was before the first `disable`, in case a page needs to be compared
byte for byte.
