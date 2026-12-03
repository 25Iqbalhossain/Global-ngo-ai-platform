/* Analytic report – frontend.
 * Pure browser JS, no build step. Talks to the FastAPI backend:
 *   GET  /api/examples?grouped=true (landing question)
 *   POST /api/report {text, lang, use_llm}
 * All parsing, SQL and report formatting happens on the server (in the chosen report language);
 * this file only renders. UI chrome strings live in UI below.
 * The page shows only the question box, a submit button and the report (SQA, 2026-11-17): no example
 * chips, status bar, "understood" chips or SQL panel. Report language: Bangla; ?lang=en for English.
 */
'use strict';

const API_BASE = window.NGO_API_BASE || '';        // same origin by default; set window.NGO_API_BASE to point elsewhere
const DEBOUNCE_MS = 250;
const BN = '০১২৩৪৫৬৭৮৯';
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const $ = id => document.getElementById(id);

const UI = {
  bn: {
    title: 'অ্যানালিটিক রিপোর্ট', submit: 'সাবমিট করুন',
    placeholder: 'যেমন: কক্সবাজারের এনজিওতে কর্মরত বিদেশী বিশেষজ্ঞদের তালিকা, প্রকল্প অনুসারে',
    loading: 'রিপোর্ট লোড হচ্ছে…',
    fetchErr: m => `সার্ভার থেকে রিপোর্ট আনা যায়নি (${m})। API চালু আছে কিনা দেখুন।`,
    sqlErr: 'এই প্রশ্নের SQL চালানো যায়নি: ', view: 'দেখুন',
    startTyping: 'টাইপ শুরু করুন; চেনা শব্দগুলো রঙিন হবে', parsed: 'পার্স:',
    unknown: n => `· ${n}টি শব্দ বোঝা যায়নি (ডটেড)`,
    desc: ' · বড় থেকে ছোট', chartTop: n => `চার্টে শীর্ষ ১৫টি; সব ${n}টি নিচের টেবিলে।`, share: 'অংশ', total: 'মোট',
    pivotTrunc: c => `${c}-এর শীর্ষ ১০টি কলাম দেখানো হয়েছে।`, serial: 'ক্রম', noRows: 'এই শর্তে কোনো রেকর্ড নেই।',
    records: 'রেকর্ড', firstRows: n => `প্রথম ${n}টি সারি দেখানো হয়েছে। শর্ত যোগ করে সংকুচিত করুন।`,
    grouped: 'গ্রুপ করা তালিকা', barChart: 'বার চার্ট', colChart: 'সময় অনুসারে কলাম চার্ট', partial: ' (অসম্পূর্ণ)',
    crore: ' কো', monthChars: 4,
    details: 'বিস্তারিত', ovMore: n => `আরও ${n}টি সারি আছে: বিস্তারিত দেখুন।`,
    tryAi: 'এআই দিয়ে চেষ্টা করুন', aiWorking: 'এআই উত্তর তৈরি করছে… (কয়েক সেকেন্ড লাগতে পারে)',
  },
  en: {
    title: 'Analytic Report', submit: 'Submit',
    placeholder: 'e.g. foreign experts working in NGOs in Cox\'s Bazar, by project',
    loading: 'Loading report…',
    fetchErr: m => `Could not load the report from the server (${m}). Check that the API is running.`,
    sqlErr: 'The SQL for this question failed: ', view: 'View',
    startTyping: 'Start typing; recognised words are coloured', parsed: 'Parsed:',
    unknown: n => `· ${n} word(s) not understood (dotted)`,
    desc: ' · largest first', chartTop: n => `Chart shows the top 15; all ${n} are in the table below.`, share: 'Share', total: 'Total',
    pivotTrunc: c => `Showing the top 10 ${c} columns.`, serial: '#', noRows: 'No records match these conditions.',
    records: 'Records', firstRows: n => `Showing the first ${n} rows. Add conditions to narrow it down.`,
    grouped: 'Grouped list', barChart: 'Bar chart', colChart: 'Column chart over time', partial: ' (incomplete)',
    crore: ' cr', monthChars: 3,
    details: 'Details', ovMore: n => `${n} more rows: open the details.`,
    tryAi: 'Try with AI', aiWorking: 'AI is writing an answer… (may take a few seconds)',
  },
};

// Bangla by default; the language switch was removed from the page, ?lang=en still gives English reports
const lang = new URLSearchParams(location.search).get('lang') === 'en' ? 'en' : 'bn';
const T = () => UI[lang];
const D = s => lang === 'bn' ? String(s).replace(/\d/g, d => BN[d]) : String(s);   // digits for UI chrome

let lastReport = null;
let inflight = null;
let timer = null;

/* ---------------- API ---------------- */
async function api(path, body) {
  const opt = body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {};
  if (body) { inflight?.abort(); inflight = new AbortController(); opt.signal = inflight.signal; }
  const r = await fetch(API_BASE + path, opt);
  if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
  return r.json();
}

/* useLlm: allow the server's optional LLM fallback (System 2) for this request. Only Enter, the submit
   button and the "try with AI" button pass true; the debounced run while typing never does. */
async function runQuery(useLlm = false) {
  const text = $('q').value, want = lang;
  $('report').classList.add('busy');
  if (useLlm && lastReport?.llm_available && lastReport.engine === 'rules' && lastReport.notice && lastReport.text === text) {
    $('report').insertAdjacentHTML('beforeend', `<div class="ins info" id="ai-wait"><p>${esc(T().aiWorking)}</p></div>`);
  }
  try {
    const rep = await api('/api/report', { text, lang: want, use_llm: useLlm });
    if ($('q').value !== text || lang !== want) return;   // a newer request will render
    lastReport = rep;
    render(rep);
  } catch (e) {
    if (e.name === 'AbortError') return;
    $('report').innerHTML = `<div class="err">${esc(T().fetchErr(e.message))}</div>`;
  } finally {
    $('report').classList.remove('busy');
    $('ai-wait')?.remove();
  }
}

/* ---------------- language ---------------- */
function applyLang() {
  document.documentElement.lang = lang;
  document.querySelectorAll('[data-i18n]').forEach(el => { el.textContent = T()[el.dataset.i18n]; });
  $('q').placeholder = T().placeholder;
  document.title = T().title;
}

/* ---------------- render ---------------- */
function render(rep) {
  renderEcho(rep);
  let h = `<div><h2 class="rtitle">${esc(rep.title)}</h2><div class="rmeta">${esc(rep.meta)}</div></div>`;
  if (rep.notice) {
    const ai = rep.llm_available && rep.text.trim() ? `<button id="try-ai">${esc(T().tryAi)}</button>` : '';
    $('report').innerHTML = h + `<div class="ins warn"><p>${esc(rep.notice)}</p>${ai}</div>`;
    $('try-ai')?.addEventListener('click', () => runQuery(true));
    return;
  }
  if (rep.error) {
    $('report').innerHTML = h + `<div class="err">${esc(T().sqlErr)}${esc(rep.error)}</div>`;
    return;
  }
  h += '<div class="kpis">' + rep.kpis.map(k =>
    `<div class="kpi${k.hero ? ' hero' : ''}"><div class="l">${esc(k.label)}</div><div class="v">${esc(k.value)}${k.unit ? ` <span style="font-size:18px">${esc(k.unit)}</span>` : ''}</div></div>`).join('') + '</div>';
  h += `<p class="narr">${rep.narrative}</p>`;          // server escapes dynamic values; only <b> tags
  if (rep.insights.length) {
    h += '<div class="insights">' + rep.insights.map(x =>
      `<div class="ins ${esc(x.severity)}"><p>${x.html}</p>${x.add ? `<button data-add="${esc(x.add)}">${esc(T().view)}</button>` : ''}</div>`).join('') + '</div>';
  }
  const b = rep.body;
  if (b.type === 'group') h += renderGroup(b);
  else if (b.type === 'pivot') h += renderPivot(b);
  else if (b.type === 'list') h += renderList(b);
  else if (b.type === 'glist') h += renderGList(b);
  else if (b.type === 'overview') h += renderOverview(b);
  $('report').innerHTML = h;
  $('report').querySelectorAll('[data-details]').forEach(btn => btn.onclick = () => {
    $('q').value = btn.dataset.details;           // the section's own question: opens the full report
    autosize(); runQuery(); window.scrollTo({ top: 0, behavior: 'smooth' });
  });
  $('report').querySelectorAll('[data-add]').forEach(btn => btn.onclick = () => {
    $('q').value = ($('q').value.trim() + ' ' + btn.dataset.add).trim();
    autosize(); runQuery();
  });
}

function renderEcho(rep) {
  const el = $('echo');
  if (!rep.text.trim()) { el.innerHTML = `<span class="lbl">${esc(T().startTyping)}</span>`; return; }
  let h = `<span class="lbl">${esc(T().parsed)}</span>` + rep.echo.map(t => `<span class="tk ${esc(t.kind)}" title="${esc(t.kind)}">${esc(t.text)}</span>`).join('');
  const unk = rep.spec.unknown_words.length;
  if (unk) h += `<span class="lbl" style="margin-left:6px">${esc(T().unknown(D(unk)))}</span>`;
  el.innerHTML = h;
}

function measureCells(row) { return row.display.map(d => `<td class="num">${esc(d)}</td>`).join(''); }

function renderGroup(b) {
  const grain = !!b.grain;
  const chartRows = grain ? b.rows : b.rows.slice(0, 15);
  let h = `<section class="panel"><h3>${esc(b.measures[0].label)}${grain ? '' : esc(T().desc)}</h3><div class="chart">${grain ? colChart(chartRows, b) : barChart(chartRows)}</div>`;
  if (!grain && b.rows.length > 15) h += `<div class="more">${esc(T().chartTop(D(b.rows.length)))}</div>`;
  h += '</section><section class="panel tablewrap"><table><thead><tr>' +
    `<th>${esc(b.group_label)}</th>${b.measures.map(m => `<th class="num">${esc(m.label)}</th>`).join('')}${b.show_share ? `<th class="num">${esc(T().share)}</th>` : ''}</tr></thead><tbody>`;
  for (const r of b.rows) {
    h += `<tr><td>${esc(r.label)}</td>${measureCells(r)}${b.show_share ? `<td class="num">${D(r.share.toFixed(1))}%</td>` : ''}</tr>`;
  }
  return h + '</tbody></table></section>';
}

function renderPivot(b) {
  return `<section class="panel"><h3>${esc(b.row_label)} × ${esc(b.col_label)} · ${esc(b.measure)}</h3>${pivotTable(b)}</section>`;
}

function pivotTable(b) {
  let h = `<div class="tablewrap"><table><thead><tr><th>${esc(b.row_label)}</th>` +
    b.cols.map(c => `<th class="num">${esc(c)}</th>`).join('') + `<th class="num">${esc(T().total)}</th></tr></thead><tbody>`;
  for (const r of b.rows) {
    h += `<tr><td>${esc(r.label)}</td>` + r.cells.map(c =>
      `<td class="heat" style="background:color-mix(in srgb,var(--accent) ${Math.round(c.heat * 55)}%,transparent)">${esc(c.d)}</td>`).join('') +
      `<td class="num"><b>${esc(r.total)}</b></td></tr>`;
  }
  h += '</tbody></table></div>';
  if (b.truncated) h += `<div class="more">${esc(T().pivotTrunc(b.col_label))}</div>`;
  return h;
}

/* management overview: one compact panel per section; "Details" runs the section's question */
function renderOverview(b) {
  return '<div class="ov-grid">' + b.sections.map(s => {
    const x = s.body;
    let inner;
    if (x.type === 'group' && x.rows.length) inner = `<div class="chart">${x.grain ? colChart(x.rows, x, 420) : barChart(x.rows, 420)}</div>`;
    else if (x.type === 'pivot' && x.rows.length) inner = pivotTable(x);
    else if (x.type === 'list' && x.rows.length) inner = `<div class="tablewrap"><table>${listHead(x.columns)}<tbody>${x.rows.map((r, i) => listRow(i + 1, r, x.columns)).join('')}</tbody></table></div>`;
    else inner = `<div class="empty">${esc(T().noRows)}</div>`;
    return `<section class="panel ov"><h3><span>${esc(s.title)}</span><button class="copy" data-details="${esc(s.question)}">${esc(T().details)}</button></h3>` +
      `<div class="ov-sub">${esc(s.subtitle)}${s.meta ? ' · ' + esc(s.meta) : ''}</div>${inner}` +
      (s.more > 0 ? `<div class="more">${esc(T().ovMore(D(s.more)))}</div>` : '') + '</section>';
  }).join('') + '</div>';
}

function listHead(cols) {
  return `<thead><tr><th class="num">${esc(T().serial)}</th>` + cols.map(c => `<th class="${c.numeric ? 'num' : ''}">${esc(c.label)}</th>`).join('') + '</tr></thead>';
}
function listRow(i, row, cols) {
  return `<tr><td class="num">${D(i)}</td>` + row.map((v, j) => `<td class="${cols[j].numeric ? 'num' : ''}">${esc(v)}</td>`).join('') + '</tr>';
}

function renderList(b) {
  if (!b.rows.length) return `<div class="panel empty">${esc(T().noRows)}</div>`;
  const show = Math.min(b.rows.length, 120);
  let h = `<section class="panel"><h3>${esc(T().records)} <span>${D(show)} / ${D(b.total)}</span></h3><div class="tablewrap"><table>${listHead(b.columns)}<tbody>`;
  b.rows.slice(0, show).forEach((r, i) => { h += listRow(i + 1, r, b.columns); });
  h += '</tbody></table></div>';
  if (b.rows.length > show) h += `<div class="more">${esc(T().firstRows(D(show)))}</div>`;
  return h + '</section>';
}

function renderGList(b) {
  if (!b.groups.length) return `<div class="panel empty">${esc(T().noRows)}</div>`;
  let h = `<section class="panel"><h3>${esc(T().grouped)} <span>${D(b.total)}</span></h3><div class="tablewrap"><table>${listHead(b.columns)}<tbody>`;
  for (const g of b.groups) {
    const cnt = b.unit ? `${D(g.count)} ${esc(b.unit)}` : D(g.count);
    h += `<tr class="grp"><td colspan="${b.columns.length + 1}">${esc(g.header)} <span style="font-weight:400">(${cnt})</span></td></tr>`;
    g.rows.forEach((r, i) => { h += listRow(i + 1, r, b.columns); });
  }
  return h + '</tbody></table></div></section>';
}

/* ---------------- charts (inline SVG, colours from CSS tokens) ---------------- */
/* W = drawing width; the overview uses a narrower canvas so text stays readable in half-width panels */
function barChart(rows, W = 640) {
  const lw = Math.round(W * .3), rh = 26, top = 6, H = top + rows.length * rh + 6, maxCh = Math.round(lw / 7.3);
  const mx = Math.max(...rows.map(r => r.values[0]), 1);
  const sc = v => (W - lw - 90) * v / mx;
  let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(T().barChart)}">`;
  rows.forEach((r, i) => {
    const y = top + i * rh, w = Math.max(2, sc(r.values[0]));
    const lab = r.label.length > maxCh ? r.label.slice(0, maxCh - 1) + '…' : r.label;
    s += `<text x="${lw - 8}" y="${y + 16}" text-anchor="end">${esc(lab)}</text>` +
      `<rect class="bar" x="${lw}" y="${y + 4}" width="${w}" height="${rh - 10}" rx="3"></rect>` +
      `<text x="${lw + w + 6}" y="${y + 16}" class="ax">${esc(r.display[0])}</text>`;
  });
  return s + '</svg>';
}

function colChart(rows, b, W = 640) {
  const H = W * .375, l = 54, bot = 30, t = 14, r = 10;
  const mx = Math.max(...rows.map(x => x.values[0]), 1);
  const nice = Math.pow(10, Math.floor(Math.log10(mx)));
  const ymax = Math.ceil(mx / nice) * nice;
  const bw = (W - l - r) / rows.length;
  const y = v => t + (H - t - bot) * (1 - v / ymax);
  const money = b.measures[0].money;
  let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(T().colChart)}"><g class="grid">`;
  for (let k = 0; k <= 4; k++) {
    const v = ymax * k / 4;
    s += `<line x1="${l}" x2="${W - r}" y1="${y(v)}" y2="${y(v)}"></line><text class="ax" x="${l - 6}" y="${y(v) + 4}" text-anchor="end">${money ? D((v / 1e7).toFixed(0)) + T().crore : D(Math.round(v))}</text>`;
  }
  s += '</g>';
  const every = Math.ceil(rows.length / 14);
  rows.forEach((x, i) => {
    const v = x.values[0], bx = l + i * bw + bw * .15;
    s += `<rect class="bar${x.partial ? ' partial' : ''}" x="${bx}" y="${y(v)}" width="${bw * .7}" height="${H - bot - y(v)}" rx="2"><title>${esc(x.label)}: ${esc(x.display[0])}${x.partial ? esc(T().partial) : ''}</title></rect>`;
    if (i % every === 0) {
      const p = x.label.split(' ');
      const lab = b.grain === 'month' && p.length > 1 ? p[0].slice(0, T().monthChars) + ' ' + p[1].slice(2) : x.label;
      s += `<text class="ax" x="${bx + bw * .35}" y="${H - bot + 16}" text-anchor="middle">${esc(lab)}</text>`;
    }
    if (rows.length <= 12 && bw >= 44) s += `<text x="${bx + bw * .35}" y="${y(v) - 5}" text-anchor="middle" class="ax">${esc(x.display[0])}</text>`;
  });
  return s + '</svg>';
}

/* ---------------- boot ---------------- */
function autosize() { const q = $('q'); q.style.height = 'auto'; q.style.height = q.scrollHeight + 'px'; }
function submit() { clearTimeout(timer); runQuery(true); }

window.addEventListener('DOMContentLoaded', async () => {
  const q = $('q');
  applyLang();
  q.addEventListener('input', () => { autosize(); clearTimeout(timer); timer = setTimeout(runQuery, DEBOUNCE_MS); });
  q.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit(); } });
  $('qform').addEventListener('submit', e => { e.preventDefault(); submit(); });

  try {
    // landing page: the management summary in the reader's language
    const groups = await api('/api/examples?grouped=true');
    q.value = lang === 'en' ? 'management summary' : (groups[0]?.items[0] || '');
  } catch (_) { /* API down: runQuery below shows the error */ }
  autosize();
  runQuery();
});
