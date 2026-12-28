(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.BoxGridNav = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const ICONS = {
    '/today': '<path d="M13 2 4 14h7l-1 8 10-12h-7l1-8z"/>',
    '/plan': '<rect x="6" y="4" width="12" height="17" rx="2"/><path d="M9 2h6v4H9z"/><path d="M9 11h6M9 15h4"/>',
    '/shoes': '<path d="m12 3 9 5-9 5-9-5 9-5z"/><path d="m3 12 9 5 9-5"/><path d="m3 16 9 5 9-5"/>',
    '/profile': '<circle cx="12" cy="8" r="3.5"/><path d="M5 20c0-3.5 3.1-6 7-6s7 2.5 7 6"/>',
  };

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
      const icon = ICONS[item.href] || '';
      return '<a class="bottom-nav__link' + activeClass + '" href="' + item.href + '"' + current + '>' +
        '<span class="bottom-nav__icon" aria-hidden="true">' +
          '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" ' +
            'stroke-linecap="round" stroke-linejoin="round">' + icon + '</svg>' +
        '</span>' +
        '<span class="bottom-nav__label">' + item.label + '</span>' +
      '</a>';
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
