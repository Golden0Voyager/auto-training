(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.BoxGridNav = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const ITEMS = [
    { href: '/today', label: '今天' },
    { href: '/plan', label: '计划' },
    { href: '/shoes', label: '鞋柜' },
    { href: '/profile', label: '我的' },
  ];

  function currentPath() {
    return typeof window !== 'undefined' && window.location
      ? window.location.pathname
      : '';
  }

  function isActive(itemHref, path) {
    if (!path) return false;
    return path === itemHref || path.indexOf(itemHref + '/') === 0;
  }

  function render(active) {
    const path = active || currentPath();
    const links = ITEMS.map(function (item) {
      const activeClass = isActive(item.href, path) ? ' is-active' : '';
      const current = activeClass ? ' aria-current="page"' : '';
      return '<a class="bottom-nav__link' + activeClass + '" href="' + item.href + '"' + current + '>' +
        item.label + '</a>';
    }).join('');
    return '<nav class="bottom-nav" aria-label="主导航">' + links + '</nav>';
  }

  function mount(active, target) {
    if (typeof document === 'undefined') return null;
    const host = target
      ? (typeof target === 'string' ? document.querySelector(target) : target)
      : (document.querySelector('[data-bottom-nav]') || document.getElementById('bottom-nav'));
    const html = render(active);
    if (host) {
      host.innerHTML = html;
      return host;
    }
    const wrapper = document.createElement('div');
    wrapper.innerHTML = html;
    const nav = wrapper.firstChild;
    document.body.appendChild(nav);
    return nav;
  }

  return {
    items: ITEMS,
    render: render,
    mount: mount,
  };
});
