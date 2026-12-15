"""Pre-compute Almog Health Index (1-10) for products in data/ingredients.src.json.

Runs on the Ubuntu server (e.g. via ubuntu_pipeline.py) using GEMINI_API_KEY.
Scores only products that have ingredient text and are missing a score or whose
ingredient text hash changed, then saves via catalog.save() (updating both
data/ingredients.src.json and docs/data/ingredients.json).
"""
import argparse
import hashlib
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import catalog  # noqa: E402

RUBRIC = """אתה מדרג מוצרי מזון לפי "מדד הבריאות של אלמוג" בסולם שלם מ-1 עד 10 על בסיס שם המוצר ורשימת הרכיבים בלבד (הרכיבים מסודרים מהכמות הגבוהה לנמוכה).

סולם הדירוג:
10 - מזון שלם וטבעי לחלוטין: רכיב טבעי אחד בלבד (או 100% רכיבים טבעיים לא מעובדים), ללא מלח, סוכר, שמן או תוספים.
9  - עיבוד מינימלי נקי: 2-4 רכיבים טבעיים ומזוהים בלבד, בעיבוד מכני/מסורתי קל, ללא סוכר מוסף וללא תוספים.
8  - בסיסי ואיכותי: רכיבים טבעיים בעיקרם; מותר מעט מלח, תבלינים או שמן איכותי, ללא סוכר מוסף, קמח לבן או תוספים מלאכותיים.
7  - יומיומי עם פשרה קלה: רוב הרכיבים טבעיים; ייתכן רכיב מעובד קל אחד בסוף הרשימה (כגון מעט סוכר או מייצב טבעי יחיד).
6  - מעובד מתון: שילוב חומרי גלם טובים עם קמח לבן, סוכר באמצע הרשימה, עמילן מעובד או 1-2 תוספים נפוצים.
5  - מעובד בינוני: רשימה בינונית-ארוכה; סוכר, קמח לבן או שמן מזוקק ב-3-4 הרכיבים הראשונים, או שילוב כמה מתחלבים/מייצבים.
4  - אולטרה-מעובד קל: מבוסס בעיקר על רכיבים מזוקקים, או מכיל חומרים משמרים, משפרי טעם (כגון E621/MSG) או ממתיקים מלאכותיים.
3  - אולטרה-מעובד מובהק: רשימה ארוכה עם ריבוי תוספים תעשייתיים, סוכר או שומן רווי/מזוקק בראש הרשימה.
2  - תעשייתי ירוד: מורכב כמעט כולו מסוכרים/סירופים, שומנים מוקשים חלקית, עמילנים וצבעי מאכל.
1  - אולטרה-מעובד קיצוני: מוצר סינתטי כמעט לחלוטין ללא חומר גלם טבעי משמעותי, עתיר סוכר/ממתיקים, כימיקלים וצבעי מאכל.

החזר JSON במבנה מערך של אובייקטים, אובייקט אחד לכל מוצר ברשימה:
[{"gtin": "...", "score": 1-10, "reason": "הסבר קצר של משפט אחד בעברית המבוסס על הרכיבים", "flags": ["עד 3 תגיות קצרות בעברית"]}]
"""


def load_api_key() -> str:
    for var in ("GEMINI_API_KEY", "HEALTH_AI_API_KEY"):
        val = os.environ.get(var, "").strip()
        if val:
            return val
    env_file = ROOT / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() in ("GEMINI_API_KEY", "HEALTH_AI_API_KEY") and v.strip():
                return v.strip().strip("\"\'")
    return ""


def ing_hash(text: str) -> str:
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()[:12]


def call_gemini(api_key: str, model: str, batch: list[dict]) -> list[dict]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    prompt = RUBRIC + "\nמוצרים לדירוג:\n" + json.dumps(batch, ensure_ascii=False)
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=90) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    parsed = json.loads(text)
    if isinstance(parsed, dict) and "items" in parsed:
        parsed = parsed["items"]
    if not isinstance(parsed, list):
        raise ValueError(f"Unexpected JSON shape: {type(parsed)}")
    return parsed


def main() -> int:
    ap = argparse.ArgumentParser(description="Score product ingredients using Almog Health Index (1-10)")
    ap.add_argument("--model", default=os.environ.get("HEALTH_AI_MODEL", "gemini-2.5-flash"))
    ap.add_argument("--batch-size", type=int, default=20)
    ap.add_argument("--limit", type=int, default=0, help="Max products to score in this run (0 = all pending)")
    ap.add_argument("--sleep", type=float, default=0.5, help="Seconds between API calls")
    args = ap.parse_args()

    api_key = load_api_key()
    if not api_key:
        print("score_health: GEMINI_API_KEY not set; skipping health scoring.")
        return 0

    rows = catalog.load()
    pending = []
    for k, r in rows.items():
        rec = r[3]
        if not isinstance(rec, dict) or not rec.get("t"):
            continue
        h_sig = ing_hash(rec["t"])
        if rec.get("h") in range(1, 11) and rec.get("hr") and rec.get("hh") == h_sig:
            continue
        pending.append((k, r[1], rec["t"], h_sig))

    if args.limit > 0:
        pending = pending[:args.limit]

    if not pending:
        print("score_health: all products with ingredients already have up-to-date scores.")
        return 0

    print(f"score_health: scoring {len(pending)} products in batches of {args.batch_size} using {args.model}...")
    scored = 0
    for i in range(0, len(pending), args.batch_size):
        chunk = pending[i:i + args.batch_size]
        batch_payload = [{"gtin": k, "name": name, "ingredients": txt} for k, name, txt, _ in chunk]
        try:
            results = call_gemini(api_key, args.model, batch_payload)
        except (urllib.error.URLError, KeyError, ValueError, json.JSONDecodeError) as e:
            print(f"score_health: batch {i // args.batch_size + 1} failed: {e}", file=sys.stderr)
            break

        by_gtin = {catalog.key(item.get("gtin", "")): item for item in results if isinstance(item, dict)}
        batch_updated = 0
        for k, _, _, h_sig in chunk:
            item = by_gtin.get(k)
            if not item:
                continue
            try:
                sc = int(round(float(item["score"])))
            except (KeyError, TypeError, ValueError):
                continue
            if not (1 <= sc <= 10):
                continue
            reason = str(item.get("reason") or "").strip()
            if not reason:
                continue
            flags = [str(f).strip() for f in (item.get("flags") or []) if str(f).strip()][:3]
            rec = dict(rows[k][3])
            rec["h"] = sc
            rec["hr"] = reason
            if flags:
                rec["hf"] = flags
            else:
                rec.pop("hf", None)
            rec["hh"] = h_sig
            rows[k][3] = rec
            batch_updated += 1
            scored += 1

        if batch_updated:
            catalog.save(rows)
        print(f"score_health: batch {i // args.batch_size + 1} -> +{batch_updated} (total {scored}/{len(pending)})")
        if i + args.batch_size < len(pending) and args.sleep > 0:
            time.sleep(args.sleep)

    print(f"score_health: finished, scored {scored} products.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
