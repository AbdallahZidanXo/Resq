(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const addRow = b => $(b.dataset.addRow).append($(b.dataset.template).content.cloneNode(true));
  const initRows = d => $$('[data-add-row]', d).forEach(b => { if (!$(b.dataset.addRow).children.length) addRow(b); });
  const openDialog = d => { d.showModal(); initRows(d); };
  $$('[data-open]').forEach(b => b.addEventListener('click', () => openDialog($(b.dataset.open))));
  $$('[data-close]').forEach(b => b.addEventListener('click', () => b.closest('dialog').close()));
  $$('dialog').forEach(d => d.addEventListener('mousedown', e => { if (e.target === d) d.close(); }));
  $$('dialog[data-autoopen]').forEach(openDialog);
  $$('[data-add-row]').forEach(b => b.addEventListener('click', () => addRow(b)));
  document.addEventListener('click', e => {
    const x = e.target.closest('.row-remove');
    if (x) {
      const row = x.closest('.row-item');
      if (row.parentElement.children.length > 1) row.remove();
    }
  });
  const applyFilter = sel => {
    const tbl = $(sel);
    if (!tbl) return;
    const q = ($(`input.search[data-table="${sel}"]`)?.value || '').toLowerCase();
    const st = $(`select.status-filter[data-table="${sel}"]`)?.value || '';
    let shown = 0;
    $$('tbody tr:not(.no-match)', tbl).forEach(r => {
      const ok = (!q || r.textContent.toLowerCase().includes(q)) && (!st || r.dataset.status === st);
      r.hidden = !ok;
      if (ok) shown++;
    });
    let nm = $('.no-match', tbl);
    if (!nm) {
      nm = tbl.tBodies[0].insertRow();
      nm.className = 'no-match';
      nm.innerHTML = `<td colspan="20" class="empty">No matching records</td>`;
    }
    nm.hidden = shown > 0 || $$('tbody tr:not(.no-match)', tbl).length === 0;
  };
  $$('input.search, select.status-filter').forEach(el => {
    const ev = el.tagName === 'INPUT' ? 'input' : 'change';
    el.addEventListener(ev, () => applyFilter(el.dataset.table));
  });
  $$('select[data-fill-qty]').forEach(s => {
    const fill = () => {
      const o = s.selectedOptions[0], t = $(s.dataset.fillQty);
      if (o && o.dataset.qty && t) {
        t.value = o.dataset.qty;
        t.max = o.dataset.qty;
      }
    };
    s.addEventListener('change', fill);
    fill();
  });
  $$('input[data-now]').forEach(i => {
    const d = new Date(Date.now() + 3600e3 - new Date().getTimezoneOffset() * 60e3);
    if (!i.value) i.value = d.toISOString().slice(0, 16);
  });
  document.addEventListener('submit', e => {
    const f = e.target;
    if (f.dataset.confirm && !confirm(f.dataset.confirm)) {
      e.preventDefault();
      return;
    }
    const b = f.querySelector('button:not([type=button])');
    if (b) setTimeout(() => { b.disabled = true; }, 0);
  });
  window.addEventListener('pageshow', () => $$('button:disabled').forEach(b => { b.disabled = false; }));
  $$('.toast').forEach(t => {
    t.addEventListener('click', () => t.remove());
    if (!t.classList.contains('error')) setTimeout(() => t.remove(), 5000);
  });
  const PALETTE = ['#c2410c', '#ea580c', '#57534e', '#a8a29e', '#292524', '#78716c', '#b91c1c', '#fb923c'];
  const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  $('#theme')?.addEventListener('click', () => {
    const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem('theme', next); } catch (e) {}
    if ($('canvas[data-chart]')) location.reload();
  });
  if (window.Chart) {
    Chart.defaults.color = css('--muted');
    Chart.defaults.font.family = css('--font');
  }
  $$('canvas[data-chart]').forEach(cv => {
    const cfg = JSON.parse(cv.dataset.chart);
    if (!window.Chart) {
      const p = document.createElement('p');
      p.className = 'empty';
      p.textContent = 'Chart library could not load (internet connection needed for Chart.js).';
      cv.replaceWith(p);
      return;
    }
    const round = cfg.type === 'doughnut', line = cfg.type === 'line';
    new Chart(cv, {
      type: cfg.type,
      data: {
        labels: cfg.labels,
        datasets: [{
          label: cfg.label,
          data: cfg.data,
          backgroundColor: round ? PALETTE : (line ? 'rgba(194,65,12,.15)' : '#c2410c'),
          borderColor: css('--line'),
          borderWidth: round ? 2 : (line ? 2.5 : 0),
          borderRadius: round || line ? 0 : 6,
          maxBarThickness: 32,
          tension: .35,
          fill: line,
          pointRadius: line ? 3 : 0
        }]
      },
      options: {
        indexAxis: cfg.horizontal ? 'y' : 'x',
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: {
            display: round,
            position: 'bottom',
            labels: { boxWidth: 10, usePointStyle: true }
          }
        },
        cutout: round ? '62%' : undefined,
        scales: round ? {} : {
          [cfg.horizontal ? 'x' : 'y']: {
            beginAtZero: true,
            ticks: { precision: 0 },
            grid: { color: css('--line') }
          },
          [cfg.horizontal ? 'y' : 'x']: { grid: { display: false } }
        }
      }
    });
  });
  const header = $('#siteHeader');
  if (header) {
    const onScroll = () => header.classList.toggle('is-scrolled', scrollY > 20);
    addEventListener('scroll', onScroll, { passive: true });
    onScroll();
    $('.nav-item.is-active', $('#mainNav'))?.scrollIntoView({ inline: 'center', block: 'nearest' });
  }
})();
