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

## Hand translations: `i18n/published.txt`

The ten most important pages are translated by hand and published one page at a
time. `i18n/published.txt` is the list that decides which page is live in which
language:

```
index.html es fr de          # page, then the languages to publish it in
about.html es
```

A page stays hidden until its hand text exists, so a language can be listed
before the translation is ready. Nothing else about the site changes: every page
that is not in the list keeps the `noindex` tag, no ads and no sitemap entry.

Hand text lives in `i18n/manual/<lang>/`:

- `glossary.json` holds text shared by several pages (recipe card titles and
descriptions, header, footer, buttons);
- `<page>.json` holds the text of one page, plus its title and description.

Each file is a map from the English text to the translation. The builder replaces
text nodes and `alt`, `placeholder`, `aria-label` and `title` values in the
header, main, footer and home hero of the English page, and fails on any string
that has no translation. No HTML is written by hand.

The build order is:

```bash
python tools/i18n-manual.py extract es   # add new strings to the packs
python tools/i18n-manual.py check es     # list the strings still missing
python tools/i18n-manual.py build es     # write es/<page>
python tools/translations-toggle.py apply   # set what is live and what is hidden
python tools/verify-adsense-review.py    # confirm the state
```

`tools/translations-toggle.py apply` reads `i18n/published.txt`, makes those
pages indexable and gives them their ads back, and gives every other page its
`noindex` tag back. It also trims the language selector and the hreflang links of
an English page to the languages that page is really published in, and puts the
`?lang=` redirect back on those pages. It is safe to run twice.

`tools/i18n-static.py` builds a hand page from its hand pack when one exists, so
a full rebuild does not put the machine text back. Run `apply` afterwards.

A translated page links to an English recipe page when that recipe is not
published in the same language, so a reader never lands on machine text.

## Recipe pages: steps, tools and checks

Every English recipe page carries a servings scaler, a US/metric switch and a
print stylesheet. The page itself still shows the amounts as written; the
script only changes them when a reader asks.

- `tools/fix-recipe-instructions.py` keeps the numbered method to real cooking
  steps. `STEP_COUNTS` lists the pages that once had tips pasted onto the end
  of the method, with the number of steps each really has. The script drops the
  rest, rebuilds `recipeInstructions` from the visible steps, and moves anything
  useful that the page does not already say into Tips or Substitutions.
  `--check` fails if the visible steps and the JSON-LD disagree, or if a step
  reads like advice. Run it after any edit to a method.
- `tools/add-recipe-tools.py` writes the `.recipe-tools` block, the `qty` spans
  and the `print.css` / `recipe-tools.js` includes. It is idempotent and has a
  `--check` mode.
- `tools/recipe_units.py` holds the cup weights used for the metric amounts
  (a cup of flour is 120 g, of sugar 200 g, of butter 227 g). Anything without a
  known cup weight is shown in ml instead.
- `tools/check-recipes.py` validates the Recipe, FAQPage and BreadcrumbList
  JSON-LD, checks that the visible FAQ and the FAQ schema match one for one,
  that ingredients match `recipeIngredient`, that the steps are actions, and
  that the tools markup is present. `tools/verify-adsense-review.py` runs it as
  its seventh check.
- `tools/update-dates.py --date YYYY-MM-DD` sets `dateModified` and the sitemap
  `lastmod` for the pages that `git diff` says changed, and leaves every other
  page alone. `datePublished` is never touched.

## Crawlable URLs: one address per page

A folder page is linked by its folder address, never by `index.html`:

```
/                 not /index.html
/blog/            not /blog/index.html
/es/              not /es/index.html
```

Each page's `<link rel="canonical">` names that same address, so a crawler that
sees `/index.html` files it as an alternate, not as a page. Two tools keep this
true:

- `tools/check-seo.py` walks every page and fails on a missing or wrong
  canonical, a link through `index.html` or `www`, an `http` link, a `?lang=`
  link, a missing hreflang target, or a sitemap that does not list exactly the
  indexable pages. `--list` prints the indexable URL list.
- `tools/fix-seo-links.py` rewrites `index.html` links to folder URLs and
  repairs a glued hreflang prefix (`/esabout.html` -> `/es/about.html`). Safe to
  run twice.

Run `check-seo.py` after any rebuild, and after `translations-toggle.py apply`.

## Unique page titles

Every page has one unique title in the form `Page Name | Hearth & Harvest`, and
the translated pages have their title translated into their own language with
the brand left as `Hearth & Harvest`. `tools/check-titles.py` walks the English
pages and all nine language folders and fails on a duplicate title, an empty or
missing title, a title over 65 characters, a title without the brand, a title
that still matches its English page, or a mismatch between `<title>`, `og:title`,
`twitter:title` and the page JSON-LD name or headline:

```bash
python tools/check-titles.py
```

Curated translated titles live in `i18n/titles.json`. Apply them to the i18n
page packs with `python tools/fix-titles.py`, then rebuild the pages with
`python tools/i18n-static.py`.

## Recipe pages: steps, tools and checks

The five category pages carry a hand-written introduction that helps a reader
choose between the recipes in that category. `tools/build-category-pages.py`
still builds the page shell and the translated packs, but it would overwrite
those introductions, so do not run it without moving the new text into its
`CATS` entries first.

No recipe page writes to local storage. The unit and serving choices last for
the page you are on, which is why the privacy and cookie policies still say the
site stores no preference of its own.
