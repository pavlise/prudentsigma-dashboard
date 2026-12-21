(function() {
  const FALLBACK = [
    { name: 'SPX', price: 7301.33, change_1d: 0.48, change_5d: 4.53 },
    { name: 'NDX', price: 27827, change_1d: 0.49, change_5d: 7.23 },
    { name: 'DXY', price: 106.32, change_1d: 0.05, change_5d: 0.57 },
    { name: 'Gold', price: 3673.90, change_1d: -0.20, change_5d: -1.72 },
    { name: 'Silver', price: 43.11, change_1d: 0.15, change_5d: 0.39 },
    { name: 'WTI Crude', price: 80.83, change_1d: 0.65, change_5d: 6.24 },
    { name: '10Y Yield', price: 4.98, change_1d: 0.02, change_5d: 2.47 },
    { name: 'VIX', price: 17.27, change_1d: -0.70, change_5d: -29.34 },
    { name: 'BTC/USD', price: 45822, change_1d: 0.80, change_5d: 4.17 }
  ];

  function fmtPx(v, name) {
    if (v === null || v === undefined) return '—';
    if (name && name.includes('Yield')) return v.toFixed(2) + '%';
    if (v >= 1000) return v.toLocaleString('en-US', { maximumFractionDigits: 2 });
    return v.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 3 });
  }
  function fmtPct(v) {
    if (v === null || v === undefined) return '—';
    return (v >= 0 ? '+' : '') + v.toFixed(2) + '%';
  }

  function renderTicker(assets) {
    const track = document.getElementById('ps-ticker-track');
    if (!track || !assets || !assets.length) return;
    const html = assets.map(a => {
      const use1d = a.change_1d !== null && a.change_1d !== undefined && a.change_1d !== 0;
      const d = use1d ? a.change_1d : a.change_5d;
      const lbl = use1d ? '1D' : '5D';
      const cls = (d || 0) >= 0 ? 'ps-tk-pos' : 'ps-tk-neg';
      return '<span class="ps-tk-item"><span class="ps-tk-sym">' + a.name + '</span><span class="ps-tk-px">' + fmtPx(a.price, a.name) + '</span><span class="' + cls + '">' + fmtPct(d) + ' <small>' + lbl + '</small></span></span>';
    }).join('');
    track.innerHTML = html + html;
  }

  function renderRegimeWidget(data) {
    const el = document.getElementById('ps-regime-dashboard');
    if (!el || !data) return;
    const regime = data.market_regime || 'Mixed';
    const regCls = regime.includes('Risk-On') ? 'ps-reg-pos' : (regime.includes('Risk-Off') ? 'ps-reg-neg' : 'ps-reg-mid');
    const opt = data.options || {};
    const fred = data.fred || {};
    const vixStr = (opt.vix !== null && opt.vix !== undefined)
      ? opt.vix.toFixed(2) + (opt.vix3m ? ' / ' + opt.vix3m.toFixed(2) : '') + ' (' + (opt.vix_term_structure || '—') + ')'
      : '—';
    const spreadStr = (fred.spread_2s10s !== null && fred.spread_2s10s !== undefined)
      ? (fred.spread_2s10s >= 0 ? '+' : '') + fred.spread_2s10s.toFixed(2) + '%'
      : '—';
    const sectors = (data.sectors || []).slice().sort((a, b) => (b.rel_5d_vs_spx || 0) - (a.rel_5d_vs_spx || 0));
    const top2 = sectors.slice(0, 2);
    const bot2 = sectors.slice(-2).reverse();
    const secChip = s => '<span class="ps-sec-chip ' + ((s.rel_5d_vs_spx || 0) >= 0 ? 'ps-tk-pos' : 'ps-tk-neg') + '">' + s.symbol + ' ' + fmtPct(s.rel_5d_vs_spx) + '</span>';
    const reportUrl = data.date ? ('reports/report_' + data.date + '.html') : 'newsletter.html';

    el.innerHTML =
      '<div class="ps-regime-card">' +
        '<div class="ps-regime-head">' +
          '<div><span class="label">Live Market Pulse · ' + (data.date || '') + '</span><h3 class="ps-regime-title">Today&rsquo;s Market Regime &amp; Top Movers</h3></div>' +
          '<div class="ps-regime-actions"><span class="ps-reg-pill ' + regCls + '">' + regime + '</span><a href="' + reportUrl + '" class="btn btn-primary" style="padding:10px 18px;font-size:0.8rem;">Read Today&rsquo;s Full Brief &#8594;</a></div>' +
        '</div>' +
        '<div class="ps-regime-grid">' +
          '<div class="ps-reg-metric"><span class="ps-reg-k">VIX / VIX3M Structure</span><span class="ps-reg-v">' + vixStr + '</span></div>' +
          '<div class="ps-reg-metric"><span class="ps-reg-k">US 2s10s Yield Curve</span><span class="ps-reg-v">' + spreadStr + '</span></div>' +
          '<div class="ps-reg-metric"><span class="ps-reg-k">Leading Sectors (5D vs SPX)</span><div class="ps-sec-row">' + top2.map(secChip).join('') + '</div></div>' +
          '<div class="ps-reg-metric"><span class="ps-reg-k">Lagging Sectors (5D vs SPX)</span><div class="ps-sec-row">' + bot2.map(secChip).join('') + '</div></div>' +
        '</div>' +
      '</div>';
    el.style.display = 'block';
  }

  const bar = document.querySelector('.ps-ticker-bar');
  const src = (bar && bar.getAttribute('data-ticker-src')) || 'reports/latest.json';
  renderTicker(FALLBACK);
  fetch(src)
    .then(r => { if (!r.ok) throw new Error(); return r.json(); })
    .then(data => {
      if (data.core_assets) renderTicker(data.core_assets);
      renderRegimeWidget(data);
    })
    .catch(() => {});

  // Auto-update all "Today's Brief" links & date labels from reports/index.json
  const latestLinks = document.querySelectorAll('[data-latest-report-link]');
  const latestDates = document.querySelectorAll('[data-latest-report-date]');
  if (latestLinks.length || latestDates.length) {
    const idxUrl = src.replace(/latest\.json$/, 'index.json');
    fetch(idxUrl)
      .then(r => { if (!r.ok) throw new Error(); return r.json(); })
      .then(idx => {
        const newest = idx && idx.reports && idx.reports[0];
        if (!newest || !newest.filename) return;
        const prefix = src.includes('reports/') ? 'reports/' : '';
        latestLinks.forEach(a => { a.setAttribute('href', prefix + newest.filename); });
        latestDates.forEach(el => { el.textContent = newest.display_date || newest.date; });
      })
      .catch(() => {});
  }

})();
