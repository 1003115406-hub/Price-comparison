// Checks the branch picker additions: freshness badges, online/physical kind, distance ordering, and that the visitor's position is never stored.
// node tests/store_ui_check.js <index.html> <docs dir>
const fs = require('fs'), vm = require('vm'), path = require('path'), assert = require('assert');
const [,, html, dir] = process.argv;
const script = fs.readFileSync(html, 'utf8').match(/<script>([\s\S]*)<\/script>/)[1];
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
const ddmmyyyy = daysAgo => { const d = new Date(); d.setDate(d.getDate() - daysAgo);
  return String(d.getDate()).padStart(2,'0') + '.' + String(d.getMonth()+1).padStart(2,'0') + '.' + d.getFullYear(); };

(async () => {
  run(script);
  for(let i = 0; i < 200 && !run("typeof STORES!=='undefined' && STORES.length>0"); i++) await sleep(50);

  // freshness thresholds (whole days)
  const fr = d => run(`freshness(${JSON.stringify({file_date: d})})`);
  assert.strictEqual(fr(ddmmyyyy(0)).cls, 'fresh');   assert.strictEqual(fr(ddmmyyyy(0)).text, 'עודכן היום');
  assert.strictEqual(fr(ddmmyyyy(1)).text, 'עודכן אתמול');
  assert.strictEqual(fr(ddmmyyyy(3)).cls, 'aging');   assert.strictEqual(fr(ddmmyyyy(3)).stale, false);
  assert.strictEqual(fr(ddmmyyyy(4)).cls, 'stale');   assert.strictEqual(fr(ddmmyyyy(4)).stale, true);
  assert.strictEqual(fr('').cls, 'aging');            assert.strictEqual(fr('garbage').text, 'תאריך עדכון לא ידוע');
  assert.strictEqual(fr(ddmmyyyy(-1)).cls, 'fresh');  // a file dated "tomorrow" (timezone skew) is not an error

  // distance: Tel Aviv -> Jerusalem is ~54 km as the crow flies
  const d = run('distKm({lat:32.0853,lng:34.7818},{lat:31.7683,lng:35.2137})');
  assert(d > 52 && d < 56, 'haversine off: ' + d);

  // synthetic branches
  const S = [
    {id:'a-1', chain:'a', chain_label:'A', label:'רחוק', city:'באר שבע', address:'x', kind:'physical', lat:31.25, lng:34.79, file_date:ddmmyyyy(0)},
    {id:'a-2', chain:'a', chain_label:'A', label:'קרוב', city:'תל אביב', address:'y', kind:'physical', lat:32.08, lng:34.78, file_date:ddmmyyyy(6)},
    {id:'a-3', chain:'a', chain_label:'A', label:'בלי קואורדינטות', city:'חיפה', address:'z', kind:'physical', file_date:ddmmyyyy(1)},
    {id:'a-4', chain:'a', chain_label:'A', label:'אתר', city:'אינטרנט', address:'a.co.il', kind:'online', lat:32.0, lng:34.8, file_date:ddmmyyyy(0)},
  ];
  run(`STORES = ${JSON.stringify(S)}; SELECTED_STORES = new Set(['a-1']); STORE_UI.open = true; STORE_UI.q = ''; STORE_UI.limit = 30; GEO.pos = null; GEO.err = '';`);

  // without a position: catalogue order, selected first; no distances shown
  run('renderStorePicker()');
  let list = el('storeList').innerHTML;
  assert(list.includes('badge online'), 'online badge missing');
  assert(list.includes('badge stale') && list.includes('נתונים ישנים'), 'stale badge missing');
  assert(!list.includes('מרחק אווירי'), 'distance shown without a position');
  assert.strictEqual(el('nearBtn').hidden, false, 'near-me button should show when branches have coordinates');
  assert(el('storeChips').innerHTML.includes('✓ רחוק'), 'chip missing');
  run("SELECTED_STORES = new Set(['a-2'])"); run('renderStorePicker()');
  assert(el('storeChips').innerHTML.includes('⚠ '), 'stale chip should carry a warning mark');
  assert(el('storeChips').innerHTML.includes('✓ ⚠ קרוב'), 'chip warning in wrong place');
  run("SELECTED_STORES = new Set(['a-4'])"); run('renderStorePicker()');
  assert(el('storeChips').innerHTML.includes('אונליין'), 'online chip missing');

  // with a position near Tel Aviv: nearest first, then no-coords, online last; online never gets a distance
  ctx.navigator = {geolocation:{getCurrentPosition:(ok)=>ok({coords:{latitude:32.0853, longitude:34.7818}})}};
  run('locateMe()');
  const order = run("storeMatches('').map(s=>s.id)");
  assert.deepStrictEqual(Array.from(order), ['a-2','a-1','a-3','a-4'], 'distance order wrong: ' + order);
  list = el('storeList').innerHTML;
  assert(list.includes('מרחק אווירי'), 'distance not displayed');
  assert.strictEqual(run('storeDist(STORES[3])'), null, 'online branch must not have a distance');
  assert(el('nearNote').textContent.includes('לא נשמר'), 'privacy note missing');

  // the position is never persisted
  for(const v of store.values()) assert(!/32\.0853|34\.7818/.test(v), 'position leaked into localStorage');

  // error paths
  run('GEO.pos = null; GEO.err = "";'); delete ctx.navigator; run('locateMe()');
  assert(run('GEO.err').includes('לא תומך'), 'missing geolocation not handled');
  ctx.navigator = {geolocation:{getCurrentPosition:(ok, bad)=>bad({code:1})}}; run('locateMe()');
  assert(run('GEO.err').includes('לא הצלחנו'), 'denied permission not handled'); assert.strictEqual(run('GEO.pos'), null);

  // no branch has coordinates: the button stays hidden
  run(`STORES = ${JSON.stringify(S.map(s => { const c = {...s}; delete c.lat; delete c.lng; return c; }))}; GEO.err=''; renderStorePicker();`);
  assert.strictEqual(el('nearBtn').hidden, true, 'near-me button must hide without coordinates');
  console.log('store_ui_check: all checks passed');
})().catch(e => { console.error('FAIL:', e.message); process.exit(1); });
