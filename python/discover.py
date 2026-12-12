"""One command: finds candidate stores for both branches and saves unambiguous picks to ../stores.json.
Run from an Israeli IP:   python discover.py
Then:                      python run.py
"""
import json, pathlib
import israeli_prices as ilp

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "stores.json"

# chain -> (street needles; ANY one must appear, city needles; ANY one must appear)
TARGETS = {
    "carrefour": (["חפץ חיים", "חפץ-חיים"], ["פתח תקווה", "פתח-תקווה", 'פ"ת', "7900"]),
    "city-market": (["הרצל"], ["פתח תקווה", "פתח-תקווה", 'פ"ת', "7900"]),
}

def text(s):
    return " ".join(filter(None, [s.name, s.address, s.city]))

def main():
    picks, report = {}, []
    for chain, (streets, cities) in TARGETS.items():
        try:
            stores = ilp.get_stores(chain).stores
        except Exception as e:
            report.append(f"[{chain}] FAILED: {e}")
            continue
        in_city = [s for s in stores if any(c in text(s) for c in cities)]
        exact = [s for s in in_city if any(st in text(s) for st in streets)]
        report.append(f"[{chain}] total={len(stores)} petah-tikva={len(in_city)} street-match={len(exact)}")
        street_any = [s for s in stores if any(st in text(s) for st in streets) and s not in in_city]
        for s in street_any:
            report.append(f"   (street only, other city) store_id={s.store_id} | {s.name} | {s.address} | {s.city}")
        for s in in_city:
            mark = "*" if s in exact else " "
            report.append(f" {mark} store_id={s.store_id} | {s.name} | {s.address} | {s.city} | {s.sub_chain_name}")
        if len(exact) == 1:
            picks[chain] = exact[0].store_id
        elif not in_city:
            # city field may be empty: fall back to street only
            loose = [s for s in stores if any(st in text(s) for st in streets)]
            report.append(f"  no city match; street-only candidates: {len(loose)}")
            for s in loose:
                report.append(f"    store_id={s.store_id} | {s.name} | {s.address} | {s.city} | {s.sub_chain_name}")
    OUT.write_text(json.dumps(picks, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n".join(report))
    print("\nauto-selected:", picks or "none (paste this output to Claude)")

if __name__ == "__main__":
    main()
