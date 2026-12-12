"""Product category classifier for Price-comparison.

Produces docs/data/categories.json from the exported store price files
(docs/data/prices/*.json) plus optional manual/AI overrides in
data/category_overrides.json.

Design goals for future AI / human maintainers:
1. High precision over blind recall: a wrong category in search results is worse
   than an uncategorized item. Every category has explicit include AND exclude
   patterns.
2. Deterministic & fast: runs in <1s on 35k+ items, no network calls.
3. Easy to extend: add a new category dict to CATEGORIES, or add GTIN -> cat_id
   (or GTIN -> null to force-exclude) in data/category_overrides.json.
4. Built-in audit CLI:
     python python/categories.py                  # build docs/data/categories.json
     python python/categories.py --audit          # counts + random samples per category
     python python/categories.py --audit-cat meat # 40 samples for one category
"""
import argparse
import glob
import json
import pathlib
import random
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
PRICES_DIR = ROOT / "docs" / "data" / "prices"
OUT_PATH = ROOT / "docs" / "data" / "categories.json"
OVERRIDES_PATH = ROOT / "data" / "category_overrides.json"

# Order matters: first matching category wins (overrides always take precedence).
CATEGORIES = [
    {
        "id": "soft_drinks",
        "label": "משקאות קלים",
        "include": [
            r"(?:קוקה|פפסי|דיאט|זירו)\s*קולה|\bקולה\b|קוקה\s*קולה|פפסי\s*מקס",
            r"ספרייט|פאנטה|שוופס|קינלי|מירנדה|סבן\s*אפ|7\s*up",
            r"פריגת|תפוזינה|ספרינג(?!\s*רול)|ג'אמפ|קריסטל|טרופית",
            r"נביעות|מי\s*עדן|עין\s*גדי|סן\s*פלגרינו|פרייה|אקווה\s*פנה",
            r"אייס\s*טי|נסטי|פיוז\s*טי|תה\s*קר",
            r"רד\s*בול|מונסטר|אקס\s*אל|\bXL\b|משקה\s*אנרגיה|בלו\s*(?:דיי|לייט|ברי|מאנגו|אנרגיה)",
            r"משקה\s*קל|משקה\s*מוגז|מים\s*מינרליים|מים\s*בטעמים|סודה\s*(?:קלאב|למון|לימון|ליין|טוניק|ג'ינג'ר)",
            r"לימונדה|לימונענע|ענבים\s*מוגז|תפוזים\s*סחוט|מיץ\s*(?:תפוזים|תפוחים|ענבים|אשכוליות|לימון|רימונים|מנגו|אפרסק)",
        ],
        "exclude": [
            r"סודה\s*לשתייה|אבקת\s*סודה|ביסלי|בייגלה|צ'יפס|סוכרי|ג'לי|גומי|מסטיק|הובה\s*בובה|ארטיק|קרטיב|שלוק|גלידה",
            r"יין|קברנה|מרלו|שרדונה|ריזלינג|בירה|וודקה|ויסקי|ג'ין|רום|ערק|טקילה|ליקר|שמפניה|קאווה|בלו\s*נאן|בלו\s*נון",
            r"חלב|סויה|שקדים|שיבולת\s*שועל|יוגורט|אקטימל|סירופ|תרכיז|קפסול|תיון|ויסוצקי|קפה|תה\s*(?:ירוק|שחור|צמחים|קמומיל)",
            r"סיגרי|טבק|פילטר|גבינ|שמפו|סבון|קרם|בושם|דאודורנט|מרכך|נוזל\s*כלים|אבקת\s*כביסה",
            r"בקבוק\s*(?:חם|תינוק|שתייה|ספורט|תרמי)|שקיות|שקית|משחת\s*|מברשת\s*|קולגייט",
        ],
    },
    {
        "id": "breads",
        "label": "לחמים",
        "include": [
            r"(?:^|\s)לחם(?:\s|$)|לחם\s*(?:אחיד|פרוס|מלא|כפרי|קל|שיפון|כוסמין|דגנים|שחור|לבן|מחמצת|חמניות|שום|אמריקאי|ציוני|טוסט)",
            r"לחמני(?:ה|ות)|חליות\s*לחמני|לחמניות\s*(?:המבורגר|נקניקיה|שמיניה|כפריות|מתוקות|קשר|שום|כוסמין|חיטה)",
            r"(?:^|\s)פיתה(?:\s|$)|פיתות|פיתה\s*(?:כוסמין|מלאה|קמח|תימנית|דרוזית|עיראקית)",
            r"(?:^|\s)חלה(?:\s|$)|חלה\s*(?:מתוקה|קלועה|לשבת|שבת|כוסמין|מלאה)|חלות(?:\s|$)",
            r"בגט|באגט|ג'בטה|צ'אבטה|פוקאצ'ה|בייגל(?:\s+(?:אמריקאי|ירושלמי|שומשום|מלא)|$)|לאפה|מלוואח",
        ],
        "exclude": [
            r"פירורי\s*לחם|פרורי\s*לחם|קרוטונים|שקדי\s*מרק|גריסיני|פריכיות|קרקר|צנימים|טוסטעים|בייגלה|חטיף\s*פיתה|סלסלת\s*לחם",
            r"טוסטר|מכונת\s*לחם|אופה\s*לחם|סכין\s*ללחם|קרש\s*חיתוך|קופסת\s*לחם|שקית\s*ללחם",
            r"אחלה|אל\s*נחלה|מחלה|נחלה|חליטת|חלבה|חלב\b",
            r"ממרח|חמאה|שוקולד|ריבה|קמח\s*(?:לחם|חלה)|שמרים|אבקת\s*אפייה",
        ],
    },
    {
        "id": "salads",
        "label": "סלטים מוכנים",
        "include": [
            r"(?:^|\s)חומוס\s*(?:אחלה|צבר|מיקי|שמיר|מעדני|ביתי|אסלי|אבו\s*גוש|גליל|מזרח|קרמי|עם\s*טחינה|עם\s*צנובר|עם\s*פול|עם\s*פטריות|מוכן|קלאסי|חלק|ישראלי|עשיר|מסבחה)",
            r"(?:^|\s)(?:צבר|אחלה|מיקי|שמיר)\s+(?:חומוס|טחינה|מטבוחה|חציל|כרוב|טורקי|אבוקדו|סלט|שום|קולסלאו|תפוחי\s*אדמה|ביצים|טונה|איקרה)",
            r"סלט\s*(?:חומוס|טחינה|מטבוחה|חצילים|חציל|כרוב|טורקי|אבוקדו|תפו\"א|תפוחי\s*אדמה|ביצים|טונה|מיונז|קולסלאו|סלק|גזר|קישואים|פלפלים|שום|רוסי|איקרה|דגים|מטיאס|כבד)",
            r"(?:^|\s)(?:מטבוחה|מטבוחציל|מסבחה|סקורדליה|צזיקי|איקרה|באבא\s*גנוש|טבולה)(?:\s|$)",
            r"טחינה\s*(?:מוכנה|ירוקה|מתובלת|אחלה|צבר|מיקי|שמיר)",
            r"חציל(?:ים)?\s*(?:בטחינה|במיונז|קלוי|על\s*האש|רומני|יווני|מטוגן|טבעי|מוכן|פיקנטי)",
        ],
        "exclude": [
            r"גרגירי\s*חומוס|גרגרי\s*חומוס|חומוס\s*(?:יבש|שלם|קפוא|קלוי|במי\s*מלח|מקולף|אורגני\s*יבש|500\s*ג|1\s*ק\"ג)|קמח\s*חומוס|חטיף\s*חומוס|פלאפל",
            r"קערת\s*סלט|מלקחיים|כף\s*לסלט|מייבש\s*חסה|רוטב\s*לסלט|תיבול\s*לסלט|ויניגרט|קרוטונים|שמן\s*זית",
            r"גבינ|שמנת|קוטג'|יוגורט|חלב\b|מרק\s*|שניצל|קפוא",
            r"אבוקדו\s*(?:טרי|בשל|יחידה|ק\"ג)|כרוב\s*(?:לבן|אדום)\s*(?:טרי|חתוך|ק\"ג)|חציל\s*(?:טרי|בלאדי|חממה|ק\"ג)",
        ],
    },
    {
        "id": "poultry",
        "label": "עופות",
        "include": [
            r"עוף\s*(?:טרי|שלם|קפוא|מפורק|מחפוד|לול|גליל|טוב|עטרה|חלק|צלוי)|כרעיים|שוקיים|כנפיים|ירכיים\s*עוף|גרונות\s*עוף|גרון\s*עוף|כבד\s*עוף|לבבות\s*עוף|קורקבנים|גב\s*עוף",
            r"חזה\s*(?:עוף|הודו)|פרגית|פרגיות|שניצל\s*(?:עוף|דק|פילה|טרי|קפוא|וינאי|אמיתי|מאמא\s*עוף|עוף\s*טוב|זוגלובק\s*עוף)",
            r"פילה\s*עוף|טחון\s*עוף|עוף\s*טחון|הודו\s*(?:אדום|לבן|נקבה|זכר|טחון|טרי|קפוא)|שווארמה\s*(?:עוף|הודו|פרגית)",
            r"(?:מאמא\s*עוף|עוף\s*טוב|מילועוף|עוף\s*הגליל|עוף\s*ירושלים|הוד\s*חפר)",
        ],
        "exclude": [
            r"אבקת\s*מרק|תיבול|תבלין|גריל\s*עוף|תערובת\s*ל|רוטב\s*|מרינדה|פירורי",
            r"טבעול|סויה|טופו|תירס|כרובית|ברוקולי|ביונד|צמחי|טבעוני|ללא\s*בשר|תחליף",
            r"חתול|כלב|גולד|פורינה|פדיגרי|מזון\s*ל|חטיף\s*לכלב|דובונים|ביסלי|במבה|צ'יפס",
            r"פסטרמה|נקניק|קבנוס|סלמי|מרק\s*עוף|קניידלך|לבבות\s*דקל",
        ],
    },
    {
        "id": "meat",
        "label": "בשר",
        "include": [
            r"אנטריקוט|סינטה|פילה\s*(?:בקר|מדומה)|שייטל|אסאדו|שפונדרה|בריסקט|אוסובוקו|צלעות\s*(?:בקר|טלה|כבש)|צלי\s*(?:כתף|בקר)",
            r"בשר\s*(?:בקר|טחון|טרי|קפוא|לצלי|לגולש|גולש|טלה|כבש|אדום|כתף|חזה|צאוור|צוואר|שריר|סינטה|ראש)|בקר\s*טחון|עגל\s*טחון",
            r"קבב\s*(?:בקר|רומני|מזרחי|טלה|עגל|קפוא|טרי)|המבורגר\s*(?:בקר|אנגוס|טלה|קפוא|טרי|אדום\s*אדום|טיבון|בלדי|מרינדו)",
            r"נקניקיות\s*(?:בקר|עגל|מרגז|חריפות|צ'וריסו|מרינדו)|כבד\s*בקר|לשון\s*בקר|מוח\s*בקר|שומן\s*(?:כבש|אווז)",
            r"אדום\s*אדום|דבאח|בלדי|טיבון\s*ויל|מרינדו|לה\s*מרשה",
        ],
        "exclude": [
            r"לחמנ|באגט|פיתה|באו\s*באן|טורטיה|פיצה|בורקס|בצק|מאפה|ג'חנון|קובה\s*סלק",
            r"קוקוס|אגוז|בזיליקום|פלפל|כמון|קפה|שקדים|תבלין|תיבול|מלח|סוכר|בשרני",
            r"דג|סלמון|טונה|בקלה|אמנון|מושט|לברק|דניס|בורי|נסיכת|מטיאס|סרדינים|אנשובי",
            r"בקרדי|יין|בירה|חתול|כלב|פורינה|רוטב|מרק|טבעוני|צמחי|ביונד|סויה|טופו",
            r"עוף|הודו|פרגית|פרגיות|שניצל",
        ],
    },
]


def load_overrides() -> dict[str, str | None]:
    if not OVERRIDES_PATH.exists():
        return {}
    raw = json.loads(OVERRIDES_PATH.read_text(encoding="utf-8"))
    return {str(k): v for k, v in raw.items() if not str(k).startswith("_")}


def compile_rules():
    compiled = []
    for cat in CATEGORIES:
        inc = [re.compile(p, re.IGNORECASE) for p in cat["include"]]
        exc = [re.compile(p, re.IGNORECASE) for p in cat["exclude"]]
        compiled.append((cat["id"], cat["label"], inc, exc))
    return compiled


def classify_item(gtin: str, name: str, mfg: str, rules, overrides: dict[str, str | None]) -> str | None:
    if gtin in overrides:
        return overrides[gtin]
    text = f"{name} {mfg}".strip()
    for cid, _label, inc, exc in rules:
        if any(r.search(text) for r in exc):
            continue
        if any(r.search(text) for r in inc):
            return cid
    return None


def load_universe() -> dict[str, tuple[str, str]]:
    items: dict[str, tuple[str, str]] = {}
    for p in sorted(PRICES_DIR.glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        for r in d["rows"]:
            g = str(r[0])
            if g not in items:
                items[g] = (r[1], r[2])
    return items


def build(write: bool = True) -> dict:
    items = load_universe()
    overrides = load_overrides()
    rules = compile_rules()
    cat_index = {cat["id"]: idx for idx, cat in enumerate(CATEGORIES)}
    mapping: dict[str, int] = {}
    counts: dict[str, int] = {cat["id"]: 0 for cat in CATEGORIES}
    by_cat: dict[str, list[tuple[str, str, str]]] = {cat["id"]: [] for cat in CATEGORIES}

    for gtin, (name, mfg) in items.items():
        cid = classify_item(gtin, name, mfg, rules, overrides)
        if cid and cid in cat_index:
            mapping[gtin] = cat_index[cid]
            counts[cid] += 1
            by_cat[cid].append((gtin, name, mfg))

    payload = {
        "c": [[cat["id"], cat["label"]] for cat in CATEGORIES],
        "m": mapping,
    }
    if write:
        OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        OUT_PATH.write_text(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n",
            encoding="utf-8",
        )
    return {"total": len(items), "classified": len(mapping), "counts": counts, "by_cat": by_cat, "payload": payload}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--audit", action="store_true", help="Print counts and sample items per category")
    ap.add_argument("--audit-cat", type=str, default="", help="Print 40 random samples for one category id")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    res = build(write=not (args.audit or args.audit_cat))
    print(f"Universe: {res['total']} items | Classified: {res['classified']} items")
    for cat in CATEGORIES:
        cid = cat["id"]
        print(f"  {cid:12s} ({cat['label']}): {res['counts'][cid]}")

    if args.audit or args.audit_cat:
        rng = random.Random(args.seed)
        targets = [c for c in CATEGORIES if not args.audit_cat or c["id"] == args.audit_cat]
        n_sample = 40 if args.audit_cat else 15
        for cat in targets:
            cid = cat["id"]
            pool = res["by_cat"][cid]
            sample = rng.sample(pool, min(n_sample, len(pool)))
            print(f"\n--- Sample {cid} ({cat['label']}) ---")
            for g, n, m in sample:
                print(f"  {g} | {n}" + (f" [{m}]" if m else ""))
    else:
        print(f"Wrote {OUT_PATH} ({OUT_PATH.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
