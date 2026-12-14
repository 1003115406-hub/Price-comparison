// Checks the nationwide branch picker: city/region filter, nearest-branches auto-pick, and the generic page title.
// node tests/store_picker_check.js <index.html> <docs dir>
const fs = require('fs'), vm = require('vm'), path = require('path'), assert = require('assert');
const [,, html, dir] = process.argv;
const src = fs.readFileSync(html, 'utf8');
const script = src.match(/<script>([\s\S]*)<\/script>/)[1];
const els = {};
function el(id){ return els[id] || (els[id] = {id, value:'', checked:false, hidden:false, innerHTML:'', textContent:'', dataset:{}, style:{},
  classList:{toggle(){}, add(){}, remove(){}, contains(){return false}}, addEventListener(){}, querySelectorAll(){return []}, querySelector(){return null}, focus(){}}); }
const store = new Map();
const ctx = {console, setTimeout, Promise,
  document:{getElementById:el, querySelectorAll:()=>[], querySelector:()=>null},
  localStorage:{getItem:k=>store.has(k)?store.get(k):null, setItem:(k,v)=>store.set(k,String(v)), removeItem:k=>store.delete(k)},
  history:{replaceState(){}}, location:{hash:'', pathname:'/', search:''},
  fetch:async u=>{ const f = path.join(dir, u); if(!fs.existsSync(f)) return {ok:false, status:404, json:async()=>{throw 0}};
    const t = fs.readFileSync(f, 'utf8'); return {ok:true, status:200, json:async()=>JSON.parse(t)}; }};
ctx.window = ctx; vm.createContext(ctx);
const run = c => vm.runInContext(c, ctx);
const sleep = ms => new Promise(r => setTimeout(r, ms));
const today = () => { const d = new Date(); return String(d.getDate()).padStart(2,'0') + '.' + String(d.getMonth()+1).padStart(2,'0') + '.' + d.getFullYear(); };

(async () => {
  assert(!/<h1>[^<]*פתח תקווה/.test(src) && !/<title>[^<]*פתח תקווה/.test(src), 'title/heading must not be tied to one city');
  run(script);
  for(let i = 0; i < 200 && !run("typeof STORES!=='undefined' && STORES.length>0"); i++) await sleep(50);
  const t = today();
  const S = [
    {id:'s-1', chain:'s', chain_label:'ש', label:'ש תא', city:'תל אביב', region:'מרכז', kind:'physical', lat:32.08, lng:34.78, file_date:t},
    {id:'r-1', chain:'r', chain_label:'ר', label:'ר תא', city:'תל אביב', region:'מרכז', kind:'physical', lat:32.07, lng:34.79, file_date:t},
    {id:'s-2', chain:'s', chain_label:'ש', label:'ש תא 2', city:'תל אביב', region:'מרכז', kind:'physical', lat:32.09, lng:34.77, file_date:t},
    {id:'s-3', chain:'s', chain_label:'ש', label:'ש חיפה', city:'חיפה', region:'צפון', kind:'physical', lat:32.79, lng:34.99, file_date:t},
    {id:'w-1', chain:'w', chain_label:'ו', label:'ו אונליין', city:'אינטרנט', kind:'online', file_date:t},
  ];
  run(`STORES = ${JSON.stringify(S)}; SELECTED_STORES = new Set(['s-3']); STORE_UI.open = true; STORE_UI.q = ''; STORE_UI.city = ''; STORE_UI.limit = 30; GEO.pos = null; GEO.err = '';`);

  // city list is built from the data and grouped by region when branches carry one
  run('renderStorePicker()');
  let sel = el('cityFilter').innerHTML;
  assert(sel.includes('כל הסניפים (5)'), 'all-country option missing');
  assert(sel.includes('תל אביב (3)') && sel.includes('חיפה (1)'), 'city counts wrong: ' + sel);
  assert(sel.includes('optgroup label="מרכז"') && sel.includes('optgroup label="צפון"'), 'region groups missing');

  // choosing a city narrows the list
  run("STORE_UI.city = 'חיפה'; renderStorePicker()");
  assert.deepStrictEqual(Array.from(run("storeMatches('').map(s=>s.id)")), ['s-3']);
  assert(el('storeMeta').textContent.startsWith('סניף 1'), 'count line wrong: ' + el('storeMeta').textContent);
  assert.strictEqual(el('autoPickBtn').hidden, false);
  assert(el('autoPickBtn').textContent.includes('בחר סניפים בחיפה'), 'button label wrong');
  // a city that disappears from the data falls back to the whole country
  run("STORE_UI.city = 'עיר שנמחקה'; renderStorePicker()");
  assert.strictEqual(run('STORE_UI.city'), '', 'stale city filter was not reset');

  // city pick: one branch per chain first, never an online branch
  run("STORE_UI.city = 'תל אביב'; autoPickStores()");
  let sel2 = Array.from(run('[...SELECTED_STORES].sort()'));
  assert.deepStrictEqual(sel2, ['r-1','s-1','s-2'], 'city pick wrong: ' + sel2);

  // nearest pick: with a position near Haifa the Haifa branch leads, then one per remaining chain
  run("STORE_UI.city = ''; GEO.pos = {lat:32.80, lng:34.99}; autoPickStores()");
  sel2 = Array.from(run('[...SELECTED_STORES]'));
  assert.strictEqual(sel2[0], 's-3', 'nearest branch should come first: ' + sel2);
  assert(sel2.includes('r-1'), 'second chain should be represented: ' + sel2);
  assert(!sel2.includes('w-1'), 'online branch must not be auto-picked');
  assert.strictEqual(sel2.length, 4, 'all physical branches fit under the cap here: ' + sel2);
  assert(el('autoPickBtn').textContent.includes('הקרובים אליי'), 'near-me label wrong: ' + el('autoPickBtn').textContent);

  // the cap is respected
  const many = Array.from({length:12}, (_, i) => ({id:'m-'+i, chain:'c'+(i%3), chain_label:'c', label:'m'+i, city:'באר שבע', kind:'physical', lat:31.2+i/100, lng:34.8, file_date:t}));
  run(`STORES = ${JSON.stringify(many)}; STORE_UI.city=''; GEO.pos=null; STORE_UI.q='באר'; autoPickStores()`);
  assert.strictEqual(run('SELECTED_STORES.size'), run('MAX_ACTIVE'), 'cap not respected');
  assert.strictEqual(new Set(Array.from(run('[...SELECTED_STORES]')).slice(0,3).map(id => many.find(s=>s.id===id).chain)).size, 3, 'chains not diversified first');
  console.log('store_picker_check: all checks passed');
})().catch(e => { console.error('FAIL:', e.message); process.exit(1); });
