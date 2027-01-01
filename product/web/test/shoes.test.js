const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const Shoes = require('../shoes.js');

const shoesSource = fs.readFileSync(path.join(__dirname, '..', 'shoes.js'), 'utf8').replace(
  '  return {\n    boot: boot,',
  '  root.__shoesTest = { state: state, searchModel: searchModel, bindEvents: bindEvents };\n  return {\n    boot: boot,'
);

function fakeNode() {
  return {
    innerHTML: '',
    textContent: '',
    className: '',
    value: '',
    listeners: {},
    addEventListener(type, handler) {
      this.listeners[type] = handler;
    },
  };
}

function loadShoes(apiOverrides) {
  const nodes = {};
  ['shoe-name', 'shoe-brand', 'shoe-generation', 'shoe-variant', 'status', 'shoe-match-result']
    .forEach((id) => { nodes[id] = fakeNode(); });
  const document = {
    readyState: 'complete',
    addEventListener() {},
    getElementById(id) {
      if (!nodes[id]) nodes[id] = fakeNode();
      return nodes[id];
    },
  };
  const api = Object.assign({
    async matchShoeModel() { throw new Error('unexpected matchShoeModel'); },
  }, apiOverrides);
  const context = {
    document,
    console,
    module: { exports: {} },
    BoxGridAPI: api,
    BoxGridView: {
      renderShoeMatch(result) {
        return '<section>' + result.status + ':' + (result.query || '') + '</section>';
      },
    },
    BoxGridMatrix: {},
    BoxGridShoeAdapter: {},
    BoxGridSettings: {},
  };
  vm.runInNewContext(shoesSource, context);
  return { controller: context.__shoesTest, nodes, api: context.module.exports };
}

const ROLES = ['RACE', 'RECOVERY', 'SPEED', 'LONG', 'DAILY'];

function matchesSelector(node, selector) {
  const pairs = Array.from(selector.matchAll(/\[([a-z-]+)="([^"]*)"\]/g));
  return pairs.every((pair) => node.getAttribute(pair[1]) === pair[2]);
}

function queryDescendants(node, selector) {
  let found = [];
  node.children.forEach((child) => {
    if (matchesSelector(child, selector)) found.push(child);
    found = found.concat(queryDescendants(child, selector));
  });
  return found;
}

function createNode(spec) {
  spec = spec || {};
  const attrs = { id: spec.id || '', role: spec.role || null, 'aria-selected': spec.ariaSelected || null };
  const node = {
    id: spec.id || '',
    attrs: attrs,
    hidden: !!spec.hidden,
    children: [],
    parentNode: null,
    focusCalls: [],
  };
  node.getAttribute = (name) => (Object.prototype.hasOwnProperty.call(attrs, name) ? attrs[name] : null);
  node.focus = (options) => { node.focusCalls.push(options || null); };
  node.contains = (candidate) => candidate === node || node.children.some((child) => child.contains(candidate));
  node.closest = (selector) => {
    const role = /^\[role="(.+)"\]$/.exec(selector);
    if (!role) return null;
    let current = node;
    while (current) {
      if (current.getAttribute('role') === role[1]) return current;
      current = current.parentNode;
    }
    return null;
  };
  node.querySelector = (selector) => queryDescendants(node, selector)[0] || null;
  (spec.children || []).forEach((child) => {
    child.parentNode = node;
    node.children.push(child);
  });
  return node;
}

function buildMatrixTree(selectedRole, excludedRole) {
  const roleKeys = ROLES.filter((key) => key !== excludedRole);
  const tabs = roleKeys.map((key) => createNode({
    id: 'matrix-tab-' + key,
    role: 'tab',
    ariaSelected: key === selectedRole ? 'true' : 'false',
  }));
  const panels = roleKeys.map((key) => createNode({
    id: 'matrix-panel-' + key,
    role: 'tabpanel',
    hidden: key !== selectedRole,
    children: key === selectedRole ? [createNode({ id: 'panel-link-' + key })] : [],
  }));
  return createNode({
    id: 'matrix',
    children: [createNode({ id: 'matrix-tabs', role: 'tablist', children: tabs })].concat(panels),
  });
}

test('captures a focused tab and restores focus to the new tab after re-render', () => {
  const before = buildMatrixTree('LONG');
  const focus = Shoes.captureMatrixFocus(before, before.querySelector('[id="matrix-tab-LONG"]'));
  assert.deepStrictEqual(focus, { type: 'tab', id: 'matrix-tab-LONG' });

  const after = buildMatrixTree('LONG');
  assert.strictEqual(Shoes.restoreMatrixFocus(after, focus), true);
  const newTab = after.querySelector('[id="matrix-tab-LONG"]');
  assert.strictEqual(newTab.focusCalls.length, 1);
  assert.deepStrictEqual(newTab.focusCalls[0], { preventScroll: true });
  assert.strictEqual(after.querySelector('[id="matrix-tab-RACE"]').focusCalls.length, 0);
});

test('captures focus inside a panel and restores focus to the visible new panel', () => {
  const before = buildMatrixTree('LONG');
  const focus = Shoes.captureMatrixFocus(before, before.querySelector('[id="panel-link-LONG"]'));
  assert.deepStrictEqual(focus, { type: 'panel', id: 'matrix-panel-LONG' });

  const after = buildMatrixTree('LONG');
  assert.strictEqual(Shoes.restoreMatrixFocus(after, focus), true);
  const newPanel = after.querySelector('[id="matrix-panel-LONG"]');
  assert.strictEqual(newPanel.focusCalls.length, 1);
  assert.deepStrictEqual(newPanel.focusCalls[0], { preventScroll: true });
});

test('stale search response cannot replace the newer result', async () => {
  const pending = {};
  const { controller, nodes } = loadShoes({
    matchShoeModel(query) {
      return new Promise((resolve, reject) => { pending[query.name] = { resolve, reject }; });
    },
  });
  nodes['shoe-name'].value = 'A';
  const first = controller.searchModel();
  nodes['shoe-name'].value = 'B';
  const second = controller.searchModel();

  pending.B.resolve({ status: 'not_found', query: 'B', model: null, candidates: [] });
  await second;
  pending.A.resolve({ status: 'matched', query: 'A', model: { spec: { name: 'A 鞋' } }, candidates: [] });
  await first;

  assert.equal(controller.state.matchResult.query, 'B');
  assert.ok(nodes['shoe-match-result'].innerHTML.includes(':B'));
  assert.ok(!nodes['shoe-match-result'].innerHTML.includes(':A'));
  assert.equal(nodes['status'].textContent, '未找到精确型号，请检查代际或版本。');
});

test('stale search error cannot overwrite the newer status', async () => {
  const pending = {};
  const { controller, nodes } = loadShoes({
    matchShoeModel(query) {
      return new Promise((resolve, reject) => { pending[query.name] = { resolve, reject }; });
    },
  });
  nodes['shoe-name'].value = 'slow';
  const first = controller.searchModel();
  nodes['shoe-name'].value = 'fast';
  const second = controller.searchModel();

  pending.fast.resolve({ status: 'not_found', query: 'fast', model: null, candidates: [] });
  await second;
  const settledStatus = nodes['status'].textContent;
  pending.slow.reject(new Error('slow failed'));
  await first;

  assert.equal(controller.state.matchResult.query, 'fast');
  assert.equal(nodes['status'].textContent, settledStatus);
});

test('does not steal focus when it was outside the matrix container', () => {
  const matrix = buildMatrixTree('LONG');
  const syncButton = createNode({ id: 'sync' });
  assert.strictEqual(Shoes.captureMatrixFocus(matrix, syncButton), null);
  assert.strictEqual(Shoes.captureMatrixFocus(matrix, matrix), null);
  assert.strictEqual(Shoes.restoreMatrixFocus(matrix, null), false);
  ROLES.forEach((key) => {
    assert.strictEqual(matrix.querySelector('[id="matrix-tab-' + key + '"]').focusCalls.length, 0);
    assert.strictEqual(matrix.querySelector('[id="matrix-panel-' + key + '"]').focusCalls.length, 0);
  });
});

test('falls back to the selected tab when the focused tab is gone after re-render', () => {
  const before = buildMatrixTree('LONG');
  const focus = Shoes.captureMatrixFocus(before, before.querySelector('[id="matrix-tab-LONG"]'));

  const after = buildMatrixTree('DAILY', 'LONG');
  assert.ok(!after.querySelector('[id="matrix-tab-LONG"]'), 'LONG tab must be absent after re-render');
  assert.strictEqual(Shoes.restoreMatrixFocus(after, focus), true);
  const selected = after.querySelector('[role="tab"][aria-selected="true"]');
  assert.strictEqual(selected.id, 'matrix-tab-DAILY');
  assert.strictEqual(selected.focusCalls.length, 1);
  assert.deepStrictEqual(selected.focusCalls[0], { preventScroll: true });
});

test('falls back to the selected tab when the focused panel is now hidden', () => {
  const before = buildMatrixTree('LONG');
  const focus = Shoes.captureMatrixFocus(before, before.querySelector('[id="matrix-panel-LONG"]'));

  const after = buildMatrixTree('DAILY');
  const hiddenPanel = after.querySelector('[id="matrix-panel-LONG"]');
  assert.strictEqual(hiddenPanel.hidden, true, 'LONG panel must exist but be hidden');
  assert.strictEqual(Shoes.restoreMatrixFocus(after, focus), true);
  const selected = after.querySelector('[role="tab"][aria-selected="true"]');
  assert.strictEqual(selected.focusCalls.length, 1);
  assert.strictEqual(hiddenPanel.focusCalls.length, 0);
});

test('matchQuery trims inputs and drops empty optional fields', () => {
  const query = Shoes.matchQuery({
    brand: ' Qiaodan ', name: '飞影 PB ', generation: ' 4.0 ', variant: '',
  });
  assert.deepStrictEqual(query, { brand: 'Qiaodan', name: '飞影 PB', generation: '4.0' });
});

test('selectedCandidateId only accepts ids that are actual candidates', () => {
  const result = {
    status: 'ambiguous',
    candidates: [{ id: 'anta.c202v6' }, { id: 'anta.c202v6pro' }],
  };
  assert.equal(Shoes.selectedCandidateId(result, 'anta.c202v6pro'), 'anta.c202v6pro');
  assert.equal(Shoes.selectedCandidateId(result, 'not.real'), null);
  assert.equal(Shoes.selectedCandidateId(result, ''), null);
});

test('shoeEditFields sends only changed fields', () => {
  const current = { nickname: '旧昵称', life_km: 800 };
  assert.deepStrictEqual(Shoes.shoeEditFields(current, { nickname: '新昵称', life_km: 800 }), { nickname: '新昵称' });
  assert.deepStrictEqual(Shoes.shoeEditFields(current, { nickname: '旧昵称', life_km: 900 }), { life_km: 900 });
  assert.deepStrictEqual(Shoes.shoeEditFields(current, { nickname: '旧昵称', life_km: 800 }), {});
});

test('shoeEditFields ignores blank nickname and invalid life', () => {
  const current = { nickname: '旧昵称', life_km: 800 };
  assert.deepStrictEqual(Shoes.shoeEditFields(current, { nickname: '  ', life_km: 800 }), {});
  assert.deepStrictEqual(Shoes.shoeEditFields(current, { nickname: '旧昵称', life_km: 0 }), {});
});

function clickShoeSave(dataset, lifeValue, nicknameValue, lifeValidity) {
  const patchCalls = [];
  const loaded = loadShoes({
    patchShoe(shoeId, fields) {
      patchCalls.push(JSON.parse(JSON.stringify({ shoeId: shoeId, fields: fields })));
      return new Promise(() => {});
    },
  });
  loaded.controller.bindEvents();
  const lifeInput = { value: lifeValue, validity: lifeValidity || { badInput: false } };
  const nicknameInput = { value: nicknameValue };
  const item = {
    dataset: dataset,
    querySelector(selector) {
      if (selector === '.js-life') return lifeInput;
      if (selector === '.js-nickname') return nicknameInput;
      return null;
    },
  };
  loaded.nodes.shoes.listeners.click({
    target: {
      closest(selector) {
        if (selector === '[data-shoe]') return item;
        if (selector === '.js-save-shoe') return {};
        return null;
      },
    },
  });
  return { patchCalls: patchCalls, nodes: loaded.nodes };
}

test('saving a nickname on an unknown-life shoe does not send life_km', () => {
  const result = clickShoeSave(
    { shoe: 'shoe_unknown_life', nickname: '旧昵称', life: '', status: 'active' },
    '',
    '新昵称'
  );
  assert.deepStrictEqual(result.patchCalls, [
    { shoeId: 'shoe_unknown_life', fields: { nickname: '新昵称' } },
  ]);
  assert.equal(result.nodes.status.className, 'status');
});

test('clearing a known life is rejected and does not patch', () => {
  const result = clickShoeSave(
    { shoe: 'shoe_known_life', nickname: '旧昵称', life: '800', status: 'active' },
    '',
    '新昵称'
  );
  assert.deepStrictEqual(result.patchCalls, []);
  assert.equal(result.nodes.status.textContent, '寿命要填一个正数。');
  assert.equal(result.nodes.status.className, 'status status--error');
});

test('invalid life inputs are rejected and do not patch', () => {
  const cases = [
    ['known zero', '800', '0'],
    ['known negative', '800', '-10'],
    ['unknown zero', '', '0'],
    ['unknown negative', '', '-10'],
    ['non numeric', '800', 'abc'],
    ['NaN', '800', 'NaN'],
    ['Infinity', '800', 'Infinity'],
  ];
  cases.forEach(([label, currentLife, inputValue]) => {
    const result = clickShoeSave(
      { shoe: 'shoe_invalid', nickname: '旧昵称', life: currentLife, status: 'active' },
      inputValue,
      '新昵称'
    );
    assert.deepStrictEqual(result.patchCalls, [], label);
    assert.equal(result.nodes.status.textContent, '寿命要填一个正数。', label);
    assert.equal(result.nodes.status.className, 'status status--error', label);
  });
});

test('incomplete number entry with badInput is rejected and does not patch', () => {
  const result = clickShoeSave(
    { shoe: 'shoe_bad_input', nickname: '旧昵称', life: '', status: 'active' },
    '',
    '新昵称',
    { badInput: true }
  );
  assert.deepStrictEqual(result.patchCalls, []);
  assert.equal(result.nodes.status.textContent, '寿命要填一个正数。');
  assert.equal(result.nodes.status.className, 'status status--error');
});

test('valid life and nickname edits keep the existing patch payloads', () => {
  const cases = [
    [
      'life only',
      { shoe: 'shoe_a', nickname: '旧昵称', life: '800', status: 'active' },
      '900',
      '旧昵称',
      { life_km: 900 },
    ],
    [
      'nickname only',
      { shoe: 'shoe_b', nickname: '旧昵称', life: '800', status: 'active' },
      '800',
      '新昵称',
      { nickname: '新昵称' },
    ],
    [
      'unknown life plus nickname',
      { shoe: 'shoe_c', nickname: '旧昵称', life: '', status: 'active' },
      '700',
      '新昵称',
      { nickname: '新昵称', life_km: 700 },
    ],
    [
      'unknown life plus positive life',
      { shoe: 'shoe_d', nickname: '旧昵称', life: '', status: 'active' },
      '650',
      '旧昵称',
      { life_km: 650 },
    ],
  ];
  cases.forEach(([label, dataset, inputValue, nickname, expected]) => {
    const result = clickShoeSave(dataset, inputValue, nickname);
    assert.deepStrictEqual(result.patchCalls, [
      { shoeId: dataset.shoe, fields: expected },
    ], label);
  });
});

test('unknown life with unchanged fields reports no changes instead of rejecting', () => {
  const result = clickShoeSave(
    { shoe: 'shoe_same', nickname: '旧昵称', life: '', status: 'active' },
    '',
    '旧昵称'
  );
  assert.deepStrictEqual(result.patchCalls, []);
  assert.equal(result.nodes.status.textContent, '没有修改。');
});
