"""Ingredient text helpers. Keeps ingredients as printed on the package (top-level split only)."""
import re

SKIP = re.compile(r"^(עלול להכיל|עלולים להכיל|ייתכנו|מכיל עקבות|may contain|contains|traces)", re.I)
CUT = re.compile(r"[.;]\s*(?=(?:עלול|עלולים|ייתכנו|מיוצר|may contain|contains|traces|produced|manufactured|מכיל))", re.I)
PREFIX = re.compile(r"^\s*(ingredients|רכיבים|מרכיבים|components)\s*[:：]\s*", re.I)

def split(text):
    t = PREFIX.sub("", (text or "").replace("\n", " ").strip())
    t = CUT.split(t, 1)[0]
    parts, cur, depth = [], "", 0
    for ch in t:
        if ch in "([{": depth += 1
        elif ch in ")]}": depth = max(0, depth - 1)
        if ch in ",;" and depth == 0:
            parts.append(cur); cur = ""
        else:
            cur += ch
    parts.append(cur)
    return [p.strip(" .\t") for p in parts if p.strip(" .\t")]

def norm(name):
    n = name.replace("[", "(").replace("]", ")").replace("{", "(").replace("}", ")")
    while re.search(r"\([^()]*\)", n):
        n = re.sub(r"\([^()]*\)", "", n)
    n = re.sub(r"[()]", "", n)
    n = re.sub(r"\d+([.,]\d+)?\s*%", "", n).replace("*", "")
    n = re.sub(r"\s+", " ", n).strip(" .:-\t").lower()
    return n

def ingredients(text):
    out, seen = [], set()
    for p in split(text):
        if SKIP.match(p): continue
        n = norm(p)
        if n and len(n) <= 60 and n not in seen:
            seen.add(n); out.append(n)
    return out
