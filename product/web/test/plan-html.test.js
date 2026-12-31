const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'plan.html'), 'utf8');

test('plan HTML exposes both initially enabled generation entries', () => {
  for (const id of ['generate-week', 'generate-race']) {
    const match = html.match(new RegExp('<button id="' + id + '"[^>]*>'));
    assert.ok(match, id + ' button missing');
    assert.ok(!match[0].includes('disabled'));
  }
  assert.ok(html.includes('生成 7 天'));
  assert.ok(html.includes('生成比赛周期'));
  assert.ok(!html.includes('后续版本开放'));
});

test('plan HTML keeps upload consent and file accept contract', () => {
  assert.ok(html.includes('id="upload-consent"'));
  assert.ok(html.includes('accept="image/png,image/jpeg,image/webp,application/pdf"'));
});

test('plan styles keep mobile cards for both tables and 44px small tap targets', () => {
  const css = fs.readFileSync(path.join(__dirname, '..', 'styles.css'), 'utf8');
  assert.match(css, /\.btn--small\s*\{[^}]*min-height:\s*44px/s);
  const mobile = css.match(/@media \(max-width: 640px\)\s*\{([\s\S]*?)\n\}/);
  assert.ok(mobile, 'mobile media query missing');
  assert.ok(mobile[1].includes('.plan-week'));
  assert.ok(mobile[1].includes('data-label'));
});

test('plan HTML contains static plan adjust panel with clean cache versions', () => {
  for (const id of [
    'plan-adjust-panel', 'adjust-strategy-conservative', 'adjust-strategy-catch_up',
    'adjust-preview-btn', 'adjust-apply-btn', 'adjust-close-btn', 'adjust-status',
    'plan-adjust-preview',
  ]) {
    assert.ok(html.includes('id="' + id + '"'), id + ' missing');
  }
  assert.match(html, /id="plan-adjust-panel"[^>]*hidden/);
  const versions = Array.from(html.matchAll(/\?v=([^"']+)/g)).map((m) => m[1]);
  assert.ok(versions.length > 0);
  assert.ok(versions.every((v) => v === versions[0]), 'all asset cache versions must match');
});
