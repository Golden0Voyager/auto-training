const test = require('node:test');
const assert = require('node:assert');
const S = require('../settings.js');

test('settings render profile and danger actions', () => {
  const html = S.renderSettings({ name: 'DemoRunner', cadence: 176 });
  assert.ok(html.includes('DemoRunner'));
  assert.ok(html.includes('导出我的数据'));
  assert.ok(html.includes('删除账号'));
  assert.ok(html.includes('Garmin token'));
  assert.ok(!html.includes('undefined'));
});

test('settings escape html and show missing paces', () => {
  const html = S.renderSettings({ name: '<script>x</script>', paces: {} });
  assert.ok(!html.includes('<script>x</script>'));
  assert.ok(html.includes('未设置'));
});

test('settings include Garmin account region selector', () => {
  const html = S.renderSettings({});
  assert.ok(html.includes('Garmin 账号区域'));
  assert.ok(html.includes('id="settings-garmin-region"'));
  assert.ok(html.includes('value="cn"'));
  assert.ok(html.includes('value="global"'));
});
