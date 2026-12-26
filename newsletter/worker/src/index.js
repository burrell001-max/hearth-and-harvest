/* Hearth & Harvest newsletter API (Cloudflare Worker + D1).
   No subscriber data, email addresses or secrets are written to logs. */

const RESEND_API = 'https://api.resend.com';
const TURNSTILE_API = 'https://challenges.cloudflare.com/turnstile/v0/siteverify';
const CONFIRM_TTL_MS = 24 * 60 * 60 * 1000;
const RESEND_COOLDOWN_MS = 10 * 60 * 1000;
const SUBSCRIBE_LIMIT = 5;          // per IP hash per hour (default)
const SUBSCRIBE_WINDOW_MS = 60 * 60 * 1000;
const SEND_BATCH = 25;              // keep CPU per invocation inside the free plan
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const PAGE_RE = /^[A-Za-z0-9][A-Za-z0-9-]{0,120}\.html$/;

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname.replace(/\/+$/, '') || '/';
    try {
      if (request.method === 'OPTIONS') return preflight(request, env);
      if (path === '/') return json({ ok: true, service: 'hearth-harvest-newsletter' });
      if (path === '/subscribe') {
        if (request.method !== 'POST') return withCors(json({ ok: false, error: 'method_not_allowed' }, 405), request, env);
        return withCors(await handleSubscribe(request, env), request, env);
      }
      if (path === '/confirm') {
        if (request.method !== 'GET') return htmlPage('Method not allowed', '<p>Method not allowed.</p>', 405);
        return handleConfirm(url, env);
      }
      if (path === '/unsubscribe') {
        if (request.method !== 'GET' && request.method !== 'POST') {
          return json({ ok: false, error: 'method_not_allowed' }, 405);
        }
        return handleUnsubscribe(request, url, env);
      }
      if (path === '/webhooks/resend') {
        if (request.method !== 'POST') return json({ ok: false, error: 'method_not_allowed' }, 405);
        return handleResendWebhook(request, env);
      }
      if (path === '/admin/announce') {
        if (request.method !== 'POST') return json({ ok: false, error: 'method_not_allowed' }, 405);
        return handleAnnounce(request, env);
      }
      if (path === '/admin/subscriber') {
        if (request.method !== 'GET' && request.method !== 'DELETE') {
          return json({ ok: false, error: 'method_not_allowed' }, 405);
        }
        return handleAdminSubscriber(request, url, env);
      }
      return json({ ok: false, error: 'not_found' }, 404);
    } catch (err) {
      // Deliberately no details in the response and nothing in the logs.
      return json({ ok: false, error: 'server_error' }, 500);
    }
  },
};

/* ------------------------------------------------------------------ */
/* small helpers                                                       */
/* ------------------------------------------------------------------ */

function json(body, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', ...extraHeaders },
  });
}

function corsOrigin(request, env) {
  const origin = request.headers.get('Origin');
  const allowed = env.ALLOWED_ORIGIN || env.SITE_URL || 'https://hearth-and-harvest.xyz';
  return origin && origin === allowed ? origin : null;
}

function withCors(response, request, env) {
  const origin = corsOrigin(request, env);
  if (!origin) return response;
  const out = new Response(response.body, response);
  out.headers.set('Access-Control-Allow-Origin', origin);
  out.headers.set('Vary', 'Origin');
  out.headers.set('Access-Control-Allow-Methods', 'POST, OPTIONS');
  out.headers.set('Access-Control-Allow-Headers', 'Content-Type');
  return out;
}

function preflight(request, env) {
  const origin = corsOrigin(request, env);
  const headers = { 'Access-Control-Allow-Methods': 'POST, OPTIONS', 'Access-Control-Allow-Headers': 'Content-Type' };
  if (origin) {
    headers['Access-Control-Allow-Origin'] = origin;
    headers['Vary'] = 'Origin';
  }
  return new Response(null, { status: 204, headers });
}

function esc(value) {
  return String(value == null ? '' : value)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function b64url(bytes) {
  let bin = '';
  for (const b of bytes) bin += String.fromCharCode(b);
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/g, '');
}

function randomToken() {
  const bytes = new Uint8Array(32);
  crypto.getRandomValues(bytes);
  return b64url(bytes);
}

async function sha256hex(value) {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(value));
  return Array.from(new Uint8Array(digest)).map((b) => b.toString(16).padStart(2, '0')).join('');
}

function b64ToBytes(value) {
  const bin = atob(value);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

async function hmacB64url(secret, message) {
  const key = await crypto.subtle.importKey(
    'raw', new TextEncoder().encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']
  );
  const sig = await crypto.subtle.sign('HMAC', key, new TextEncoder().encode(message));
  return b64url(new Uint8Array(sig));
}

async function hmacSha256B64(secretBytes, message) {
  const key = await crypto.subtle.importKey(
    'raw', secretBytes, { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']
  );
  const sig = await crypto.subtle.sign('HMAC', key, new TextEncoder().encode(message));
  let bin = '';
  for (const b of new Uint8Array(sig)) bin += String.fromCharCode(b);
  return btoa(bin);
}

function safeEqual(a, b) {
  if (typeof a !== 'string' || typeof b !== 'string' || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

function normalizeEmail(value) {
  if (typeof value !== 'string') return null;
  const email = value.trim().toLowerCase();
  if (email.length < 3 || email.length > 254) return null;
  if (!EMAIL_RE.test(email)) return null;
  if (/[\u0000-\u001f\u007f]/.test(email)) return null;
  return email;
}

function normalizeLang(value) {
  return String(value || '').toLowerCase().startsWith('es') ? 'es' : 'en';
}

async function readJson(request) {
  const text = await request.text();
  if (text.length > 100000) return null;
  try {
    const data = JSON.parse(text);
    return data && typeof data === 'object' ? data : null;
  } catch {
    return null;
  }
}

async function checkRateLimit(env, request, prefix, limit, windowMs) {
  const ip = request.headers.get('CF-Connecting-IP') || 'local';
  const salt = env.RATE_SALT || 'dev-salt';
  const ipHash = (await sha256hex(salt + ':' + ip)).slice(0, 32);
  const now = Date.now();
  const window = Math.floor(now / windowMs);
  const bucket = `${prefix}:${ipHash}:${window}`;
  await env.DB.prepare('DELETE FROM rate_limits WHERE created_at < ?').bind(now - 2 * 86400000).run();
  const row = await env.DB.prepare(
    `INSERT INTO rate_limits (bucket, count, created_at) VALUES (?, 1, ?)
     ON CONFLICT(bucket) DO UPDATE SET count = count + 1
     RETURNING count`
  ).bind(bucket, now).first();
  return !row || row.count <= limit;
}

async function verifyTurnstile(env, request, token) {
  if (env.ALLOW_NO_TURNSTILE === 'true') return true;
  if (!env.TURNSTILE_SECRET || typeof token !== 'string' || !token || token.length > 2048) return false;
  const base = env.TURNSTILE_API_BASE || TURNSTILE_API;
  const body = new URLSearchParams();
  body.set('secret', env.TURNSTILE_SECRET);
  body.set('response', token);
  const ip = request.headers.get('CF-Connecting-IP');
  if (ip) body.set('remoteip', ip);
  const res = await fetch(base, { method: 'POST', body, headers: { 'Content-Type': 'application/x-www-form-urlencoded' } });
  if (!res.ok) return false;
  const data = await res.json().catch(() => null);
  return Boolean(data && data.success === true);
}

/* ------------------------------------------------------------------ */
/* subscribe / confirm / unsubscribe                                   */
/* ------------------------------------------------------------------ */

function confirmTtlMs(env) {
  const override = Number(env.CONFIRM_TTL_SECONDS);
  return Number.isFinite(override) && override > 0 ? override * 1000 : CONFIRM_TTL_MS;
}

function subscribeLimit(env) {
  const override = Number(env.SUBSCRIBE_LIMIT);
  return Number.isFinite(override) && override > 0 ? override : SUBSCRIBE_LIMIT;
}

async function handleSubscribe(request, env) {
  const body = await readJson(request);
  if (!body) return json({ ok: false, error: 'bad_request' }, 400);

  const allowed = await checkRateLimit(env, request, 'sub', subscribeLimit(env), SUBSCRIBE_WINDOW_MS);
  if (!allowed) return json({ ok: false, error: 'rate_limited' }, 429);

  const email = normalizeEmail(body.email);
  if (!email) return json({ ok: false, error: 'invalid_email' }, 400);
  const lang = normalizeLang(body.lang);

  // Honeypot: pretend success and do nothing.
  if (typeof body.website === 'string' && body.website.trim() !== '') {
    return json({ ok: true });
  }

  const human = await verifyTurnstile(env, request, body.turnstile_token);
  if (!human) return json({ ok: false, error: 'captcha_failed' }, 400);

  const now = Date.now();
  const ttl = confirmTtlMs(env);
  const existing = await env.DB.prepare('SELECT * FROM subscribers WHERE email = ?').bind(email).first();

  let pendingId = null;
  let previous = null;
  let needsSend = false;

  if (!existing) {
    const rawToken = randomToken();
    const hash = await sha256hex(rawToken);
    const result = await env.DB.prepare(
      `INSERT INTO subscribers (email, lang, status, confirm_token_hash, confirm_expires_at, created_at)
       VALUES (?, ?, 'pending', ?, ?, ?)`
    ).bind(email, lang, hash, now + ttl, now).run();
    pendingId = result.meta && result.meta.last_row_id;
    needsSend = true;
    // Keep the raw token only in memory for this request.
    var confirmToken = rawToken;
  } else if (existing.status === 'confirmed') {
    needsSend = false;
  } else if (existing.status === 'pending') {
    if (now - (existing.last_sent_at || 0) >= RESEND_COOLDOWN_MS) {
      const rawToken = randomToken();
      const hash = await sha256hex(rawToken);
      await env.DB.prepare(
        `UPDATE subscribers SET confirm_token_hash = ?, confirm_expires_at = ?, lang = ? WHERE id = ? AND status = 'pending'`
      ).bind(hash, now + ttl, lang, existing.id).run();
      previous = { id: existing.id };
      needsSend = true;
      var confirmToken = rawToken;
    }
  } else if (existing.status === 'unsubscribed') {
    const rawToken = randomToken();
    const hash = await sha256hex(rawToken);
    await env.DB.prepare(
      `UPDATE subscribers SET status = 'pending', lang = ?, confirm_token_hash = ?, confirm_expires_at = ?,
       confirmed_at = NULL, unsubscribed_at = NULL, last_sent_at = NULL WHERE id = ?`
    ).bind(lang, hash, now + ttl, existing.id).run();
    previous = { id: existing.id };
    needsSend = true;
    var confirmToken = rawToken;
  } else {
    // bounced or complained: keep suppressed, send nothing.
    needsSend = false;
  }

  if (!needsSend) return json({ ok: true });

  try {
    await sendConfirmation(env, email, lang, confirmToken);
  } catch {
    if (pendingId) {
      await env.DB.prepare('DELETE FROM subscribers WHERE id = ? AND status = ?').bind(pendingId, 'pending').run();
    }
    return json({ ok: false, error: 'send_failed' }, 502);
  }

  if (previous) {
    await env.DB.prepare('UPDATE subscribers SET last_sent_at = ? WHERE id = ?').bind(now, previous.id).run();
  } else if (pendingId) {
    await env.DB.prepare('UPDATE subscribers SET last_sent_at = ? WHERE id = ?').bind(now, pendingId).run();
  }
  return json({ ok: true });
}

function pageShell(title, body) {
  return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>${esc(title)}</title>
<style>
body{font-family:'Segoe UI',system-ui,sans-serif;background:#f8f9fa;color:#2c3e50;margin:0;padding:24px;line-height:1.6}
main{max-width:560px;margin:40px auto;background:#fff;border-radius:12px;box-shadow:0 4px 15px rgba(0,0,0,.06);padding:32px}
h1{font-size:1.5rem;margin:0 0 12px;color:#2c3e50}
a{color:#b5651d}
.brand{color:#e67e22;font-weight:700;text-decoration:none;display:inline-block;margin-bottom:18px}
</style>
</head>
<body>
<main>
<a class="brand" href="https://hearth-and-harvest.xyz/">HearthHarvest</a>
${body}
</main>
</body>
</html>`;
}

function htmlPage(title, body, status = 200) {
  return new Response(pageShell(title, body), {
    status,
    headers: { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' },
  });
}

async function handleConfirm(url, env) {
  const token = url.searchParams.get('token') || '';
  if (!token || token.length < 20 || token.length > 200) {
    return htmlPage('Invalid link', confirmErrorHtml('en'));
  }
  const hash = await sha256hex(token);
  const row = await env.DB.prepare(
    `SELECT id, lang, status, confirm_expires_at FROM subscribers WHERE confirm_token_hash = ?`
  ).bind(hash).first();
  const now = Date.now();
  if (!row || row.status !== 'pending') {
    return htmlPage('Invalid or expired link', confirmErrorHtml('en') );
  }
  const lang = normalizeLang(row.lang);
  if (!row.confirm_expires_at || row.confirm_expires_at < now) {
    await env.DB.prepare(
      `UPDATE subscribers SET confirm_token_hash = NULL, confirm_expires_at = NULL WHERE id = ? AND status = 'pending'`
    ).bind(row.id).run();
    return htmlPage(lang === 'es' ? 'Enlace caducado' : 'Expired link', confirmErrorHtml(lang));
  }
  await env.DB.prepare(
    `UPDATE subscribers SET status = 'confirmed', confirmed_at = ?, confirm_token_hash = NULL, confirm_expires_at = NULL
     WHERE id = ? AND status = 'pending'`
  ).bind(now, row.id).run();
  const copy = confirmSuccessCopy(lang);
  return htmlPage(copy.title, `<h1>${esc(copy.title)}</h1><p>${esc(copy.body)}</p>
<p><a href="${esc(env.SITE_URL || 'https://hearth-and-harvest.xyz')}/">${esc(copy.home)}</a></p>`);
}

function confirmSuccessCopy(lang) {
  if (lang === 'es') {
    return {
      title: 'Suscripción confirmada',
      body: 'Gracias. Ya recibirás un correo cuando Hearth & Harvest publique recetas nuevas. Puedes darte de baja en cualquier momento desde el enlace de cada correo.',
      home: 'Volver a las recetas',
    };
  }
  return {
    title: 'Subscription confirmed',
    body: 'Thank you. You will now get an email when Hearth & Harvest publishes new recipes. You can unsubscribe at any time from the link in every email.',
    home: 'Back to the recipes',
  };
}

function confirmErrorHtml(lang) {
  const site = 'https://hearth-and-harvest.xyz';
  if (lang === 'es') {
    return `<h1>El enlace no es válido o ha caducado</h1>
<p>Los enlaces de confirmación caducan a las 24 horas. Puedes pedir uno nuevo desde el formulario de la página principal.</p>
<p><a href="${site}/es/">Volver a Hearth &amp; Harvest</a></p>`;
  }
  return `<h1>This link is invalid or has expired</h1>
<p>Confirmation links expire after 24 hours. You can request a new one from the form on the home page.</p>
<p><a href="${site}/">Back to Hearth &amp; Harvest</a></p>`;
}

function unsubToken(env, id) {
  return hmacB64url(env.UNSUB_SECRET || '', 'unsubscribe:' + id);
}

async function unsubscribeLink(env, id) {
  const sig = await unsubToken(env, id);
  const base = env.API_URL || new URL('https://api.hearth-and-harvest.xyz').origin;
  return `${base}/unsubscribe?token=${encodeURIComponent(id + '.' + sig)}`;
}

async function verifyUnsubToken(env, token) {
  if (typeof token !== 'string' || token.length > 300) return null;
  const dot = token.indexOf('.');
  if (dot <= 0) return null;
  const idRaw = token.slice(0, dot);
  const sig = token.slice(dot + 1);
  if (!/^[0-9]{1,12}$/.test(idRaw)) return null;
  if (!env.UNSUB_SECRET) return null;
  const expected = await unsubToken(env, Number(idRaw));
  if (!safeEqual(sig, expected)) return null;
  return Number(idRaw);
}

async function handleUnsubscribe(request, url, env) {
  let token = url.searchParams.get('token') || '';
  // RFC 8058 one-click POST carries the token in the query string.
  if (!token && request.method === 'POST') {
    const body = await readJson(request);
    if (body && typeof body.token === 'string') token = body.token;
  }
  const id = await verifyUnsubToken(env, token);
  if (!id) {
    const isPost = request.method === 'POST';
    if (isPost) return json({ ok: false, error: 'invalid_token' }, 400);
    return htmlPage('Invalid link', unsubErrorHtml('en'));
  }
  const row = await env.DB.prepare('SELECT id, lang, status FROM subscribers WHERE id = ?').bind(id).first();
  if (!row) {
    if (request.method === 'POST') return json({ ok: false, error: 'not_found' }, 404);
    return htmlPage('Invalid link', unsubErrorHtml('en'));
  }
  const now = Date.now();
  if (row.status !== 'unsubscribed' && row.status !== 'bounced' && row.status !== 'complained') {
    await env.DB.prepare(
      `UPDATE subscribers SET status = 'unsubscribed', unsubscribed_at = ?, confirm_token_hash = NULL, confirm_expires_at = NULL WHERE id = ?`
    ).bind(now, row.id).run();
  }
  if (request.method === 'POST') return json({ ok: true });
  const lang = normalizeLang(row.lang);
  const copy = unsubCopy(lang);
  return htmlPage(copy.title, `<h1>${esc(copy.title)}</h1><p>${esc(copy.body)}</p>
<p><a href="${esc(env.SITE_URL || 'https://hearth-and-harvest.xyz')}${lang === 'es' ? '/es/' : '/'}">${esc(copy.home)}</a></p>`);
}

function unsubCopy(lang) {
  if (lang === 'es') {
    return {
      title: 'Te has dado de baja',
      body: 'Ya no recibirás correos de recetas de Hearth & Harvest. Si fue un error, puedes volver a suscribirte desde la página principal.',
      home: 'Volver a las recetas',
    };
  }
  return {
    title: 'You are unsubscribed',
    body: 'You will no longer receive recipe emails from Hearth & Harvest. If this was a mistake, you can sign up again from the home page.',
    home: 'Back to the recipes',
  };
}

function unsubErrorHtml(lang) {
  const site = 'https://hearth-and-harvest.xyz';
  if (lang === 'es') {
    return `<h1>El enlace no es válido</h1>
<p>Este enlace de baja no funciona. Si sigue recibiendo correos, escríbenos a <a href="mailto:info@hearth-and-harvest.xyz">info@hearth-and-harvest.xyz</a>.</p>
<p><a href="${site}/es/">Volver a Hearth &amp; Harvest</a></p>`;
  }
  return `<h1>This link is invalid</h1>
<p>This unsubscribe link does not work. If you still receive emails, write to <a href="mailto:info@hearth-and-harvest.xyz">info@hearth-and-harvest.xyz</a>.</p>
<p><a href="${site}/">Back to Hearth &amp; Harvest</a></p>`;
}

/* ------------------------------------------------------------------ */
/* email content and sending                                           */
/* ------------------------------------------------------------------ */

function fromHeader(env) {
  return env.MAIL_FROM || 'Hearth & Harvest <info@hearth-and-harvest.xyz>';
}

function replyTo(env) {
  return env.REPLY_TO || 'info@hearth-and-harvest.xyz';
}

function siteUrl(env) {
  return (env.SITE_URL || 'https://hearth-and-harvest.xyz').replace(/\/+$/, '');
}

function postal(env) {
  return env.POSTAL_ADDRESS || 'Hearth & Harvest, info@hearth-and-harvest.xyz';
}

function emailFooterHtml(env, lang, unsubUrl) {
  const site = siteUrl(env);
  if (lang === 'es') {
    return `<hr style="border:0;border-top:1px solid #eee;margin:24px 0">
<p style="font-size:12px;color:#7f8c8d;line-height:1.6">Recibes este correo porque confirmaste tu dirección para recibir recetas de <a href="${site}/" style="color:#b5651d">Hearth &amp; Harvest</a>.<br>
${esc(postal(env))}<br>
<a href="${esc(unsubUrl)}" style="color:#b5651d">Darte de baja</a> &middot; <a href="${site}/es/privacy-policy.html" style="color:#b5651d">Política de privacidad</a></p>`;
  }
  return `<hr style="border:0;border-top:1px solid #eee;margin:24px 0">
<p style="font-size:12px;color:#7f8c8d;line-height:1.6">You receive this email because you confirmed your address for <a href="${site}/" style="color:#b5651d">Hearth &amp; Harvest</a> recipe emails.<br>
${esc(postal(env))}<br>
<a href="${esc(unsubUrl)}" style="color:#b5651d">Unsubscribe</a> &middot; <a href="${site}/privacy-policy.html" style="color:#b5651d">Privacy policy</a></p>`;
}

function emailFooterText(env, lang, unsubUrl) {
  const site = siteUrl(env);
  if (lang === 'es') {
    return `\n\n---\nRecibes este correo porque confirmaste tu dirección para recibir recetas de Hearth & Harvest.\n${postal(env)}\nDarte de baja: ${unsubUrl}\nPolítica de privacidad: ${site}/es/privacy-policy.html\n`;
  }
  return `\n\n---\nYou receive this email because you confirmed your address for Hearth & Harvest recipe emails.\n${postal(env)}\nUnsubscribe: ${unsubUrl}\nPrivacy policy: ${site}/privacy-policy.html\n`;
}

function wrapHtml(lang, innerHtml) {
  return `<!DOCTYPE html><html lang="${lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body style="margin:0;padding:24px;background:#f8f9fa;font-family:'Segoe UI',system-ui,sans-serif;color:#2c3e50">
<div style="max-width:600px;margin:0 auto;background:#ffffff;border-radius:12px;padding:28px">
<div style="font-size:20px;font-weight:700;color:#e67e22;margin-bottom:18px">Hearth &amp; Harvest</div>
${innerHtml}
</div></body></html>`;
}

async function sendConfirmation(env, email, lang, token) {
  const base = env.API_URL || 'https://api.hearth-and-harvest.xyz';
  const link = `${base}/confirm?token=${encodeURIComponent(token)}`;
  const site = siteUrl(env);
  let subject, inner, text;
  if (lang === 'es') {
    subject = 'Confirma tu suscripción a las recetas de Hearth & Harvest';
    inner = `<h1 style="font-size:1.3rem;margin:0 0 12px">Confirma tu correo</h1>
<p style="line-height:1.6">Pide confirmar tu dirección para recibir un correo cuando Hearth &amp; Harvest publique recetas nuevas.</p>
<p style="margin:22px 0"><a href="${esc(link)}" style="display:inline-block;background:#e67e22;color:#ffffff;text-decoration:none;padding:12px 20px;border-radius:8px;font-weight:600">Confirmar suscripción</a></p>
<p style="line-height:1.6;font-size:14px">El enlace caduca en 24 horas. Si no lo pediste, ignora este correo y no te suscribiremos.</p>
<p style="font-size:12px;color:#7f8c8d">Enlace directo: <a href="${esc(link)}" style="color:#b5651d">${esc(link)}</a></p>`;
    text = `Confirma tu correo para recibir recetas de Hearth & Harvest.\nAbre este enlace (caduca en 24 horas):\n${link}\n\nSi no lo pediste, ignora este correo.\n${site}`;
  } else {
    subject = 'Confirm your Hearth & Harvest recipe emails';
    inner = `<h1 style="font-size:1.3rem;margin:0 0 12px">Confirm your email</h1>
<p style="line-height:1.6">Please confirm your address to get an email when Hearth &amp; Harvest publishes new recipes.</p>
<p style="margin:22px 0"><a href="${esc(link)}" style="display:inline-block;background:#e67e22;color:#ffffff;text-decoration:none;padding:12px 20px;border-radius:8px;font-weight:600">Confirm subscription</a></p>
<p style="line-height:1.6;font-size:14px">The link expires in 24 hours. If you did not ask for this, ignore this email and we will not subscribe you.</p>
<p style="font-size:12px;color:#7f8c8d">Direct link: <a href="${esc(link)}" style="color:#b5651d">${esc(link)}</a></p>`;
    text = `Confirm your email to receive Hearth & Harvest recipe emails.\nOpen this link (it expires in 24 hours):\n${link}\n\nIf you did not ask for this, ignore this email.\n${site}`;
  }
  const html = wrapHtml(lang, inner + emailFooterHtml(env, lang, `${site}/${lang === 'es' ? 'es/' : ''}`));
  await sendMail(env, { from: fromHeader(env), to: [email], reply_to: replyTo(env), subject, html, text: text + `\n${postal(env)}\n` });
}

async function sendMail(env, message) {
  const key = env.RESEND_API_KEY;
  if (!key) throw new Error('mail_not_configured');
  const base = (env.RESEND_API_BASE || RESEND_API).replace(/\/+$/, '');
  const res = await fetch(`${base}/emails`, {
    method: 'POST',
    headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
    body: JSON.stringify(message),
  });
  if (!res.ok) throw new Error('mail_send_failed');
  return res;
}

async function sendMailBatch(env, messages) {
  if (messages.length === 0) return;
  const key = env.RESEND_API_KEY;
  if (!key) throw new Error('mail_not_configured');
  const base = (env.RESEND_API_BASE || RESEND_API).replace(/\/+$/, '');
  const res = await fetch(`${base}/emails/batch`, {
    method: 'POST',
    headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
    body: JSON.stringify(messages),
  });
  if (!res.ok) throw new Error('mail_send_failed');
}

/* ------------------------------------------------------------------ */
/* announcements                                                       */
/* ------------------------------------------------------------------ */

function cleanRecipes(list) {
  if (!Array.isArray(list) || list.length < 1 || list.length > 12) return null;
  const out = [];
  for (const item of list) {
    if (!item || typeof item !== 'object') return null;
    const path = String(item.path || '');
    if (!PAGE_RE.test(path)) return null;
    const title = String(item.title || '').replace(/[\r\n]+/g, ' ').trim().slice(0, 200);
    if (!title) return null;
    const description = String(item.description || '').replace(/[\r\n]+/g, ' ').trim().slice(0, 500);
    const titleEs = String(item.title_es || '').replace(/[\r\n]+/g, ' ').trim().slice(0, 200);
    const descEs = String(item.description_es || '').replace(/[\r\n]+/g, ' ').trim().slice(0, 500);
    let pathEs = String(item.path_es || '').trim();
    if (pathEs && !PAGE_RE.test(pathEs)) return null;
    out.push({ path, title, description, titleEs: titleEs || title, descEs: descEs || description, pathEs });
  }
  return out;
}

function announcementKey(recipes) {
  return sha256hex(recipes.map((r) => r.path).sort().join('\n'));
}

function renderAnnouncement(env, lang, recipes, unsubUrl) {
  const site = siteUrl(env);
  const isEs = lang === 'es';
  const subject = isEs
    ? (recipes.length === 1 ? `Nueva receta: ${recipes[0].titleEs}` : `${recipes.length} recetas nuevas en Hearth & Harvest`)
    : (recipes.length === 1 ? `New recipe: ${recipes[0].title}` : `${recipes.length} new recipes on Hearth & Harvest`);
  const intro = isEs
    ? 'Hemos publicado recetas nuevas en Hearth &amp; Harvest:'
    : 'We have added new recipes to Hearth &amp; Harvest:';
  const itemsHtml = recipes.map((r) => {
    const url = isEs && r.pathEs ? `${site}/es/${r.pathEs}` : `${site}/${r.path}`;
    const title = isEs ? r.titleEs : r.title;
    const desc = isEs ? r.descEs : r.description;
    return `<h2 style="font-size:1.1rem;margin:22px 0 6px"><a href="${esc(url)}" style="color:#b5651d">${esc(title)}</a></h2>
${desc ? `<p style="margin:0 0 8px;line-height:1.6">${esc(desc)}</p>` : ''}
<p style="margin:0"><a href="${esc(url)}" style="color:#b5651d">${esc(url)}</a></p>`;
  }).join('\n');
  const textItems = recipes.map((r) => {
    const url = isEs && r.pathEs ? `${site}/es/${r.pathEs}` : `${site}/${r.path}`;
    const title = isEs ? r.titleEs : r.title;
    const desc = isEs ? r.descEs : r.description;
    return `${title}\n${url}${desc ? '\n' + desc : ''}`;
  }).join('\n\n');
  const html = wrapHtml(lang, `<h1 style="font-size:1.35rem;margin:0 0 10px">${isEs ? 'Recetas nuevas' : 'New recipes'}</h1>
<p style="line-height:1.6">${intro}</p>
${itemsHtml}
${emailFooterHtml(env, lang, unsubUrl)}`);
  const text = `${isEs ? 'Recetas nuevas' : 'New recipes'}\n\n${isEs ? 'Hemos publicado recetas nuevas en Hearth & Harvest:' : 'We have added new recipes to Hearth & Harvest:'}\n\n${textItems}${emailFooterText(env, lang, unsubUrl)}`;
  return { subject, html, text };
}

function authOk(request, env) {
  const token = env.ADMIN_TOKEN;
  if (!token || token.length < 16) return false;
  const header = request.headers.get('Authorization') || '';
  const m = /^Bearer (.+)$/.exec(header);
  if (!m) return false;
  return safeEqual(m[1], token);
}

function adminHeaders(env, unsubUrl) {
  return {
    'List-Unsubscribe': `<${unsubUrl}>`,
    'List-Unsubscribe-Post': 'List-Unsubscribe=One-Click',
  };
}

async function handleAnnounce(request, env) {
  if (!authOk(request, env)) return json({ ok: false, error: 'unauthorized' }, 401);
  const body = await readJson(request);
  if (!body) return json({ ok: false, error: 'bad_request' }, 400);
  const mode = body.mode === 'send' ? 'send' : body.mode === 'test' ? 'test' : 'preview';
  const recipes = cleanRecipes(body.recipes);
  if (!recipes) return json({ ok: false, error: 'invalid_recipes' }, 400);
  const key = await announcementKey(recipes);

  if (mode === 'preview') {
    const counts = await env.DB.prepare(
      `SELECT lang, COUNT(*) AS n FROM subscribers WHERE status = 'confirmed' GROUP BY lang`
    ).all();
    const recipients = { en: 0, es: 0, total: 0 };
    for (const row of (counts.results || [])) {
      if (row.lang === 'es') recipients.es = row.n;
      else recipients.en = row.n;
      recipients.total += row.n;
    }
    const previewUnsub = `${env.API_URL || 'https://api.hearth-and-harvest.xyz'}/unsubscribe?token=PREVIEW`;
    return json({
      ok: true,
      mode,
      announcement_key: key,
      recipients,
      previews: {
        en: renderAnnouncement(env, 'en', recipes, previewUnsub),
        es: renderAnnouncement(env, 'es', recipes, previewUnsub),
      },
    });
  }

  if (mode === 'test') {
    if (env.ALLOW_NO_MAIL === 'true') return json({ ok: true, mode, sent: 0, test: true });
    const to = normalizeEmail(body.test_email || env.TEST_RECIPIENT || 'info@hearth-and-harvest.xyz');
    if (!to) return json({ ok: false, error: 'invalid_test_email' }, 400);
    const wanted = body.lang === 'both' ? ['en', 'es'] : [normalizeLang(body.lang)];
    const testUnsub = `${env.API_URL || 'https://api.hearth-and-harvest.xyz'}/unsubscribe?token=TEST`;
    const sent = [];
    for (const lang of wanted) {
      const rendered = renderAnnouncement(env, lang, recipes, testUnsub);
      await sendMail(env, {
        from: fromHeader(env),
        to: [to],
        reply_to: replyTo(env),
        subject: `[TEST] ${rendered.subject}`,
        html: rendered.html,
        text: rendered.text,
        headers: env.TEST_NO_UNSUB === 'true' ? {} : adminHeaders(env, testUnsub),
      });
      sent.push(lang);
    }
    return json({ ok: true, mode, sent: sent.length, lang: wanted });
  }

  // mode === 'send'
  await env.DB.prepare(
    `INSERT OR IGNORE INTO announcements (announcement_key, created_at) VALUES (?, ?)`
  ).bind(key, Date.now()).run();
  const ann = await env.DB.prepare('SELECT id FROM announcements WHERE announcement_key = ?').bind(key).first();
  if (!ann) return json({ ok: false, error: 'server_error' }, 500);

  const pending = await env.DB.prepare(
    `SELECT s.id, s.email, s.lang FROM subscribers s
     LEFT JOIN announcement_sends a ON a.announcement_id = ? AND a.subscriber_id = s.id
     WHERE s.status = 'confirmed' AND a.subscriber_id IS NULL
     ORDER BY s.id LIMIT ?`
  ).bind(ann.id, SEND_BATCH).all();
  const rows = pending.results || [];
  if (rows.length === 0) {
    return json({ ok: true, mode, sent: 0, remaining: 0 });
  }

  if (env.ALLOW_NO_MAIL === 'true') {
    return json({ ok: true, mode, sent: 0, remaining: 0, test: true });
  }

  const messages = [];
  const claimed = [];
  for (const sub of rows) {
    const claim = await env.DB.prepare(
      `INSERT OR IGNORE INTO announcement_sends (announcement_id, subscriber_id, sent_at) VALUES (?, ?, ?)`
    ).bind(ann.id, sub.id, Date.now()).run();
    if (!claim.meta || claim.meta.changes !== 1) continue;
    claimed.push(sub.id);
    const lang = normalizeLang(sub.lang);
    const unsubUrl = await unsubscribeLink(env, sub.id);
    const rendered = renderAnnouncement(env, lang, recipes, unsubUrl);
    messages.push({
      from: fromHeader(env),
      to: [sub.email],
      reply_to: replyTo(env),
      subject: rendered.subject,
      html: rendered.html,
      text: rendered.text,
      headers: adminHeaders(env, unsubUrl),
    });
  }

  try {
    await sendMailBatch(env, messages);
  } catch {
    for (const id of claimed) {
      await env.DB.prepare(
        `DELETE FROM announcement_sends WHERE announcement_id = ? AND subscriber_id = ?`
      ).bind(ann.id, id).run();
    }
    return json({ ok: false, error: 'send_failed' }, 502);
  }

  const remainingRow = await env.DB.prepare(
    `SELECT COUNT(*) AS n FROM subscribers s
     LEFT JOIN announcement_sends a ON a.announcement_id = ? AND a.subscriber_id = s.id
     WHERE s.status = 'confirmed' AND a.subscriber_id IS NULL`
  ).bind(ann.id).first();
  return json({ ok: true, mode, sent: messages.length, remaining: remainingRow ? remainingRow.n : 0 });
}

/* ------------------------------------------------------------------ */
/* Resend webhook: bounces and complaints stop future email            */
/* ------------------------------------------------------------------ */

async function handleResendWebhook(request, env) {
  const secret = env.RESEND_WEBHOOK_SECRET;
  if (!secret) return json({ ok: false, error: 'unauthorized' }, 401);
  const id = request.headers.get('svix-id') || '';
  const timestamp = request.headers.get('svix-timestamp') || '';
  const signatureHeader = request.headers.get('svix-signature') || '';
  const raw = await request.text();
  if (!id || !timestamp || !signatureHeader) return json({ ok: false, error: 'unauthorized' }, 401);
  const ts = Number(timestamp);
  if (!Number.isFinite(ts) || Math.abs(Date.now() / 1000 - ts) > 300) {
    return json({ ok: false, error: 'unauthorized' }, 401);
  }
  let secretBytes;
  try {
    const clean = secret.startsWith('whsec_') ? secret.slice(6) : secret;
    secretBytes = b64ToBytes(clean);
  } catch {
    return json({ ok: false, error: 'unauthorized' }, 401);
  }
  const expected = await hmacSha256B64(secretBytes, `${id}.${timestamp}.${raw}`);
  const valid = signatureHeader.split(' ').some((part) => {
    const idx = part.indexOf(',');
    return idx > 0 && safeEqual(part.slice(idx + 1), expected);
  });
  if (!valid) return json({ ok: false, error: 'unauthorized' }, 401);

  let event;
  try {
    event = JSON.parse(raw);
  } catch {
    return json({ ok: false, error: 'bad_request' }, 400);
  }
  const type = event && event.type;
  if (type !== 'email.bounced' && type !== 'email.complained') {
    return json({ ok: true, ignored: true });
  }
  const data = event.data || {};
  let recipients = data.to;
  if (typeof recipients === 'string') recipients = [recipients];
  if (!Array.isArray(recipients)) recipients = data.email ? [data.email] : [];
  const status = type === 'email.complained' ? 'complained' : 'bounced';
  let updated = 0;
  for (const rawEmail of recipients) {
    const email = normalizeEmail(rawEmail);
    if (!email) continue;
    const res = await env.DB.prepare(
      `UPDATE subscribers SET status = ?, confirm_token_hash = NULL, confirm_expires_at = NULL
       WHERE email = ? AND status != 'unsubscribed'`
    ).bind(status, email).run();
    if (res.meta && res.meta.changes) updated += res.meta.changes;
  }
  return json({ ok: true, updated });
}

/* ------------------------------------------------------------------ */
/* admin: export or delete one subscriber                              */
/* ------------------------------------------------------------------ */

async function handleAdminSubscriber(request, url, env) {
  if (!authOk(request, env)) return json({ ok: false, error: 'unauthorized' }, 401);
  let emailParam = url.searchParams.get('email');
  if (!emailParam && request.method === 'DELETE') {
    const body = await readJson(request);
    if (body && typeof body.email === 'string') emailParam = body.email;
  }
  const email = normalizeEmail(emailParam);
  if (!email) return json({ ok: false, error: 'invalid_email' }, 400);
  const row = await env.DB.prepare(
    `SELECT id, email, lang, status, created_at, confirmed_at, unsubscribed_at, last_sent_at,
            confirm_expires_at FROM subscribers WHERE email = ?`
  ).bind(email).first();
  if (!row) return json({ ok: false, error: 'not_found' }, 404);
  if (request.method === 'GET') return json({ ok: true, subscriber: row });
  await env.DB.prepare('DELETE FROM announcement_sends WHERE subscriber_id = ?').bind(row.id).run();
  await env.DB.prepare('DELETE FROM subscribers WHERE id = ?').bind(row.id).run();
  return json({ ok: true, deleted: true });
}
