const test = require('node:test');
const assert = require('node:assert');
const Nav = require('../nav.js');

test('bottom nav renders four destinations with icons and active state', () => {
  const html = Nav.render('/shoes');
  assert.equal((html.match(/class="bottom-nav__link/g) || []).length, 4);
  assert.equal((html.match(/<svg/g) || []).length, 4);
  assert.ok(html.includes('aria-current="page"'));
  ['今天', '计划', '鞋柜', '我的'].forEach((label) => assert.ok(html.includes(label)));
});
