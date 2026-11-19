const store = require('./utils/store.js');

App({
  globalData: {
    derived: null,
  },

  onLaunch() {
    store.init();
    this.globalData.derived = store.derive();
  },

  /** 任何数据变更后调用，让所有页面拿到最新派生结果 */
  refresh() {
    const d = store.derive();
    this.globalData.derived = d;
    return d;
  },

  /** 页面拿数据：优先用缓存的派生结果 */
  derived() {
    if (!this.globalData.derived) this.refresh();
    return this.globalData.derived;
  },
});
