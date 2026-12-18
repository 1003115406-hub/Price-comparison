"""Smart daily fetch orchestrator for Ubuntu server and GitHub Actions.

Skips branches that already have a valid price file for today (unless --force is passed),
skips known-broken/disabled portals cleanly without wasting retry time,
fetches remaining branches concurrently with per-portal rate limits and automatic retries,
isolates per-branch failures so one down portal never blocks the rest of the stores,
prunes old raw files (keeping the newest 3 per branch) to keep the repo lean,
and writes a clear Markdown summary to GITHUB_STEP_SUMMARY when available.
"""
import argparse
import concurrent.futures
import datetime
import os
import pathlib
import re
import subprocess
import sys
import threading
import time
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parent.parent
TZ_IL = ZoneInfo("Asia/Jerusalem")

DISABLED_JOBS = {}

# (id, label, raw_subdir, command, required)
JOBS = [
    ("shufersal-334", "שופרסל אקספרס שפירא (334)", "shufersal/334", [sys.executable, "python/shufersal_fetch.py", "--store", "334"], True),
    ("shufersal-15", "יש בשכונה רוטשילד (15)", "shufersal/15", [sys.executable, "python/shufersal_fetch.py", "--store", "15"], True),
    ("shufersal-22", "שופרסל שלי סמילנסקי (22)", "shufersal/22", [sys.executable, "python/shufersal_fetch.py", "--store", "22"], True),
    ("shufersal-300", "יש חסד בארות יצחק (300)", "shufersal/300", [sys.executable, "python/shufersal_fetch.py", "--store", "300"], True),
    ("shufersal-117", "שופרסל שלי תל אביב איכילוב (117)", "shufersal/117", [sys.executable, "python/shufersal_fetch.py", "--store", "117"], False),
    ("shufersal-42", "שופרסל שלי ירושלים ניות (42)", "shufersal/42", [sys.executable, "python/shufersal_fetch.py", "--store", "42"], False),
    ("shufersal-336", "שופרסל שלי חיפה רמות ספיר (336)", "shufersal/336", [sys.executable, "python/shufersal_fetch.py", "--store", "336"], False),
    ("shufersal-371", "שופרסל שלי ראשון לציון ברניצקי (371)", "shufersal/371", [sys.executable, "python/shufersal_fetch.py", "--store", "371"], False),
    ("shufersal-278", "שופרסל שלי פתח תקווה העצמאות (278)", "shufersal/278", [sys.executable, "python/shufersal_fetch.py", "--store", "278"], False),
    ("shufersal-9", "שופרסל שלי נתניה ויצמן (9)", "shufersal/9", [sys.executable, "python/shufersal_fetch.py", "--store", "9"], False),
    ("shufersal-248", "שופרסל דיל באר שבע נווה מנחם (248)", "shufersal/248", [sys.executable, "python/shufersal_fetch.py", "--store", "248"], False),
    ("shufersal-24", "שופרסל שלי אשדוד הנביאים (24)", "shufersal/24", [sys.executable, "python/shufersal_fetch.py", "--store", "24"], False),
    ("shufersal-164", "שופרסל שלי רמת גן ביאליק (164)", "shufersal/164", [sys.executable, "python/shufersal_fetch.py", "--store", "164"], False),
    ("shufersal-374", "שופרסל שלי הרצליה הבנים (374)", "shufersal/374", [sys.executable, "python/shufersal_fetch.py", "--store", "374"], False),
    ("shufersal-343", "שופרסל שלי ראש העין- ברקן (343)", "shufersal/343", [sys.executable, "python/shufersal_fetch.py", "--store", "343"], False),
    ("shufersal-333", "שופרסל שלי חיפה- אורן (333)", "shufersal/333", [sys.executable, "python/shufersal_fetch.py", "--store", "333"], False),
    ("shufersal-308", "שופרסל שלי קרית אתא- איינשטין (308)", "shufersal/308", [sys.executable, "python/shufersal_fetch.py", "--store", "308"], False),
    ("shufersal-287", "שופרסל שלי גבעתיים-שביט (287)", "shufersal/287", [sys.executable, "python/shufersal_fetch.py", "--store", "287"], False),
    ("shufersal-271", "שופרסל שלי רחובות- יעקובי (271)", "shufersal/271", [sys.executable, "python/shufersal_fetch.py", "--store", "271"], False),
    ("shufersal-247", "שופרסל שלי חולון- רבינוביץ (247)", "shufersal/247", [sys.executable, "python/shufersal_fetch.py", "--store", "247"], False),
    ("shufersal-230", "שופרסל שלי כ\"ס- ויצמן (230)", "shufersal/230", [sys.executable, "python/shufersal_fetch.py", "--store", "230"], False),
    ("shufersal-104", "שופרסל שלי פ\"ת- גד מכנס (104)", "shufersal/104", [sys.executable, "python/shufersal_fetch.py", "--store", "104"], False),
    ("shufersal-80", "שופרסל שלי ראשל\"צ- נווה הדרים (80)", "shufersal/80", [sys.executable, "python/shufersal_fetch.py", "--store", "80"], False),
    ("shufersal-70", "שופרסל שלי רמת גן- מרום נווה (70)", "shufersal/70", [sys.executable, "python/shufersal_fetch.py", "--store", "70"], False),
    ("shufersal-69", "שופרסל שלי ת\"א- רמת אביב ב (69)", "shufersal/69", [sys.executable, "python/shufersal_fetch.py", "--store", "69"], False),
    ("shufersal-57", "שופרסל שלי רמת השרון- אוסישקין (57)", "shufersal/57", [sys.executable, "python/shufersal_fetch.py", "--store", "57"], False),
    ("shufersal-27", "שופרסל שלי רעננה- אחוזה (27)", "shufersal/27", [sys.executable, "python/shufersal_fetch.py", "--store", "27"], False),
    ("shufersal-5", "שופרסל שלי ירושלים- יובל (5)", "shufersal/5", [sys.executable, "python/shufersal_fetch.py", "--store", "5"], False),
    ("shufersal-12", "שופרסל יש בני ברק- ירושלים (12)", "shufersal/12", [sys.executable, "python/shufersal_fetch.py", "--store", "12"], False),
    ("shufersal-843", "שופרסל גוד מרקט בית שמש (843)", "shufersal/843", [sys.executable, "python/shufersal_fetch.py", "--store", "843"], False),
    ("shufersal-396", "שופרסל דיל הקדר נתניה (396)", "shufersal/396", [sys.executable, "python/shufersal_fetch.py", "--store", "396"], False),
    ("shufersal-320", "שופרסל דיל האגס (320)", "shufersal/320", [sys.executable, "python/shufersal_fetch.py", "--store", "320"], False),
    ("shufersal-316", "שופרסל דיל קרית מוצקין-שד ויצמן (316)", "shufersal/316", [sys.executable, "python/shufersal_fetch.py", "--store", "316"], False),
    ("shufersal-222", "שופרסל דיל רמות ב\"ש ב' (222)", "shufersal/222", [sys.executable, "python/shufersal_fetch.py", "--store", "222"], False),
    ("ramilevy-034", "רמי לוי פתח תקווה (034)", "ramilevy/034", [sys.executable, "python/ramilevy_fetch.py", "--store", "034"], False),
    ("ramilevy-039", "רמי לוי אונליין (039)", "ramilevy/039", [sys.executable, "python/ramilevy_fetch.py", "--store", "039"], False),
    ("ramilevy-001", "רמי לוי תלפיות (001)", "ramilevy/001", [sys.executable, "python/ramilevy_fetch.py", "--store", "001"], False),
    ("ramilevy-002", "רמי לוי בזק מחסני מזון (002)", "ramilevy/002", [sys.executable, "python/ramilevy_fetch.py", "--store", "002"], False),
    ("ramilevy-003", "רמי לוי רמות (003)", "ramilevy/003", [sys.executable, "python/ramilevy_fetch.py", "--store", "003"], False),
    ("ramilevy-005", "רמי לוי רב מכר (005)", "ramilevy/005", [sys.executable, "python/ramilevy_fetch.py", "--store", "005"], False),
    ("ramilevy-006", "רמי לוי מישור אדומים (006)", "ramilevy/006", [sys.executable, "python/ramilevy_fetch.py", "--store", "006"], False),
    ("ramilevy-007", "רמי לוי מבשרת (007)", "ramilevy/007", [sys.executable, "python/ramilevy_fetch.py", "--store", "007"], False),
    ("ramilevy-008", "רמי לוי שער בנימין (008)", "ramilevy/008", [sys.executable, "python/ramilevy_fetch.py", "--store", "008"], False),
    ("ramilevy-009", "רמי לוי קסיטנה (009)", "ramilevy/009", [sys.executable, "python/ramilevy_fetch.py", "--store", "009"], False),
    ("ramilevy-010", "רמי לוי מודיעין חדש (010)", "ramilevy/010", [sys.executable, "python/ramilevy_fetch.py", "--store", "010"], False),
    ("ramilevy-011", "רמי לוי עפולה (011)", "ramilevy/011", [sys.executable, "python/ramilevy_fetch.py", "--store", "011"], False),
    ("ramilevy-012", "רמי לוי ביתר עלית (012)", "ramilevy/012", [sys.executable, "python/ramilevy_fetch.py", "--store", "012"], False),
    ("ramilevy-013", "רמי לוי גבעת שאול (013)", "ramilevy/013", [sys.executable, "python/ramilevy_fetch.py", "--store", "013"], False),
    ("ramilevy-014", "רמי לוי טבריה (014)", "ramilevy/014", [sys.executable, "python/ramilevy_fetch.py", "--store", "014"], False),
    ("ramilevy-015", "רמי לוי נשר (015)", "ramilevy/015", [sys.executable, "python/ramilevy_fetch.py", "--store", "015"], False),
    ("ramilevy-016", "רמי לוי רמת גן איילון (016)", "ramilevy/016", [sys.executable, "python/ramilevy_fetch.py", "--store", "016"], False),
    ("ramilevy-017", "רמי לוי ראש העין (017)", "ramilevy/017", [sys.executable, "python/ramilevy_fetch.py", "--store", "017"], False),
    ("ramilevy-019", "רמי לוי אדמרליטי (019)", "ramilevy/019", [sys.executable, "python/ramilevy_fetch.py", "--store", "019"], False),
    ("ramilevy-020", "רמי לוי זכרון יעקב (020)", "ramilevy/020", [sys.executable, "python/ramilevy_fetch.py", "--store", "020"], False),
    ("ramilevy-022", "רמי לוי כנפי נשרים (022)", "ramilevy/022", [sys.executable, "python/ramilevy_fetch.py", "--store", "022"], False),
    ("ramilevy-023", "רמי לוי גוש עציון (023)", "ramilevy/023", [sys.executable, "python/ramilevy_fetch.py", "--store", "023"], False),
    ("ramilevy-024", "רמי לוי נתניה פולג (024)", "ramilevy/024", [sys.executable, "python/ramilevy_fetch.py", "--store", "024"], False),
    ("ramilevy-025", "רמי לוי מודעין ישפרו (025)", "ramilevy/025", [sys.executable, "python/ramilevy_fetch.py", "--store", "025"], False),
    ("ramilevy-026", "רמי לוי אשדוד (026)", "ramilevy/026", [sys.executable, "python/ramilevy_fetch.py", "--store", "026"], False),
    ("ramilevy-027", "רמי לוי באר שבע (027)", "ramilevy/027", [sys.executable, "python/ramilevy_fetch.py", "--store", "027"], False),
    ("ramilevy-028", "רמי לוי עכו (028)", "ramilevy/028", [sys.executable, "python/ramilevy_fetch.py", "--store", "028"], False),
    ("ramilevy-029", "רמי לוי פרדס חנה ביג (029)", "ramilevy/029", [sys.executable, "python/ramilevy_fetch.py", "--store", "029"], False),
    ("ramilevy-030", "רמי לוי קדימה (030)", "ramilevy/030", [sys.executable, "python/ramilevy_fetch.py", "--store", "030"], False),
    ("ramilevy-031", "רמי לוי נתיבות (031)", "ramilevy/031", [sys.executable, "python/ramilevy_fetch.py", "--store", "031"], False),
    ("ramilevy-032", "רמי לוי נהריה (032)", "ramilevy/032", [sys.executable, "python/ramilevy_fetch.py", "--store", "032"], False),
    ("ramilevy-033", "רמי לוי כפר סבא (033)", "ramilevy/033", [sys.executable, "python/ramilevy_fetch.py", "--store", "033"], False),
    ("ramilevy-035", "רמי לוי אשקלון (035)", "ramilevy/035", [sys.executable, "python/ramilevy_fetch.py", "--store", "035"], False),
    ("ramilevy-036", "רמי לוי כרמיאל (036)", "ramilevy/036", [sys.executable, "python/ramilevy_fetch.py", "--store", "036"], False),
    ("ramilevy-037", "רמי לוי נתניה צפון (אורזים) (037)", "ramilevy/037", [sys.executable, "python/ramilevy_fetch.py", "--store", "037"], False),
    ("ramilevy-038", "רמי לוי קרית שמונה (038)", "ramilevy/038", [sys.executable, "python/ramilevy_fetch.py", "--store", "038"], False),
    ("ramilevy-040", "רמי לוי יבנה (040)", "ramilevy/040", [sys.executable, "python/ramilevy_fetch.py", "--store", "040"], False),
    ("ramilevy-041", "רמי לוי רחובות (041)", "ramilevy/041", [sys.executable, "python/ramilevy_fetch.py", "--store", "041"], False),
    ("ramilevy-042", "רמי לוי לוד (042)", "ramilevy/042", [sys.executable, "python/ramilevy_fetch.py", "--store", "042"], False),
    ("ramilevy-043", "רמי לוי ראשון לציון (043)", "ramilevy/043", [sys.executable, "python/ramilevy_fetch.py", "--store", "043"], False),
    ("ramilevy-044", "רמי לוי חדרה (044)", "ramilevy/044", [sys.executable, "python/ramilevy_fetch.py", "--store", "044"], False),
    ("ramilevy-045", "רמי לוי בת ים (045)", "ramilevy/045", [sys.executable, "python/ramilevy_fetch.py", "--store", "045"], False),
    ("ramilevy-046", "רמי לוי רעננה (046)", "ramilevy/046", [sys.executable, "python/ramilevy_fetch.py", "--store", "046"], False),
    ("ramilevy-048", "רמי לוי עטרות (048)", "ramilevy/048", [sys.executable, "python/ramilevy_fetch.py", "--store", "048"], False),
    ("ramilevy-049", "רמי לוי בית שמש (049)", "ramilevy/049", [sys.executable, "python/ramilevy_fetch.py", "--store", "049"], False),
    ("ramilevy-050", "רמי לוי חולון (050)", "ramilevy/050", [sys.executable, "python/ramilevy_fetch.py", "--store", "050"], False),
    ("ramilevy-053", "רמי לוי אריאל (053)", "ramilevy/053", [sys.executable, "python/ramilevy_fetch.py", "--store", "053"], False),
    ("ramilevy-054", "רמי לוי קרית גת (054)", "ramilevy/054", [sys.executable, "python/ramilevy_fetch.py", "--store", "054"], False),
    ("ramilevy-055", "רמי לוי רמת החייל (055)", "ramilevy/055", [sys.executable, "python/ramilevy_fetch.py", "--store", "055"], False),
    ("ramilevy-056", "רמי לוי אשקלון צפון (056)", "ramilevy/056", [sys.executable, "python/ramilevy_fetch.py", "--store", "056"], False),
    ("ramilevy-057", "רמי לוי עזריאלי חיפה (057)", "ramilevy/057", [sys.executable, "python/ramilevy_fetch.py", "--store", "057"], False),
    ("ramilevy-058", "רמי לוי חדרה ויוה (058)", "ramilevy/058", [sys.executable, "python/ramilevy_fetch.py", "--store", "058"], False),
    ("ramilevy-059", "רמי לוי רמלה (059)", "ramilevy/059", [sys.executable, "python/ramilevy_fetch.py", "--store", "059"], False),
    ("ramilevy-061", "רמי לוי כרמי גת (061)", "ramilevy/061", [sys.executable, "python/ramilevy_fetch.py", "--store", "061"], False),
    ("ramilevy-062", "רמי לוי צק פוסט (062)", "ramilevy/062", [sys.executable, "python/ramilevy_fetch.py", "--store", "062"], False),
    ("ramilevy-063", "רמי לוי ביג באר שבע החדש (063)", "ramilevy/063", [sys.executable, "python/ramilevy_fetch.py", "--store", "063"], False),
    ("ramilevy-064", "רמי לוי אור עקיבא (064)", "ramilevy/064", [sys.executable, "python/ramilevy_fetch.py", "--store", "064"], False),
    ("ramilevy-066", "רמי לוי מגדל העמק (066)", "ramilevy/066", [sys.executable, "python/ramilevy_fetch.py", "--store", "066"], False),
    ("ramilevy-068", "רמי לוי יהלום נתניה (068)", "ramilevy/068", [sys.executable, "python/ramilevy_fetch.py", "--store", "068"], False),
    ("ramilevy-069", "רמי לוי אופקים (069)", "ramilevy/069", [sys.executable, "python/ramilevy_fetch.py", "--store", "069"], False),
    ("ramilevy-070", "רמי לוי שדרות (070)", "ramilevy/070", [sys.executable, "python/ramilevy_fetch.py", "--store", "070"], False),
    ("ramilevy-071", "רמי לוי רמת בית שמש (071)", "ramilevy/071", [sys.executable, "python/ramilevy_fetch.py", "--store", "071"], False),
    ("ramilevy-074", "רמי לוי בית שאן (074)", "ramilevy/074", [sys.executable, "python/ramilevy_fetch.py", "--store", "074"], False),
    ("ramilevy-203", "רמי לוי אילת (203)", "ramilevy/203", [sys.executable, "python/ramilevy_fetch.py", "--store", "203"], False),
    ("ramilevy-700", "רמי לוי - בית הפירות פסגת זאב (700)", "ramilevy/700", [sys.executable, "python/ramilevy_fetch.py", "--store", "700"], False),
    ("ramilevy-703", "רמי לוי - בית הפירות פת (703)", "ramilevy/703", [sys.executable, "python/ramilevy_fetch.py", "--store", "703"], False),
    ("ramilevy-704", "רמי לוי - בית הפירות בית שמש (704)", "ramilevy/704", [sys.executable, "python/ramilevy_fetch.py", "--store", "704"], False),
    ("ramilevy-705", "רמי לוי - בית הפירות קריית יוב (705)", "ramilevy/705", [sys.executable, "python/ramilevy_fetch.py", "--store", "705"], False),
    ("ramilevy-706", "רמי לוי - ב.הפירות ארמון הנציב (706)", "ramilevy/706", [sys.executable, "python/ramilevy_fetch.py", "--store", "706"], False),
    ("ramilevy-708", "רמי לוי עזריאלי אור יהודה (708)", "ramilevy/708", [sys.executable, "python/ramilevy_fetch.py", "--store", "708"], False),
    ("ramilevy-709", "רמי לוי שבט לוי אשדוד (709)", "ramilevy/709", [sys.executable, "python/ramilevy_fetch.py", "--store", "709"], False),
    ("ramilevy-710", "רמי לוי אלי כהן אשקלון (710)", "ramilevy/710", [sys.executable, "python/ramilevy_fetch.py", "--store", "710"], False),
    ("ramilevy-711", "רמי לוי רגר באר שבע (711)", "ramilevy/711", [sys.executable, "python/ramilevy_fetch.py", "--store", "711"], False),
    ("ramilevy-712", "רמי לוי מנחם בגין גבעת שמואל (712)", "ramilevy/712", [sys.executable, "python/ramilevy_fetch.py", "--store", "712"], False),
    ("ramilevy-713", "רמי לוי בן גוריון גבעתיים (713)", "ramilevy/713", [sys.executable, "python/ramilevy_fetch.py", "--store", "713"], False),
    ("ramilevy-714", "רמי לוי מגדיאל הוד השרון (714)", "ramilevy/714", [sys.executable, "python/ramilevy_fetch.py", "--store", "714"], False),
    ("ramilevy-715", "רמי לוי סוקולוב הרצליה (715)", "ramilevy/715", [sys.executable, "python/ramilevy_fetch.py", "--store", "715"], False),
    ("ramilevy-716", "רמי לוי הרצל חדרה (716)", "ramilevy/716", [sys.executable, "python/ramilevy_fetch.py", "--store", "716"], False),
    ("ramilevy-717", "רמי לוי הנשיא חדרה (717)", "ramilevy/717", [sys.executable, "python/ramilevy_fetch.py", "--store", "717"], False),
    ("ramilevy-718", "רמי לוי שוויצריה סוקולוב (718)", "ramilevy/718", [sys.executable, "python/ramilevy_fetch.py", "--store", "718"], False),
    ("ramilevy-719", "רמי לוי רוטשילד כפר סבא (719)", "ramilevy/719", [sys.executable, "python/ramilevy_fetch.py", "--store", "719"], False),
    ("ramilevy-720", "רמי לוי הרטום נתניה (720)", "ramilevy/720", [sys.executable, "python/ramilevy_fetch.py", "--store", "720"], False),
    ("ramilevy-721", "רמי לוי שוויצריה ויצמן נתניה (721)", "ramilevy/721", [sys.executable, "python/ramilevy_fetch.py", "--store", "721"], False),
    ("ramilevy-722", "רמי לוי חטיבה תשע עפולה (722)", "ramilevy/722", [sys.executable, "python/ramilevy_fetch.py", "--store", "722"], False),
    ("ramilevy-723", "רמי לוי הארז פרדסיה (723)", "ramilevy/723", [sys.executable, "python/ramilevy_fetch.py", "--store", "723"], False),
    ("ramilevy-724", "רמי לוי קניון אבנת פתח תקווה (724)", "ramilevy/724", [sys.executable, "python/ramilevy_fetch.py", "--store", "724"], False),
    ("ramilevy-725", "רמי לוי שטמפפר פתח תקווה (725)", "ramilevy/725", [sys.executable, "python/ramilevy_fetch.py", "--store", "725"], False),
    ("ramilevy-726", "רמי לוי רוטשילד פתח תקווה (726)", "ramilevy/726", [sys.executable, "python/ramilevy_fetch.py", "--store", "726"], False),
    ("ramilevy-727", "רמי לוי קיריון קרית ביאליק (727)", "ramilevy/727", [sys.executable, "python/ramilevy_fetch.py", "--store", "727"], False),
    ("ramilevy-728", "רמי לוי שבזי ראש העין (728)", "ramilevy/728", [sys.executable, "python/ramilevy_fetch.py", "--store", "728"], False),
    ("ramilevy-729", "רמי לוי קניון הבאר (729)", "ramilevy/729", [sys.executable, "python/ramilevy_fetch.py", "--store", "729"], False),
    ("ramilevy-730", "רמי לוי רוטשילד ראשון לציון (730)", "ramilevy/730", [sys.executable, "python/ramilevy_fetch.py", "--store", "730"], False),
    ("ramilevy-731", "רמי לוי ביאליק רמת גן (731)", "ramilevy/731", [sys.executable, "python/ramilevy_fetch.py", "--store", "731"], False),
    ("ramilevy-732", "רמי לוי אחוזה רעננה (732)", "ramilevy/732", [sys.executable, "python/ramilevy_fetch.py", "--store", "732"], False),
    ("ramilevy-733", "רמי לוי בן יהודה תל אביב (733)", "ramilevy/733", [sys.executable, "python/ramilevy_fetch.py", "--store", "733"], False),
    ("ramilevy-734", "רמי לוי אסתר המלכה תל אביב (734)", "ramilevy/734", [sys.executable, "python/ramilevy_fetch.py", "--store", "734"], False),
    ("ramilevy-735", "רמי לוי החשמונאים תל אביב (735)", "ramilevy/735", [sys.executable, "python/ramilevy_fetch.py", "--store", "735"], False),
    ("ramilevy-736", "רמי לוי שוקן תל אביב (736)", "ramilevy/736", [sys.executable, "python/ramilevy_fetch.py", "--store", "736"], False),
    ("ramilevy-737", "רמי לוי בן יהודה תל אביב (737)", "ramilevy/737", [sys.executable, "python/ramilevy_fetch.py", "--store", "737"], False),
    ("freshmarket-022", "מחסני להב נתניה (022)", "freshmarket/022", [sys.executable, "python/ramilevy_fetch.py", "--store", "022", "--user", "freshmarket", "--chain-dir", "freshmarket"], False),
    ("osher-ad-010", "אושר עד פתח תקווה - סגולה (010)", "osher-ad/010", [sys.executable, "python/ramilevy_fetch.py", "--store", "010", "--user", "osherad", "--chain-dir", "osher-ad"], False),
    ("osher-ad-001", "אושר עד מגדל העמק (001)", "osher-ad/001", [sys.executable, "python/ramilevy_fetch.py", "--store", "001", "--user", "osherad", "--chain-dir", "osher-ad"], False),
    ("osher-ad-003", "אושר עד גבעת שאול (003)", "osher-ad/003", [sys.executable, "python/ramilevy_fetch.py", "--store", "003", "--user", "osherad", "--chain-dir", "osher-ad"], False),
    ("osher-ad-005", "אושר עד קרית ביאליק (005)", "osher-ad/005", [sys.executable, "python/ramilevy_fetch.py", "--store", "005", "--user", "osherad", "--chain-dir", "osher-ad"], False),
    ("osher-ad-006", "אושר עד כנות (006)", "osher-ad/006", [sys.executable, "python/ramilevy_fetch.py", "--store", "006", "--user", "osherad", "--chain-dir", "osher-ad"], False),
    ("osher-ad-009", "אושר עד אשדוד (009)", "osher-ad/009", [sys.executable, "python/ramilevy_fetch.py", "--store", "009", "--user", "osherad", "--chain-dir", "osher-ad"], False),
    ("osher-ad-011", "אושר עד בני ברק (011)", "osher-ad/011", [sys.executable, "python/ramilevy_fetch.py", "--store", "011", "--user", "osherad", "--chain-dir", "osher-ad"], False),
    ("osher-ad-013", "אושר עד באר שבע (013)", "osher-ad/013", [sys.executable, "python/ramilevy_fetch.py", "--store", "013", "--user", "osherad", "--chain-dir", "osher-ad"], False),
    ("osher-ad-014", "אושר עד חדרה (014)", "osher-ad/014", [sys.executable, "python/ramilevy_fetch.py", "--store", "014", "--user", "osherad", "--chain-dir", "osher-ad"], False),
    ("osher-ad-016", "אושר עד בית שמש - גליל (016)", "osher-ad/016", [sys.executable, "python/ramilevy_fetch.py", "--store", "016", "--user", "osherad", "--chain-dir", "osher-ad"], False),
    ("osher-ad-018", "אושר עד ביתר עילית (018)", "osher-ad/018", [sys.executable, "python/ramilevy_fetch.py", "--store", "018", "--user", "osherad", "--chain-dir", "osher-ad"], False),
    ("osher-ad-019", "אושר עד עפולה (019)", "osher-ad/019", [sys.executable, "python/ramilevy_fetch.py", "--store", "019", "--user", "osherad", "--chain-dir", "osher-ad"], False),
    ("osher-ad-020", "אושר עד לוד (020)", "osher-ad/020", [sys.executable, "python/ramilevy_fetch.py", "--store", "020", "--user", "osherad", "--chain-dir", "osher-ad"], False),
    ("osher-ad-022", "אושר עד אשקלון בת הדר (022)", "osher-ad/022", [sys.executable, "python/ramilevy_fetch.py", "--store", "022", "--user", "osherad", "--chain-dir", "osher-ad"], False),
    ("osher-ad-023", "אושר עד נתניה (023)", "osher-ad/023", [sys.executable, "python/ramilevy_fetch.py", "--store", "023", "--user", "osherad", "--chain-dir", "osher-ad"], False),
    ("osher-ad-024", "אושר עד תל אביב (024)", "osher-ad/024", [sys.executable, "python/ramilevy_fetch.py", "--store", "024", "--user", "osherad", "--chain-dir", "osher-ad"], False),
    ("osher-ad-025", "אושר עד ראשון לציון (025)", "osher-ad/025", [sys.executable, "python/ramilevy_fetch.py", "--store", "025", "--user", "osherad", "--chain-dir", "osher-ad"], False),
    ("osher-ad-026", "אושר עד תלפיות (026)", "osher-ad/026", [sys.executable, "python/ramilevy_fetch.py", "--store", "026", "--user", "osherad", "--chain-dir", "osher-ad"], False),
    ("osher-ad-028", "אושר עד שמגר (028)", "osher-ad/028", [sys.executable, "python/ramilevy_fetch.py", "--store", "028", "--user", "osherad", "--chain-dir", "osher-ad"], False),
    ("osher-ad-029", "אושר עד קרית ים (029)", "osher-ad/029", [sys.executable, "python/ramilevy_fetch.py", "--store", "029", "--user", "osherad", "--chain-dir", "osher-ad"], False),
    ("osher-ad-030", "אושר עד חיפה (030)", "osher-ad/030", [sys.executable, "python/ramilevy_fetch.py", "--store", "030", "--user", "osherad", "--chain-dir", "osher-ad"], False),
    ("osher-ad-031", "אושר עד כפר סבא (031)", "osher-ad/031", [sys.executable, "python/ramilevy_fetch.py", "--store", "031", "--user", "osherad", "--chain-dir", "osher-ad"], False),
    ("osher-ad-032", "אושר עד קרית אונו (032)", "osher-ad/032", [sys.executable, "python/ramilevy_fetch.py", "--store", "032", "--user", "osherad", "--chain-dir", "osher-ad"], False),
    ("osher-ad-034", "אושר עד עד הלום (034)", "osher-ad/034", [sys.executable, "python/ramilevy_fetch.py", "--store", "034", "--user", "osherad", "--chain-dir", "osher-ad"], False),
    ("mahsanei-hashuk-263", "מחסני השוק בנימין נתניה (263)", "mahsanei-hashuk/263", [sys.executable, "python/matrixcatalog_fetch.py", "--store", "263"], False),
    ("carrefour-407", "קרפור מרקט חפיף חולון (407)", "carrefour/407", [sys.executable, "python/carrefour_fetch.py", "--store", "407"], False),
    ("netiv-hachesed-042", "נתיב החסד נתניה (042)", "netiv-hachesed/042", [sys.executable, "python/netivhachesed_fetch.py", "--store", "042"], False),
    ("shufersal-765", "יש חסד בן איש חי (765)", "shufersal/765", [sys.executable, "python/shufersal_fetch.py", "--store", "765"], False),
    ("shufersal-611", "יש חסד בני ברק- השומר (611)", "shufersal/611", [sys.executable, "python/shufersal_fetch.py", "--store", "611"], False),
    ("shufersal-610", "יש חסד ירושלים- רמת שלמה (610)", "shufersal/610", [sys.executable, "python/shufersal_fetch.py", "--store", "610"], False),
    ("shufersal-609", "יש חסד אלעד-ניסים גאון (609)", "shufersal/609", [sys.executable, "python/shufersal_fetch.py", "--store", "609"], False),
    ("shufersal-608", "יש חסד ירושלים-קרית שאול (608)", "shufersal/608", [sys.executable, "python/shufersal_fetch.py", "--store", "608"], False),
    ("shufersal-607", "יש חסד מודיעיןעלי-ק.ספר (607)", "shufersal/607", [sys.executable, "python/shufersal_fetch.py", "--store", "607"], False),
    ("shufersal-606", "יש חסד בית שמש- מ. מסחרי (606)", "shufersal/606", [sys.executable, "python/shufersal_fetch.py", "--store", "606"], False),
    ("shufersal-593", "יש חסד באר טוביה (593)", "shufersal/593", [sys.executable, "python/shufersal_fetch.py", "--store", "593"], False),
    ("shufersal-499", "יש חסד עפולה עילית (499)", "shufersal/499", [sys.executable, "python/shufersal_fetch.py", "--store", "499"], False),
    ("shufersal-496", "יש חסד כנפי נשרים (496)", "shufersal/496", [sys.executable, "python/shufersal_fetch.py", "--store", "496"], False),
    ("shufersal-364", "יש חסד בית וגן (364)", "shufersal/364", [sys.executable, "python/shufersal_fetch.py", "--store", "364"], False),
    ("shufersal-349", "יש חסד צפת-כנען (349)", "shufersal/349", [sys.executable, "python/shufersal_fetch.py", "--store", "349"], False),
    ("shufersal-295", "יש חסד בני ברק-שלמה המלך (295)", "shufersal/295", [sys.executable, "python/shufersal_fetch.py", "--store", "295"], False),
    ("shufersal-234", "יש חסד רסידו (234)", "shufersal/234", [sys.executable, "python/shufersal_fetch.py", "--store", "234"], False),
    ("shufersal-219", "יש חסד בני ברק- עזרא (219)", "shufersal/219", [sys.executable, "python/shufersal_fetch.py", "--store", "219"], False),
    ("shufersal-133", "יש חסד ביתר עילית- הר\"ן (133)", "shufersal/133", [sys.executable, "python/shufersal_fetch.py", "--store", "133"], False),
    ("shufersal-111", "יש חסד טבריה עלית-לב האג (111)", "shufersal/111", [sys.executable, "python/shufersal_fetch.py", "--store", "111"], False),
    ("shufersal-81", "יש חסד מודיעין עלית דרום (81)", "shufersal/81", [sys.executable, "python/shufersal_fetch.py", "--store", "81"], False),
    ("shufersal-73", "יש חסד אשדוד (73)", "shufersal/73", [sys.executable, "python/shufersal_fetch.py", "--store", "73"], False),
    ("shufersal-62", "יש חסד רכסים (62)", "shufersal/62", [sys.executable, "python/shufersal_fetch.py", "--store", "62"], False),
    ("shufersal-314", "יש חיפה- צרפת (314)", "shufersal/314", [sys.executable, "python/shufersal_fetch.py", "--store", "314"], False),
    ("shufersal-307", "יש קרית אתא- זבולון (307)", "shufersal/307", [sys.executable, "python/shufersal_fetch.py", "--store", "307"], False),
    ("shufersal-306", "יש נוה שאנן חיפה- חניתה (306)", "shufersal/306", [sys.executable, "python/shufersal_fetch.py", "--store", "306"], False),
    ("shufersal-288", "יש רחובות- סירני (288)", "shufersal/288", [sys.executable, "python/shufersal_fetch.py", "--store", "288"], False),
    ("shufersal-207", "יש אור יהודה - אליהו סעדו (207)", "shufersal/207", [sys.executable, "python/shufersal_fetch.py", "--store", "207"], False),
    ("shufersal-78", "יש הר נוף ירושלים-שאולזו (78)", "shufersal/78", [sys.executable, "python/shufersal_fetch.py", "--store", "78"], False),
    ("shufersal-21", "יש מרים ירושלים- פארן (21)", "shufersal/21", [sys.executable, "python/shufersal_fetch.py", "--store", "21"], False),
    ("shufersal-854", "שופרסל דיל גבעת אלונים (854)", "shufersal/854", [sys.executable, "python/shufersal_fetch.py", "--store", "854"], False),
    ("shufersal-790", "שופרסל דיל רמלה (790)", "shufersal/790", [sys.executable, "python/shufersal_fetch.py", "--store", "790"], False),
    ("shufersal-361", "שופרסל דיל מגדל העמק- א ת דרומי (361)", "shufersal/361", [sys.executable, "python/shufersal_fetch.py", "--store", "361"], False),
    ("shufersal-359", "שופרסל דיל חיפה- גרנד קניון (359)", "shufersal/359", [sys.executable, "python/shufersal_fetch.py", "--store", "359"], False),
    ("shufersal-357", "שופרסל דיל צורן קדימה- לב השרון (357)", "shufersal/357", [sys.executable, "python/shufersal_fetch.py", "--store", "357"], False),
    ("shufersal-350", "שופרסל דיל גבעת אולגה-הרב ניסים (350)", "shufersal/350", [sys.executable, "python/shufersal_fetch.py", "--store", "350"], False),
    ("shufersal-344", "שופרסל דיל מעלות- דרך האלוף עוז (344)", "shufersal/344", [sys.executable, "python/shufersal_fetch.py", "--store", "344"], False),
    ("shufersal-342", "שופרסל דיל כרמיאל- קניון לב (342)", "shufersal/342", [sys.executable, "python/shufersal_fetch.py", "--store", "342"], False),
    ("shufersal-339", "שופרסל דיל טבריה- העמקים (339)", "shufersal/339", [sys.executable, "python/shufersal_fetch.py", "--store", "339"], False),
    ("shufersal-312", "שופרסל דיל חיפה- קרית אליעזר (312)", "shufersal/312", [sys.executable, "python/shufersal_fetch.py", "--store", "312"], False),
    ("shufersal-290", "שופרסל דיל פ\"ת- יכין סנטר (290)", "shufersal/290", [sys.executable, "python/shufersal_fetch.py", "--store", "290"], False),
    ("shufersal-282", "שופרסל דיל צומת גבעת מרדכי (282)", "shufersal/282", [sys.executable, "python/shufersal_fetch.py", "--store", "282"], False),
    ("shufersal-281", "שופרסל דיל מגדל העמק- המדע (281)", "shufersal/281", [sys.executable, "python/shufersal_fetch.py", "--store", "281"], False),
    ("mahsanei-hashuk-246", "מחסני השוק חפץ חיים נתניה (246)", "mahsanei-hashuk/246", [sys.executable, "python/matrixcatalog_fetch.py", "--store", "246"], False),
    ("mahsanei-hashuk-247", "מחסני השוק לב יסמין נתניה (247)", "mahsanei-hashuk/247", [sys.executable, "python/matrixcatalog_fetch.py", "--store", "247"], False),
    ("mahsanei-hashuk-262", "מחסני השוק ויצמן נתניה (262)", "mahsanei-hashuk/262", [sys.executable, "python/matrixcatalog_fetch.py", "--store", "262"], False),
    ("mahsanei-hashuk-264", "מחסני השוק פולג נתניה (264)", "mahsanei-hashuk/264", [sys.executable, "python/matrixcatalog_fetch.py", "--store", "264"], False),
    ("mahsanei-hashuk-289", "מחסני השוק ניצה נתניה (289)", "mahsanei-hashuk/289", [sys.executable, "python/matrixcatalog_fetch.py", "--store", "289"], False),
    ("mahsanei-hashuk-261", "מחסני השוק ראשון לציון (261)", "mahsanei-hashuk/261", [sys.executable, "python/matrixcatalog_fetch.py", "--store", "261"], False),
    ("mahsanei-hashuk-277", "מחסני השוק הראשונים ראשל\"צ (277)", "mahsanei-hashuk/277", [sys.executable, "python/matrixcatalog_fetch.py", "--store", "277"], False),
    ("mahsanei-hashuk-290", "מחסני השוק כפר סבא (290)", "mahsanei-hashuk/290", [sys.executable, "python/matrixcatalog_fetch.py", "--store", "290"], False),
    ("mahsanei-hashuk-083", "מחסני השוק גבעת שמואל (083)", "mahsanei-hashuk/083", [sys.executable, "python/matrixcatalog_fetch.py", "--store", "083"], False),
    ("mahsanei-hashuk-091", "מחסני השוק ז'בוטינסקי רמת גן (091)", "mahsanei-hashuk/091", [sys.executable, "python/matrixcatalog_fetch.py", "--store", "091"], False),
    ("mahsanei-hashuk-054", "מחסני השוק רחובות הנשיא (054)", "mahsanei-hashuk/054", [sys.executable, "python/matrixcatalog_fetch.py", "--store", "054"], False),
    ("mahsanei-hashuk-265", "מחסני השוק רחובות גורודצקי (265)", "mahsanei-hashuk/265", [sys.executable, "python/matrixcatalog_fetch.py", "--store", "265"], False),
    ("mahsanei-hashuk-052", "מחסני השוק מודיעין (052)", "mahsanei-hashuk/052", [sys.executable, "python/matrixcatalog_fetch.py", "--store", "052"], False),
    ("mahsanei-hashuk-072", "מחסני השוק הפלמ\"ח אשדוד (072)", "mahsanei-hashuk/072", [sys.executable, "python/matrixcatalog_fetch.py", "--store", "072"], False),
    ("mahsanei-hashuk-260", "מחסני השוק אשדוד דב גור (260)", "mahsanei-hashuk/260", [sys.executable, "python/matrixcatalog_fetch.py", "--store", "260"], False),
    ("mahsanei-hashuk-244", "מחסני השוק יבנה (244)", "mahsanei-hashuk/244", [sys.executable, "python/matrixcatalog_fetch.py", "--store", "244"], False),
    ("mahsanei-hashuk-245", "מחסני השוק גדרה (245)", "mahsanei-hashuk/245", [sys.executable, "python/matrixcatalog_fetch.py", "--store", "245"], False),
    ("mahsanei-hashuk-202", "מחסני השוק בית הכרם ירושלים (202)", "mahsanei-hashuk/202", [sys.executable, "python/matrixcatalog_fetch.py", "--store", "202"], False),
    ("mahsanei-hashuk-203", "מחסני השוק הפלמ\"ח ירושלים (203)", "mahsanei-hashuk/203", [sys.executable, "python/matrixcatalog_fetch.py", "--store", "203"], False),
    ("mahsanei-hashuk-001", "מחסני השוק באר שבע בית אשל (001)", "mahsanei-hashuk/001", [sys.executable, "python/matrixcatalog_fetch.py", "--store", "001"], False),
]


def today_il_yyyymmdd() -> str:
    return datetime.datetime.now(TZ_IL).date().strftime("%Y%m%d")


def has_todays_file(raw_subdir: str, today_str: str) -> bool:
    raw_dir = ROOT / "data" / "raw" / raw_subdir
    if not raw_dir.is_dir():
        return False
    for p in raw_dir.iterdir():
        if p.is_file() and today_str in p.name and p.stat().st_size > 1024:
            return True
    return False


def _file_sort_key(p: pathlib.Path):
    m = re.findall(r"-(\d{8})-?(\d{4,6})?", p.name)
    stamp = m[-1] if m else ("00000000", "000000")
    return (stamp, p.stat().st_mtime, p.name)


def prune_old_files(raw_subdir: str, keep: int = 3) -> int:
    raw_dir = ROOT / "data" / "raw" / raw_subdir
    if not raw_dir.is_dir():
        return 0
    files = sorted(
        [p for p in raw_dir.iterdir() if p.is_file() and p.name.lower().startswith("pricefull")],
        key=_file_sort_key,
    )
    removed = 0
    if len(files) > keep:
        for old in files[:-keep]:
            old.unlink()
            removed += 1
    return removed


def _portal_key(job_id: str) -> str:
    if job_id.startswith("shufersal-"):
        return "shufersal"
    if job_id.startswith("ramilevy-") or job_id.startswith("freshmarket-") or job_id.startswith("osher-ad-"):
        return "cerberus"
    return "default"


def run_with_retries(cmd, retries=3, backoff=(5, 15)):
    last_rc = 1
    logs = []
    for attempt in range(1, retries + 1):
        res = subprocess.run(
            cmd,
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        if res.stdout:
            logs.append(res.stdout.rstrip())
        last_rc = res.returncode
        if last_rc == 0:
            return 0, attempt, "\n".join(logs)
        if last_rc == 1:
            # Deterministic data error — do not retry
            return last_rc, attempt, "\n".join(logs)
        if attempt < retries:
            wait = backoff[min(attempt - 1, len(backoff) - 1)]
            logs.append(f"Attempt {attempt}/{retries} failed (exit {last_rc}); retrying in {wait}s...")
            time.sleep(wait)
    return last_rc, retries, "\n".join(logs)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--workers", type=int, default=6, help="Max concurrent branch fetches")
    parser.add_argument("--force", action="store_true", help="Fetch all branches even if today's file already exists")
    parser.add_argument("--include-disabled", action="store_true", help="Also attempt jobs marked in DISABLED_JOBS")
    parser.add_argument("--keep", type=int, default=3, help="Number of recent PriceFull files to retain per branch (0 disables pruning)")
    args = parser.parse_args()

    today_str = today_il_yyyymmdd()
    print_lock = threading.Lock()
    semaphores = {
        "shufersal": threading.Semaphore(max(1, min(args.workers, 6))),
        "cerberus": threading.Semaphore(2),
        "default": threading.Semaphore(3),
    }

    indexed_results = {}
    to_fetch = []

    for idx, job in enumerate(JOBS):
        job_id, label, raw_subdir, cmd, required = job
        disabled_reason = None if args.include_disabled else DISABLED_JOBS.get(job_id)
        if disabled_reason:
            print(f"=== {job_id}: SKIP (disabled: {disabled_reason}) ===")
            indexed_results[idx] = (job_id, label, required, False, "disabled", 0, 0)
        elif not args.force and has_todays_file(raw_subdir, today_str):
            print(f"=== {job_id}: SKIP (already have today's file {today_str}) ===")
            indexed_results[idx] = (job_id, label, required, True, "skipped", 0, 0)
        else:
            to_fetch.append((idx, job))

    def worker(idx_job):
        idx, (job_id, label, raw_subdir, cmd, required) = idx_job
        sem = semaphores[_portal_key(job_id)]
        with sem:
            rc, attempts, output = run_with_retries(cmd, retries=args.retries)
        ok = rc == 0
        status = "OK" if ok else f"FAILED (exit {rc})"
        with print_lock:
            print(f"=== Fetching {job_id}: {label} ===", flush=True)
            if output:
                print(output, flush=True)
            print(f"--- {job_id}: {status} after {attempts} attempt(s) ---", flush=True)
        return idx, (job_id, label, required, ok, "fetched", rc, attempts)

    if to_fetch:
        max_workers = max(1, min(args.workers, len(to_fetch)))
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
            for idx, res in pool.map(worker, to_fetch):
                indexed_results[idx] = res

    results = [indexed_results[i] for i in range(len(JOBS))]

    total_pruned = 0
    if args.keep > 0:
        for _, _, raw_subdir, _, _ in JOBS:
            total_pruned += prune_old_files(raw_subdir, keep=args.keep)
        if total_pruned:
            print(f"Pruned {total_pruned} old PriceFull file(s) (keeping latest {args.keep} per branch).")

    summary_lines = ["### סיכום הורדת נתונים יומית", "", "| סניף | סטטוס | ניסיונות |", "|---|---|---|"]
    for job_id, label, required, ok, state, rc, attempts in results:
        if state == "disabled":
            badge = "⏸️ מושבת זמנית (פורטל לא זמין)"
        elif state == "skipped":
            badge = "⏭️ כבר קיים מהיום"
        elif ok:
            badge = "✅ עודכן"
        elif required:
            badge = "❌ נכשל זמנית (אתר קודם קיים)"
        else:
            badge = "⚠️ נכשל (פורטל בעייתי, נשמר קובץ קודם)"
        summary_lines.append(f"| {label} (`{job_id}`) | {badge} | {attempts} |")

    summary_text = "\n".join(summary_lines) + "\n"
    print("\n" + summary_text)

    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as f:
            f.write(summary_text)

    if sum(1 for r in results if r[3]) == 0:
        print("ERROR: All store downloads failed!", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
