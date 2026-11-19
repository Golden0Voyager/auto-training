const store = require('../../utils/store.js');
const V = require('../../utils/view.js');
const E = require('../../utils/engine.js');

Page({
  data: {
    filter: 'all',
    list: [],
    projection: [],
    totalKm: 0,
    activeCount: 0,
  },

  onShow() {
    this.refresh();
  },

  refresh() {
    const d = store.derive();
    const s = store.get();
    const f = this.data.filter;

    const list = s.shoes
      .filter(sh => {
        if (f === 'road') return sh.surface === 'road' && !sh.retired;
        if (f === 'trail') return sh.surface === 'trail';
        if (f === 'retired') return !!sh.retired;
        return !sh.retired;
      })
      .map(V.shoeView);

    const projection = d.wear.summary.map(x => ({
      name: x.name,
      usedKm: x.usedKm,
      uses: x.uses,
      wearPct: x.wearPct,
      wearCls: x.wearPct > 85 ? 'bad' : x.wearPct > 70 ? 'warn' : '',
      remaining: x.remainingKm,
    }));

    this.setData({
      list,
      projection,
      totalKm: Math.round(s.shoes.reduce((a, x) => a + (x.mileage || 0), 0)),
      activeCount: s.shoes.filter(x => !x.retired).length,
    });
  },

  setFilter(e) {
    this.setData({ filter: e.currentTarget.dataset.f }, () => this.refresh());
  },

  addMileage(e) {
    const id = e.currentTarget.dataset.id;
    const sh = store.get().shoes.find(x => x.id === id);
    if (!sh) return;
    wx.showModal({
      title: sh.name,
      editable: true,
      placeholderText: '本次跑量 km，如 10.5',
      success: res => {
        if (!res.confirm) return;
        const add = parseFloat(res.content);
        if (!isFinite(add) || add <= 0) {
          wx.showToast({ title: '输入不合法', icon: 'none' });
          return;
        }
        store.addMileage(id, add);
        getApp().refresh();
        this.refresh();
        const w = E.shoeWear(store.get().shoes.find(x => x.id === id));
        wx.showToast({ title: '已加 ' + add + 'km · ' + Math.round(w.pct) + '%', icon: 'none' });
      },
    });
  },

  toggleRetire(e) {
    const id = e.currentTarget.dataset.id;
    const sh = store.get().shoes.find(x => x.id === id);
    if (!sh) return;
    wx.showModal({
      title: sh.retired ? '恢复在役' : '标记退役',
      content: sh.retired ? '把这双鞋重新加入选鞋候选？' : '退役后不再参与选鞋匹配，历史里程保留。',
      success: res => {
        if (!res.confirm) return;
        store.toggleRetire(id);
        getApp().refresh();
        this.refresh();
      },
    });
  },
});
