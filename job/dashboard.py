import html
import json
import os
import sys


def build(stats, models=None, dedup=None):
    data = json.dumps({**stats, "models": models, "dedup": dedup}, ensure_ascii=False).replace("</", "<\\/")
    title = "Arabic corpus analysis: ARABIC-RAW-TEXT (riotu-lab)"
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
body{{font-family:system-ui,Segoe UI,Arial,sans-serif;margin:0;background:#f6f7f9;color:#1c2330}}
header{{background:#1f3b57;color:#fff;padding:18px 28px}}
header h1{{margin:0;font-size:22px;font-weight:600}}
header p{{margin:4px 0 0;opacity:.85;font-size:13px}}
main{{padding:22px 28px;max-width:1200px;margin:auto}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:14px;margin-bottom:22px}}
.card{{background:#fff;border-radius:10px;padding:14px 16px;box-shadow:0 1px 3px rgba(0,0,0,.08)}}
.card .k{{font-size:12px;color:#5b6676;text-transform:uppercase;letter-spacing:.04em}}
.card .v{{font-size:24px;font-weight:600;margin-top:4px}}
section{{background:#fff;border-radius:10px;padding:16px 18px;margin-bottom:18px;box-shadow:0 1px 3px rgba(0,0,0,.08)}}
section h2{{font-size:16px;margin:0 0 12px}}
.row{{display:flex;align-items:center;gap:10px;margin:7px 0;font-size:14px}}
.row .lbl{{width:200px;flex:none}}
.bar{{height:16px;background:#3b7bbf;border-radius:3px}}
.row .num{{width:150px;flex:none;text-align:right;color:#425066}}
table{{border-collapse:collapse;width:100%;font-size:14px}}
td,th{{padding:6px 8px;border-bottom:1px solid #e6e9ee;text-align:left}}
th{{color:#5b6676;font-weight:600}}
.note{{font-size:12px;color:#5b6676;margin-top:8px}}
.sample{{direction:rtl;text-align:right;font-size:15px;padding:6px 0;border-bottom:1px solid #eef0f3}}
.stack{{display:flex;height:26px;border-radius:4px;overflow:hidden;margin:6px 0}}
.stack div{{height:100%}}
.legend span{{display:inline-block;margin-right:14px;font-size:13px}}
select,input{{font:inherit;padding:4px 8px;border:1px solid #b9c1cc;border-radius:6px;background:#fff;color:inherit}}
.ctl{{display:flex;flex-wrap:wrap;gap:16px;align-items:center;margin-bottom:12px;font-size:14px}}
.sw{{display:inline-block;width:11px;height:11px;border-radius:2px;margin-right:5px;vertical-align:middle}}
</style></head>
<body>
<header><h1>{html.escape(title)}</h1><p id="sub"></p></header>
<main>
<div class="cards" id="cards"></div>
<section><h2>Character mix</h2><div class="stack" id="mix"></div><div class="legend" id="mixleg"></div></section>
<section><h2>Document classes</h2><div id="classes"></div></section>
<section><h2>Document length (characters)</h2>
<div class="ctl"><label>Minimum length <select id="minlen"></select></label>
<label>Show as <select id="unit"><option value="n">lines</option><option value="p">percent</option></select></label>
<b id="lenout" aria-live="polite"></b></div><div id="lens"></div></section>
<section><h2>Quality filter pass rates</h2><div class="ctl"><label>Rule <select id="rule"></select></label>
<b id="ruleout" aria-live="polite"></b></div><table id="qf"></table>
<div class="note" id="qfnote"></div></section>
<section id="modelsec" hidden><h2>Model comparison</h2>
<div class="ctl"><label>Metric <select id="metric"><option value="f1">F1-score</option><option value="roc_auc">ROC-AUC</option>
<option value="precision">Precision</option><option value="recall">Recall</option><option value="accuracy">Accuracy</option></select></label></div>
<div id="models"></div><div class="note">Labels are built from the length, Arabic-share, digit and link rules.</div></section>
<section><h2>Most frequent Arabic words (sample)</h2>
<div class="ctl"><label>Search <input id="q" dir="rtl" size="12"></label>
<label>Words shown <input id="top" type="range" min="5" max="50" step="5" value="15"> <span id="topn"></span></label></div><table id="words"></table></section>
<section><h2>Sample documents that pass all filters</h2><div id="samples"></div></section>
</main>
<script>
const S = {data};
const fmt = n => Number(n).toLocaleString('en-US');
const pct = x => (100 * x).toFixed(1) + '%';
const gb = b => (b / 1e9).toFixed(2) + ' GB';
document.getElementById('sub').textContent =
  'Source: ' + S.input + ' | Generated ' + S.generated_utc + ' | Runtime ' + S.runtime_seconds + ' s';
const cards = [
  ['Data analysed', gb(S.byte_limit || S.input_bytes)],
  ['Documents (lines)', fmt(S.documents_nonempty_lines)],
  ['Total characters', fmt(S.total_characters)],
  ['Avg chars per doc', fmt(S.avg_chars_per_doc)],
  ['Arabic char share', pct(S.char_mix.arabic_share)],
  ['Docs passing all filters', pct(S.quality_filter.pass_rate.all)],
  S.dedup ? ['Duplicate rate (exact)', pct(S.dedup.duplicate_rate)] : ['Duplicate rate (est.)', pct(S.quality_filter.duplicate_rate_estimate)],
  ['Throughput', S.throughput_mb_s + ' MB/s']
];
document.getElementById('cards').innerHTML = cards.map(([k, v]) =>
  `<div class="card"><div class="k">${{k}}</div><div class="v">${{v}}</div></div>`).join('');

const mix = [['Arabic', S.char_mix.arabic_share, '#2f7d5b'], ['Latin', S.char_mix.latin_share, '#3b7bbf'],
             ['Digits', S.char_mix.digit_share, '#c98a2b']];
const other = Math.max(0, 1 - mix.reduce((a, m) => a + m[1], 0));
mix.push(['Other', other, '#9aa3ae']);
document.getElementById('mix').innerHTML = mix.map(m =>
  `<div style="width:${{(100*m[1]).toFixed(2)}}%;background:${{m[2]}}"></div>`).join('');
document.getElementById('mixleg').innerHTML = mix.map(m =>
  `<span><span class="sw" style="background:${{m[2]}}"></span>${{m[0]}} ${{pct(m[1])}}</span>`).join('');

const cls = S.document_classes, ctot = Object.values(cls).reduce((a, b) => a + b, 0) || 1;
document.getElementById('classes').innerHTML = Object.entries(cls).map(([k, v]) =>
  `<div class="row"><div class="lbl">${{k.replace(/_/g, ' ')}}</div><div class="bar" style="width:${{(60*v/ctot).toFixed(1)}}%"></div><div class="num">${{fmt(v)}} (${{pct(v/ctot)}})</div></div>`).join('');

const el = id => document.getElementById(id);
const bars = (rows, color) => rows.map(([k, w, t, on]) =>
  `<div class="row" style="opacity:${{on === false ? .3 : 1}}"><div class="lbl">${{k}}</div><div class="bar" style="width:${{(60*w).toFixed(1)}}%;background:${{color}}"></div><div class="num">${{t}}</div></div>`).join('');
const lh = S.length_histogram, lmax = Math.max(...lh.map(x => x.count)) || 1, ltot = lh.reduce((a, x) => a + x.count, 0) || 1;
el('minlen').innerHTML = lh.map((x, i) => `<option value="${{i}}">${{x.bin.split(/[-+]/)[0]}}</option>`).join('');
function drawLen() {{
  const from = +el('minlen').value, share = el('unit').value === 'p';
  el('lens').innerHTML = bars(lh.map((x, i) => [x.bin, x.count / lmax, share ? pct(x.count / ltot) : fmt(x.count), i >= from]), '#2f7d5b');
  const kept = lh.slice(from).reduce((a, x) => a + x.count, 0);
  el('lenout').textContent = fmt(kept) + ' lines kept (' + pct(kept / ltot) + ')';
}}
el('minlen').onchange = el('unit').onchange = drawLen; drawLen();

const rules = S.quality_filter.rules, rates = S.quality_filter.pass_rate;
let qf = '<tr><th>Rule</th><th>Meaning</th><th>Pass rate</th></tr>';
for (const k of Object.keys(rules)) qf += `<tr><td>${{k}}</td><td>${{rules[k]}}</td><td>${{pct(rates[k])}}</td></tr>`;
qf += `<tr><td><b>all</b></td><td>all five rules together</td><td><b>${{pct(rates.all)}}</b></td></tr>`;
document.getElementById('qf').innerHTML = qf;
document.getElementById('qfnote').textContent = S.quality_filter.duplicate_note;
el('rule').innerHTML = Object.keys(rules).map(k => `<option value="${{k}}">${{rules[k].replace(/ \\(.*/, '')}}</option>`).join('') + '<option value="all">all five rules</option>';
function drawRule() {{
  const p = rates[el('rule').value], n = S.documents_nonempty_lines;
  el('ruleout').textContent = pct(p) + ' pass, about ' + fmt(Math.round(n * (1 - p) / 1e5) / 10) + ' million lines removed';
}}
el('rule').onchange = drawRule; drawRule();

if (S.models) {{
  el('modelsec').hidden = false;
  const draw = () => {{ const m = el('metric').value;
    el('models').innerHTML = bars(Object.entries(S.models.results).map(([k, v]) => [k.replace('>=', '≥'), v[m], v[m].toFixed(4)]), '#3b7bbf'); }};
  el('metric').onchange = draw; draw();
}}

function drawWords() {{
  const q = el('q').value.trim(), n = +el('top').value;
  el('topn').textContent = n;
  el('words').innerHTML = '<tr><th>Word</th><th>Count</th></tr>' +
    S.top_words_sample.words.filter(([w]) => w.includes(q)).slice(0, n).map(([w, c]) => `<tr><td dir="rtl">${{w}}</td><td>${{fmt(c)}}</td></tr>`).join('') +
    `<tr><td colspan="2" class="note">Counted over the first ${{fmt(S.top_words_sample.sample_docs)}} documents.</td></tr>`;
}}
el('q').oninput = el('top').oninput = drawWords; drawWords();

document.getElementById('samples').innerHTML = S.sample_passing_docs.length ?
  S.sample_passing_docs.map(s => `<div class="sample">${{s.replace(/</g, '&lt;')}}</div>`).join('') :
  '<div class="note">No samples.</div>';
</script>
</body></html>"""


if __name__ == "__main__":
    def load(name):
        return json.load(open(os.path.join(sys.argv[1], name), encoding="utf-8"))
    open(sys.argv[2], "w", encoding="utf-8").write(build(load("stats.json"), load("model_results.json"), load("dedup.json")))
