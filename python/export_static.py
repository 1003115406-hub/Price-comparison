"""Exports the price data for the website: ONE FILE PER STORE plus a store list.

  <out>/data/stores.json                  the list of stores (label, chain, city, address, item count, file date, file)
  <out>/data/prices/<chain>-<store>.json  {"rows": [[gtin, name, manufacturer, price_agorot, info?], ...]}
      info (only when it has content): {n: name in this store, q: quantity, u: unit, p: unit price (agorot), m: per, w: weighted}

Reads data/prices.db (python/build_db.py) and data/sources.json. Nothing here is committed to git:
the workflow publishes the output straight to GitHub Pages.
Usage: python python/export_static.py [--out _site]"""
import argparse, datetime, json, pathlib, re, sqlite3, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import build_db
import catalog

DROP = (None, "", 0, "0", "0.00", "לא ידוע")


def clean_mfg(m):
    """Same rule as cleanMfg in docs/index.html: trim stray separators; one-character values are dropped."""
    m = re.sub(r"^[\s,.\-–]+|[\s,.\-–]+$", "", m or "").strip()
    return "" if len(m) < 2 else m
dump = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="_site")
    out = pathlib.Path(ap.parse_args().out) / "data"
    (out / "prices").mkdir(parents=True, exist_ok=True)

    con = sqlite3.connect(build_db.ROOT / "data" / "prices.db")
    con.row_factory = sqlite3.Row
    sources = json.loads((build_db.ROOT / "data" / "sources.json").read_text(encoding="utf-8"))
    src_by = {(s["chain"], s["store_id"]): s for s in sources}
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    stores = []
    for st in con.execute("SELECT id, chain, store_id, name, address, city FROM stores ORDER BY id").fetchall():
        src = src_by.get((st["chain"], st["store_id"]), {})
        sid = f'{st["chain"]}-{st["store_id"]}'
        lines = []
        for r in con.execute(
            """
            SELECT p.gtin, p.name, COALESCE(p.manufacturer, '') AS mfg, pr.price_agorot,
                   pr.name AS sname, pr.qty, pr.unit, pr.unit_price_agorot, pr.uom, pr.weighted
            FROM prices pr JOIN products p ON p.gtin = pr.gtin
            WHERE pr.store_pk = ? ORDER BY p.name, p.gtin
            """, (st["id"],)):
            info = {"n": r["sname"] if r["sname"] != r["name"] else "", "q": r["qty"], "u": r["unit"],
                    "p": r["unit_price_agorot"], "m": r["uom"], "w": r["weighted"]}
            info = {k: v for k, v in info.items() if v not in DROP}
            row = [catalog.key(r["gtin"]), r["name"], clean_mfg(r["mfg"]), int(r["price_agorot"])]
            if info:
                row.append(info)
            lines.append(dump(row))
        (out / "prices" / f"{sid}.json").write_text(
            '{"id":%s,"generated_at":%s,"rows":[\n%s\n]}\n' % (dump(sid), dump(now), ",\n".join(lines)), encoding="utf-8")

        meta = {"id": sid, "chain": st["chain"], "chain_label": src.get("chain_label") or st["chain"],
                "store_id": st["store_id"], "label": st["name"] or st["chain"], "address": st["address"] or "",
                "city": st["city"] or "", "item_count": len(lines), "file": f"prices/{sid}.json"}
        if src.get("default"):
            meta["default"] = True
        # date of the price file this store was built from (taken from its file name)
        if src:
            m = re.search(r"-(\d{4})(\d\d)(\d\d)", pathlib.Path(build_db.latest(src) or "").name)
            if m:
                meta["file_date"] = f"{m[3]}.{m[2]}.{m[1]}"
        stores.append(meta)

    (out / "stores.json").write_text('{"generated_at":%s,"stores":%s}\n' % (dump(now), dump(stores)), encoding="utf-8")
    total = sum(s["item_count"] for s in stores)
    print(f"Exported {len(stores)} stores, {total} prices to {out}")


if __name__ == "__main__":
    main()
