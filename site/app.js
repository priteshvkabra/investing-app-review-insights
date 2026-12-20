// Investing App Review Insights: reads the published JSON and draws the page for the company in focus.
(() => {
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const pct = (x) => (x == null ? '–' : `${Math.round(x * 100)}%`);
  const num = (n) => Number(n).toLocaleString('en-IN');
  const day = (iso, year) => new Date(`${iso.slice(0, 10)}T00:00:00+05:30`).toLocaleDateString('en-GB',
    { day: 'numeric', month: 'short', ...(year ? { year: 'numeric' } : {}), timeZone: 'Asia/Kolkata' });
  const when = (iso) => new Date(iso).toLocaleString('en-GB',
    { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', hour12: true, timeZone: 'Asia/Kolkata' });
  // [key, full name, short name for small screens]
  const CATEGORIES = [['kyc', 'Account opening and KYC', 'KYC'], ['speed', 'Speed and crashes', 'Speed'],
    ['orders', 'Orders and execution', 'Orders'], ['charges', 'Charges and fees', 'Charges'],
    ['payments', 'Withdrawals and payments', 'Payments'], ['support', 'Customer support', 'Support'],
    ['mf', 'Mutual funds and SIP', 'Funds'], ['design', 'Features and design', 'Design'],
    ['launches', 'AI and new launches', 'AI, new'], ['other', 'General / other', 'Other']];
  const label2 = (long, short) => `<span class="long">${long}</span><span class="short">${short}</span>`;

  let comp = null, focus = null, report = null;
  const cache = {};

  async function getJSON(path) {
    const r = await fetch(`${path}?t=${Date.now()}`, { cache: 'no-store' });
    if (!r.ok) throw new Error(`${path}: ${r.status}`);
    return r.json();
  }
  const show = (id, yes) => { $(id).hidden = !yes; };

  // ---------- Company in focus ----------

  function setFocus(key) {
    focus = comp.apps.find((a) => a.key === key) || comp.apps.find((a) => a.key === comp.focus) || comp.apps[0];
    document.documentElement.style.setProperty('--accent', focus.accent);
    $('company').value = focus.key;
    const url = new URL(location.href);
    if (focus.key === comp.focus) url.searchParams.delete('app'); else url.searchParams.set('app', focus.key);
    history.replaceState(null, '', url);
    document.title = `What ${focus.name} users said this week · Investing App Review Insights`;
    $('share-panel').hidden = true;
    $('btn-share').setAttribute('aria-expanded', 'false');
  }

  async function loadFocus() {
    try {
      const [rep, status] = await Promise.all([
        cache[focus.key] || getJSON(`/data/${focus.key}/latest.json`),
        getJSON(`/data/${focus.key}/status.json`).catch(() => null)]);
      cache[focus.key] = rep;
      render(rep, status);
    } catch (e) {
      console.error('Report failed to load or draw:', e);
      showError(`There is no report for ${focus.name} yet. Please check back after the next weekly run.`);
    }
  }

  // ---------- Render ----------

  function render(rep, status) {
    report = rep;
    const s = rep.summary, b = rep.baseline, ai = rep.ai || {}, aiOk = ai.status === 'ok';
    $('title').textContent = `What ${rep.app_name} users said this week`;
    $('meta').textContent = `Play Store reviews, ${day(rep.window.start)} to ${day(rep.window.end, true)} · updated ${when(rep.generated_at)}`;
    for (const id of ['stats-wrap', 'spike-block', 'compare-block', 'rivals-block', 'trend-block', 'btn-share']) show(id, true);

    const notes = [];
    if (status && status.ok === false) notes.push(`The last update, on ${when(status.last_attempt)}, failed. This is the last good report.`);
    if (!aiOk) notes.push('AI summaries are not switched on yet, so this page shows the numbers only.');
    const camp = rep.signals && rep.signals.campaign;
    if (camp && camp.flag) notes.push(`Possible review campaign: ${pct(camp.duplicate_share)} of this week's longer reviews are word-for-word copies. Topics count each copied text once.`);
    $('notice').hidden = !notes.length;
    $('notice').textContent = notes.join(' ');

    $('stats').innerHTML = [
      [num(s.reviews), 'Reviews', `Before: ${num(Math.round(b.reviews / 4))}`],
      [s.avg_rating.toFixed(2), 'Average rating', `Before: ${b.avg_rating.toFixed(2)}`],
      [pct(s.one_star_share), '1-star reviews', `Before: ${pct(b.one_star_share)}`],
      [pct(s.happy_share), '4 or 5 stars', `Before: ${pct(b.happy_share)}`],
    ].map(([v, l, c]) => `<div class="stat"><span class="stat-value">${esc(v)}</span><span class="stat-label">${l}</span><span class="stat-change">${esc(c)}</span></div>`).join('');

    show('lead', aiOk);
    if (aiOk) $('lead').textContent = ai.headline;
    for (const id of ['pains-block', 'launches-block', 'ideas-block', 'btn-brief']) show(id, aiOk);
    $('btn-brief').href = `/data/${rep.app}/brief.pdf?t=${encodeURIComponent(rep.generated_at)}`;
    $('btn-brief').setAttribute('download', `${rep.app_name.replace(/\s+/g, '-')}-review-brief-${rep.data_through}.pdf`);

    if (aiOk) {
      renderPains(ai);
      renderLaunches(ai);
      $('ideas').innerHTML = ai.ideas.map((x) => `<article class="card"><span class="card-title">${esc(x.title)}</span><p>${esc(x.why)}</p></article>`).join('');
    }
    renderSpikes(rep, aiOk ? ai.spike : null);
    renderCompare();
    renderRivals();
    drawTrend();
    $('page').setAttribute('aria-busy', 'false');
  }

  function renderPains(ai) {
    const better = Object.fromEntries((focus.better || []).map((x) => [x.category, x]));
    const smp = ai.sample || {};
    let note = `From the last 4 weeks: ${num(ai.coverage.labelled)} reviews with text${smp.sampled ? `, a random sample of the ${num(smp.eligible)} written` : ''}. Complaints include the unhappy part of 4 and 5 star reviews.`;
    if (ai.other_share > 0.25) note += ` ${pct(ai.other_share)} of complaints fit no topic, so the topic list may be missing one.`;
    $('pains-note').textContent = note;
    $('pains').innerHTML = ai.top_pains.length ? ai.top_pains.map((p, i) => {
      const r = better[p.key];
      return `<article class="card">
        <div class="card-head"><span class="card-title">${i + 1}. ${esc(p.name)}</span>
          <span class="card-nums">${p.complaints} complaints · ${pct(p.complaint_share)} of all</span></div>
        <p>${esc(p.summary)}</p>
        ${p.rating_drag >= 0.01 ? `<p class="topics">Costs the app about ${p.rating_drag.toFixed(2)} stars in its average rating${p.happy_complaints ? ` · ${p.happy_complaints} from 4–5 star users` : ''}</p>` : ''}
        ${p.quote ? `<blockquote class="quote">“${esc(p.quote.text)}”<small>${p.quote.stars}-star review, ${day(p.quote.day)}</small></blockquote>` : ''}
        ${r ? `<p class="rival"><b>${esc(r.rival)} does better here:</b> ${pct(r.rival_share)} of its complaints, against ${pct(r.share)}.</p>` : ''}
        <p class="idea">${esc(p.idea)}</p>
      </article>`;
    }).join('') : '<p class="empty">Too few complaints this week to rank pain points.</p>';
  }

  function renderSpikes(rep, sp) {
    let html = '';
    if (sp) {
      html = `<article class="card"><div class="card-head"><span class="card-title">${esc(sp.label)}</span>
        <span class="card-nums">${esc(sp.reasons.join('; '))}</span></div><p>${esc(sp.summary)}</p>
        ${sp.top_categories.length ? `<p class="topics">Most complaints that day: ${esc(sp.top_categories.map((c) => `${c.name} (${c.complaints})`).join(', '))}</p>` : ''}</article>`;
    } else if (rep.unusual_days.length) {
      html = rep.unusual_days.map((u) => `<article class="card"><div class="card-head"><span class="card-title">${day(u.day)}</span>
        <span class="card-nums">${esc(u.reasons.join('; '))}</span></div></article>`).join('');
    } else {
      html = `<p class="empty">No unusual days at ${esc(rep.app_name)} this week. Daily ratings stayed close to the 4 weeks before.</p>`;
    }
    const rivals = comp.apps.filter((a) => a.key !== focus.key).flatMap((a) => (a.unusual_days || []).map((u) => `${a.name} on ${day(u.day)}`));
    html += `<p class="others">${rivals.length ? `At rivals: ${esc(rivals.join(', '))}. These can be openings for ${esc(rep.app_name)}.` : 'No unusual days at the rival apps either.'}</p>`;
    $('spike').innerHTML = html;
  }

  function renderLaunches(ai) {
    const live = ai.launches.filter((l) => l.mentions > 0);
    const names = ai.launches.filter((l) => l.name !== 'other ai tool').map((l) => l.name);
    $('launches').innerHTML = live.length ? `<div class="card table-card"><table>
        <thead><tr><th>Launch</th><th class="num">Mentions</th><th class="num">Praise</th><th class="num">Complaints</th></tr></thead>
        <tbody>${live.map((l) => `<tr><td>${esc(l.name)}</td><td class="num">${l.mentions}</td><td class="num">${l.praise}</td><td class="num">${l.complaints}</td></tr>`).join('')}</tbody>
      </table></div>`
      : `<p class="empty">${names.length ? `No reviews mentioned ${esc(names.join(', '))} this week.` : 'No AI tools were mentioned in reviews this week.'}</p>`;
  }

  function ordered() {
    return [focus, ...comp.apps.filter((a) => a.key !== focus.key)];
  }

  function renderCompare() {
    const apps = ordered().filter((a) => a.summary);
    const topicRows = apps.some((a) => a.ai_ok);
    const cell = (a, i, v) => `<td class="num${i === 0 ? ' focus' : ''}">${v}</td>`;
    const head = apps.map((a, i) => `<th class="num${i === 0 ? ' focus' : ''}">${esc(a.short)}${a.campaign && a.campaign.flag ? '*' : ''}</th>`).join('');
    const rep = (a) => a.replies || {};
    const replyRate = apps.map((a, i) => cell(a, i, pct(rep(a).rate))).join('');
    const replyTime = apps.map((a, i) => cell(a, i, rep(a).median_hours == null ? '–' : rep(a).median_hours < 48 ? `${Math.round(rep(a).median_hours)} h` : `${Math.round(rep(a).median_hours / 24)} d`)).join('');
    const flagged = apps.filter((a) => a.campaign && a.campaign.flag).map((a) => a.name);
    const reviews = apps.map((a, i) => cell(a, i, num(a.summary.reviews))).join('');
    const rating = apps.map((a, i) => cell(a, i, a.summary.avg_rating.toFixed(2))).join('');
    const rows = !topicRows ? '' : CATEGORIES.map(([key, name, short]) => `<tr><td>${label2(name, short)}</td>${apps.map((a, i) =>
      a.ai_ok ? `<td class="num${i === 0 ? ' focus' : ''}">${pct(a.shares[key])}</td>` : '<td class="num na">–</td>').join('')}</tr>`).join('');
    $('compare').innerHTML = `<div class="card table-card"><table class="matrix">
      <thead><tr><th></th>${head}</tr></thead>
      <tbody><tr><td>${label2('Reviews this week', 'Reviews')}</td>${reviews}</tr>
        <tr><td>${label2('Average rating', 'Rating')}</td>${rating}</tr>
        <tr><td>${label2('Replies to 1–2 star reviews', 'Replies')}</td>${replyRate}</tr>
        <tr><td>${label2('Time to reply (median)', 'Reply time')}</td>${replyTime}</tr>${rows}</tbody></table></div>
      <p class="fine">Apps with few reviews swing more from week to week. A dash means too few reviews to measure. Replies within minutes are usually automatic, so speed is not the same as help.${flagged.length ? ` * Possible review campaign this week: ${esc(flagged.join(', '))}.` : ''}</p>`;
  }

  function renderRivals() {
    // One compact card per direction: counts in a small table, then at most two quotes, switching talk first.
    const card = (title, list, label) => {
      if (!list.length) return '';
      const quotes = list.slice().sort((a, b) => b.x.switching - a.x.switching)
        .flatMap((o) => o.x.quotes.map((q) => ({ ...q, from: o.from }))).slice(0, 2);
      return `<div class="card table-card"><p class="others">${esc(title)}</p><table>
        <thead><tr><th>${label}</th><th class="num">Reviews</th><th class="num">About switching</th></tr></thead>
        <tbody>${list.map((o) => `<tr><td>${esc(o.name)}</td><td class="num">${o.x.reviews}</td><td class="num">${o.x.switching}</td></tr>`).join('')}</tbody></table>
        ${quotes.map((q) => `<blockquote class="quote">“${esc(q.text)}”<small>${q.stars}-star review of ${esc(q.from)}, ${day(q.day)}</small></blockquote>`).join('')}</div>`;
    };
    const mine = (focus.rivals || []).filter((x) => x.reviews > 0).map((x) => ({ name: x.name, x, from: focus.name }));
    const aboutUs = comp.apps.filter((a) => a.key !== focus.key)
      .map((a) => ({ name: a.name, x: (a.rivals || []).find((x) => x.rival === focus.key), from: a.name }))
      .filter((o) => o.x && o.x.reviews > 0).sort((a, b) => b.x.reviews - a.x.reviews);
    const html = card(`In ${focus.name} reviews, users name these apps`, mine, 'App named')
      + card(`In rivals' reviews, users name ${focus.name}`, aboutUs, 'Reviews of');
    $('rivals').innerHTML = html || '<p class="empty">No reviews named a rival in the last 4 weeks.</p>';
  }

  function drawTrend() {
    const box = $('trend'), apps = ordered().filter((a) => a.weekly_trend && a.weekly_trend.length >= 2);
    const mine = apps.find((a) => a.key === focus.key);
    if (!mine) {
      box.innerHTML = '<p class="empty">The trend appears after two full weeks of reviews.</p>';
      $('legend').innerHTML = '';
      return;
    }
    const weeks = mine.weekly_trend.map((w) => w.week_ending);
    const all = apps.flatMap((a) => a.weekly_trend.filter((w) => weeks.includes(w.week_ending)).map((w) => w.avg_rating));
    const W = Math.max(box.clientWidth, 280), H = 168, top = 24, bottom = 32, side = 24;
    const mid = (Math.min(...all) + Math.max(...all)) / 2;
    const span = Math.max(0.6, (Math.max(...all) - Math.min(...all)) * 1.2);   // honest scale: small wiggles look small
    const lo = Math.max(1, mid - span / 2), hi = Math.min(5, lo + span);
    const x = (i) => side + (i * (W - side * 2)) / (weeks.length - 1);
    const y = (v) => top + (1 - (v - lo) / (hi - lo)) * (H - top - bottom);
    const line = (a) => a.weekly_trend.filter((w) => weeks.includes(w.week_ending))
      .map((w) => `${x(weeks.indexOf(w.week_ending)).toFixed(1)},${y(w.avg_rating).toFixed(1)}`).join(' ');
    const every = W < 420 && weeks.length > 6 ? 2 : 1;
    box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Average rating by week, ${esc(focus.name)} against rivals">
      <line class="axis" x1="0" x2="${W}" y1="${H - bottom}" y2="${H - bottom}"/>
      ${apps.filter((a) => a !== mine).map((a) => `<polyline class="rival-line" points="${line(a)}"/>`).join('')}
      <polyline class="line" points="${line(mine)}"/>
      ${mine.weekly_trend.map((w, i) => `<circle class="dot" cx="${x(i)}" cy="${y(w.avg_rating)}" r="4"/>
        ${i % every === 0 || i === weeks.length - 1 ? `<text class="val" x="${x(i)}" y="${y(w.avg_rating) - 12}" text-anchor="middle">${w.avg_rating.toFixed(2)}</text>
        <text x="${x(i)}" y="${H - 8}" text-anchor="middle">${day(w.week_ending)}</text>` : ''}`).join('')}
    </svg>`;
    $('legend').innerHTML = apps.map((a) => `<span class="${a === mine ? 'focus' : ''}"><i></i>${esc(a.short)} ${a.weekly_trend[a.weekly_trend.length - 1].avg_rating.toFixed(2)}</span>`).join('');
  }

  function showError(message) {
    $('page').setAttribute('aria-busy', 'false');
    $('meta').textContent = message;
    $('notice').hidden = true;
    for (const id of ['stats-wrap', 'lead', 'pains-block', 'spike-block', 'compare-block', 'rivals-block', 'trend-block', 'launches-block', 'ideas-block', 'btn-brief', 'btn-share']) show(id, false);
  }

  let resizeTimer;
  addEventListener('resize', () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(() => report && drawTrend(), 150); });

  // ---------- Share: the visitor's own apps, nothing is sent from this site ----------

  $('btn-share').addEventListener('click', () => {
    const panel = $('share-panel');
    panel.hidden = !panel.hidden;
    $('btn-share').setAttribute('aria-expanded', String(!panel.hidden));
    if (panel.hidden) return;
    const url = location.href;
    const ai = report && report.ai && report.ai.status === 'ok' ? report.ai : null;
    const text = ai ? `What ${focus.name} users said this week: ${ai.headline}` : `What ${focus.name} users said this week`;
    $('share-wa').href = `https://wa.me/?text=${encodeURIComponent(`${text} ${url}`)}`;
    $('share-li').href = `https://www.linkedin.com/sharing/share-offsite/?url=${encodeURIComponent(url)}`;
    $('share-x').href = `https://x.com/intent/post?text=${encodeURIComponent(text)}&url=${encodeURIComponent(url)}`;
    $('share-mail').href = `mailto:?subject=${encodeURIComponent(`What ${focus.name} users said this week`)}&body=${encodeURIComponent(`${text}\n\n${url}`)}`;
    $('share-native').hidden = !navigator.share;
    $('share-native').onclick = () => navigator.share({ title: document.title, text, url }).catch(() => {});
    $('share-copy').onclick = async () => {
      try { await navigator.clipboard.writeText(url); $('share-copy').textContent = 'Copied'; }
      catch (e) { $('share-copy').textContent = 'Copy failed'; }
      setTimeout(() => { $('share-copy').textContent = 'Copy link'; }, 1600);
    };
    const probe = typeof File === 'function' ? new File([''], 'a.pdf', { type: 'application/pdf' }) : null;
    $('share-pdf').hidden = !(ai && navigator.canShare && probe && navigator.canShare({ files: [probe] }));
    $('share-pdf').onclick = async () => {
      try {
        const blob = await (await fetch($('btn-brief').href)).blob();
        await navigator.share({ files: [new File([blob], $('btn-brief').getAttribute('download'), { type: 'application/pdf' })], title: document.title });
      } catch (e) { /* the visitor closed the share sheet */ }
    };
  });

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

  // ---------- Start ----------

  (async () => {
    try {
      comp = await getJSON('/data/compare.json');
    } catch (e) {
      console.error('Comparison failed to load:', e);
      showError("Couldn't load the reports. Check your connection and refresh the page.");
      return;
    }
    $('company').innerHTML = comp.apps.map((a) => `<option value="${a.key}">${esc(a.name)}</option>`).join('');
    $('company').addEventListener('change', (e) => { setFocus(e.target.value); loadFocus(); });
    setFocus(new URLSearchParams(location.search).get('app'));
    loadFocus();
  })();
})();
