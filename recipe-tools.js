/* Serving scaler, US/metric switch and print button for recipe pages.
 *
 * The page carries the original US amounts. Every ingredient quantity sits in
 * a span with its own amount and the metric equivalent that
 * tools/add-recipe-tools.py worked out, so nothing here needs a density table
 * and a reader without JavaScript still sees the recipe as written.
 */
(function () {
  'use strict';

  var tools = document.querySelector('[data-recipe-tools]');
  if (!tools) return;

  var servingsOut = tools.querySelector('[data-servings]');
  var baseServings = parseInt(servingsOut.textContent, 10) || 1;
  var scale = 1;
  var system = 'us';
  var quantities = [].slice.call(document.querySelectorAll('[data-qty]'));

  var FRACTIONS = [
    [0.125, '1/8'], [0.25, '1/4'], [0.333, '1/3'], [0.375, '3/8'],
    [0.5, '1/2'], [0.625, '5/8'], [0.667, '2/3'], [0.75, '3/4'],
    [0.875, '7/8']
  ];

  function formatAmount(value) {
    if (!isFinite(value) || value <= 0) return '';
    var whole = Math.floor(value + 1e-6);
    var rest = value - whole;
    var best = null;
    var bestDiff = 0.06;
    for (var i = 0; i < FRACTIONS.length; i += 1) {
      var diff = Math.abs(rest - FRACTIONS[i][0]);
      if (diff < bestDiff) {
        bestDiff = diff;
        best = FRACTIONS[i][1];
      }
    }
    if (best) return (whole ? whole + ' ' : '') + best;
    if (rest < 0.06) return String(whole);
    return (Math.round(value * 10) / 10).toString();
  }

  function formatMetric(value, unit) {
    if (unit === 'ml') return Math.round(value);
    if (value >= 100) return Math.round(value / 5) * 5;
    if (value >= 20) return Math.round(value);
    return Math.round(value * 2) / 2;
  }

  function render() {
    for (var i = 0; i < quantities.length; i += 1) {
      var el = quantities[i];
      var original = el.getAttribute('data-us') || '';
      var amount = parseFloat(el.getAttribute('data-qty'));
      var amountMax = parseFloat(el.getAttribute('data-qty-max'));
      var unitText = el.getAttribute('data-unit-text') || '';
      var unitPlural = el.getAttribute('data-unit-plural') || unitText;
      var metricValue = parseFloat(el.getAttribute('data-metric'));
      var metricUnit = el.getAttribute('data-metric-unit') || 'g';

      if (system === 'metric' && !isNaN(metricValue)) {
        el.textContent = formatMetric(metricValue * scale, metricUnit) +
          ' ' + metricUnit;
        continue;
      }
      if (isNaN(amount)) {
        el.textContent = original;
        continue;
      }
      var scaled = amount * scale;
      var text = formatAmount(scaled);
      if (!isNaN(amountMax)) text += ' to ' + formatAmount(amountMax * scale);
      if (unitText) {
        text += ' ' + (Math.abs(scaled - 1) < 1e-6 ? unitText : unitPlural);
      }
      el.textContent = text.trim();
    }
    servingsOut.textContent = formatAmount(baseServings * scale);
    tools.querySelector('[data-scale-down]').disabled = scale <= 0.5;
    tools.querySelector('[data-scale-up]').disabled = scale >= 3;
  }

  function setSystem(next) {
    system = next;
    var buttons = tools.querySelectorAll('[data-units]');
    for (var i = 0; i < buttons.length; i += 1) {
      var on = buttons[i].getAttribute('data-units') === next;
      buttons[i].setAttribute('aria-pressed', on ? 'true' : 'false');
    }
    render();
  }

  tools.addEventListener('click', function (event) {
    var button = event.target.closest ? event.target.closest('button') : null;
    if (!button) return;
    if (button.hasAttribute('data-scale-up')) {
      scale = Math.min(3, scale + 0.5);
      render();
    } else if (button.hasAttribute('data-scale-down')) {
      scale = Math.max(0.5, scale - 0.5);
      render();
    } else if (button.hasAttribute('data-units')) {
      setSystem(button.getAttribute('data-units'));
    } else if (button.hasAttribute('data-print')) {
      window.print();
    }
  });

  setSystem(system);
})();
