# מדריך ל-AI הבא

נכון ל-12.12.2026. זה המדריך העדכני היחיד. אם משהו כאן סותר את הקוד, הקוד קובע, ויש לתקן את המדריך.

## כללים
- עונים למשתמש בעברית, בקצרה.
- המשתמש עובד מהטלפון בלבד. לא לבקש ממנו להריץ פקודות.
- לא לטעון ש"עובד" בלי שהורץ, ולא להמציא מזהי סניפים או נתיבים.
- הריפו **ציבורי**. לא לכתוב כאן פרטים אישיים, מפתחות או סיסמאות.
- לא להשתמש ב-il-supermarket-scraper / il-supermarket-parsers ובדאטה שלהם ב-Kaggle (שימוש לא מסחרי בלבד).
- לפני השקה פומבית או מסחרית: להמליץ להתייעץ עם עו"ד.

## מה זה
אתר להשוואת מחירי מדף בין שלושה סניפים בפתח תקווה:

| chain/store | סניף | מחירים שנטענו | מקור |
|---|---|---|---|
| carrefour/407 | קרפור סיטי חפץ חיים, הרצל 28 | 8,359 | העלאה ידנית |
| city-market/029 | סיטי מרקט עין גנים 65 | 30,487 | הורדה אוטומטית |
| shufersal/334 | שופרסל אקספרס שפירא, קק"ל 35 | 3,538 | הורדה אוטומטית מ-prices.shufersal.co.il |

אתר: https://1003115406-hub.github.io/Price-comparison/ (GitHub Pages, פריסה מ-GitHub Actions).
4,583 מוצרים משותפים לשני הסניפים. טקסט רכיבים קיים ל-664 מוצרים בלבד.

## זרימת הנתונים
```
data/sources.json -> python/fetch_all.py -> data/raw/**          (הורדה אוטומטית לסניפים עם fetch)
data/raw/** -> python/build_db.py (לפי data/sources.json) -> data/prices.db
            -> python/export_static.py -> _site/data/stores.json + _site/data/prices/<רשת>-<סניף>.json
docs/ (index.html, data/ingredients.json) + _site/data/** -> GitHub Pages (פריסה ישירה מה-workflow)
```
**נתוני מחירים לא נשמרים בגיט.** הם נבנים בכל ריצה ומתפרסמים ישירות ל-Pages. בגיט נשמר רק קובץ הרכיבים. (עד 12.12.2026 היה קובץ יחיד `docs/data.json`; הוא פוצל כי עם 50 סניפים ומעלה הוא היה עשרות MB, נטען כולו בכל כניסה, ומתווסף להיסטוריית הגיט בכל יום.)

| קובץ | תפקיד |
|---|---|
| `.github/workflows/pages.yml` | `refresh-and-publish-site`: הורדה, בנייה, איסוף רכיבים, פריסה ל-Pages. רץ ב-push ל-`data/raw/**`, `data/sources.json`, `docs/**`, `python/**`, ידנית, ותזמון יומי 04:10 UTC |
| `.github/workflows/merge-ingredients.yml` | ממזג קובץ `*ingredients*.json` מהשורש ל-`docs/data/ingredients.json` ומפעיל פריסה |
| `python/fetch_all.py` | מוריד PriceFull לכל סניף ב-`sources.json` שיש לו `fetch` (`citymarket`/`shufersal`); כשל בסניף אחד לא עוצר את השאר |
| `python/citymarket_fetch.py` | מוריד PriceFull אחד של סניף סיטי מרקט ועוצר אם StoreID הפנימי שונה |
| `python/shufersal_fetch.py` | כנ"ל לשופרסל, לפי מספר סניף בפורטל |
| `python/load_portal_file.py` | טוען קובץ PriceFull ל-SQLite |
| `python/export_static.py` | מייצא `stores.json` וקובץ מחירים לכל סניף. `--out` (ברירת מחדל `_site`); לא נוגע ב-`docs/` |
| `python/fetch_ingredients.py` | רכיבים מ-Open Food Facts לפי הברקודים שב-`data/prices.db`, כותב ל-`docs/data/ingredients.json` |
| `python/catalog.py` | קריאה/כתיבה של `docs/data/ingredients.json`; `add <file.json>` ו-`merge <file.json>` |
| `schema.sql` | מבנה המסד; מחירים באגורות |

**פורמט הנתונים באתר** (`docs/index.html` טוען רק מה שצריך):
- `data/stores.json`: `{stores:[{id, chain, chain_label, store_id, label, address, city, item_count, file, file_date?, default?}]}`. `id` הוא `<chain>-<store_id>` ויציב (לא מספר פנימי של המסד).
- `data/prices/<id>.json`: `{rows:[[gtin, name, manufacturer, price_agorot, info?]]}`; `info` (רק אם יש תוכן) = `{n: שם בסניף, q: כמות, u: יחידה, p: מחיר ליחידה, m: ל-, w: שקיל}`.
- `data/ingredients.json`: `{items:[[gtin, name, manufacturer, record]]}`; `record` = `{t, i, l, s}` או `{x, d}` (נבדק ולא נמצא). נטען רק כשצריך.
- האתר טוען רק את הסניפים שנבחרו, עד `MAX_ACTIVE` (6) בו-זמנית. הבחירה נשמרת ב-localStorage (`price_comp_stores_v2`). סניפים עם `"default": true` ב-`sources.json` נבחרים לגולש חדש.

רץ אך לא משמש את האתר: `php/search.php`, `index.php` (Pages לא מריץ PHP; ה-workflow רק בודק שיש פלט).
קוד ישן של ניסיון Bina: `fetch_prices.py`, `discover.py`, `find_stores.py`, `run.py`.
`.github/workflows/discover.yml` הוא בדיקה זמנית.

## הוספת סניף (בלי לגעת בקוד או ב-workflow)
1. להוסיף אובייקט ל-`data/sources.json`: `chain`, `store_id` (מספר הסניף בפורטל), `name`, `address`, `city`, `chain_label` (שם הרשת בעברית), `fetch` (`citymarket` / `shufersal` / `manual`), `glob` (`data/raw/<chain>/<store_id>/PriceFull*`), ואופציונלי `default`, `keep_names`, `note`.
2. `fetch: manual`: להעלות את קובץ PriceFull ל-`data/raw/<chain>/<store_id>/`.
3. ה-push מפעיל בנייה ופריסה. הסניף מופיע ברשימת הסניפים באתר.
4. רשת חדשה שאין לה מוריד: לכתוב `python/<רשת>_fetch.py` (לפי `shufersal_fetch.py`) ולהוסיף אותו ל-`SCRIPTS` ב-`fetch_all.py`.
5. פריסה ל-Pages דורשת: Settings -> Pages -> Source: **GitHub Actions**.

## עדכון מחירים
- **קרפור:** המשתמש מוריד PriceFull של 407 מהטלפון ומעלה ל-`data/raw/carrefour/407/`. ה-push מפעיל בנייה. הפורטל `prices.carrefour.co.il` לא היה נגיש מ-GitHub Actions או Composio (timeout, כנראה חסימה גאוגרפית).
- **סיטי מרקט:** מתעדכן אוטומטית (`pages.yml`), או להריץ אותו ידנית. פורטל: `citymarket-shops.co.il/?p=<עמוד>&s=<סניף>&f=<0 חלקי|1 מלא>&t=<1 מחירים|2 מבצעים|3 חנויות>&d=<תאריך>`. לא נמצא תקנון בדף הבית; לשמור על בקשות מתונות.

- **שופרסל אקספרס שפירא (334):** הורדה אוטומטית מ-`prices.shufersal.co.il` (קטגוריה PriceFull). הכתובת קק"ל 35 אומתה בקובץ Stores של שופרסל; סניף 348 הוא אקספרס קק"ל 2 ואינו בשימוש. ב-`sources.json` מסומן `keep_names`: שמות המוצרים של שופרסל הם קיצורי קופה, ולכן הם לא דורסים שם שנטען מסניף אחר (רק מוצרים חדשים מקבלים את שמם).
- **קובץ רכיבים (פורמט `ingredients.json`, או data.json הישן, או `{products:[{barcode,name,manufacturer,ingredients_text,source}]}`):** מעלים לשורש הריפו בשם שמכיל `ingredients`; `merge-ingredients` ממזג לפי ברקוד ומוחק את הקובץ.

## מלכודות
1. **קרפור, שני קבצים באותה תיקייה:**
   - `..._20_281_29__1_.gz` הוא הקובץ המלא; בתוכו `StoreID=117`.
   - הקובץ עם השם הקצר הוא עותק מצומצם (חמישה שדות), ובתוכו `StoreID=407`. קודי המוצרים, המחירים, הזמנים והשמות זהים לקובץ המלא. **הוא אינו ראיה שהנתונים מסניף 407.**
   - `build_db.py` בוחר לפי חותמת זמן ואז לפי גודל, ולכן נטען הקובץ המלא (117).
   - השיוך ל-407 נשען על אישור המשתמש בלבד. בדיקה בחנות שמומלצת: קוקה קולה 1.5 ל' 9.50, ביצים L 12 יח' 14.54, נוטלה (80135463) 17.90.
5. מוצרים בלי ברקוד באורך 8-14 ספרות (חלק מהירקות והשקילים) מדולגים.

## באגים ושיפורים פתוחים (לפי עדיפות)
נמצאו בקריאת קוד ובבדיקת הנתונים; תוקנו ב-12.12.2026 ולכן הוסרו: חיפוש בשמות שני הסניפים, סל לפי מחירים עדכניים, תאריך קובץ לכל סניף, תזמון יומי; ובענפים fix/review-feedback-ui ו-add-shufersal-shapira (בבדיקה): ספירת מוצרים בכותרת (רק עם מחיר), תיקו נספר בנפרד בסיכום החיפוש, סל עם מוצר שקיים בסניף אחד, אזהרת מארז/יחידה וכמות שונה, פורמט יחידות, ניקוי יצרן ',' ואיחוד רכיבים כפולי שפה (הכול בצד הלקוח, docs/index.html; export_static.py עדיין שומר יצרן ',' במקור).

**נכונות**
1. לוודא בחנות שקובץ קרפור אכן שייך ל-407.
5. יש 23 מוצרים עם פער מחיר של יותר מפי 2; חלקם נראים כמארז מול יחידה. לבדוק כמות/יחידה ולסמן.

**אוטומציה**
8. לשמור את הקובץ האחרון שהורד, כדי שכשל הורדה לא יוריד את הסניף מהאתר או יחזיר מחירים ישנים (היום הסניף נבנה מקובץ ישן שנשמר בגיט, ואם אין כזה הוא חסר).
12. גילוי סניפים אוטומטי: כל רשת מפרסמת רשימת סניפים. מוסיפים סניף ידנית ב-`sources.json`; סקריפט שמפיק רשומות מתוך רשימת הרשת עדיין לא נכתב.
13. נרמול יחידות ואזהרות מארז/יחידה עדיין בדפדפן (`suspect`, `UNITS` ב-`index.html`). ניקוי היצרן כבר בבנייה.

**ניקוי ורישוי**
9. להחליט על מחיקת הקוד הישן, ה-PHP ו-discover.yml, ו-`israeli-prices` מה-requirements (באישור המשתמש).
10. להוסיף באתר קרדיט ל-Open Food Facts (ODbL), ולציין שהמחירים בלי מבצעים.
11. ב-`ingredients.json` יש 300 רשומות רכיבים עם מקור `shufersal` ואין בריפו קוד שאסף אותן; לברר מקור ותנאים. גם 55 הרשומות הידניות לא אומתו מול אריזות.

## איך עובדים
- GitHub דרך Composio; הריפו ציבורי ואפשר לשכפל אותו.
- בדיקה מקומית (בלי רשת): `python python/build_db.py && python python/export_static.py --out /tmp/site`, ואז `cp -r docs/. /tmp/site/` ושרת סטטי על `/tmp/site`. הייצוא לא נוגע ב-`docs/`.
- לוגים: `/repos/{owner}/{repo}/actions/runs` -> `/runs/{id}/jobs` -> `/jobs/{id}/logs`.
- ה-workflow החדש (`pages.yml`) נבדק מקומית (בנייה, ייצוא, ממשק עם 58 סניפים לדוגמה) אבל טרם רץ ב-GitHub Actions; אחרי המיזוג לבדוק את הריצה הראשונה.
- בסוף עבודה: לעדכן את המדריך הזה (תאריך, מה תוקן).
