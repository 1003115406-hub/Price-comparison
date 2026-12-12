"""Step 0: find store_ids by city/street. Usage:
   python find_stores.py carrefour "פתח תקווה" "חפץ חיים"
   python find_stores.py all "פתח תקווה"      # scan every supermarket chain
"""
import sys
import israeli_prices as ilp

def search(chain, *needles):
    try:
        sf = ilp.get_stores(chain)
    except Exception as e:
        print(f"[{chain}] failed: {e}")
        return
    for s in sf.stores:
        text = " ".join(filter(None, [s.name, s.address, s.city]))
        if all(n in text for n in needles):
            print(f"[{chain}] store_id={s.store_id} | {s.name} | {s.address} | {s.city} | {s.sub_chain_name}")

if __name__ == "__main__":
    chain, needles = sys.argv[1], sys.argv[2:]
    chains = [c.slug for c in ilp.list_chains() if c.implemented] if chain == "all" else [chain]
    for c in chains:
        search(c, *needles)
