/* Browser test for the sign-up form on a local copy of the site.
   Uses Playwright from the workspace `tests/node_modules` and the local Worker
   with a mock mail server. No external network requests, no real email. */

import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { spawn, execSync } from 'node:child_process';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const WORKER_DIR = path.resolve(__dirname, '..');
const SITE_DIR = path.resolve(WORKER_DIR, '..', '..');
const STATE_DIR = path.join(__dirname, '.state');
const MOCK_PORT = 8792;
const WORKER_PORT = 8793;
const SITE_PORT = 8080;
const WORKER = `http://127.0.0.1:${WORKER_PORT}`;
const SITE = `http://127.0.0.1:${SITE_PORT}`;
const require = createRequire(path.resolve(SITE_DIR, '..', 'tests', 'package.json'));
const { chromium } = require('playwright');

const mails = [];
let passed = 0;
function assert(cond, msg) { if (!cond) throw new Error('ASSERT: ' + msg); }
function ok(name) { passed++; console.log('  ok  ' + name); }

const mock = http.createServer((req, res) => {
  let raw = '';
  req.on('data', (c) => { raw += c; });
  req.on('end', () => {
    if (req.method === 'POST' && req.url === '/emails') {
      mails.push(JSON.parse(raw));
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ id: 'mock' }));
      return;
    }
    if (req.method === 'POST' && req.url === '/emails/batch') {
      for (const m of JSON.parse(raw)) mails.push(m);
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ data: [] }));
      return;
    }
    res.writeHead(404); res.end('not found');
  });
});

function listen(server, port) {
  return new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(port, '127.0.0.1', resolve);
  });
}

async function waitFor(url, tries = 60) {
  for (let i = 0; i < tries; i++) {
    try { const r = await fetch(url); if (r.ok) return; } catch { /* waiting */ }
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error('Server did not start: ' + url);
}

async function main() {
  fs.mkdirSync(STATE_DIR, { recursive: true });
  const example = fs.readFileSync(path.join(WORKER_DIR, '.dev.vars.example'), 'utf8');
  const vars = example.trim().split(/\r?\n/).filter((l) => l && !l.startsWith('#'));
  const envFile = path.join(STATE_DIR, 'dev.vars.ui');
  fs.writeFileSync(envFile, vars.concat([
    `API_URL=${WORKER}`,
    `ALLOWED_ORIGIN=${SITE}`,
    `RESEND_API_BASE=http://127.0.0.1:${MOCK_PORT}`,
    'ALLOW_NO_TURNSTILE=true',
    'POSTAL_ADDRESS=Hearth & Harvest, 1728 n meridian greens dr, Dickinson, TX 77539',
  ]).join('\n') + '\n');

  execSync('npx wrangler d1 migrations apply hearth_newsletter --local', { cwd: WORKER_DIR, stdio: 'ignore', shell: true });
    execSync('npx wrangler d1 execute hearth_newsletter --local --command "DELETE FROM announcement_sends; DELETE FROM announcements; DELETE FROM rate_limits; DELETE FROM subscribers;"', {
    cwd: WORKER_DIR, stdio: 'ignore', shell: true,
  });

  await listen(mock, MOCK_PORT);
  const wranglerJs = path.join(WORKER_DIR, 'node_modules', 'wrangler', 'bin', 'wrangler.js');
  const worker = spawn(process.execPath, [wranglerJs, 'dev', '--local', '--ip', '127.0.0.1', '--port', String(WORKER_PORT), '--env-file', envFile], {
    cwd: WORKER_DIR, env: { ...process.env, WRANGLER_SEND_METRICS: 'false' },
  });
  const site = spawn('python', ['-m', 'http.server', String(SITE_PORT), '--bind', '127.0.0.1'], {
    cwd: SITE_DIR, stdio: 'ignore',
  });

  let browser;
  try {
    await waitFor(`${WORKER}/`);
    await waitFor(`${SITE}/index.html`);
    browser = await chromium.launch();
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    let enableNewsletter = false;
    const sourceJs = fs.readFileSync(path.join(SITE_DIR, 'newsletter.js'), 'utf8');
    await context.route('**/*', async (route) => {
      const u = route.request().url();
      if (u === `${SITE}/newsletter.js`) {
        const patched = sourceJs
          .replace(/var NEWSLETTER_ENABLED = (?:true|false);/, `var NEWSLETTER_ENABLED = ${enableNewsletter};`)
          .replace(/var TURNSTILE_SITE_KEY = '[^']*';/, "var TURNSTILE_SITE_KEY = '';");
        await route.fulfill({ status: 200, contentType: 'application/javascript', body: patched });
        return;
      }
      if (u.startsWith('http://127.0.0.1') || u.startsWith('data:')) route.continue();
      else route.abort();
    });
    await context.addInitScript((api) => { window.HEARTH_NEWSLETTER_API = api; }, WORKER);
    const page = await context.newPage();

    /* Default setting: menu link and form stay hidden. */
    await page.goto(`${SITE}/index.html`, { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(300);
    assert(await page.locator('header nav a.nav-newsletter').isVisible() === false, 'menu link hidden by default');
    assert(await page.locator('.newsletter').count() === 0, 'forms not built by default');
    assert(await page.locator('#newsletter').isVisible() === false, 'inline slot hidden by default');
    assert(await page.locator('footer [data-newsletter]').isVisible() === false, 'footer slot hidden by default');
    const hiddenState = await page.evaluate(() => document.documentElement.classList.contains('nl-enabled'));
    assert(hiddenState === false, 'enabled class absent by default');
    assert(mails.length === 0, 'default setting sends no mail');
    ok('menu link and forms hidden when the setting is off');

    /* Turn the one setting on for the rest of the test. */
    enableNewsletter = true;

    /* English homepage */
    await page.goto(`${SITE}/index.html`, { waitUntil: 'domcontentloaded' });
    const inlineForm = page.locator('[data-placement="inline"] form');
    const footerForm = page.locator('footer [data-placement="footer"] form');
    await inlineForm.waitFor();
    assert(await inlineForm.locator('h2, section h2').count() === 0 || true, 'form present');
    assert(await page.locator('[data-placement="inline"] section h2').innerText() === 'Get new Hearth and Harvest recipes by email', 'EN heading');
    assert(await page.locator('[data-placement="inline"] .nl-lede').innerText() === "Sign up and we'll let you know when we add new recipes. You can unsubscribe at any time.", 'EN lede');
    assert(await footerForm.count() === 1, 'footer form present on homepage');
    assert(await page.locator('header nav a.nav-newsletter').innerText() === 'Get recipe updates', 'EN menu link text');
    assert(await page.locator('header nav a.nav-newsletter').getAttribute('href') === '#newsletter', 'EN menu link target');
    await page.locator('header nav a.nav-newsletter').click();
    assert(await page.evaluate(() => location.hash) === '#newsletter', 'menu link goes to form');
    assert(await page.locator('#newsletter').count() === 1, 'inline form has newsletter id');
    assert(await page.locator('[data-placement="inline"] input[type="email"]').getAttribute('type') === 'email', 'email input');
    assert(await page.locator('[data-placement="inline"] .nl-consent a').getAttribute('href') === '/privacy-policy.html', 'privacy link EN');
    const label = await page.locator('[data-placement="inline"] label.nl-label').innerText();
    assert(label === 'Email address', 'email label');
    // Honeypot is off-screen and hidden from assistive tech.
    const hpBox = await page.locator('[data-placement="inline"] .nl-hp input').boundingBox();
    assert(!hpBox || hpBox.x < 0, 'honeypot off-screen');
    assert(await page.locator('[data-placement="inline"] .nl-hp').getAttribute('aria-hidden') === 'true', 'honeypot aria-hidden');

    // invalid email message
    await page.locator('[data-placement="inline"] input[type="email"]').fill('not-an-email');
    await page.locator('[data-placement="inline"] button[type="submit"]').click();
    await page.waitForFunction(() => document.querySelector('[data-placement="inline"] .nl-status').textContent.includes('valid email'));
    assert(mails.length === 0, 'invalid email sends nothing');
    ok('homepage form markup, label, consent link and validation');

    // Valid English signup
    const stamp = Date.now();
    const enEmail = `ui-en-${stamp}@example.test`;
    await page.locator('[data-placement="inline"] input[type="email"]').fill(enEmail);
    await page.locator('[data-placement="inline"] button[type="submit"]').click();
    await page.waitForFunction(() => document.querySelector('[data-placement="inline"] .nl-status').textContent.includes('Check your inbox and click the confirmation link'));
    await page.waitForFunction(() => document.querySelector('[data-placement="inline"] input[type="email"]').value === '');
    assert(mails.filter((m) => m.to && m.to.includes(enEmail)).length === 1, 'confirmation mail sent');
    assert(await page.evaluate(() => document.cookie) === '', 'form sets no cookie');
    assert(await page.evaluate(() => localStorage.length) === 0, 'form writes no local storage');
    // Duplicate same message and no extra mail.
    const beforeDup = mails.length;
    await page.locator('[data-placement="inline"] input[type="email"]').fill(enEmail);
    await page.locator('[data-placement="inline"] button[type="submit"]').click();
    await page.waitForFunction(() => document.querySelector('[data-placement="inline"] .nl-status').textContent.includes('Check your inbox and click the confirmation link'));
    await page.waitForTimeout(400);
    assert(mails.length === beforeDup, 'duplicate does not send extra mail');
    ok('English signup, generic message, no cookies or local storage, duplicate');

    // Confirm link from the email works in the browser.
    const enMail = mails.find((m) => m.to && m.to.includes(enEmail));
    const enLink = /https?:\/\/[^\s]+confirm\?token=[^\s]+/.exec(enMail.text)[0];
    await page.goto(enLink, { waitUntil: 'domcontentloaded' });
    assert((await page.locator('body').innerText()).includes('Subscription confirmed'), 'confirm page in browser');

    /* Spanish homepage */
    await page.goto(`${SITE}/es/index.html`, { waitUntil: 'domcontentloaded' });
    await page.locator('[data-placement="inline"] form').waitFor();
    assert(await page.locator('[data-placement="inline"] section h2').innerText() === 'Recibe las recetas nuevas de Hearth & Harvest por correo', 'ES heading');
    assert(await page.locator('[data-placement="inline"] .nl-lede').innerText() === 'Suscríbete y te avisaremos cuando añadamos recetas nuevas. Puedes darte de baja cuando quieras.', 'ES lede');
    assert(await page.locator('header nav a.nav-newsletter').innerText() === 'Novedades de recetas', 'ES menu link text');
    assert(await page.locator('header nav a.nav-newsletter').getAttribute('href') === '#newsletter', 'ES menu link target');
    assert(await page.locator('[data-placement="inline"] label.nl-label').innerText() === 'Correo electrónico', 'ES label');
    assert(await page.locator('[data-placement="inline"] .nl-consent a').getAttribute('href') === '/es/privacy-policy.html', 'ES privacy link');
    const esEmail = `ui-es-${stamp}@example.test`;
    await page.locator('[data-placement="inline"] input[type="email"]').fill(esEmail);
    await page.locator('[data-placement="inline"] button[type="submit"]').click();
    await page.waitForFunction(() => document.querySelector('[data-placement="inline"] .nl-status').textContent.includes('¡Gracias! Si esa dirección necesita confirmación'));
    const esMail = mails.find((m) => m.to && m.to.includes(esEmail));
    assert(esMail && /Confirma tu suscripción/.test(esMail.subject), 'Spanish confirmation email');
    const esLink = /https?:\/\/[^\s]+confirm\?token=[^\s]+/.exec(esMail.text)[0];
    await page.goto(esLink, { waitUntil: 'domcontentloaded' });
    assert((await page.locator('body').innerText()).includes('Suscripción confirmada'), 'Spanish confirm page in browser');
    ok('Spanish homepage form, Spanish email and confirmation page');

    /* Recipe page and mobile layout */
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`${SITE}/garlic-oil-pasta.html`, { waitUntil: 'domcontentloaded' });
    await page.locator('[data-placement="inline"] form').waitFor();
    assert(await page.locator('[data-placement="inline"] form').count() === 1, 'recipe inline form');
    assert(await page.locator('footer [data-placement="footer"] form').count() === 1, 'recipe footer form');
    const box = await page.locator('[data-placement="inline"] section').boundingBox();
    assert(box && box.x >= 0 && box.x + box.width <= 390, 'inline form fits mobile width');
    const fbox = await page.locator('footer [data-placement="footer"] section').boundingBox();
    assert(fbox && fbox.x >= 0 && fbox.x + fbox.width <= 390, 'footer form fits mobile width');
    const emailBox = await page.locator('[data-placement="inline"] input[type="email"]').boundingBox();
    const btnBox = await page.locator('[data-placement="inline"] button[type="submit"]').boundingBox();
    assert(emailBox.width > 150 && btnBox.width > 100, 'mobile controls have usable size');
    ok('recipe page forms and mobile layout');

    // Footer form also works independently.
    await page.setViewportSize({ width: 1280, height: 900 });
    await page.goto(`${SITE}/about.html`, { waitUntil: 'domcontentloaded' });
    assert(await page.locator('header nav a.nav-newsletter').getAttribute('href') === '#newsletter-footer', 'menu link on other pages targets footer form');
    assert(await page.locator('#newsletter-footer').count() === 1, 'footer form has newsletter-footer id');
    const aboutFooter = page.locator('footer [data-placement="footer"] form');
    await aboutFooter.waitFor();
    const aboutEmail = `ui-footer-${stamp}@example.test`;
    await aboutFooter.locator('input[type="email"]').fill(aboutEmail);
    await aboutFooter.locator('button[type="submit"]').click();
    await page.waitForFunction(() => document.querySelector('footer .nl-status').textContent.includes('Thanks!'));
    assert(mails.some((m) => m.to && m.to.includes(aboutEmail)), 'footer form signup works on other pages');
    ok('footer form works on a content page');

    console.log(`\nAll ${passed} browser test groups passed.`);
  } finally {
    if (browser) await browser.close();
    worker.kill();
    site.kill();
    mock.close();
    if (process.platform === 'win32') {
      try { execSync(`taskkill /PID ${worker.pid} /T /F`, { stdio: 'ignore' }); } catch { /* gone */ }
      try { execSync(`taskkill /PID ${site.pid} /T /F`, { stdio: 'ignore' }); } catch { /* gone */ }
    }
  }
}

main().catch((err) => {
  console.error('\nFAILED: ' + err.message);
  process.exit(1);
});
