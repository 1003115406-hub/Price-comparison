"""Runs fetch_prices.py using the store_ids saved by discover.py (../stores.json)."""
import json, pathlib
import fetch_prices

picks = json.loads((pathlib.Path(__file__).resolve().parent.parent / "stores.json").read_text(encoding="utf-8"))
fetch_prices.STORES = [(chain, sid) for chain, sid in picks.items()]
fetch_prices.main()
