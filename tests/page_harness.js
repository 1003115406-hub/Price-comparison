const fs=require('fs'),vm=require('vm'),path=require('path'),crypto=require('crypto');
const [,, html, dir, outFile]=process.argv;
const src=fs.readFileSync(html,'utf8');
const script=src.match(/<script>([\s\S]*)<\/script>/)[1];
const els={};
function el(id){ return els[id]||(els[id]={id,value:'',checked:false,innerHTML:'',textContent:'',dataset:{},style:{},
  classList:{toggle(){},add(){},remove(){},contains(){return false}},addEventListener(){},querySelectorAll(){return []},querySelector(){return null},focus(){}}); }
const store=new Map();
const ctx={console,setTimeout,Promise,
 document:{getElementById:el,querySelectorAll:()=>[],querySelector:()=>null},
 localStorage:{getItem:k=>store.has(k)?store.get(k):null,setItem:(k,v)=>store.set(k,String(v)),removeItem:k=>store.delete(k)},
 history:{replaceState(){}},location:{hash:'',pathname:'/',search:''},
 fetch:async u=>{ const f=path.join(dir,u); if(!fs.existsSync(f)) return {ok:false,status:404,json:async()=>{throw 0}};
   const t=fs.readFileSync(f,'utf8'); return {ok:true,status:200,json:async()=>JSON.parse(t)}; }};
ctx.window=ctx; vm.createContext(ctx);
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{
  vm.runInContext(script+`\n;globalThis.__x={get ALL(){return ALL_ITEMS},get STORES(){return STORES},get CMP(){return CMP},get ING(){return ING},runSearch,renderCompare,renderCmpList,drawIngList,ensureIng,toggleBasketItem,renderBasketSheet,syncBasketUI,setView,cmpPair,isLocalProduct,showGtin};`,ctx);
  const X=ctx.__x;
  for(let i=0;i<400;i++){ await sleep(50); const ok=vm.runInContext("(typeof LOADED==='undefined'? ALL_ITEMS.length>0 : (STORES.length>0 && LOADED.size===STORES.length))",ctx); if(ok) break; } await sleep(200);
  await X.ensureIng();
  const local = X.ALL.find(x=>X.isLocalProduct(x.gtin));
  if(!local) throw new Error('Branch-local products were not imported');
  el('qInput').value = local.name; el('commonOnly').checked = false; X.runSearch();
  const localHtml = el('resultsArea').innerHTML;
  if(!localHtml.includes(`data-gtin="${local.gtin}"`) || !localHtml.includes('ללא ברקוד')) throw new Error('Local product is not searchable or lacks its no-barcode label');
  el('commonOnly').checked = true; X.runSearch();
  if(el('resultsArea').innerHTML.includes(`data-gtin="${local.gtin}"`)) throw new Error('A branch-local product leaked into common-only results');
  el('qInput').value = ''; el('commonOnly').checked = false;
  const out={}; const put=(k,v)=>out[k]=crypto.createHash('md5').update(String(v)).digest('hex')+':'+String(v).length;
  out.badge=el('countBadge').textContent;
  const raw={};
  const queries=['חלב','קולה','ביצים','לחם',"קוטג'",'שמן זית','טונה','אורז','שוקולד','נוטלה','ביסלי','קפה נמס','מים','פסטה','7290','80135463','תפוח','גבינה צהובה','xyz','יוגורט 5%','סוכר','מלח','חומוס','שניצל','עוף'];
  for(const q of queries) for(const sort of ['rel','spread','price_asc','name']) for(const common of [false,true]){
    el('qInput').value=q; el('sortSelect').value=sort; el('commonOnly').checked=common;
    X.runSearch(); put(`s|${q}|${sort}|${common}`,el('resultsArea').innerHTML);
  }
  // basket
  for(const g of X.ALL.filter(x=>Object.keys(x.prices).length).slice(0,3000).filter((_,i)=>i%250===0).map(x=>x.gtin)) X.toggleBasketItem(g);
  X.syncBasketUI(); put('bar',el('basketBarSub').textContent+el('basketBarTitle').textContent);
  X.renderBasketSheet(); put('sheet',el('basketTotals').innerHTML+el('basketItemsList').innerHTML);
  // compare
  const n=X.STORES.length;
  const cmpIdx=[...new Set([0,1,Math.floor(n/3),Math.floor(2*n/3),n-2,n-1].filter(i=>i>=0&&i<n))];
  for(const a of cmpIdx) for(const b of cmpIdx){ if(a===b) continue;
    X.CMP.ai=a;X.CMP.bi=b;X.CMP.shared=null;X.CMP.built=false;X.CMP.tab='a';X.CMP.q='';X.CMP.limit=50;
    X.renderCompare(); put(`c|${a}|${b}|sum`,el('compareView').innerHTML);
    for(const tab of ['a','b','e']) for(const sort of ['diff','pct','name']){ X.CMP.tab=tab;X.CMP.sort=sort;X.CMP.limit=100000;X.renderCmpList(); put(`c|${a}|${b}|${tab}|${sort}`,el('cmpList').innerHTML); }
  }
  // ingredients
  await X.ensureIng(); X.ING.built=false; X.ING.he=false; X.ING.q=''; X.ING.sel=null; X.ING.limit=100000;
  const ingBox=el('ingView'); ingBox.innerHTML='';
  X.drawIng&&0; vm.runInContext('drawIng()',ctx); put('ing|list',el('ingList').innerHTML);
  vm.runInContext('ING.he=true;ING.limit=100000;drawIngList()',ctx); put('ing|he',el('ingList').innerHTML);
  vm.runInContext('ING.he=false;ING.sel="מלח";drawIngList()',ctx); put('ing|sel',el('ingList').innerHTML);
  fs.writeFileSync(outFile,JSON.stringify(out,null,0));
  console.log('keys',Object.keys(out).length,'items',X.ALL.length);
})();
