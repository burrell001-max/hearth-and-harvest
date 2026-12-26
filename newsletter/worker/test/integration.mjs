/* Integration tests for the newsletter Worker.
   Runs a local mock mail/Turnstile server and `wrangler dev --local` with a
   separate temporary local D1 database. No real email is sent. */

import http from 'node:http';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { spawn, execSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const WORKER_DIR = path.resolve(__dirname, '..');
const STATE_DIR = path.join(__dirname, '.state');
const MOCK_PORT = 8791;
const WORKER_PORT = 8790;
const WORKER = `http://127.0.0.1:${WORKER_PORT}`;
const ADMIN_TOKEN = 'local-admin-token-change-me-123456';
const WEBHOOK_SECRET_B64 = 'bG9jYWwtd2ViaG9vay1zZWNyZXQ=';
const FROM = 'Hearth & Harvest <info@hearth-and-harvest.xyz>';
const REPLY_TO = 'info@hearth-and-harvest.xyz';

const mails = [];
let mockAuthOk = true;
let passed = 0;

function assert(cond, message) {
  if (!cond) throw new Error('ASSERT: ' + message);
}
function ok(name) {
  passed++;
  console.log('  ok  ' + name);
}

/* ---------------- mock Resend / Turnstile ---------------- */
const mock = http.createServer((req, res) => {
  let raw = '';
  req.on('data', (c) => { raw += c; });
  req.on('end', () => {
    if (req.method === 'POST' && req.url === '/emails') {
      if (req.headers.authorization !== 'Bearer replace-me-local-test-only') mockAuthOk = false;
      const mail = JSON.parse(raw);
      mails.push(mail);
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ id: 'mock_' + mails.length }));
      return;
    }
    if (req.method === 'POST' && req.url === '/emails/batch') {
      if (req.headers.authorization !== 'Bearer replace-me-local-test-only') mockAuthOk = false;
      const batch = JSON.parse(raw);
      for (const mail of batch) mails.push(mail);
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ data: batch.map((_, i) => ({ id: 'mock_batch_' + i })) }));
      return;
    }
    if (req.method === 'POST' && req.url === '/turnstile') {
      const params = new URLSearchParams(raw);
      const success = params.get('response') === 'good-token' && params.get('secret') === 'local-turnstile-secret';
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ success }));
      return;
    }
    res.writeHead(404);
    res.end('not found');
  });
});

function listen(server, port) {
  return new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(port, '127.0.0.1', resolve);
  });
}

/* ---------------- worker helpers ---------------- */
let nextIp = 1;
function freshIp() {
  nextIp++;
  return `198.51.100.${nextIp}`;
}

async function postSubscribe(body, ip) {
  const res = await fetch(`${WORKER}/subscribe`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'CF-Connecting-IP': ip || freshIp(), Origin: 'https://hearth-and-harvest.xyz' },
    body: JSON.stringify(body),
  });
  const text = await res.text();
  let data = null;
  try { data = JSON.parse(text); } catch { data = text; }
  return { status: res.status, data, text, headers: res.headers };
}

async function admin(pathname, opts = {}) {
  const res = await fetch(`${WORKER}${pathname}`, {
    ...opts,
    headers: {
      Authorization: 'Bearer ' + ADMIN_TOKEN,
      'Content-Type': 'application/json',
      ...(opts.headers || {}),
    },
  });
  const text = await res.text();
  let data = null;
  try { data = JSON.parse(text); } catch { data = text; }
  return { status: res.status, data, text };
}

function mailsTo(email) {
  return mails.filter((m) => Array.isArray(m.to) && m.to.includes(email));
}

function confirmTokenFrom(mail) {
  const m = /confirm\?token=([A-Za-z0-9_%.-]+)/.exec(mail.text || '');
  assert(m, 'confirmation link present');
  return decodeURIComponent(m[1]);
}

function unsubTokenFrom(mail) {
  const m = /unsubscribe\?token=([A-Za-z0-9_%.-]+)/.exec(mail.text || '');
  assert(m, 'unsubscribe link present');
  return decodeURIComponent(m[1]);
}

function svixHeaders(raw) {
  const id = 'msg_' + crypto.randomBytes(6).toString('hex');
  const ts = Math.floor(Date.now() / 1000).toString();
  const secret = Buffer.from(WEBHOOK_SECRET_B64, 'base64');
  const sig = crypto.createHmac('sha256', secret).update(`${id}.${ts}.${raw}`).digest('base64');
  return { 'svix-id': id, 'svix-timestamp': ts, 'svix-signature': `v1,${sig}`, 'Content-Type': 'application/json' };
}

async function webhook(event, valid = true) {
  const raw = JSON.stringify(event);
  const headers = svixHeaders(raw);
  if (!valid) headers['svix-signature'] = 'v1,invalid';
  const res = await fetch(`${WORKER}/webhooks/resend`, { method: 'POST', headers, body: raw });
  const data = await res.json().catch(() => null);
  return { status: res.status, data };
}

async function main() {
  fs.mkdirSync(STATE_DIR, { recursive: true });
  const example = fs.readFileSync(path.join(WORKER_DIR, '.dev.vars.example'), 'utf8');
  const vars = example.trim().split(/\r?\n/).filter((l) => l && !l.startsWith('#'))
  const extra = [
    `API_URL=http://127.0.0.1:${WORKER_PORT}`,
    `ALLOWED_ORIGIN=https://hearth-and-harvest.xyz`,
    `RESEND_API_BASE=http://127.0.0.1:${MOCK_PORT}`,
    `TURNSTILE_API_BASE=http://127.0.0.1:${MOCK_PORT}/turnstile`,
    'CONFIRM_TTL_SECONDS=2',
    'SUBSCRIBE_LIMIT=5',
  ];
  const envFile = path.join(STATE_DIR, 'dev.vars.test');
  fs.writeFileSync(envFile, vars.concat(extra).join('\n') + '\n');

  // Fresh local database (apply the schema first on a clean checkout).
  execSync('npx wrangler d1 migrations apply hearth_newsletter --local', { cwd: WORKER_DIR, stdio: 'ignore', shell: true });
  execSync('npx wrangler d1 execute hearth_newsletter --local --command "DELETE FROM announcement_sends; DELETE FROM announcements; DELETE FROM rate_limits; DELETE FROM subscribers;"', {
    cwd: WORKER_DIR, stdio: 'ignore', shell: true,
  });

  await listen(mock, MOCK_PORT);
  let workerLog = '';
  const wranglerJs = path.join(WORKER_DIR, 'node_modules', 'wrangler', 'bin', 'wrangler.js');
  const worker = spawn(process.execPath, [wranglerJs, 'dev', '--local', '--ip', '127.0.0.1', '--port', String(WORKER_PORT), '--env-file', envFile], {
    cwd: WORKER_DIR, env: { ...process.env, WRANGLER_SEND_METRICS: 'false' },
  });
  worker.stdout.on('data', (d) => { workerLog += d.toString(); });
  worker.stderr.on('data', (d) => { workerLog += d.toString(); });

  try {
    let up = false;
    for (let i = 0; i < 60; i++) {
      try {
        const r = await fetch(`${WORKER}/`);
        if (r.ok) { up = true; break; }
      } catch { /* not ready */ }
      await new Promise((r) => setTimeout(r, 500));
    }
    if (!up) throw new Error('Worker did not start. Log:\n' + workerLog.slice(-2000));

    console.log('Worker and mock mail server running');

    /* 1. root + CORS */
    const root = await fetch(`${WORKER}/`).then((r) => r.json());
    assert(root.ok === true, 'root ok');
    const pre = await fetch(`${WORKER}/subscribe`, {
      method: 'OPTIONS',
      headers: { Origin: 'https://hearth-and-harvest.xyz' },
    });
    assert(pre.status === 204 && pre.headers.get('Access-Control-Allow-Origin') === 'https://hearth-and-harvest.xyz', 'CORS preflight');
    const badOrigin = await fetch(`${WORKER}/subscribe`, {
      method: 'POST', headers: { Origin: 'https://evil.example', 'Content-Type': 'application/json' },
      body: JSON.stringify({ email: 'nope@example.test' }),
    });
    assert(!badOrigin.headers.get('Access-Control-Allow-Origin'), 'no CORS for other origins');
    ok('service and CORS');

    /* 2. validation, honeypot, Turnstile */
    let r = await postSubscribe({ email: 'not-an-email', lang: 'en', turnstile_token: 'good-token' });
    assert(r.status === 400 && r.data.error === 'invalid_email', 'invalid email rejected');
    const hpBefore = mails.length;
    r = await postSubscribe({ email: 'hp@example.test', lang: 'en', website: 'http://spam.example', turnstile_token: 'good-token' });
    assert(r.status === 200 && r.data.ok === true, 'honeypot returns generic ok');
    assert(mails.length === hpBefore, 'honeypot sends no mail');
    const adminHp = await admin('/admin/subscriber?email=hp%40example.test');
    assert(adminHp.status === 404, 'honeypot not stored');
    r = await postSubscribe({ email: 'cap1@example.test', lang: 'en', turnstile_token: '' });
    assert(r.status === 400 && r.data.error === 'captcha_failed', 'missing captcha rejected');
    r = await postSubscribe({ email: 'cap2@example.test', lang: 'en', turnstile_token: 'bad-token' });
    assert(r.status === 400 && r.data.error === 'captcha_failed', 'bad captcha rejected');
    assert(mailsTo('cap1@example.test').length === 0 && mailsTo('cap2@example.test').length === 0, 'captcha failures send no mail');
    ok('validation, honeypot and Turnstile');

    /* 3. English signup, confirmation, duplicate behaviour */
    r = await postSubscribe({ email: 'Alice@Example.Test', lang: 'en', turnstile_token: 'good-token' });
    assert(r.status === 200 && r.data.ok === true, 'signup accepted');
    assert(r.headers.get('Access-Control-Allow-Origin') === 'https://hearth-and-harvest.xyz', 'signup CORS header');
    assert(mailsTo('alice@example.test').length === 1, 'one confirmation sent');
    const aMail = mailsTo('alice@example.test')[0];
    assert(aMail.from === FROM, 'from header exact');
    assert(aMail.reply_to === REPLY_TO, 'reply-to exact');
    assert(aMail.subject === 'Confirm your Hearth & Harvest recipe emails', 'English confirmation subject');
    assert(aMail.html.includes('Confirm') && aMail.text.includes('/confirm?token='), 'confirmation has link');
    const aToken = confirmTokenFrom(aMail);
    let row = await admin('/admin/subscriber?email=alice%40example.test');
    assert(row.status === 200 && row.data.subscriber.status === 'pending' && row.data.subscriber.lang === 'en', 'pending saved with lang');

    // Duplicate while pending: same response, no extra mail inside cooldown.
    const pendingMailCount = mailsTo('alice@example.test').length;
    r = await postSubscribe({ email: 'alice@example.test', lang: 'en', turnstile_token: 'good-token' });
    assert(r.status === 200 && r.text === '{"ok":true}', 'duplicate pending same response');
    assert(mailsTo('alice@example.test').length === pendingMailCount, 'no extra mail in cooldown');

    // Confirm link.
    let confirmRes = await fetch(`${WORKER}/confirm?token=${encodeURIComponent(aToken)}`);
    let confirmHtml = await confirmRes.text();
    assert(confirmRes.status === 200 && /Subscription confirmed/.test(confirmHtml), 'confirm page');
    row = await admin('/admin/subscriber?email=alice%40example.test');
    assert(row.data.subscriber.status === 'confirmed', 'status confirmed');
    // Reuse of confirm link fails.
    confirmRes = await fetch(`${WORKER}/confirm?token=${encodeURIComponent(aToken)}`);
    confirmHtml = await confirmRes.text();
    assert(/invalid or has expired/i.test(confirmHtml), 'confirm link single use');
    // Duplicate confirmed: same response, no mail.
    const confirmedMailCount = mailsTo('alice@example.test').length;
    r = await postSubscribe({ email: 'alice@example.test', lang: 'es', turnstile_token: 'good-token' });
    assert(r.status === 200 && r.text === '{"ok":true}', 'duplicate confirmed same response');
    assert(mailsTo('alice@example.test').length === confirmedMailCount, 'confirmed duplicate gets no mail');
    row = await admin('/admin/subscriber?email=alice%40example.test');
    assert(row.data.subscriber.lang === 'en', 'language unchanged for existing subscriber');
    ok('English signup, confirmation and duplicate responses');

    /* 4. Spanish signup and confirmation */
    r = await postSubscribe({ email: 'bianca@example.test', lang: 'es', turnstile_token: 'good-token' });
    assert(r.status === 200, 'Spanish signup');
    const bMail = mailsTo('bianca@example.test')[0];
    assert(bMail && /Confirma tu suscripción/.test(bMail.subject), 'Spanish confirmation subject');
    assert(bMail.from === FROM && bMail.reply_to === REPLY_TO, 'Spanish mail headers');
    const bToken = confirmTokenFrom(bMail);
    confirmRes = await fetch(`${WORKER}/confirm?token=${encodeURIComponent(bToken)}`);
    confirmHtml = await confirmRes.text();
    assert(/Suscripción confirmada/.test(confirmHtml), 'Spanish confirm page');
    row = await admin('/admin/subscriber?email=bianca%40example.test');
    assert(row.data.subscriber.status === 'confirmed' && row.data.subscriber.lang === 'es', 'Spanish confirmed');
    // invalid token page
    confirmRes = await fetch(`${WORKER}/confirm?token=abcdefghijklmnopqrstuvwxyz123456`);
    confirmHtml = await confirmRes.text();
    assert(/invalid or has expired/i.test(confirmHtml), 'invalid confirm token rejected');
    ok('Spanish signup and confirmation');

    /* 5. expired confirmation link */
    r = await postSubscribe({ email: 'carlos@example.test', lang: 'es', turnstile_token: 'good-token' });
    const cMail = mailsTo('carlos@example.test')[0];
    const cToken = confirmTokenFrom(cMail);
    await new Promise((resolve) => setTimeout(resolve, 2400));
    confirmRes = await fetch(`${WORKER}/confirm?token=${encodeURIComponent(cToken)}`);
    confirmHtml = await confirmRes.text();
    assert(/caducado|expired/i.test(confirmHtml), 'expired link page');
    row = await admin('/admin/subscriber?email=carlos%40example.test');
    assert(row.data.subscriber.status === 'pending', 'expired link does not confirm');
    ok('expired confirmation link rejected');

    /* 6. announcement preview, test and send */
    let res = await fetch(`${WORKER}/admin/announce`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mode: 'preview', recipes: [] }),
    });
    assert(res.status === 401, 'admin auth required');
    res = await fetch(`${WORKER}/admin/subscriber?email=alice%40example.test`);
    assert(res.status === 401, 'admin subscriber auth required');

    const recipes1 = [{
      path: 'garlic-oil-pasta.html',
      title: 'Garlic & Oil Pasta',
      description: 'A classic Italian staple.',
      title_es: 'Pasta con ajo y aceite',
      description_es: 'Un clásico italiano.',
      path_es: 'garlic-oil-pasta.html',
    }];
    let prev = await admin('/admin/announce', { method: 'POST', body: JSON.stringify({ mode: 'preview', recipes: recipes1 }) });
    assert(prev.status === 200 && prev.data.ok, 'preview ok');
    assert(prev.data.recipients.total === 2 && prev.data.recipients.en === 1 && prev.data.recipients.es === 1, 'preview recipient counts');
    assert(prev.data.previews.en.subject.includes('New recipe: Garlic & Oil Pasta'), 'English preview subject');
    assert(prev.data.previews.es.subject.includes('Nueva receta: Pasta con ajo y aceite'), 'Spanish preview subject');
    assert(prev.data.previews.en.text.includes('https://hearth-and-harvest.xyz/garlic-oil-pasta.html'), 'English recipe link');
    assert(prev.data.previews.es.text.includes('https://hearth-and-harvest.xyz/es/garlic-oil-pasta.html'), 'Spanish recipe link');
    assert(!JSON.stringify(prev.data).includes('alice@example.test'), 'preview has no subscriber addresses');
    const mailsAfterPreview = mails.length;
    assert(mailsAfterPreview === mailsTo('alice@example.test').length + mailsTo('bianca@example.test').length + mailsTo('carlos@example.test').length, 'preview sends no mail');
    ok('announcement preview');

    // Test send defaults to info@ address.
    let t = await admin('/admin/announce', { method: 'POST', body: JSON.stringify({ mode: 'test', lang: 'both', recipes: recipes1 }) });
    assert(t.status === 200 && t.data.ok && t.data.sent === 2, 'test send both languages');
    const testMails = mailsTo('info@hearth-and-harvest.xyz');
    assert(testMails.length === 2, 'test mails go to info@ default');
    assert(testMails.every((m) => m.subject.startsWith('[TEST]') && m.from === FROM && m.reply_to === REPLY_TO), 'test mail headers');
    assert(testMails.some((m) => /New recipe/.test(m.subject)) && testMails.some((m) => /Nueva receta/.test(m.subject)), 'test both languages');
    row = await admin('/admin/subscriber?email=alice%40example.test');
    assert(row.data.subscriber.status === 'confirmed', 'test does not change subscribers');
    ok('test-send defaults to info@ and sends both languages');

    // Real send (mock), loop like the workflow.
    let send = await admin('/admin/announce', { method: 'POST', body: JSON.stringify({ mode: 'send', recipes: recipes1 }) });
    assert(send.status === 200 && send.data.sent === 2 && send.data.remaining === 0, 'send delivered to confirmed subscribers');
    const aAnn = mailsTo('alice@example.test').find((m) => /New recipe/.test(m.subject));
    const bAnn = mailsTo('bianca@example.test').find((m) => /Nueva receta/.test(m.subject));
    assert(aAnn && bAnn, 'EN and ES announcements delivered');
    assert(!mailsTo('carlos@example.test').some((m) => /recipe|receta/i.test(m.subject) && !/Confirma/.test(m.subject)), 'pending subscriber not announced');
    assert(aAnn.from === FROM && aAnn.reply_to === REPLY_TO, 'announcement from/reply-to');
    assert(aAnn.html.includes('https://hearth-and-harvest.xyz/garlic-oil-pasta.html'), 'announcement links recipe page');
    assert(aAnn.text.includes('Hearth & Harvest, 1728 n meridian greens dr, Dickinson, TX 77539'), 'postal footer included');
    assert(aAnn.headers['List-Unsubscribe'] && aAnn.headers['List-Unsubscribe-Post'] === 'List-Unsubscribe=One-Click', 'one-click headers EN');
    assert(aAnn.headers['List-Unsubscribe'].includes('/unsubscribe?token='), 'List-Unsubscribe URL');
    assert(bAnn.subject.includes('Nueva receta') && bAnn.html.includes('https://hearth-and-harvest.xyz/es/garlic-oil-pasta.html'), 'Spanish announcement links Spanish page');
    assert(bAnn.text.includes('Darte de baja:') && bAnn.headers['List-Unsubscribe-Post'] === 'List-Unsubscribe=One-Click', 'Spanish unsubscribe footer and headers');
    // Idempotent resend.
    const countAfterSend = mails.length;
    send = await admin('/admin/announce', { method: 'POST', body: JSON.stringify({ mode: 'send', recipes: recipes1 }) });
    assert(send.status === 200 && send.data.sent === 0 && send.data.remaining === 0, 'same announcement not sent twice');
    assert(mails.length === countAfterSend, 'no duplicate mail');
    ok('announcement send, language links, headers, postal footer and idempotency');

    /* 7. unsubscribe link and one-click POST */
    const aUnsub = unsubTokenFrom(aAnn);
    let unsubRes = await fetch(`${WORKER}/unsubscribe?token=${encodeURIComponent(aUnsub)}`);
    let unsubHtml = await unsubRes.text();
    assert(/You are unsubscribed/.test(unsubHtml), 'unsubscribe page');
    row = await admin('/admin/subscriber?email=alice%40example.test');
    assert(row.data.subscriber.status === 'unsubscribed', 'unsubscribed status');
    // Invalid token.
    unsubRes = await fetch(`${WORKER}/unsubscribe?token=1.bad`);
    unsubHtml = await unsubRes.text();
    assert(/invalid/i.test(unsubHtml), 'invalid unsubscribe token page');
    let badPost = await fetch(`${WORKER}/unsubscribe?token=1.bad`, { method: 'POST' });
    assert(badPost.status === 400, 'invalid one-click token rejected');

    // Second announcement goes only to the still-confirmed Spanish subscriber.
    const recipes2 = [{
      path: 'banana-bread.html', title: 'Banana Bread', description: 'Moist banana bread.',
      title_es: 'Pan de plátano', description_es: 'Pan de plátano húmedo.', path_es: 'banana-bread.html',
    }];
    const beforeSecond = mails.length;
    send = await admin('/admin/announce', { method: 'POST', body: JSON.stringify({ mode: 'send', recipes: recipes2 }) });
    assert(send.data.ok && send.data.sent === 1, 'second announcement only to confirmed');
    const secondB = mailsTo('bianca@example.test').find((m) => /Pan de plátano/.test(m.text));
    assert(secondB, 'Spanish second announcement received');
    assert(!mailsTo('alice@example.test').slice(-1)[0] || mailsTo('alice@example.test').length === 2, 'unsubscribed user not emailed again');
    assert(aAnn && mailsTo('alice@example.test').length === 2, 'Alice received only confirmation and first announcement');
    assert(mails.length === beforeSecond + 1, 'only one recipient in second send');
    // One-click POST from second announcement unsubscribes.
    const bUnsub = unsubTokenFrom(secondB);
    let post = await fetch(`${WORKER}/unsubscribe?token=${encodeURIComponent(bUnsub)}`, { method: 'POST' });
    let postData = await post.json();
    assert(post.status === 200 && postData.ok, 'one-click POST unsubscribe');
    row = await admin('/admin/subscriber?email=bianca%40example.test');
    assert(row.data.subscriber.status === 'unsubscribed', 'one-click sets unsubscribed');
    ok('unsubscribe link, one-click POST and skip unsubscribed');

    /* 8. resubscribe after unsubscribe works */
    r = await postSubscribe({ email: 'alice@example.test', lang: 'es', turnstile_token: 'good-token' });
    assert(r.status === 200, 'resubscribe accepted');
    const reMail = mailsTo('alice@example.test').slice(-1)[0];
    assert(/Confirma tu suscripción/.test(reMail.subject), 'resubscribe uses new language and sends confirmation');
    row = await admin('/admin/subscriber?email=alice%40example.test');
    assert(row.data.subscriber.status === 'pending' && row.data.subscriber.lang === 'es', 'resubscribe resets to pending');
    ok('resubscribe after unsubscribe');

    /* 9. bounce and complaint webhooks stop email */
    const dart = await postSubscribe({ email: 'dave@example.test', lang: 'en', turnstile_token: 'good-token' });
    assert(dart.status === 200, 'dave signup');
    await fetch(`${WORKER}/confirm?token=${encodeURIComponent(confirmTokenFrom(mailsTo('dave@example.test')[0]))}`);
    const eve = await postSubscribe({ email: 'eve@example.test', lang: 'en', turnstile_token: 'good-token' });
    assert(eve.status === 200, 'eve signup');
    await fetch(`${WORKER}/confirm?token=${encodeURIComponent(confirmTokenFrom(mailsTo('eve@example.test')[0]))}`);

    let wh = await webhook({ type: 'email.bounced', data: { to: ['dave@example.test'] } }, false);
    assert(wh.status === 401, 'invalid webhook signature rejected');
    wh = await webhook({ type: 'email.delivered', data: { to: ['dave@example.test'] } });
    assert(wh.status === 200 && wh.data.ignored === true, 'other events ignored');
    wh = await webhook({ type: 'email.bounced', data: { to: ['dave@example.test'] } });
    assert(wh.status === 200 && wh.data.updated === 1, 'bounce webhook accepted');
    row = await admin('/admin/subscriber?email=dave%40example.test');
    assert(row.data.subscriber.status === 'bounced', 'bounce sets bounced');
    wh = await webhook({ type: 'email.complained', data: { to: ['eve@example.test'] } });
    assert(wh.status === 200 && wh.data.updated === 1, 'complaint webhook accepted');
    row = await admin('/admin/subscriber?email=eve%40example.test');
    assert(row.data.subscriber.status === 'complained', 'complaint sets complained');

    // They are skipped by announcements and by new signups.
    const beforeBounceSend = mails.length;
    const recipes3 = [{ path: 'apple-crisp.html', title: 'Apple Crisp', description: 'Warm apple crisp.' }];
    send = await admin('/admin/announce', { method: 'POST', body: JSON.stringify({ mode: 'send', recipes: recipes3 }) });
    assert(send.data.ok && send.data.sent === 0, 'bounced/complained skipped');
    assert(mails.length === beforeBounceSend, 'no mail to bounced/complained');
    r = await postSubscribe({ email: 'dave@example.test', lang: 'en', turnstile_token: 'good-token' });
    assert(r.status === 200 && r.text === '{"ok":true}', 'bounced address gets generic response');
    assert(mailsTo('dave@example.test').length === 1, 'bounced address gets no new confirmation');
    ok('bounce and complaint webhooks stop future email');

    /* 10. rate limit */
    const rlIp = '203.0.113.77';
    let limited = false;
    for (let i = 0; i < 8; i++) {
      const rr = await postSubscribe({ email: `rl${i}@example.test`, lang: 'en', turnstile_token: 'bad-token' }, rlIp);
      if (rr.status === 429) { limited = true; break; }
    }
    assert(limited, 'rate limit returns 429');
    ok('rate limit');

    /* 11. export and delete a subscriber */
    let exp = await admin('/admin/subscriber?email=bianca%40example.test');
    assert(exp.status === 200 && exp.data.subscriber.email === 'bianca@example.test' && !('confirm_token_hash' in exp.data.subscriber), 'export record without token hash');
    let del = await admin('/admin/subscriber?email=bianca%40example.test', { method: 'DELETE' });
    assert(del.status === 200 && del.data.deleted === true, 'delete record');
    exp = await admin('/admin/subscriber?email=bianca%40example.test');
    assert(exp.status === 404, 'deleted record gone');
    ok('export and delete subscriber');

    /* 12. mock auth and no addresses/tokens in worker source logs */
    assert(mockAuthOk, 'Resend API key sent as bearer token');
    assert(!/console\.(log|error|warn|info)/.test(fs.readFileSync(path.join(WORKER_DIR, 'src/index.js'), 'utf8')), 'worker has no console logging');
    ok('secrets used as bearer and no application logging');

    console.log(`\nAll ${passed} integration test groups passed. No real email was sent.`);
  } finally {
    worker.kill();
    mock.close();
    // Stop the child tree too on Windows.
    if (process.platform === 'win32') {
      try { execSync(`taskkill /PID ${worker.pid} /T /F`, { stdio: 'ignore' }); } catch { /* already gone */ }
    }
  }
}

main().catch((err) => {
  console.error('\nFAILED: ' + err.message);
  process.exit(1);
});
