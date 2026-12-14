"""Build-time cross-store matching fixes. Both functions run on `grouped` from export_static.main():
    grouped[gtin] = [gtin, canonical_name, manufacturer, {store_pk: price_agorot}, {store_pk: info}]
and they are pure functions of the data, so every daily refresh gets the same treatment automatically.

1. merge_weighted_produce():  fruit, vegetables, meat and fish that are sold by weight have no real barcode. Every chain uses its
   own internal code (LOCAL:<chain>:<store>:<code>, or a short PLU), so the same banana ended up as five unrelated products.
   Here per-kg weighed items are grouped by normalized name and get one shared key `LOCAL:produce:<name>`.
2. infer_missing_units(): some files (Freshmarket / Machsanei Lahav) give a quantity with no unit, so size warnings never fired for them.
   The unit is recovered from the product name, the unit-price label or another branch that sells the same barcode.

Guardrails (a wrong merge is worse than no merge): exact normalized-name match only; a store that has two different rows with the same name
is left alone; a group whose prices differ by more than MAX_PRICE_RATIO is not merged (probably different varieties/cuts).
"""
import re
import unicodedata

import normalize

PRODUCE_PREFIX = "LOCAL:produce:"   # reuses the LOCAL: namespace the site already treats as "no barcode", so no front-end change is needed
MAX_PRICE_RATIO = 2.5
MIN_STORES = 2

_QUOTES = re.compile("[\"'`´׳״’‘]")
_NIKUD = re.compile("[\u0591-\u05C7]")
_PUNCT = re.compile(r"[^\w\s]")
# words that only describe presentation, not the product (organic / frozen / skin-on etc. are NOT here on purpose)
_NOISE = {"מובחרת", "מובחר", "טרי", "טריה", "טריים", "טריות", "במשקל", "ארוז", "ארוזה", "קג", "לק", "ק"}
_SINGULAR = {
    "בננות": "בננה", "עגבניות": "עגבניה", "תפוחים": "תפוח", "תפוחי": "תפוח",
    "מלפפונים": "מלפפון", "גזרים": "גזר", "בצלים": "בצל", "לימונים": "לימון",
    "תפוזים": "תפוז", "פלפלים": "פלפל", "קישואים": "קישוא", "חצילים": "חציל",
    "אגסים": "אגס", "אפרסקים": "אפרסק", "שזיפים": "שזיף", "משמשים": "משמש",
    "תותים": "תות", "פטריות": "פטריה", "נקטרינות": "נקטרינה",
}


def produce_name(name):
    s = unicodedata.normalize("NFKC", str(name or ""))
    s = _NIKUD.sub("", _QUOTES.sub("", s))
    s = _PUNCT.sub(" ", s.lower())
    toks = sorted({_SINGULAR.get(t, t) for t in s.split() if t not in _NOISE})
    return " ".join(toks)


def is_per_kg_weighed(info):
    """Weighed item priced per kg. Files that give no unit at all (Lahav) are accepted; an explicit other unit is not."""
    if not info or not info.get("w"):
        return False
    if info.get("f"):
        return info["f"] == "g" and info["z"] == 1000
    return True


def merge_weighted_produce(grouped, report=None):
    cand = {}  # name -> {store_pk: [gtin, ...]}
    for gtin, e in grouped.items():
        if gtin.startswith(PRODUCE_PREFIX):
            continue
        for pk, info in e[4].items():
            if pk in e[3] and is_per_kg_weighed(info):
                key = produce_name(info.get("n") or e[1])
                if key:
                    cand.setdefault(key, {}).setdefault(pk, []).append(gtin)
    merged, skipped = 0, []
    for key, per_store in cand.items():
        usable = {pk: gs[0] for pk, gs in per_store.items() if len(gs) == 1}
        if len(usable) < MIN_STORES:
            continue
        prices = [grouped[g][3][pk] for pk, g in usable.items() if grouped[g][3][pk] > 0]
        if len(prices) < MIN_STORES:
            continue
        if max(prices) / min(prices) > MAX_PRICE_RATIO:
            skipped.append({"name": key, "reason": "price_ratio", "min": min(prices), "max": max(prices)})
            continue
        new = PRODUCE_PREFIX + key.replace(" ", "_")
        names = sorted({(grouped[g][1] or "").strip() for g in usable.values() if grouped[g][1]}, key=len)
        entry = grouped.setdefault(new, [new, names[0] if names else key, "", {}, {}])
        for pk, g in usable.items():
            src = grouped[g]
            entry[3][pk] = src[3].pop(pk)
            inf = src[4].pop(pk, {})
            entry[4][pk] = inf
            if not src[3]:
                del grouped[g]
        merged += 1
    if report is not None:
        report["produce_groups_merged"] = merged
        report["produce_groups_skipped"] = skipped[:50]
        report["produce_groups_skipped_total"] = len(skipped)
    return merged


_PER_LABEL_FAM = {"לליטר": ("ml", 1000), 'לק"ג': ("g", 1000), "ל-100 גרם": ("g", 1), 'ל-100 מ"ל': ("ml", 1)}


def _close(a, b, tol=0.02):
    return a and b and abs(a - b) / max(a, b) <= tol


def infer_missing_units(grouped, report=None):
    """Fill f/z/u for rows that have a quantity but no unit. Returns the number of rows fixed."""
    fixed = 0
    for gtin, e in grouped.items():
        if gtin.startswith(PRODUCE_PREFIX):
            continue
        infos = e[4]
        for pk, info in infos.items():
            q = info.get("q")
            if info.get("f") or not isinstance(q, (int, float)) or q <= 0 or info.get("w"):
                continue
            fam = z = None
            label = _PER_LABEL_FAM.get(info.get("m"))
            nm = normalize.size_from_name(info.get("n") or e[1])
            if label and q <= 30 and label[1] == 1000:
                fam, z = label[0], q * 1000
            elif nm and nm[0] in ("g", "ml") and (_close(q, nm[3]) or _close(q, nm[1])):
                fam, z = nm[0], q
            else:
                for o_pk, o in infos.items():
                    if o_pk != pk and o.get("f") in ("g", "ml") and _close(q, o.get("z")):
                        fam, z = o["f"], q
                        break
            if fam:
                normalize_unit = {"g": ("גרם", "ק\"ג"), "ml": ('מ"ל', "ליטר")}[fam]
                info["f"], info["z"] = fam, int(z) if z == int(z) else z
                info["u"] = normalize_unit[1] if z >= 1000 and z % 1000 == 0 else normalize_unit[0]
                info["q"] = int(z // 1000) if info["u"] == normalize_unit[1] else info["z"]
                fixed += 1
    if report is not None:
        report["units_inferred"] = fixed
    return fixed
