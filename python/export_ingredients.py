"""Builds docs/ingredients.json from products.jsonl + manual.jsonl (manual wins)."""
import datetime, json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from fetch_ingredients import load, DB, MAN, ROOT
from ingredients_lib import ingredients

def main():
    auto, manual = load(DB), load(MAN)
    names = {}
    for it in json.loads((ROOT / "docs" / "data.json").read_text(encoding="utf-8"))["items"]:
        names[str(it[0]).lstrip("0")] = it[1]
    stats = {"queried": len(auto), "manual": len(manual)}
    for r in auto.values(): stats[r["status"]] = stats.get(r["status"], 0) + 1
    products = {}
    for g, r in {**auto, **manual}.items():
        if r.get("status", "found") != "found" or not r.get("text"): continue
        ings = ingredients(r["text"])
        if not ings: continue
        products[g] = {"n": r.get("name") or names.get(g.lstrip("0"), g), "l": r.get("lang", "he"),
                       "t": r["text"], "i": ings, "s": r.get("source", "manual")}
    out = {"generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "stats": stats, "products": products}
    (ROOT / "docs" / "ingredients.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print("exported", len(products), "products with ingredients | stats:", stats)

if __name__ == "__main__":
    main()
