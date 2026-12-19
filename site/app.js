// Review Pulse: reads the latest report (plain JSON in the repo) and draws the page.
(() => {
  const APP = new URLSearchParams(location.search).get('app') || 'groww';
  const DATA = `/data/${APP}`;
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const pct = (x) => (x == null ? '–' : `${Math.round(x * 100)}%`);
  const num = (n) => Number(n).toLocaleString('en-IN');
  const day = (iso, withYear) => new Date(`${iso.slice(0, 10)}T00:00:00+05:30`).toLocaleDateString('en-GB',
    { day: 'numeric', month: 'short', ...(withYear ? { year: 'numeric' } : {}), timeZone: 'Asia/Kolkata' });
  const when = (iso) => new Date(iso).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', hour12: true, timeZone: 'Asia/Kolkata' });

  let report = null;

  async function getJSON(path) {
    const r = await fetch(`${path}?t=${Date.now()}`, { cache: 'no-store' });
    if (!r.ok) throw new Error(`${path}: ${r.status}`);
    return r.json();
  }

  // ---------- Render ----------

  function render(rep, status) {
    report = rep;
    const s = rep.summary, ai = rep.ai || {}, aiOk = ai.status === 'ok';
    $('brand-sub').textContent = `${rep.app_name} Play Store reviews`;
    $('title').textContent = `What ${rep.app_name} users said this week`;
    $('meta').textContent = `Reviews from ${day(rep.window.start)} to ${day(rep.window.end, true)} · updated ${when(rep.generated_at)}`;

    const notes = [];
    if (status && status.ok === false) notes.push(`The last refresh, on ${when(status.last_attempt)}, failed. You're seeing the last good report.`);
    if (!aiOk) notes.push('AI summaries are not switched on yet, so this page shows the numbers only.');
    $('notice').hidden = !notes.length;
    $('notice').textContent = notes.join(' ');

    const b = rep.baseline;
    $('stats').innerHTML = [
      [num(s.reviews), 'Reviews', `Before: ${num(Math.round(b.reviews / 4))}`],
      [s.avg_rating.toFixed(2), 'Average rating', `Before: ${b.avg_rating.toFixed(2)}`],
      [pct(s.one_star_share), '1-star reviews', `Before: ${pct(b.one_star_share)}`],
      [pct(s.happy_share), '4 or 5 stars', `Before: ${pct(b.happy_share)}`],
    ].map(([v, l, c]) => `<div class="stat"><span class="stat-value">${esc(v)}</span><span class="stat-label">${esc(l)}</span><span class="stat-change">${esc(c)}</span></div>`).join('');

    $('lead').hidden = !aiOk;
    if (aiOk) $('lead').textContent = ai.headline;
    for (const id of ['pains-block', 'launches-block', 'cats-block', 'ideas-block']) $(id).hidden = !aiOk;

    const brief = $('btn-brief');
    brief.hidden = !aiOk;
    brief.href = `${DATA}/brief.pdf?t=${encodeURIComponent(rep.generated_at)}`;
    brief.setAttribute('download', `${rep.app_name}-review-brief-${rep.data_through}.pdf`);

    if (aiOk) {
      $('pains').innerHTML = ai.top_pains.length ? ai.top_pains.map((p, i) => `
        <article class="card">
          <div class="card-head"><span class="card-title">${i + 1}. ${esc(p.name)}</span>
            <span class="card-nums">${p.complaints} complaints · ${pct(p.complaint_share)} of all</span></div>
          <p>${esc(p.summary)}</p>
          ${p.topics.length ? `<p class="topics">Often about ${esc(p.topics.map((t) => t.topic).join(', '))}${p.happy_complaints ? ` · ${p.happy_complaints} from 4–5 star users` : ''}</p>` : ''}
          ${p.quote ? `<blockquote class="quote">“${esc(p.quote.text)}”<small>${p.quote.stars}-star review, ${day(p.quote.day)}</small></blockquote>` : ''}
          <p class="idea">${esc(p.idea)}</p>
        </article>`).join('') : '<p class="empty">Too few complaints this week to rank pain points.</p>';

      const live = ai.launches.filter((l) => l.mentions > 0);
      $('launches').innerHTML = live.length ? `<div class="card table-card"><table>
          <thead><tr><th>Launch</th><th class="num">Mentions</th><th class="num">Praise</th><th class="num">Complaints</th></tr></thead>
          <tbody>${live.map((l) => `<tr><td>${esc(l.name)}</td><td class="num">${l.mentions}</td><td class="num">${l.praise}</td><td class="num">${l.complaints}</td></tr>`).join('')}</tbody>
        </table></div>`
        : `<p class="empty">No reviews mentioned ${esc(ai.launches.filter((l) => l.name !== 'other ai tool').map((l) => l.name).join(', '))} this week.</p>`;

      const trend = rep.category_trend;
      const prev = trend && trend.weeks.length > 1 ? Object.fromEntries(trend.rows.map((r) => [r.key, r.shares[r.shares.length - 2]])) : null;
      const rows = [...ai.categories].sort((a, b) => (a.key === 'other') - (b.key === 'other') || b.complaints - a.complaints || a.name.localeCompare(b.name));
      const max = Math.max(...rows.map((r) => r.complaint_share), 0.01);
      $('cats').innerHTML = `<div class="card table-card"><table>
        <thead><tr><th>Category</th><th class="num">Complaints</th><th class="num">Share</th>${prev ? '<th class="num">Last week</th>' : ''}</tr></thead>
        <tbody>${rows.map((c) => `<tr><td>${esc(c.name)}<span class="share-bar"><span style="width:${(c.complaint_share / max) * 100}%"></span></span></td>
          <td class="num">${c.complaints}</td><td class="num">${pct(c.complaint_share)}</td>${prev ? `<td class="num">${pct(prev[c.key])}</td>` : ''}</tr>`).join('')}</tbody>
      </table></div>`;

      $('ideas').innerHTML = ai.ideas.map((x) => `<article class="card"><span class="card-title">${esc(x.title)}</span><p>${esc(x.why)}</p></article>`).join('');
    }

    // Unusual days: AI explains the latest one; without AI, the code's flags are listed.
    const sp = aiOk ? ai.spike : null;
    if (sp) {
      $('spike').innerHTML = `<article class="card"><div class="card-head"><span class="card-title">${esc(sp.label)}</span>
        <span class="card-nums">${esc(sp.reasons.join('; '))}</span></div><p>${esc(sp.summary)}</p>
        ${sp.top_categories.length ? `<p class="topics">Most complaints that day: ${esc(sp.top_categories.map((c) => `${c.name} (${c.complaints})`).join(', '))}</p>` : ''}</article>`;
    } else if (rep.unusual_days.length) {
      $('spike').innerHTML = rep.unusual_days.map((u) => `<article class="card"><div class="card-head"><span class="card-title">${day(u.day)}</span>
        <span class="card-nums">${esc(u.reasons.join('; '))}</span></div></article>`).join('');
    } else {
      $('spike').innerHTML = '<p class="empty">No unusual days this week. Daily ratings stayed close to the 4 weeks before.</p>';
    }

    drawTrend(rep.weekly_trend);
    $('page').setAttribute('aria-busy', 'false');
  }

  function drawTrend(weeks) {
    const box = $('trend');
    if (!weeks || weeks.length < 2) {
      box.innerHTML = '<p class="empty">The trend appears after two full weeks of reviews.</p>';
      return;
    }
    const W = Math.max(box.clientWidth, 280), H = 168, top = 24, bottom = 32, side = 24;
    // An honest scale: at least 0.6 of a star tall, so small wiggles look small.
    const vals = weeks.map((w) => w.avg_rating);
    const mid = (Math.min(...vals) + Math.max(...vals)) / 2;
    const span = Math.max(0.6, (Math.max(...vals) - Math.min(...vals)) * 1.4);
    const lo = Math.max(1, mid - span / 2), hi = Math.min(5, lo + span);
    const x = (i) => side + (i * (W - side * 2)) / (weeks.length - 1);
    const y = (v) => top + (1 - (v - lo) / (hi - lo)) * (H - top - bottom);
    const every = W < 420 && weeks.length > 6 ? 2 : 1;
    const pts = weeks.map((w, i) => `${x(i).toFixed(1)},${y(w.avg_rating).toFixed(1)}`).join(' ');
    box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Average rating by week">
      <line class="axis" x1="0" x2="${W}" y1="${H - bottom}" y2="${H - bottom}"/>
      <polyline class="line" points="${pts}"/>
      ${weeks.map((w, i) => `<circle class="dot" cx="${x(i)}" cy="${y(w.avg_rating)}" r="4"/>
        ${i % every === 0 || i === weeks.length - 1 ? `<text class="val" x="${x(i)}" y="${y(w.avg_rating) - 12}" text-anchor="middle">${w.avg_rating.toFixed(2)}</text>
        <text x="${x(i)}" y="${H - 8}" text-anchor="middle">${day(w.week_ending)}</text>` : ''}`).join('')}
    </svg>`;
  }

  function showError() {
    $('page').setAttribute('aria-busy', 'false');
    $('meta').textContent = "Couldn't load the report. Check your connection and refresh the page.";
    $('stats').parentElement.hidden = true;
    for (const id of ['lead', 'pains-block', 'spike-block', 'launches-block', 'cats-block', 'trend-block', 'ideas-block', 'btn-brief', 'btn-share']) $(id).hidden = true;
  }

  async function load() {
    try {
      const [rep, status] = await Promise.all([getJSON(`${DATA}/latest.json`), getJSON(`${DATA}/status.json`).catch(() => null)]);
      render(rep, status);
      return rep;
    } catch (e) {
      console.error('Report failed to load or draw:', e);
      showError();
      return null;
    }
  }

  let resizeTimer;
  addEventListener('resize', () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(() => report && drawTrend(report.weekly_trend), 150); });

  // ---------- Share: the visitor's own apps, nothing sent from here ----------

  $('btn-share').addEventListener('click', () => {
    const panel = $('share-panel');
    panel.hidden = !panel.hidden;
    if (panel.hidden) return;
    const url = location.origin + location.pathname + (APP !== 'groww' ? `?app=${APP}` : '');
    const name = report ? report.app_name : 'Groww';
    const text = report && report.ai && report.ai.status === 'ok'
      ? `What ${name} users said this week: ${report.ai.headline}` : `What ${name} users said this week`;
    $('share-wa').href = `https://wa.me/?text=${encodeURIComponent(`${text} ${url}`)}`;
    $('share-li').href = `https://www.linkedin.com/sharing/share-offsite/?url=${encodeURIComponent(url)}`;
    $('share-x').href = `https://x.com/intent/post?text=${encodeURIComponent(text)}&url=${encodeURIComponent(url)}`;
    $('share-mail').href = `mailto:?subject=${encodeURIComponent(`Review Pulse: ${name} this week`)}&body=${encodeURIComponent(`${text}\n\n${url}`)}`;
    $('share-copy').onclick = async () => {
      try { await navigator.clipboard.writeText(url); $('share-copy').textContent = 'Copied'; }
      catch (e) { $('share-copy').textContent = 'Copy failed'; }
      setTimeout(() => { $('share-copy').textContent = 'Copy link'; }, 1600);
    };
    const pdfBtn = $('share-pdf');
    const probe = typeof File === 'function' ? new File([''], 'a.pdf', { type: 'application/pdf' }) : null;
    pdfBtn.hidden = !(report && report.ai && report.ai.status === 'ok' && navigator.canShare && probe && navigator.canShare({ files: [probe] }));
    pdfBtn.onclick = async () => {
      try {
        const blob = await (await fetch($('btn-brief').href)).blob();
        const file = new File([blob], $('btn-brief').getAttribute('download'), { type: 'application/pdf' });
        await navigator.share({ files: [file], title: `Review Pulse: ${name}` });
      } catch (e) { /* the visitor closed the share sheet */ }
    };
  });

  // ---------- Refresh now: starts the GitHub workflow through /api/refresh ----------

  const RUN_MINUTES = 4;
  let polling = null;

  function cooldownText(next) {
    return `Refreshed recently. You can refresh again after ${when(next)}.`;
  }

  function showProgress(text, fraction) {
    $('progress').hidden = false;
    $('progress-text').textContent = text;
    $('progress-bar').style.width = `${Math.round(Math.min(fraction, 1) * 100)}%`;
  }

  async function refreshState() {
    const r = await fetch(`/api/refresh?app=${APP}`, { cache: 'no-store' });
    return r.json();
  }

  async function initRefresh() {
    let st;
    try { st = await refreshState(); } catch (e) { return; }   // API not deployed: no button
    if (!st.configured) return;
    const btn = $('btn-refresh');
    btn.hidden = false;
    if (st.state === 'queued' || st.state === 'in_progress') return follow(st);
    if (st.next_allowed_at && new Date(st.next_allowed_at) > new Date()) {
      btn.disabled = true;
      btn.title = cooldownText(st.next_allowed_at);
    }
    btn.addEventListener('click', start);
  }

  async function start() {
    const btn = $('btn-refresh');
    btn.disabled = true;
    showProgress('Starting a fresh analysis…', 0.02);
    try {
      const r = await fetch(`/api/refresh?app=${APP}`, { method: 'POST' });
      const body = await r.json();
      if (!r.ok) {
        showProgress(body.next_allowed_at ? cooldownText(body.next_allowed_at) : (body.message || 'Refresh is not available right now.'), 0);
        $('progress-bar').parentElement.hidden = true;
        return;
      }
      follow({ state: 'queued', started_at: new Date().toISOString() });
    } catch (e) {
      showProgress('Could not start the refresh. Please try again later.', 0);
      btn.disabled = false;
    }
  }

  function follow(st) {
    $('btn-refresh').disabled = true;
    $('progress-bar').parentElement.hidden = false;
    const startedAt = new Date(st.started_at || Date.now());
    const before = report ? report.generated_at : null;
    clearInterval(polling);
    const tick = async () => {
      const mins = (Date.now() - startedAt) / 60000;
      let cur = st;
      try { cur = await refreshState(); } catch (e) { /* keep waiting */ }
      if (cur.state === 'completed' && cur.conclusion !== 'success') {
        clearInterval(polling);
        showProgress('The refresh failed. The last good report is still shown.', 0);
        $('progress-bar').parentElement.hidden = true;
        return;
      }
      if (cur.state === 'completed') {
        showProgress('Publishing the new report…', 0.95);
        const rep = await getJSON(`${DATA}/latest.json`).catch(() => null);
        if (rep && rep.generated_at !== before) {
          clearInterval(polling);
          render(rep, { ok: true });
          showProgress('Updated just now.', 1);
          setTimeout(() => { $('progress').hidden = true; }, 4000);
        }
        return;
      }
      showProgress(`Analysing the latest reviews. This takes about ${RUN_MINUTES} minutes.`, 0.05 + 0.85 * Math.min(mins / RUN_MINUTES, 1));
    };
    tick();
    polling = setInterval(tick, 15000);
  }

  // ---------- Appearance: each tap moves System > Light > Dark > System ----------

  const themeBtn = $('theme-toggle'), label = $('theme-label');
  const systemDark = matchMedia('(prefers-color-scheme: dark)');
  const LABELS = { light: 'Light', dark: 'Dark', system: 'System' }, ORDER = ['system', 'light', 'dark'];
  const metas = document.querySelectorAll('meta[name="theme-color"]');
  let labelTimer;

  function savedChoice() {
    try { const v = localStorage.getItem('theme'); return v === 'light' || v === 'dark' ? v : 'system'; }
    catch (e) { return document.documentElement.dataset.theme || 'system'; }
  }
  function applyChoice(choice) {
    const root = document.documentElement;
    if (choice === 'system') delete root.dataset.theme; else root.dataset.theme = choice;
    const dark = choice === 'dark' || (choice === 'system' && systemDark.matches);
    metas.forEach((m) => m.setAttribute('content', dark ? '#121318' : '#ffffff'));
    themeBtn.dataset.choice = choice;
    themeBtn.setAttribute('aria-label', `Appearance: ${LABELS[choice]}. Tap to change`);
  }
  themeBtn.addEventListener('click', () => {
    const next = ORDER[(ORDER.indexOf(themeBtn.dataset.choice || 'system') + 1) % ORDER.length];
    try { if (next === 'system') localStorage.removeItem('theme'); else localStorage.setItem('theme', next); } catch (e) { }
    applyChoice(next);
    label.textContent = LABELS[next];
    label.classList.add('show');
    clearTimeout(labelTimer);
    labelTimer = setTimeout(() => label.classList.remove('show'), 900);
  });
  systemDark.addEventListener('change', () => applyChoice(savedChoice()));
  applyChoice(savedChoice());

  load().then(() => initRefresh());
})();
