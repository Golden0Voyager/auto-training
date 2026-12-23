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
