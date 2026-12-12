const fs = require('fs'), vm = require('vm'), path = require('path'), assert = require('assert');
const [,, html, dir] = process.argv;
const src = fs.readFileSync(html, 'utf8');
const script = src.match(/<script>([\s\S]*)<\/script>/)[1];
const els = {};
function el(id){
  return els[id] || (els[id] = {
    id, value:'', checked:false, innerHTML:'', textContent:'', className:'', dataset:{}, style:{},
    classList:{toggle(){}, add(){}, remove(){}, contains(){return false}},
    addEventListener(){}, querySelectorAll(){return []}, querySelector(){return null}, focus(){}
  });
}
const store = new Map();
const ctx = {
  console, setTimeout, Promise,
  document: {getElementById: el, querySelectorAll: ()=>[], querySelector: ()=>null},
  localStorage: {getItem: k=>store.has(k)?store.get(k):null, setItem:(k,v)=>store.set(k,String(v)), removeItem:k=>store.delete(k)},
  history: {replaceState(){}}, location: {hash:'', pathname:'/', search:''},
  fetch: async u => {
    const f = path.join(dir, u);
    if(!fs.existsSync(f)) return {ok:false, status:404, json: async()=>{throw 0}};
    return {ok:true, status:200, json: async()=>JSON.parse(fs.readFileSync(f, 'utf8'))};
  }
};
ctx.window = ctx;
vm.createContext(ctx);
const sleep = ms => new Promise(r=>setTimeout(r, ms));

(async()=>{
  vm.runInContext(script + '\n;globalThis.__c={get ALL(){return ALL_ITEMS},get STORES(){return STORES},get CATS(){return CATS},ensureCats,setCategory,runSearch};', ctx);
  const C = ctx.__c;
  for(let i=0; i<400; i++){
    await sleep(50);
    if(vm.runInContext('STORES.length>0 && LOADED.size===STORES.length && CATS.loaded', ctx)) break;
  }
  assert(C.CATS.loaded, 'CATS should be loaded');
  assert(C.CATS.list.length >= 10, 'Should have at least 10 categories');
  assert(C.CATS.byGtin.size > 1000, 'Should classify >1000 items');

  // 1. Browse by category without query
  const softIdx = C.CATS.list.findIndex(x=>x.id==='soft_drinks');
  assert(softIdx >= 0, 'soft_drinks exists');
  el('qInput').value = '';
  C.setCategory(softIdx);
  assert(el('resultsArea').innerHTML.includes('משקאות קלים') || el('catBar').innerHTML.includes('active'), 'category bar active');
  assert(el('resultsArea').innerHTML.includes('נמצאו '), 'browse category shows results');

  // 2. Search "קולה" -> suggests משקאות קלים, filtering narrows results
  C.setCategory(softIdx); // toggle off -> null
  el('qInput').value = 'קולה';
  C.runSearch();
  const barHtml = el('catBar').innerHTML;
  assert(barHtml.includes('סנן לפי קטגוריה מוצעת:'), 'suggests category on search');
  assert(barHtml.includes('משקאות קלים'), 'suggests soft_drinks for קולה');
  const allResCount = Number(el('resultsArea').innerHTML.match(/נמצאו ([\d,]+)/)[1].replace(/,/g,''));
  C.setCategory(softIdx);
  const filteredCount = Number(el('resultsArea').innerHTML.match(/נמצאו ([\d,]+)/)[1].replace(/,/g,''));
  assert(filteredCount > 0 && filteredCount <= allResCount, `filtered (${filteredCount}) <= all (${allResCount})`);

  // 3. Search "חומוס" -> suggests סלטים מוכנים
  C.setCategory(null);
  el('qInput').value = 'חומוס';
  C.runSearch();
  assert(el('catBar').innerHTML.includes('סלטים מוכנים'), 'suggests salads for חומוס');

  // 4. Search "לחם" -> suggests לחמים
  el('qInput').value = 'לחם';
  C.runSearch();
  assert(el('catBar').innerHTML.includes('לחמים'), 'suggests breads for לחם');

  console.log('categories_check: all checks passed');
})();
