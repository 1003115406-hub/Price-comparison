<?php
$pdo = new PDO('sqlite:' . __DIR__ . '/../data/prices.db', null, null, [
    PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
]);

$stores = $pdo->query("
    SELECT s.id, s.chain, s.store_id,
           COALESCE(NULLIF(s.name, ''), s.chain) AS label,
           s.address,
           COUNT(pr.gtin) AS item_count
    FROM stores s
    LEFT JOIN prices pr ON pr.store_pk = s.id
    GROUP BY s.id
    ORDER BY s.id
")->fetchAll(PDO::FETCH_ASSOC);

$allStoreIds = array_map(fn($s) => (int)$s['id'], $stores);
$selectedIds = $allStoreIds;
if (!empty($_GET['stores'])) {
    $reqIds = array_values(array_filter(
        array_map('intval', explode(',', (string)$_GET['stores'])),
        fn($id) => in_array($id, $allStoreIds, true)
    ));
    if ($reqIds) {
        $selectedIds = $reqIds;
    }
}
$selectedStores = array_values(array_filter($stores, fn($s) => in_array((int)$s['id'], $selectedIds, true)));

$totalProducts = (int)$pdo->query("SELECT COUNT(*) FROM products")->fetchColumn();

$q = trim((string)($_GET['q'] ?? ''));
$onlyCommon = (($_GET['common'] ?? '') === '1') && count($selectedIds) > 1;
$sort = (string)($_GET['sort'] ?? 'spread');
$format = (string)($_GET['format'] ?? '');

$items = [];
if ($q !== '') {
    $words = array_values(array_filter(preg_split('/\s+/u', $q) ?: [], fn($w) => $w !== ''));
    $params = [];
    if (count($words) === 1 && preg_match('/^\d{4,}$/', $words[0])) {
        $where = "(ltrim(p.gtin, '0') = ltrim(:g, '0') OR p.gtin LIKE :glike)";
        $params[':g'] = $words[0];
        $params[':glike'] = '%' . $words[0] . '%';
    } else {
        $clauses = [];
        foreach ($words as $idx => $w) {
            $key = ':w' . $idx;
            $clauses[] = "p.name LIKE $key";
            $params[$key] = '%' . $w . '%';
        }
        $where = '(' . implode(' AND ', $clauses) . ')';
    }

    $inPlaceholders = implode(',', array_map('intval', $selectedIds));
    $sql = "
        SELECT p.gtin, p.name, COALESCE(p.manufacturer, '') AS manufacturer,
               pr.store_pk, pr.price_agorot, pr.price_updated
        FROM products p
        JOIN prices pr ON pr.gtin = p.gtin
        WHERE $where AND pr.store_pk IN ($inPlaceholders)
        ORDER BY p.name
        LIMIT 800
    ";
    $st = $pdo->prepare($sql);
    $st->execute($params);

    $grouped = [];
    foreach ($st as $r) {
        $gtin = (string)$r['gtin'];
        if (!isset($grouped[$gtin])) {
            $grouped[$gtin] = [
                'gtin' => $gtin,
                'name' => (string)$r['name'],
                'manufacturer' => (string)$r['manufacturer'],
                'prices' => [],
                'updated' => [],
            ];
        }
        $spk = (int)$r['store_pk'];
        $grouped[$gtin]['prices'][$spk] = (int)$r['price_agorot'];
        if (!empty($r['price_updated'])) {
            $grouped[$gtin]['updated'][$spk] = (string)$r['price_updated'];
        }
    }

    foreach ($grouped as $item) {
        if ($onlyCommon && count($item['prices']) < 2) {
            continue;
        }
        $vals = array_values($item['prices']);
        $minP = min($vals);
        $maxP = max($vals);
        $item['min_price'] = $minP;
        $item['max_price'] = $maxP;
        $item['spread'] = $maxP - $minP;
        $item['store_count'] = count($vals);
        $items[] = $item;
    }

    usort($items, function ($a, $b) use ($sort) {
        if ($sort === 'price_asc') {
            return $a['min_price'] <=> $b['min_price'] ?: strcmp($a['name'], $b['name']);
        }
        if ($sort === 'name') {
            return strcmp($a['name'], $b['name']);
        }
        $c = ($b['store_count'] > 1 ? 1 : 0) <=> ($a['store_count'] > 1 ? 1 : 0);
        if ($c !== 0) return $c;
        $s = $b['spread'] <=> $a['spread'];
        if ($s !== 0) return $s;
        return strcmp($a['name'], $b['name']);
    });

    $items = array_slice($items, 0, 150);
}

if ($format === 'json') {
    if (!headers_sent()) {
        header('Content-Type: application/json; charset=utf-8');
        header('Cache-Control: no-store');
    }
    echo json_encode([
        'query' => $q,
        'count' => count($items),
        'stores' => $selectedStores,
        'items' => $items,
    ], JSON_UNESCAPED_UNICODE);
    exit;
}

$h = fn($s) => htmlspecialchars((string)$s, ENT_QUOTES, 'UTF-8');
$quickTerms = ['חלב', 'קולה', 'ביצים', 'לחם', 'קוטג\'', 'שמן זית', 'טונה', 'אורז', 'במבה'];
?><!doctype html>
<html lang="he" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#0f766e">
<title>השוואת מחירים · פתח תקווה</title>
<style>
:root{
  --bg:#f4f6f8;--card:#ffffff;--ink:#0f172a;--muted:#64748b;--line:#e2e8f0;
  --brand:#0f766e;--brand-soft:#ccfbf1;--win-bg:#ecfdf5;--win-border:#10b981;--win-ink:#065f46;
  --diff-ink:#b91c1c;--radius:14px;
}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
body{
  margin:0;background:var(--bg);color:var(--ink);
  font-family:system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;
  padding-bottom:calc(84px + env(safe-area-inset-bottom));
}
.topbar{
  position:sticky;top:0;z-index:30;background:var(--brand);color:#fff;
  padding:12px 14px 10px;box-shadow:0 2px 10px rgba(15,23,42,.12);
}
.topbar-title{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:10px}
.topbar-title h1{margin:0;font-size:1.1rem;font-weight:700}
.topbar-sub{font-size:.78rem;opacity:.9}
.search-row{display:flex;gap:8px;align-items:center}
.input-wrap{position:relative;flex:1}
.search-input{
  width:100%;height:46px;border:0;border-radius:12px;
  padding:0 14px 0 38px;font-size:16px;background:#fff;color:var(--ink);outline:none;
}
.clear-btn{
  position:absolute;left:8px;top:50%;transform:translateY(-50%);
  width:28px;height:28px;border:0;border-radius:50%;
  background:#e2e8f0;color:#334155;font-size:16px;display:none;align-items:center;justify-content:center;cursor:pointer;
}
.clear-btn.show{display:flex}
.search-btn{
  height:46px;padding:0 16px;border:0;border-radius:12px;
  background:#0f172a;color:#fff;font-size:15px;font-weight:600;cursor:pointer;flex-shrink:0;
}
.chips{display:flex;gap:6px;overflow-x:auto;padding:10px 14px 4px;scrollbar-width:none}
.chips::-webkit-scrollbar{display:none}
.chip{
  flex:0 0 auto;border:1px solid var(--line);background:#fff;color:var(--ink);
  border-radius:999px;padding:7px 13px;font-size:.86rem;cursor:pointer;white-space:nowrap;
}
.chip.active{background:var(--brand);color:#fff;border-color:var(--brand)}
.container{max-width:760px;margin:0 auto;padding:8px 12px 20px}
.store-picker{display:flex;flex-wrap:wrap;gap:6px;margin:4px 0 10px}
.store-pill{
  display:inline-flex;align-items:center;gap:5px;
  border:1px solid var(--line);background:#fff;color:var(--muted);
  border-radius:10px;padding:7px 11px;font-size:.82rem;font-weight:600;cursor:pointer;
}
.store-pill.on{background:var(--brand-soft);border-color:var(--brand);color:#0f172a}
.controls{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px;margin:8px 0 12px}
.toggle-pill{
  display:inline-flex;align-items:center;gap:6px;background:#fff;
  border:1px solid var(--line);border-radius:999px;padding:7px 12px;font-size:.85rem;cursor:pointer;user-select:none;
}
.toggle-pill input{accent-color:var(--brand);width:16px;height:16px;margin:0}
.sort-select{height:36px;border:1px solid var(--line);border-radius:10px;background:#fff;color:var(--ink);padding:0 10px;font-size:.86rem}
.stats-bar{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:8px;margin:8px 0 14px}
.store-stat{background:#fff;border:1px solid var(--line);border-radius:12px;padding:10px 12px}
.store-stat-name{font-size:.84rem;font-weight:700}
.store-stat-meta{font-size:.76rem;color:var(--muted);margin-top:2px}
.results-meta{font-size:.84rem;color:var(--muted);margin:0 0 10px}
.card{background:var(--card);border:1px solid var(--line);border-radius:var(--radius);padding:12px;margin-bottom:10px}
.card-head{display:flex;justify-content:space-between;align-items:flex-start;gap:10px}
.card-title{font-size:1rem;font-weight:700;line-height:1.35}
.card-meta{font-size:.76rem;color:var(--muted);margin-top:2px}
.add-btn{
  flex-shrink:0;border:1px solid var(--brand);background:#fff;color:var(--brand);
  border-radius:10px;padding:7px 11px;font-size:.82rem;font-weight:700;cursor:pointer;
}
.add-btn.in-basket{background:var(--brand);color:#fff}
.price-list{margin-top:10px;display:flex;flex-direction:column;gap:6px}
.price-row{
  display:flex;align-items:center;justify-content:space-between;gap:8px;
  padding:8px 10px;border-radius:10px;background:#f8fafc;border:1px solid transparent;
}
.price-row.win{background:var(--win-bg);border-color:var(--win-border)}
.price-row.na{opacity:.55}
.store-label{font-size:.86rem;font-weight:600;display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.win-badge{font-size:.7rem;font-weight:700;background:#10b981;color:#fff;padding:2px 7px;border-radius:999px}
.price-val{text-align:left;white-space:nowrap}
.price-main{font-size:1rem;font-weight:800}
.price-row.win .price-main{color:var(--win-ink)}
.price-diff{display:block;font-size:.72rem;color:var(--diff-ink);font-weight:600}
.empty-box{background:#fff;border:1px dashed #cbd5e1;border-radius:var(--radius);padding:24px 16px;text-align:center;color:var(--muted)}
.basket-bar{
  position:fixed;left:0;right:0;bottom:0;z-index:40;background:#0f172a;color:#fff;
  padding:10px 14px calc(10px + env(safe-area-inset-bottom));
  display:none;align-items:center;justify-content:space-between;gap:10px;cursor:pointer;
}
.basket-bar.show{display:flex}
.basket-bar-info{font-size:.9rem;line-height:1.3}
.basket-bar-sub{font-size:.76rem;color:#94a3b8}
.basket-open-btn{background:var(--brand);color:#fff;border:0;border-radius:10px;padding:9px 14px;font-size:.86rem;font-weight:700}
.modal-backdrop{position:fixed;inset:0;z-index:50;background:rgba(15,23,42,.55);display:none;align-items:flex-end;justify-content:center}
.modal-backdrop.open{display:flex}
.sheet{width:100%;max-width:760px;max-height:85vh;overflow-y:auto;background:#fff;border-radius:18px 18px 0 0;padding:16px 14px 24px}
.sheet-head{display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid var(--line);padding-bottom:10px;margin-bottom:12px}
.sheet-head h2{margin:0;font-size:1.08rem}
.sheet-close{border:0;background:#f1f5f9;border-radius:10px;padding:6px 12px;font-size:.9rem;cursor:pointer}
.basket-totals{display:flex;flex-direction:column;gap:8px;margin-bottom:14px}
.basket-store-row{display:flex;justify-content:space-between;align-items:center;padding:10px 12px;border-radius:12px;border:1px solid var(--line);background:#f8fafc}
.basket-store-row.best{background:var(--win-bg);border-color:var(--win-border)}
.basket-item{display:flex;justify-content:space-between;align-items:center;gap:8px;padding:8px 0;border-bottom:1px solid var(--line)}
.qty-ctrl{display:flex;align-items:center;gap:6px}
.qty-btn{width:30px;height:30px;border:1px solid var(--line);background:#fff;border-radius:8px;font-size:1rem;font-weight:700;cursor:pointer}
.clear-basket-btn{margin-top:12px;width:100%;padding:10px;border:1px solid #fecaca;background:#fef2f2;color:#b91c1c;border-radius:10px;font-weight:700;cursor:pointer}
</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-title">
    <h1>השוואת מחירים · פתח תקווה</h1>
    <span class="topbar-sub"><?= number_format($totalProducts) ?> מוצרים</span>
  </div>
  <form class="search-row" id="searchForm" method="get">
    <div class="input-wrap">
      <input class="search-input" id="qInput" name="q" type="search" enterkeyhint="search"
             value="<?= $h($q) ?>" placeholder="חפש מוצר או ברקוד..." autocomplete="off">
      <button type="button" class="clear-btn <?= $q !== '' ? 'show' : '' ?>" id="clearBtn" aria-label="נקה">×</button>
    </div>
    <button class="search-btn" type="submit">חפש</button>
  </form>
</header>

<div class="chips" id="quickChips">
  <?php foreach ($quickTerms as $term): ?>
    <button type="button" class="chip <?= $q === $term ? 'active' : '' ?>" data-q="<?= $h($term) ?>"><?= $h($term) ?></button>
  <?php endforeach; ?>
</div>

<main class="container">
  <div class="store-picker" id="storePicker" aria-label="בחירת סופרים להשוואה">
    <?php foreach ($stores as $s): $on = in_array((int)$s['id'], $selectedIds, true); ?>
      <button type="button" class="store-pill <?= $on ? 'on' : '' ?>" data-store="<?= (int)$s['id'] ?>"><?= $on ? '✓ ' : '+ ' ?><?= $h($s['label']) ?></button>
    <?php endforeach; ?>
  </div>
  <div class="controls">
    <label class="toggle-pill">
      <input type="checkbox" id="commonOnly" <?= $onlyCommon ? 'checked' : '' ?>>
      <span>רק מוצרים ב-2+ סניפים</span>
    </label>
    <select class="sort-select" id="sortSelect" aria-label="מיון">
      <option value="spread" <?= $sort === 'spread' ? 'selected' : '' ?>>פער מחיר גבוה תחילה</option>
      <option value="price_asc" <?= $sort === 'price_asc' ? 'selected' : '' ?>>מחיר נמוך לגבוה</option>
      <option value="name" <?= $sort === 'name' ? 'selected' : '' ?>>לפי א-ב</option>
    </select>
  </div>

  <div id="resultsArea">
    <?php if ($q === ''): ?>
      <div class="stats-bar">
        <?php foreach ($selectedStores as $s): ?>
          <div class="store-stat">
            <div class="store-stat-name"><?= $h($s['label']) ?></div>
            <div class="store-stat-meta"><?= number_format((int)$s['item_count']) ?> מחירים מעודכנים</div>
          </div>
        <?php endforeach; ?>
      </div>
      <div class="empty-box">בחר סופרים למעלה והקלד שם מוצר או ברקוד, או לחץ על אחד המוצרים המהירים.</div>
    <?php elseif (!$items): ?>
      <div class="empty-box">לא נמצאו מוצרים התואמים לחיפוש "<?= $h($q) ?>" בסופרים שנבחרו.</div>
    <?php else: ?>
      <p class="results-meta">נמצאו <?= count($items) ?> מוצרים</p>
      <?php foreach ($items as $item):
          $minP = $item['min_price'];
          $hasCompare = count($item['prices']) > 1;
      ?>
      <article class="card" data-gtin="<?= $h($item['gtin']) ?>">
        <div class="card-head">
          <div>
            <div class="card-title"><?= $h($item['name']) ?></div>
            <div class="card-meta"><?= $item['manufacturer'] !== '' ? $h($item['manufacturer']) . ' · ' : '' ?><?= $h($item['gtin']) ?></div>
          </div>
          <button type="button" class="add-btn" onclick="toggleBasketItem('<?= $h($item['gtin']) ?>')">+ לסל</button>
        </div>
        <div class="price-list">
          <?php foreach ($selectedStores as $s):
              $p = $item['prices'][$s['id']] ?? null;
              $isWin = ($p !== null && $p === $minP && $hasCompare);
              $diff = ($p !== null && $hasCompare && $p > $minP) ? ($p - $minP) : 0;
          ?>
            <div class="price-row <?= $p === null ? 'na' : ($isWin ? 'win' : '') ?>">
              <span class="store-label">
                <?= $h($s['label']) ?>
                <?php if ($isWin): ?><span class="win-badge">הכי זול</span><?php endif; ?>
              </span>
              <span class="price-val">
                <span class="price-main"><?= $p === null ? 'לא במלאי' : number_format($p / 100, 2) . ' ₪' ?></span>
                <?php if ($diff > 0): ?><span class="price-diff">+<?= number_format($diff / 100, 2) ?> ₪</span><?php endif; ?>
              </span>
            </div>
          <?php endforeach; ?>
        </div>
      </article>
      <?php endforeach; ?>
    <?php endif; ?>
  </div>
</main>

<div class="basket-bar" id="basketBar">
  <div>
    <div class="basket-bar-info" id="basketBarTitle">🛒 0 מוצרים בסל</div>
    <div class="basket-bar-sub" id="basketBarSub">לחץ להשוואת סל הקניות בין הסניפים</div>
  </div>
  <button type="button" class="basket-open-btn">השווה סל</button>
</div>

<div class="modal-backdrop" id="basketModal">
  <div class="sheet" role="dialog" aria-label="סל קניות">
    <div class="sheet-head">
      <h2>השוואת סל קניות</h2>
      <button type="button" class="sheet-close" id="closeBasketBtn">סגור</button>
    </div>
    <div class="basket-totals" id="basketTotals"></div>
    <div id="basketItemsList"></div>
    <button type="button" class="clear-basket-btn" id="clearBasketBtn">נקה את כל הסל</button>
  </div>
</div>

<script>
const STORES = <?= json_encode($stores, JSON_UNESCAPED_UNICODE) ?>;
let SELECTED_STORES = new Set(<?= json_encode(array_map('strval', $selectedIds), JSON_UNESCAPED_UNICODE) ?>);
let CURRENT_ITEMS = <?= json_encode($items, JSON_UNESCAPED_UNICODE) ?>;
const BASKET_KEY = 'price_comp_basket_v1';

function loadBasket(){ try{return JSON.parse(localStorage.getItem(BASKET_KEY)||'{}')}catch{return {}} }
function saveBasket(b){ localStorage.setItem(BASKET_KEY, JSON.stringify(b)); }
function esc(s){ return String(s).replace(/[&<>"']/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
function fmt(a){ return (a/100).toFixed(2) + ' ₪'; }
function activeStores(){ return STORES.filter(s=>SELECTED_STORES.has(String(s.id))); }

function renderStorePicker(){
  const el = document.getElementById('storePicker');
  el.innerHTML = STORES.map(s=>{
    const id = String(s.id);
    const on = SELECTED_STORES.has(id);
    return `<button type="button" class="store-pill ${on?'on':''}" data-store="${esc(id)}">${on?'✓ ':'+ '}${esc(s.label)}</button>`;
  }).join('');
  el.querySelectorAll('.store-pill').forEach(btn=>{
    btn.addEventListener('click', ()=>{
      const id = btn.dataset.store;
      if(SELECTED_STORES.has(id)){
        if(SELECTED_STORES.size <= 1) return;
        SELECTED_STORES.delete(id);
      } else {
        SELECTED_STORES.add(id);
      }
      renderStorePicker();
      runLiveSearch();
      syncBasketUI();
    });
  });
}

function toggleBasketItem(gtin){
  const b = loadBasket();
  if(b[gtin]) delete b[gtin];
  else{
    const it = CURRENT_ITEMS.find(x=>x.gtin===gtin);
    if(!it) return;
    b[gtin] = {gtin:it.gtin, name:it.name, manufacturer:it.manufacturer||'', qty:1, prices:it.prices||{}};
  }
  saveBasket(b);
  syncBasketUI();
}
function changeQty(gtin, d){
  const b = loadBasket();
  if(!b[gtin]) return;
  b[gtin].qty += d;
  if(b[gtin].qty<=0) delete b[gtin];
  saveBasket(b);
  syncBasketUI();
  renderBasketSheet();
}
function computeStoreTotals(basket){
  const items = Object.values(basket);
  return activeStores().map(s=>{
    let total=0, missing=0;
    for(const it of items){
      const p = it.prices ? it.prices[s.id] : null;
      if(p===undefined || p===null) missing+=1;
      else total += p*(it.qty||1);
    }
    return {id:s.id, label:s.label, total, missing};
  });
}
function syncBasketUI(){
  const b = loadBasket();
  const keys = Object.keys(b);
  document.querySelectorAll('.card[data-gtin]').forEach(c=>{
    const btn = c.querySelector('.add-btn');
    if(!btn) return;
    const inB = Boolean(b[c.dataset.gtin]);
    btn.classList.toggle('in-basket', inB);
    btn.textContent = inB ? '✓ בסל' : '+ לסל';
  });
  const bar = document.getElementById('basketBar');
  if(!keys.length){ bar.classList.remove('show'); return; }
  bar.classList.add('show');
  const units = keys.reduce((s,k)=>s+(b[k].qty||1),0);
  const totals = computeStoreTotals(b);
  const complete = totals.filter(s=>s.missing===0);
  const best = (complete.length?complete:totals).sort((a,b)=>a.total-b.total)[0];
  document.getElementById('basketBarTitle').textContent = `🛒 ${units} מוצרים בסל`;
  document.getElementById('basketBarSub').textContent = best
    ? `הזול ביותר: ${best.label} (${fmt(best.total)}${best.missing?`, חסרים ${best.missing}`:''})`
    : 'לחץ להשוואת סל הקניות';
}
function renderBasketSheet(){
  const b = loadBasket();
  const items = Object.values(b);
  const tEl = document.getElementById('basketTotals');
  const lEl = document.getElementById('basketItemsList');
  if(!items.length){ tEl.innerHTML='<div class="empty-box">הסל ריק.</div>'; lEl.innerHTML=''; return; }
  const totals = computeStoreTotals(b).sort((a,b)=>(a.missing-b.missing)||(a.total-b.total));
  const bestId = totals[0]?.id;
  tEl.innerHTML = totals.map(t=>`
    <div class="basket-store-row ${t.id===bestId?'best':''}">
      <div>
        <strong>${esc(t.label)}</strong>
        ${t.missing>0?`<div style="font-size:.76rem;color:#b91c1c">חסרים ${t.missing} מוצרים בסניף</div>`:''}
      </div>
      <div style="font-size:1.05rem;font-weight:800">${fmt(t.total)}</div>
    </div>
  `).join('');
  lEl.innerHTML = items.map(it=>`
    <div class="basket-item">
      <div style="font-size:.9rem;font-weight:600">${esc(it.name)}</div>
      <div class="qty-ctrl">
        <button type="button" class="qty-btn" onclick="changeQty('${esc(it.gtin)}',-1)">−</button>
        <span>${it.qty||1}</span>
        <button type="button" class="qty-btn" onclick="changeQty('${esc(it.gtin)}',1)">+</button>
      </div>
    </div>
  `).join('');
}
function renderResults(data){
  CURRENT_ITEMS = data.items || [];
  const stores = data.stores || activeStores();
  const area = document.getElementById('resultsArea');
  if(!data.query){
    area.innerHTML = `<div class="empty-box">בחר סופרים למעלה והקלד שם מוצר או ברקוד, או לחץ על אחד המוצרים המהירים.</div>`;
    syncBasketUI();
    return;
  }
  if(!CURRENT_ITEMS.length){
    area.innerHTML = `<div class="empty-box">לא נמצאו מוצרים התואמים לחיפוש "${esc(data.query)}" בסופרים שנבחרו.</div>`;
    syncBasketUI();
    return;
  }
  const cards = CURRENT_ITEMS.map(item=>{
    const prices = item.prices || {};
    const hasCompare = Object.keys(prices).length > 1;
    const minP = item.min_price;
    const rows = stores.map(s=>{
      const p = prices[s.id] !== undefined ? prices[s.id] : null;
      const isWin = p!==null && p===minP && hasCompare;
      const diff = (p!==null && hasCompare && p>minP) ? (p-minP) : 0;
      return `
        <div class="price-row ${p===null?'na':(isWin?'win':'')}">
          <span class="store-label">${esc(s.label)}${isWin?'<span class="win-badge">הכי זול</span>':''}</span>
          <span class="price-val">
            <span class="price-main">${p===null?'לא במלאי':fmt(p)}</span>
            ${diff>0?`<span class="price-diff">+${fmt(diff)}</span>`:''}
          </span>
        </div>`;
    }).join('');
    return `
      <article class="card" data-gtin="${esc(item.gtin)}">
        <div class="card-head">
          <div>
            <div class="card-title">${esc(item.name)}</div>
            <div class="card-meta">${item.manufacturer?esc(item.manufacturer)+' · ':''}${esc(item.gtin)}</div>
          </div>
          <button type="button" class="add-btn" onclick="toggleBasketItem('${esc(item.gtin)}')">+ לסל</button>
        </div>
        <div class="price-list">${rows}</div>
      </article>`;
  }).join('');
  area.innerHTML = `<p class="results-meta">נמצאו ${CURRENT_ITEMS.length} מוצרים</p>${cards}`;
  syncBasketUI();
}

let searchTimer = null;
async function runLiveSearch(){
  const q = document.getElementById('qInput').value.trim();
  const common = document.getElementById('commonOnly').checked ? '1' : '0';
  const sort = document.getElementById('sortSelect').value;
  document.getElementById('clearBtn').classList.toggle('show', q.length>0);

  const params = new URLSearchParams();
  if(q) params.set('q', q);
  if(common==='1') params.set('common', '1');
  if(sort!=='spread') params.set('sort', sort);
  if(SELECTED_STORES.size < STORES.length) params.set('stores', [...SELECTED_STORES].join(','));
  const qs = params.toString();
  history.replaceState(null, '', qs ? ('?' + qs) : location.pathname);

  document.querySelectorAll('.chip').forEach(ch=>ch.classList.toggle('active', ch.dataset.q===q));

  const apiParams = new URLSearchParams(params);
  apiParams.set('format', 'json');
  const res = await fetch('?' + apiParams.toString());
  const data = await res.json();
  renderResults(data);
}

document.getElementById('qInput').addEventListener('input', ()=>{
  clearTimeout(searchTimer);
  searchTimer = setTimeout(runLiveSearch, 220);
});
document.getElementById('searchForm').addEventListener('submit', e=>{ e.preventDefault(); runLiveSearch(); });
document.getElementById('clearBtn').addEventListener('click', ()=>{
  document.getElementById('qInput').value='';
  runLiveSearch();
  document.getElementById('qInput').focus();
});
document.getElementById('commonOnly').addEventListener('change', runLiveSearch);
document.getElementById('sortSelect').addEventListener('change', runLiveSearch);
document.querySelectorAll('.chip').forEach(ch=>ch.addEventListener('click',()=>{
  document.getElementById('qInput').value = ch.dataset.q;
  runLiveSearch();
}));
const modal = document.getElementById('basketModal');
document.getElementById('basketBar').addEventListener('click',()=>{renderBasketSheet();modal.classList.add('open');});
document.getElementById('closeBasketBtn').addEventListener('click',()=>modal.classList.remove('open'));
modal.addEventListener('click',e=>{if(e.target===modal)modal.classList.remove('open');});
document.getElementById('clearBasketBtn').addEventListener('click',()=>{saveBasket({});syncBasketUI();renderBasketSheet();});

renderStorePicker();
syncBasketUI();
</script>
</body>
</html>
