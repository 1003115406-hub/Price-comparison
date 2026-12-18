// Runs the page script against docs/data with a stub DOM and prints / checks "similar products".
// node tests/similar_check.js <index.html> <docs dir> [--print]
// Without --print it only runs the assertions (exit code 1 on failure).
const fs = require('fs'), vm = require('vm'), path = require('path');
const [,, html, dir, flag] = process.argv;
const PRINT = flag === '--print';
const src = fs.readFileSync(html, 'utf8');
const script = src.match(/<script>([\s\S]*)<\/script>/)[1];
const els = {};
function el(id){ return els[id] || (els[id] = {id, value:'', checked:false, innerHTML:'', textContent:'', dataset:{}, style:{},
  classList:{toggle(){}, add(){}, remove(){}, contains(){return false}}, addEventListener(){}, querySelectorAll(){return []}, querySelector(){return null}, focus(){}}); }
const store = new Map();
const ctx = {console, setTimeout, Promise,
  document:{getElementById:el, querySelectorAll:()=>[], querySelector:()=>null},
  localStorage:{getItem:k=>store.has(k)?store.get(k):null, setItem:(k,v)=>store.set(k,String(v)), removeItem:k=>store.delete(k)},
  history:{replaceState(){}}, location:{hash:'', pathname:'/', search:''},
  fetch: async u => { const f = path.join(dir, u); if(!fs.existsSync(f)) return {ok:false, status:404, json:async()=>{throw 0}};
    const t = fs.readFileSync(f, 'utf8'); return {ok:true, status:200, json:async()=>JSON.parse(t)}; }};
ctx.window = ctx; vm.createContext(ctx);
const sleep = ms => new Promise(r => setTimeout(r, ms));
let failed = 0;
const check = (ok, msg) => { if(!ok){ failed++; console.log('FAIL:', msg); } else if(PRINT) console.log('ok  :', msg); };

(async () => {
  vm.runInContext(script + `\n;globalThis.__x={simGuard,ITEMS,STORES,get SEL(){return SELECTED_STORES},similarTo,sizeFromName,simWords,unitPrice,bestPrice,toggleBasketItem,toggleAlt,setAltMode,altMore,renderBasketSheet,swapBasketItem,addAltToBasket,changeQty,loadBasket,ALT,els:null};`, ctx);
  const X = ctx.__x;
  for(let i=0;i<400;i++){ await sleep(50); if(vm.runInContext("STORES.length>0 && LOADED.size===STORES.length", ctx)) break; }
  await sleep(200);
  const sids = [...X.SEL];
  check(sids.length >= 2, 'at least two branches selected (' + sids.join(',') + ')');

  // ---- size parser ----
  const sz = (n, fam, v) => { const r = X.sizeFromName(n); check(r && r.fam===fam && Math.abs(r.v-v)<1e-9, `sizeFromName("${n}") -> ${JSON.stringify(r)} expected ${fam} ${v}`); };
  sz('דיאט קוקה קולה 1.5 ל', 'ml', 1500);
  sz('פפסי קולה 6*1.5 ליטר', 'ml', 9000);
  sz("פפסי קולה 500 מ'ל", 'ml', 500);
  sz('אחלה קולסלאו 500ג', 'g', 500);
  sz('בזיליקום טחון 15 גרם', 'g', 15);
  sz('בקלה טחון 1 ק"ג רוזנ', 'g', 1000);
  sz("5 יח'  לחמניה כפרית", 'u', 5);
  check(X.sizeFromName('חומוס צבר') === null, 'no size in plain name');
  check(X.sizeFromName('3 גבינות פיצה') === null, '"3 גבינות" is not 3 grams');

  // ---- tokens ----
  const w = X.simWords("חלב 3% תנובה 1 ל'");
  check(w.includes('3%') && w.includes('חלב') && !w.includes('1'), 'tokens keep % and drop plain numbers: ' + JSON.stringify(w));

  // ---- alternatives for sample products ----
  const find = re => [...X.ITEMS.values()].filter(i => re.test(i.name) && X.bestPrice(i, sids));
  const COLA = /^קוקה[- ]קולה(?!.*(?:זירו|דל קלוריות|דייט|דיאט)).*1\.5/;   // regular cola, 1.5 L
  const samples = [COLA, /^חלב תנובה 3%/, /חומוס צבר/, /^שמן זית/, /^פסטה/, /^טונה/, /^קוטג/];
  for(const re of samples){
    const base = find(re)[0];
    if(!base){ if(PRINT) console.log('(no item for', re, ')'); continue; }
    const t0 = Date.now();
    const res = X.similarTo(base, sids);
    const ms = Date.now() - t0;
    if(PRINT){
      console.log(`\n== ${base.name} [${base.mfg}] ${JSON.stringify(X.unitPrice(base, sids))}  (${res.length} candidates, ${ms}ms)`);
      for(const r of res.slice(0, 8)) console.log(`  ${r.score.toFixed(2)} ${r.it.name} [${r.it.mfg}] ${r.best.price} pct=${r.pct==null?'-':(r.pct*100).toFixed(0)+'%'}`);
    }
    check(!res.some(r => r.it.gtin === base.gtin), `source not in its own alternatives (${base.name})`);
    check(res.every(r => X.bestPrice(r.it, sids)), `all alternatives have a price in the selected branches (${base.name})`);
    check(res.every((r, i) => i===0 || res[i-1].score >= r.score - 1e-9), `sorted by score (${base.name})`);
    check(ms < 1500, `fast enough: ${ms}ms (${base.name})`);
  }

  // ---- hard separators: sugar-free, diapers, infant formula ----
  const alts = re => { const b = find(re)[0]; if(!b){ if(PRINT) console.log('(skip: no sample item for ' + re + ' in selected stores)'); return null; } return {b, res: X.similarTo(b, sids)}; };
  {
    const r = alts(COLA);
    if(r) check(r.res.length > 0 && r.res.every(a => !X.simGuard(a.it).sugarFree), 'regular cola gets no zero/diet alternatives');
    const z = alts(/^קוקה קולה זירו משקה קולה מוגז דל קלוריות 6/);
    if(z) check(z.res.length > 0 && z.res.every(a => X.simGuard(a.it).sugarFree), 'zero cola gets only sugar-free alternatives: ' + z.res.slice(0,3).map(a=>a.it.name).join(' | '));
  }
  {
    const r = alts(/^חיתולים פרידום דריי 8-12 קילו שלב 4 /);
    const stage = n => (n.match(/שלב\s*(\d\+?)/) || n.match(/מידה\s*(\d\+?)/) || [])[1];
    if(r) check(r.res.every(a => /חיתול/.test(a.it.name) && stage(a.it.name) === '4'), 'diaper stage 4 gets only stage 4 diapers: ' + r.res.map(a=>a.it.name).join(' | '));
    const sw = alts(/חיתולי שחייה/);
    if(sw) check(sw.res.every(a => /שחייה/.test(a.it.name)), 'swim diapers only get swim diapers');
  }
  {
    const r = alts(/^מטרנה צמחית מגיל לידה/);
    if(r){
      check(r.res.length > 0, 'plant formula from birth still has alternatives');
      check(r.res.every(a => /צמחי/.test(a.it.name) && !/שנה ואילך/.test(a.it.name)), 'plant formula from birth: only plant, same stage: ' + r.res.map(a=>a.it.name).join(' | '));
    }
    const d = alts(/^תרכובת מזון לתינוק מטרנה חלבי שלב 1/);
    if(d) check(d.res.length > 0 && d.res.every(a => !/צמחי|שלב\s*[23]|פליטונה/.test(a.it.name)), 'dairy formula stage 1: no plant, no other stage: ' + d.res.map(a=>a.it.name).join(' | '));
    const f = alts(/פליטונה שישיה/);
    if(f) check(f.res.every(a => !X.simGuard(a.it).baby), 'a non-formula item is never offered formula');
    check(!X.simGuard([...X.ITEMS.values()].find(i => /^מטרנה דייסת וניל/.test(i.name))).baby, 'baby cereal is not classified as formula');
  }
  // ---- basket flow: open alternatives, switch mode, swap ----
  {
    const cola = find(COLA)[0];
    check(!!cola, 'cola sample exists in the data (basket flow needs it)');
    if(!cola){ console.log(failed + ' FAILED'); process.exit(1); }
    X.toggleBasketItem(cola.gtin);
    X.changeQty(cola.gtin, 1);                       // qty 2
    X.renderBasketSheet();
    let list = el('basketItemsList').innerHTML;
    check(list.includes('toggleAlt('), 'basket item shows the alternatives link');
    check(!list.includes('alt-panel'), 'panel closed by default');
    X.toggleAlt(cola.gtin);
    list = el('basketItemsList').innerHTML;
    check(list.includes('alt-panel') && list.includes('swapBasketItem('), 'panel opens with swap buttons');
    check(list.includes('הכי דומים') && list.includes('זולים יותר ליחידת מידה'), 'both modes offered');
    X.setAltMode('cheap');
    list = el('basketItemsList').innerHTML;
    const diffs = [...list.matchAll(/alt-diff (good|bad|na)/g)].map(m => m[1]);
    check(diffs.length > 0 && diffs.every(d => d === 'good'), 'cheap mode lists only cheaper-per-unit items: ' + diffs.join(','));
    X.setAltMode('sim');
    const alt = X.similarTo(cola, sids)[0].it;
    X.swapBasketItem(cola.gtin, alt.gtin);
    const b = X.loadBasket();
    check(!b[cola.gtin] && b[alt.gtin] && b[alt.gtin].qty === 2, 'swap replaces the item and keeps the quantity');
    check(X.ALT.open === null, 'panel closes after a swap');
    // swapping onto something already in the basket merges quantities
    X.toggleBasketItem(cola.gtin); const b2 = X.loadBasket();
    X.swapBasketItem(cola.gtin, alt.gtin);
    check(X.loadBasket()[alt.gtin].qty === 3, 'swap onto an item already in the basket adds the quantities');
  }
  console.log(failed ? `${failed} FAILED` : 'all checks passed');
  process.exit(failed ? 1 : 0);
})();
