"""Generate static SEO product pages (docs/p/<gtin>.html), docs/sitemap.xml, and docs/robots.txt.

All internal links inside docs/p/*.html use relative paths (../) so the entire docs/
directory works identically on GitHub Pages and when synced via git to cPanel.
"""
import argparse
import datetime
import html
import json
import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
DATA_DIR = DOCS / "data"
HEALTH_JSON = DATA_DIR / "health.json"
ING_JSON = DATA_DIR / "ingredients.json"
OUT_P = DOCS / "p"
DEFAULT_BASE_URL = "https://1003115406-hub.github.io/Price-comparison"


def ean13(g: str) -> str:
    s = str(g).strip().lstrip("0")
    return s.zfill(13) if len(s) <= 13 else s


def tier_class(score: int) -> str:
    if score >= 8:
        return "high"
    if score >= 5:
        return "mid"
    return "low"


def tier_label(score: int) -> str:
    if score >= 8:
        return "בריא ואיכותי"
    if score >= 5:
        return "מעובד בינוני"
    return "אולטרה-מעובד"


def render_product_page(gtin: str, name: str, mfg: str, ing_text: str, score: int, reason: str, flags: list[str], img: str = "") -> str:
    cls = tier_class(score)
    t_lbl = tier_label(score)
    esc = html.escape
    title = f"{name} – מדד הבריאות של אלמוג ({score}/10)"
    desc = f"מדד הבריאות של אלמוג ל{name}: ציון {score}/10. {reason}"
    flags_html = ""
    if flags:
        flags_html = '<div class="flags">' + "".join(f'<span class="flag">{esc(f)}</span>' for f in flags) + "</div>"
    ing_html = f'<section class="box"><h2>רכיבים</h2><p dir="auto">{esc(ing_text)}</p></section>' if ing_text else ""
    mfg_html = f" · {esc(mfg)}" if mfg else ""
    img = img if isinstance(img, str) and img.startswith(("http://", "https://")) else ""
    img_html = f'<div class="prod-img"><img src="{esc(img)}" alt="{esc(name)}" loading="lazy"></div>' if img else ""
    og_img = f'<meta property="og:image" content="{esc(img)}">' if img else ""

    ld = _safe_json_ld({
        "@context": "https://schema.org",
        "@type": "Product",
        "name": name,
        "gtin13": gtin,
        "brand": {"@type": "Brand", "name": mfg} if mfg else None,
        "description": desc,
        "image": img or None,
    })

    return f"""<!doctype html>
<html lang="he" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="description" content="{esc(desc)}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
{og_img}
<title>{esc(title)}</title>
<script type="application/ld+json">{ld}</script>
<style>
:root{{--bg:#f3ecdd;--card:#fffaf0;--ink:#2e2820;--muted:#7b6f5c;--line:#e2d6bd;--brand:#4b5e2f;--accent:#b5572f;--win-bg:#eaf0d4;--win-border:#7a9a45;--win-ink:#33501b}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);font-family:"Heebo",system-ui,-apple-system,sans-serif;line-height:1.55}}
.wrap{{max-width:720px;margin:0 auto;padding:18px 14px 48px}}
.nav{{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:14px;font-size:.88rem}}
.nav a{{color:var(--brand);font-weight:700;text-decoration:none}}
.nav a:hover{{text-decoration:underline}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:18px;box-shadow:0 2px 10px rgba(74,56,30,.07)}}
h1{{margin:0 0 4px;font-size:1.35rem;line-height:1.35}}
.meta{{font-size:.84rem;color:var(--muted);margin-bottom:12px}}
.badge{{display:inline-flex;align-items:center;gap:6px;font-size:.95rem;font-weight:800;padding:5px 14px;border-radius:999px;border:1px solid transparent}}
.badge.high{{background:var(--win-bg);border-color:var(--win-border);color:var(--win-ink)}}
.badge.mid{{background:#fbf0d2;border-color:#e3c36f;color:#7a4a12}}
.badge.low{{background:#fbebe4;border-color:#e3b4a4;color:#8a2c17}}
.box{{margin-top:14px;padding:12px 14px;border-radius:12px;background:#f7f0e0;border:1px solid var(--line)}}
.box h2{{margin:0 0 6px;font-size:1rem}}
.box p{{margin:0;font-size:.94rem}}
.flags{{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}}
.flag{{font-size:.76rem;font-weight:700;padding:2px 9px;border-radius:999px;background:var(--card);border:1px solid var(--line);color:var(--muted)}}
.cta{{display:inline-block;margin-top:16px;background:var(--brand);color:#fff;text-decoration:none;font-weight:700;padding:10px 16px;border-radius:12px;font-size:.92rem}}
.prod-img{{margin:0 0 12px}}
.prod-img img{{max-width:220px;max-height:220px;object-fit:contain;border-radius:12px;border:1px solid var(--line);background:#f4ebd7;padding:4px}}
.note{{margin-top:16px;font-size:.8rem;color:var(--muted)}}
</style>
</head>
<body>
<main class="wrap">
  <nav class="nav">
    <a href="../index.html">→ חזרה להשוואת מחירים</a>
    <a href="../index.html#health">מדד הבריאות של אלמוג</a>
    <a href="../health.html">איך המדד עובד?</a>
  </nav>
  <article class="card">
    {img_html}
    <h1>{esc(name)}</h1>
    <div class="meta">ברקוד {esc(gtin)}{mfg_html}</div>
    <div><span class="badge {cls}">מדד הבריאות של אלמוג: {score}/10 · {esc(t_lbl)}</span></div>
    <section class="box">
      <h2>למה ניתן ציון {score}/10?</h2>
      <p>{esc(reason)}</p>
      {flags_html}
    </section>
    {ing_html}
    <a class="cta" href="../index.html?p={esc(gtin)}">השווה מחירים למוצר זה בסניפים ←</a>
    <p class="note">מדד הבריאות של אלמוג (1–10) מחושב מראש על בסיס רשימת הרכיבים בלבד ואינו מהווה ייעוץ רפואי או תזונתי.</p>
  </article>
</main>
</body>
</html>
"""


def _safe_json_ld(obj) -> str:
    """Serialize JSON-LD safely for embedding inside a <script> tag."""
    return (
        json.dumps(obj, ensure_ascii=False)
        .replace("</", "<\\/")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="Build static SEO product pages and sitemap.xml")
    ap.add_argument("--base-url", default=os.environ.get("SITE_BASE_URL", DEFAULT_BASE_URL))
    args = ap.parse_args()
    base = args.base_url.rstrip("/")

    health_products = {}
    if HEALTH_JSON.is_file():
        health_products.update(json.loads(HEALTH_JSON.read_text(encoding="utf-8")).get("products", {}))

    ing_by_gtin = {}
    if ING_JSON.is_file():
        for r in json.loads(ING_JSON.read_text(encoding="utf-8")).get("items", []):
            g = ean13(r[0])
            ing_by_gtin[g] = r
            rec = r[3] if len(r) > 3 and isinstance(r[3], dict) else {}
            if rec.get("h") and g not in health_products:
                health_products[g] = {"h": rec["h"], "hr": rec.get("hr", ""), "hf": rec.get("hf", [])}

    OUT_P.mkdir(parents=True, exist_ok=True)
    urls = [f"{base}/", f"{base}/health.html", f"{base}/#health"]
    written = 0
    for g, hp in sorted(health_products.items()):
        try:
            sc = int(round(float(hp.get("h"))))
        except (TypeError, ValueError):
            continue
        if not (1 <= sc <= 10):
            continue
        reason = str(hp.get("hr") or "").strip()
        if not reason:
            continue
        flags = [str(f).strip() for f in (hp.get("hf") or []) if str(f).strip()][:4]
        r = ing_by_gtin.get(g)
        name = (r[1] if r else None) or g
        mfg = (r[2] if r else None) or ""
        ing_text = (r[3].get("t", "") if r and isinstance(r[3], dict) else "")
        img = (r[3].get("img", "") if r and isinstance(r[3], dict) else "")
        page_html = render_product_page(g, name, mfg, ing_text, sc, reason, flags, img)
        (OUT_P / f"{g}.html").write_text(page_html, encoding="utf-8")
        urls.append(f"{base}/p/{g}.html")
        written += 1

    today = datetime.date.today().isoformat()
    sm_entries = "\n".join(f"  <url><loc>{html.escape(u)}</loc><lastmod>{today}</lastmod></url>" for u in urls)
    (DOCS / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{sm_entries}\n</urlset>\n',
        encoding="utf-8",
    )
    (DOCS / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {base}/sitemap.xml\n", encoding="utf-8")
    print(f"build_seo: wrote {written} product pages, sitemap.xml ({len(urls)} URLs), robots.txt")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
