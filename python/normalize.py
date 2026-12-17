"""Build-time normalization. Runs once when data.json is written, so the browser does not repeat it for every visitor.

- norm_info():  per-store product info. q becomes a number, u a display unit, f/z the size family and size in base
  units (g / ml / u / m), m a ready 'per ...' label. The page only compares f/z.
- clean_mfg():  manufacturer name without leading/trailing punctuation; '' when shorter than 2 characters.
- canon_list(): ingredient names with synonyms and language duplicates merged (salt -> מלח), '(12%)' dropped.
All functions are idempotent."""
import re

# unit name -> (family, display label, factor to the base unit)
UNITS = {
    "גרם": ("g", "גרם", 1), "גרמים": ("g", "גרם", 1), "גר'": ("g", "גרם", 1),
    "קילוגרם": ("g", 'ק"ג', 1000), "קילוגרמים": ("g", 'ק"ג', 1000), 'ק"ג': ("g", 'ק"ג', 1000),
    "מיליליטר": ("ml", 'מ"ל', 1), "מל'": ("ml", 'מ"ל', 1), 'מ"ל': ("ml", 'מ"ל', 1),
    "ליטר": ("ml", "ליטר", 1000), "ליטרים": ("ml", "ליטר", 1000),
    "יחידות": ("u", "יח'", 1), "יחידה": ("u", "יח'", 1), "יח'": ("u", "יח'", 1),
    "מטרים": ("m", "מטר", 1), "מטר": ("m", "מטר", 1),
}

# raw 'per' text -> label
PER = {
    "100 גרם": "ל-100 גרם", "100 מיליליטר": 'ל-100 מ"ל', "100 מל'": 'ל-100 מ"ל',
    "ליטר": "לליטר", "ליטר 1": "לליטר", "1 ליטר": "לליטר", "1ליטר": "לליטר", "ליטרים": "לליטר",
    "קילוגרם": 'לק"ג', "1 קילוגרם": 'לק"ג', '1 ק"ג': 'לק"ג', '1ק"ג': 'לק"ג', "קילוגרמים": 'לק"ג',
    "100גרם": "ל-100 גרם", '100מ"ל': 'ל-100 מ"ל',
    "יחידות": "ליחידה", "יחידה": "ליחידה", "1 יח'": "ליחידה",
    "מיליליטר": 'למ"ל', "מטרים": "למטר",
}

ING_SYN = {
    "salt": "מלח", "sel": "מלח", "sale": "מלח", "sea salt": "מלח ים", "sugar": "סוכר", "sucre": "סוכר",
    "zucker": "סוכר", "סוכר לבן": "סוכר", "מלח שולחן": "מלח", "water": "מים", "wheat flour": "קמח חיטה",
    "milk": "חלב", "cocoa butter": "חמאת קקאו", "palm oil": "שמן דקל", "sunflower oil": "שמן חמניות",
    "coconut oil": "שמן קוקוס", "rapeseed oil": "שמן קנולה", "cream": "שמנת", "whey powder": "אבקת מי גבינה",
    "emulsifier": "מתחלב", "emulsifiers": "מתחלב", "מתחלבים": "מתחלב", "מייצבים": "מייצב",
    "מווסתי חומציות": "מווסת חומציות", "חומרי תפיחה": "חומר תפיחה", "ויטמין d": "ויטמין D", "ויטמין b12": "ויטמין B12",
    "sodium chloride": "מלח", "nacl": "מלח", "aqua": "מים", "סוכרים": "סוכר", "sugars": "סוכר",
    "sodium benzoate": "סודיום בנזואט", "citric acid": "חומצת לימון", "potassium sorbate": "פוטסיום סורבט",
    "lactic acid": "חומצה לקטית", "ascorbic acid": "חומצה אסקורבית", "parfum": "בושם", "fragrance": "בושם",
    "glycerin": "גליצרין", "glycerol": "גליצרין", "panthenol": "פנטנול", "tocopherol": "ויטמין E",
    "xanthan gum": "קסנטן גאם", "guar gum": "גואר גאם", "soy lecithin": "לציטין סויה",
    "sunflower lecithin": "לציטין חמניות", "sodium hydroxide": "נתרן הידרוקסידי",
    "cocamidopropyl betaine": "קוקאמידופרופיל בטאין", "sodium laureth sulfate": "סודיום לאורת סולפט",
    "phenoxyethanol": "פנוקסיאתנול", "benzyl alcohol": "בנזיל אלכוהול", "limonene": "לימונן",
    "linalool": "לינלול", "citronellol": "ציטרונלול", "coumarin": "קומרין",
    "propylene glycol": "פרופילן גליקול", "carbomer": "קרבומר",
    "סירופ גלוקוזה": "סירופ גלוקוז", "glucose syrup": "סירופ גלוקוז",
    "חומר טעם": "חומר טעם וריח", "חומרי טעם": "חומר טעם וריח", "חומרי טעם וריח": "חומר טעם וריח",
    "צבעי מאכל": "צבע מאכל", "צבע": "צבע מאכל",
    "חומרים משמרים": "חומר משמר", "מעבים": "מעבה",
    "חומרי הלחה": "חומר הלחה", "מעכבי חמצון": "מעכב חמצון",
}

_EDGE = re.compile(r"^[\s,.\-–]+|[\s,.\-–]+$")
_PCT = re.compile(r"\s*\(\s*[\d.,]+\s*%\s*\)\s*$")


_MFG_EY = re.compile(r"(?:^|\s)עי(?=\s|$)")
_MFG_BAM = re.compile(r"(?:^|\s)בעמ(?=\s|$)")


_BIDI_RE = re.compile(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


def _clean_text(s):
    s = _BIDI_RE.sub("", str(s or ""))
    s = s.replace("''", '"').replace("״", '"').replace("׳", "'")
    return " ".join(s.split())


def clean_mfg(s):
    s = _EDGE.sub("", _clean_text(s)).strip()
    if not s or s in ("כללי", "לא ידוע", "אחר", "לא צוין", "ללא", "קריות זול"):
        return ""
    s = _MFG_EY.sub(lambda m: m.group(0).replace("עי", 'ע"י'), s)
    s = _MFG_BAM.sub(lambda m: m.group(0).replace("בעמ", 'בע"מ'), s)
    return "" if len(s) < 2 else s


def per_label(m):
    s = " ".join(str(m or "").split())
    if not s:
        return "ליחידת מידה"
    return PER.get(s) or (f"ל-{s}" if s[0].isdigit() else f"ל{s}")


_THOUSANDS_RE = re.compile(r"(?<=\d),(?=\d{3}(?:\D|$))")


def _clean_number_text(s):
    """Strip thousands commas (1,000 -> 1000) before turning decimal commas (1,5 -> 1.5) into dots."""
    s = _THOUSANDS_RE.sub("", str(s or ""))
    return s.replace(",", ".")


def _num(x):
    if isinstance(x, str):
        x = _clean_number_text(x.strip())
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if v != v or v in (float("inf"), float("-inf")):
        return None
    return int(v) if v == int(v) else v


def norm_info(info):
    """info: {n,q,u,p,m,w} straight from the price file -> {n,q,u,f,z,p,m,w} (empty values dropped)."""
    out = {}
    if info.get("n"):
        out["n"] = info["n"]
    q = _num(info.get("q")) if info.get("q") not in (None, "") else None
    u = str(info.get("u") or "").strip()
    if q is not None:
        out["q"] = q
        un = UNITS.get(u)
        if un:
            out["u"] = un[1]
            if q > 0:
                out["f"], out["z"] = un[0], q * un[2]
        elif u:
            out["u"] = u
    if info.get("p"):
        out["p"] = info["p"]
        out["m"] = per_label(info.get("m"))
    if info.get("w"):
        out["w"] = info["w"]
    return out


TYPOS = {
    "חחלב": "חלב", "רינדר": "קינדר", "פוליורס": "פוליויקס",
    "איחסון": "אחסון", "בייצים": "ביצים", "פרוטיאין": "פרוטאין",
    "מבשרת שיניים": "מברשת שיניים", "חומץ בסלמי": "חומץ בלסמי",
    "קרם יידים": "קרם ידיים", "טיק טק וורוד": "טיק טק ורוד",
    "סאן בנטטו": "סאן בנדטו", "סוכריות ריבות חלב": "סוכריות ריבת חלב",
    "נוטל לקטוז": "נטול לקטוז", "דל לקטזו": "דל לקטוז",
    "סופרגודס שמיים": "סופרגוד שמיים",
}

_HE_NUM = re.compile(r"([א-ת])(\d)")
_NUM_UNIT_HE = re.compile(r"(\d)(גרם|ק\"ג|מ\"ל|ליטר|יח'|יחידות|מל\b|גר\b|ליט\b)")
_TRUNC_END_RE = re.compile(r"(?:(?<=\s)|(?<=\d))(ליט|גר|מל|יח)$")
_TRUNC_MAP = {"ליט": "ליטר", "גר": "גרם", "מל": 'מ"ל', "יח": "יח'"}


def fix_name(s):
    s = re.sub(r"^[\\/*#]+\s*", "", _clean_text(s))
    s = re.sub(r"\*+$", "", s)
    for bad, good in TYPOS.items():
        s = s.replace(bad, good)
    s = re.sub(r"(\d)\s*מייל(?![א-ת])", r'\1 מ"ל', s)
    s = _HE_NUM.sub(r"\1 \2", s)
    s = _NUM_UNIT_HE.sub(r"\1 \2", s)
    s = " ".join(s.split())
    s = _TRUNC_END_RE.sub(lambda m: _TRUNC_MAP.get(m.group(1), m.group(1)), s)
    return s


_SIZE_WEIGHT_RE = re.compile(
    r"(?:(\d+(?:\.\d+)?)\s*[*x×]\s*)?(\d+(?:\.\d+)?)\s*"
    r"(קילוגרם|קילו|קג|מיליליטר|מל|ליטר|גרם|גר|ג|ל)(?![א-ת])"
)
_NUTRITION_WORDS = r"חלבון|פרוטאין|סוכר|סוכרים|פחמימות|שומן|סיבים|נתרן|מלח|קלוריות|קקל|ויטמין"
_NUTRITION_AFTER_RE = re.compile(
    rf"^\s*(?:{_NUTRITION_WORDS})(?![א-ת])"
)
_NUTRITION_BEFORE_RE = re.compile(
    rf"(?:{_NUTRITION_WORDS})\s*(?:של\s+|כ[- ]?)?$"
)
_VERBAL_PACK_MAP = (
    (re.compile(r"(?<![א-ת])(?:זוג|צמד)(?![א-ת])"), 2),
    (re.compile(r"(?<![א-ת])(?:שלישייה|שלישית|שלישיית|שלשייה|שלשיית)(?![א-ת])"), 3),
    (re.compile(r"(?<![א-ת])(?:רביעייה|רביעית|רביעיית)(?![א-ת])"), 4),
    (re.compile(r"(?<![א-ת])(?:חמישייה|חמישית|חמישיית)(?![א-ת])"), 5),
    (re.compile(r"(?<![א-ת])(?:שישייה|שישית|שישיית)(?![א-ת])"), 6),
    (re.compile(r"(?<![א-ת])(?:שביעייה|שביעית|שביעיית)(?![א-ת])"), 7),
    (re.compile(r"(?<![א-ת])(?:שמינייה|שמינית|שמיניית)(?![א-ת])"), 8),
    (re.compile(r"(?<![א-ת])(?:עשירייה|עשירית|עשיריית)(?![א-ת])"), 10),
    (re.compile(r"(?<![א-ת])(?:תריסר)(?![א-ת])"), 12),
)
_SIZE_UNIT_RE = re.compile(r"(\d+)\s*(?:יחידות|יח|ביצים|ביצי\b)(?![א-ת])")
_PACK_AFTER_RE = re.compile(r"[*x×]\s*(\d+)\s*(?:יח|יחידות)?(?![א-ת0-9])")


def _verbal_pack_count(s):
    for rx, count in _VERBAL_PACK_MAP:
        if rx.search(s):
            return count
    return 1


def size_from_name(name):
    """Extract (fam, single_z, pack_count, total_z) from a product name, or None."""
    s = str(name or "").lower()
    for ch in ('"', "'", "`", "´", "׳", "״", "’", "‘"):
        s = s.replace(ch, "")
    s = _clean_number_text(s)
    verbal_pack = _verbal_pack_count(s)
    candidates = []
    for m in _SIZE_WEIGHT_RE.finditer(s):
        if _NUTRITION_AFTER_RE.match(s[m.end():]):
            continue
        if not m.group(1) and m.group(3) in ("גרם", "גר", "ג") and _NUTRITION_BEFORE_RE.search(s[:m.start()]):
            # Skip "חלבון 20 גרם" unless the word is itself the trailing label of a previous nutrition value ("27 גרם חלבון 150 גרם")
            prev_word = s[:m.start()]
            if not re.search(rf"\d\s*(?:גרם|גר|ג|מל|מיליליטר|ליטר|ל)\s*(?:{_NUTRITION_WORDS})\s*$", prev_word):
                continue
        k = float(m.group(1)) if m.group(1) else 1.0
        v_raw = float(m.group(2))
        u = m.group(3)
        if v_raw > 0:
            if u in ("קילוגרם", "קילו", "קג"):
                fam, factor = "g", 1000.0
            elif u in ("מיליליטר", "מל"):
                fam, factor = "ml", 1.0
            elif u in ("ליטר", "ל"):
                fam, factor = "ml", 1000.0
            else:
                fam, factor = "g", 1.0
            single = v_raw * factor
            if not m.group(1):
                pm = _PACK_AFTER_RE.search(s[m.end():m.end() + 12])
                if pm:
                    k = float(pm.group(1))
                elif verbal_pack > 1:
                    k = float(verbal_pack)
            pack = int(k) if k == int(k) and k >= 1 else 1
            candidates.append((fam, single, pack, single * k))
    if candidates:
        return candidates[0]
    mu = _SIZE_UNIT_RE.search(s)
    if mu and int(mu.group(1)) > 0:
        cnt = float(int(mu.group(1)))
        return "u", cnt, 1, cnt
    return None


def is_valid_gtin(code):
    """Validate GS1 Mod-10 check digit for GTIN-8/12/13/14 codes."""
    s = str(code or "").strip()
    if not s.isdigit() or len(s) not in (8, 12, 13, 14):
        return False
    digits = [int(ch) for ch in s]
    check = digits[-1]
    body = digits[:-1]
    total = 0
    for idx, d in enumerate(reversed(body)):
        total += d * (3 if idx % 2 == 0 else 1)
    expected = (10 - (total % 10)) % 10
    return check == expected


def unit_price_per_base(price_agorot, info):
    """Canonical unit price in agorot: per 100g/100ml for g/ml, or per 1u/1m for u/m."""
    if not info or not price_agorot or price_agorot <= 0:
        return None
    f, z = info.get("f"), info.get("z")
    if f not in ("g", "ml", "u", "m") or not z or z <= 0:
        return None
    if f == "g":
        return (price_agorot / z * 100.0, "ל-100 גרם")
    if f == "ml":
        return (price_agorot / z * 100.0, 'ל-100 מ"ל')
    if f == "u":
        return (price_agorot / z, "ליחידה")
    return (price_agorot / z, "למטר")


def fix_liters(infos):
    """Some files label grams or ml as liters ("500 liter" of cheese). Takes the unit from another branch or the name;
    without evidence the size is dropped rather than shown wrong."""
    fams = {i["f"] for i in infos.values() if i.get("f") in ("g", "ml") and not (i.get("u") == "ליטר" and i.get("q", 0) >= 30)}
    out = {}
    for k, i in infos.items():
        if i.get("u") == "ליטר" and i.get("q", 0) >= 30:
            fam = "ml" if 'מ"ל' in i.get("n", "") else (next(iter(fams)) if len(fams) == 1 else None)
            i = {x: v for x, v in i.items() if x not in ("u", "f", "z", "p", "m")}
            if fam:
                i.update(u="גרם" if fam == "g" else 'מ"ל', f=fam, z=i["q"])
            else:
                i.pop("q", None)
        out[k] = i
    return out


def canon_ing(x):
    k = _PCT.sub("", str(x)).strip().replace("דו-חמצני", "דו חמצני")
    k = "ממתיק" if k == "ממתיקים" else k
    return ING_SYN.get(k.lower()) or k


def canon_list(items):
    seen, out = set(), []
    for x in items or []:
        c = canon_ing(x)
        if c and c not in seen:
            seen.add(c)
            out.append(c)
    return out
