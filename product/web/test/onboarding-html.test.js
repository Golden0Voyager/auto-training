const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

test('onboarding has a Garmin account region selector', () => {
  const html = fs.readFileSync(path.join(__dirname, '..', 'onboarding.html'), 'utf8');
  assert.ok(html.includes('id="garmin-region"'));
  assert.ok(html.includes('value="cn"'));
  assert.ok(html.includes('value="global"'));
  assert.ok(html.includes('garmin.cn'));
  assert.ok(html.includes('garmin.com'));
});

test('onboarding has a training method selector with balanced and Hansons options', () => {
  const html = fs.readFileSync(path.join(__dirname, '..', 'onboarding.html'), 'utf8');
  assert.ok(html.includes('id="training-method"'));
  assert.ok(html.includes('value="balanced"'));
  assert.ok(html.includes('value="hansons"'));
  assert.ok(html.includes('汉森训练法'));
});
