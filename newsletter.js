/* Hearth & Harvest email sign-up form.
   Builds the form inside every [data-newsletter] slot, in English or Spanish
   from the page language. Uses no cookies and no local storage. */
(function () {
  'use strict';

  // Master switch for the menu link and the signup forms.
  // Keep this false until the Worker, Resend and Turnstile are live and tested.
  // Change only this value to true to show them on the site.
  var NEWSLETTER_ENABLED = true;

  // Set this to your deployed Worker address after setup.
  var API = window.HEARTH_NEWSLETTER_API || 'https://hearth-harvest-newsletter.saverbites.workers.dev';
  // Public Turnstile site key from the Cloudflare dashboard.
  var TURNSTILE_SITE_KEY = '0x4AAAAAAHB6Cq7zWxnXxNCQ';

  var COPY = {
    en: {
      lang: 'en',
      heading: 'Get new Hearth and Harvest recipes by email',
      lede: 'Sign up and we\'ll let you know when we add new recipes. You can unsubscribe at any time.',
      label: 'Email address',
      placeholder: 'you@example.com',
      button: 'Notify me',
      sending: 'Sending...',
      consentStart: 'I agree to receive emails from Hearth and Harvest about new recipes. I can unsubscribe at any time. Read the ',
      privacyText: 'Privacy Policy',
      privacyHref: '/privacy-policy.html',
      done: 'Thanks! Check your inbox and click the confirmation link to finish signing up.',
      invalid: 'Enter a valid email address.',
      captcha: 'Verification failed. Please complete the Cloudflare check and try again.',
      rate: 'Too many attempts. Please wait a while and try again.',
      error: 'Server error. Please try again later.',
      honeypot: 'Leave this field empty'
    },
    es: {
      lang: 'es',
      heading: 'Recibe las recetas nuevas de Hearth & Harvest por correo',
      lede: 'Suscríbete y te avisaremos cuando añadamos recetas nuevas. Puedes darte de baja cuando quieras.',
      label: 'Correo electrónico',
      placeholder: 'tu@ejemplo.com',
      button: 'Avísame',
      sending: 'Enviando...',
      consentStart: 'Al suscribirte aceptas recibir correos de anuncios de recetas. Puedes darte de baja cuando quieras. Consulta la ',
      privacyText: 'política de privacidad',
      privacyHref: '/es/privacy-policy.html',
      done: '¡Gracias! Si esa dirección necesita confirmación, busca un enlace en tu correo.',
      invalid: 'Escribe una dirección de correo válida.',
      captcha: 'Completa la verificación.',
      rate: 'Demasiadas solicitudes. Inténtalo de nuevo más tarde.',
      error: 'Algo ha fallado. Inténtalo de nuevo más tarde.',
      honeypot: 'Deja este campo vacío'
    }
  };

  var counter = 0;
  var turnstileLoaded = false;
  var turnstileKey = TURNSTILE_SITE_KEY && TURNSTILE_SITE_KEY.indexOf('REPLACE_') !== 0 ? TURNSTILE_SITE_KEY : '';

  function pageLang() {
    var lang = (document.documentElement.getAttribute('lang') || 'en').toLowerCase();
    return lang.indexOf('es') === 0 ? 'es' : 'en';
  }

  function loadTurnstile() {
    if (!turnstileKey || turnstileLoaded) return;
    turnstileLoaded = true;
    var s = document.createElement('script');
    s.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js';
    s.async = true;
    s.defer = true;
    document.head.appendChild(s);
  }

  function setStatus(statusEl, message, isError) {
    statusEl.textContent = message;
    statusEl.className = 'nl-status' + (isError ? ' nl-error' : '');
  }

  function build(container) {
    var lang = pageLang();
    var t = COPY[lang];
    var n = ++counter;
    var placement = container.getAttribute('data-placement') || 'inline';

    var section = document.createElement('section');
    section.className = 'newsletter' + (placement === 'inline' ? ' newsletter-inline' : ' newsletter-footer');
    section.setAttribute('aria-labelledby', 'nl-title-' + n);

    var h2 = document.createElement('h2');
    h2.id = 'nl-title-' + n;
    h2.textContent = t.heading;
    section.appendChild(h2);

    var lede = document.createElement('p');
    lede.className = 'nl-lede';
    lede.textContent = t.lede;
    section.appendChild(lede);

    var form = document.createElement('form');
    form.className = 'nl-form';
    form.setAttribute('novalidate', '');

    var row = document.createElement('div');
    row.className = 'nl-row';

    var field = document.createElement('div');
    field.className = 'nl-field';
    var label = document.createElement('label');
    label.className = 'nl-label';
    label.setAttribute('for', 'nl-email-' + n);
    label.textContent = t.label;
    var input = document.createElement('input');
    input.type = 'email';
    input.id = 'nl-email-' + n;
    input.name = 'email';
    input.autocomplete = 'email';
    input.inputMode = 'email';
    input.required = true;
    input.maxLength = 254;
    input.placeholder = t.placeholder;
    input.setAttribute('aria-describedby', 'nl-consent-' + n + ' nl-status-' + n);
    field.appendChild(label);
    field.appendChild(input);

    var button = document.createElement('button');
    button.type = 'submit';
    button.textContent = t.button;

    row.appendChild(field);
    row.appendChild(button);
    form.appendChild(row);

    // Honeypot.
    var hp = document.createElement('div');
    hp.className = 'nl-hp';
    hp.setAttribute('aria-hidden', 'true');
    var hpLabel = document.createElement('label');
    hpLabel.setAttribute('for', 'nl-web-' + n);
    hpLabel.textContent = t.honeypot;
    var hpInput = document.createElement('input');
    hpInput.type = 'text';
    hpInput.id = 'nl-web-' + n;
    hpInput.name = 'website';
    hpInput.tabIndex = -1;
    hpInput.autocomplete = 'off';
    hp.appendChild(hpLabel);
    hp.appendChild(hpInput);
    form.appendChild(hp);

    // Turnstile widget, only when a site key is configured.
    if (turnstileKey) {
      var ts = document.createElement('div');
      ts.className = 'nl-turnstile cf-turnstile';
      ts.setAttribute('data-sitekey', turnstileKey);
      ts.setAttribute('data-action', 'newsletter');
      ts.setAttribute('data-theme', 'light');
      // Below the home page search box, let the widget shrink on small screens.
      if (container.closest && container.closest('.hero-section')) {
        ts.setAttribute('data-size', 'flexible');
      }
      form.appendChild(ts);
      loadTurnstile();
    }

    section.appendChild(form);

    var consent = document.createElement('p');
    consent.className = 'nl-consent';
    consent.id = 'nl-consent-' + n;
    consent.appendChild(document.createTextNode(t.consentStart));
    var link = document.createElement('a');
    link.href = t.privacyHref;
    link.textContent = t.privacyText;
    consent.appendChild(link);
    section.appendChild(consent);

    var status = document.createElement('p');
    status.className = 'nl-status';
    status.id = 'nl-status-' + n;
    status.setAttribute('role', 'status');
    status.setAttribute('aria-live', 'polite');
    section.appendChild(status);

    form.addEventListener('submit', function (event) {
      event.preventDefault();
      if (button.disabled) return;
      var email = input.value.trim();
      var valid = input.checkValidity() && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) && email.length <= 254;
      if (!valid) {
        setStatus(status, t.invalid, true);
        input.focus();
        return;
      }
      var tsToken = '';
      if (turnstileKey) {
        var tsInput = form.querySelector('[name="cf-turnstile-response"]');
        tsToken = tsInput ? tsInput.value : '';
        if (!tsToken) {
          setStatus(status, t.captcha, true);
          return;
        }
      }
      button.disabled = true;
      button.textContent = t.sending;
      setStatus(status, t.sending, false);

      fetch(API + '/subscribe', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          email: email,
          lang: t.lang,
          website: hpInput.value,
          turnstile_token: tsToken
        })
      }).then(function (res) {
        return res.json().catch(function () { return {}; }).then(function (data) {
          if (res.status === 429 || data.error === 'rate_limited') {
            setStatus(status, t.rate, true);
          } else if (res.ok) {
            setStatus(status, t.done, false);
            form.reset();
          } else if (data.error === 'captcha_failed') {
            setStatus(status, t.captcha, true);
          } else if (data.error === 'invalid_email' || res.status === 400) {
            setStatus(status, t.invalid, true);
          } else {
            setStatus(status, t.error, true);
          }
        });
      }).catch(function () {
        setStatus(status, t.error, true);
      }).then(function () {
        button.disabled = false;
        button.textContent = t.button;
        if (turnstileKey && window.turnstile && typeof window.turnstile.reset === 'function') {
          window.turnstile.reset();
        }
      });
    });

    container.appendChild(section);
  }

  function init() {
    if (!NEWSLETTER_ENABLED) return;
    document.documentElement.classList.add('nl-enabled');
    var slots = document.querySelectorAll('[data-newsletter]');
    for (var i = 0; i < slots.length; i++) {
      if (!slots[i].getAttribute('data-ready')) {
        slots[i].setAttribute('data-ready', 'true');
        build(slots[i]);
      }
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
