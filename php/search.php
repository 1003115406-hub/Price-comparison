<?php
// השוואת מחיר: מוצר אחד בשורה, עמודה לכל סניף, הזול מודגש.
$pdo = new PDO('sqlite:' . __DIR__ . '/../data/prices.db', null, null, [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION]);
$stores = $pdo->query("SELECT id, chain, COALESCE(NULLIF(name,''), chain) AS label FROM stores ORDER BY id")->fetchAll(PDO::FETCH_ASSOC);

$q = trim($_GET['q'] ?? '');
$table = [];
if ($q !== '') {
    $st = $pdo->prepare(
        "SELECT p.gtin, p.name, pr.store_pk, pr.price_agorot, pr.price_updated
         FROM products p JOIN prices pr ON pr.gtin = p.gtin
         WHERE p.name LIKE :n OR ltrim(p.gtin,'0') = ltrim(:g,'0')
         ORDER BY p.name LIMIT 600");
    $st->execute([':n' => "%$q%", ':g' => $q]);
    foreach ($st as $r) {
        $table[$r['gtin']]['name'] = $r['name'];
        $table[$r['gtin']]['prices'][$r['store_pk']] = $r['price_agorot'];
    }
}
$h = fn($s) => htmlspecialchars((string)$s, ENT_QUOTES, 'UTF-8');
?><!doctype html>
<html lang="he" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>השוואת מחירים</title>
<style>body{font-family:system-ui,sans-serif;margin:1.5rem}td,th{padding:6px 10px;border-bottom:1px solid #ddd}
.min{font-weight:700;color:#0a7a2f}.na{color:#999}table{border-collapse:collapse}</style></head><body>
<h1>השוואת מחירים</h1>
<form><input name="q" value="<?= $h($q) ?>" placeholder="שם מוצר או ברקוד" size="30"> <button>חפש</button></form>
<?php if ($q !== '' && !$table): ?><p>לא נמצאו מוצרים.</p><?php elseif ($table): ?>
<table><tr><th>מוצר</th><?php foreach ($stores as $s): ?><th><?= $h($s['label']) ?></th><?php endforeach; ?></tr>
<?php foreach ($table as $gtin => $row):
    $min = min($row['prices']); ?>
<tr><td><?= $h($row['name']) ?></td>
<?php foreach ($stores as $s): $p = $row['prices'][$s['id']] ?? null; ?>
<td class="<?= $p === null ? 'na' : ($p === $min && count($row['prices']) > 1 ? 'min' : '') ?>">
<?= $p === null ? '—' : number_format($p / 100, 2) . ' ₪' ?></td>
<?php endforeach; ?></tr><?php endforeach; ?></table><?php endif; ?>
</body></html>
