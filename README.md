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

The five category pages carry a hand-written introduction that helps a reader
choose between the recipes in that category. `tools/build-category-pages.py`
still builds the page shell and the translated packs, but it would overwrite
those introductions, so do not run it without moving the new text into its
`CATS` entries first.

No recipe page writes to local storage. The unit and serving choices last for
the page you are on, which is why the privacy and cookie policies still say the
site stores no preference of its own.
