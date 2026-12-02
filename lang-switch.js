/* Static language switcher. Every page lives at its own URL:

     /garlic-oil-pasta.html      English
     /es/garlic-oil-pasta.html   Spanish
     /blog/index.html            English blog index
     /es/blog/index.html         Spanish blog index

   The dropdown navigates to the same page in the chosen language instead of
   rewriting the current page, so each translation has one indexable URL. */
(function () {
  'use strict';

  var LANGS = ['es', 'fr', 'de', 'pt', 'it', 'nl', 'ja', 'ko', 'ar'];
  var path = location.pathname || '/';
  var match = path.match(/^\/(es|fr|de|pt|it|nl|ja|ko|ar)(\/.*)?$/);
  var current = match ? match[1] : 'en';
  var rest = match ? (match[2] || '/') : path;
  if (!rest) rest = '/';

  var select = document.getElementById('langSelect');
  if (!select) return;
  select.value = current;

  select.addEventListener('change', function () {
    var code = select.value;
    if (code === current) return;
    var target = code === 'en' ? rest : '/' + code + rest;
    location.href = target + location.hash;
  });
})();
