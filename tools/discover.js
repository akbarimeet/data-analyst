// Runs the pattern finder on any CSV and prints JSON.   Run:  node tools/discover.js file.csv [column to explain]
const fs = require('fs'), path = require('path'), html = fs.readFileSync(path.join(__dirname, '..', 'frontend', 'index.html'), 'utf8');
const part = n => html.slice(html.indexOf(`// <${n}>`), html.indexOf(`// </${n}>`));
const D = new Function(part('analyst-engine') + '\n' + part('discover-engine') + '\nreturn DWDiscover;')();
const L = fs.readFileSync(process.argv[2], 'utf8').trim().split(/\r?\n/).map(l => l.split(',').map(v => v.replace(/^"|"$/g, ''))), h = L[0], rows = L.slice(1).map(r => Object.fromEntries(h.map((k, i) => [k, r[i] ?? '']))); // simple CSV, no commas inside values
const num = v => (v === '' || isNaN(+v) ? null : +v), date = v => (/^\d{4}-\d\d-\d\d/.test(v) ? new Date(v.replace(' ', 'T')) : null), T = {};
h.forEach(k => { const v = rows.map(r => r[k]).filter(Boolean), u = new Set(v); T[k] = v.every(date) ? 'date' : v.every(x => num(x) !== null) && u.size > 2 ? 'num' : 'cat'; });
const x = D.run(rows, h, { type: k => T[k], isId: k => /(^|_)id$/i.test(k), num, date }, process.argv[3] ? { target: process.argv[3] } : {});
const rel = r => ({ t: r.t, e: r.e, p: r.p, r: r.r, H: r.H, x2: r.x2, n: r.n });
console.log(JSON.stringify({ target: x.target && x.target.h, why: x.why.map(w => ({ x: w.x.h, ...rel(w.rel) })), rest: x.rest.map(w => ({ a: w.a.h, b: w.b.h, ...rel(w.rel) })), same: x.same, tests: x.tests,
  rev: x.rev.map(r => ({ t: r.t, a: r.a.h, b: r.b.h, c: r.c.h, r: r.r, w: r.w, hi: r.hi, lo: r.lo, raw: r.raw, adj: r.adj })), seg: x.seg, odd: x.odd }));
