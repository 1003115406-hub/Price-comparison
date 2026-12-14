"""Smart daily fetch orchestrator for GitHub Actions.

Runs each configured branch fetcher with automatic retries on transient network/portal errors,
isolates per-branch failures so one down portal never blocks the rest of the stores,
and writes a clear Markdown summary to GITHUB_STEP_SUMMARY when available.
"""
import argparse
import os
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent

# (id, label, command, required)
JOBS = [
    ("citymarket-029", "סיטי מרקט עין גנים (029)", [sys.executable, "python/citymarket_fetch.py", "--store", "029"], True),
    ("shufersal-334", "שופרסל אקספרס שפירא (334)", [sys.executable, "python/shufersal_fetch.py", "--store", "334"], True),
    ("shufersal-15", "יש בשכונה רוטשילד (15)", [sys.executable, "python/shufersal_fetch.py", "--store", "15"], True),
    ("shufersal-22", "שופרסל שלי סמילנסקי נתניה (22)", [sys.executable, "python/shufersal_fetch.py", "--store", "22"], True),
    ("shufersal-300", "יש חסד בארות יצחק (300)", [sys.executable, "python/shufersal_fetch.py", "--store", "300"], True),
    ("ramilevy-034", "רמי לוי פתח תקווה (034)", [sys.executable, "python/ramilevy_fetch.py", "--store", "034"], False),
    ("ramilevy-039", "רמי לוי אונליין (039)", [sys.executable, "python/ramilevy_fetch.py", "--store", "039"], False),
    ("freshmarket-022", "מחסני להב נתניה (022)", [sys.executable, "python/ramilevy_fetch.py", "--store", "022", "--user", "freshmarket", "--chain-dir", "freshmarket"], False),
    ("mahsanei-hashuk-263", "מחסני השוק בנימין נתניה (263)", [sys.executable, "python/matrixcatalog_fetch.py", "--store", "263"], False),
    ("carrefour-407", "קרפור מרקט חפיף חולון (407)", [sys.executable, "python/carrefour_fetch.py", "--store", "407"], False),
    ("netiv-hachesed-042", "נתיב החסד נתניה (042)", [sys.executable, "python/netivhachesed_fetch.py", "--store", "042"], False),
]


def run_with_retries(cmd, retries=3, backoff=(5, 15)):
    last_rc = 1
    for attempt in range(1, retries + 1):
        res = subprocess.run(cmd, cwd=ROOT)
        last_rc = res.returncode
        if last_rc == 0:
            return 0, attempt
        if last_rc == 1:
            # StoreID mismatch — deterministic data error, do not retry
            return last_rc, attempt
        if attempt < retries:
            wait = backoff[min(attempt - 1, len(backoff) - 1)]
            print(f"Attempt {attempt}/{retries} failed (exit {last_rc}); retrying in {wait}s...")
            time.sleep(wait)
    return last_rc, retries


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--retries", type=int, default=3)
    args = parser.parse_args()

    results = []
    for job_id, label, cmd, required in JOBS:
        print(f"=== Fetching {job_id}: {label} ===")
        rc, attempts = run_with_retries(cmd, retries=args.retries)
        ok = rc == 0
        results.append((job_id, label, required, ok, rc, attempts))
        status = "OK" if ok else f"FAILED (exit {rc})"
        print(f"--- {job_id}: {status} after {attempts} attempt(s) ---")

    summary_lines = ["### סיכום הורדה יומית", "", "| סניף | סטטוס | ניסיונות |", "|---|---|---|"]
    for job_id, label, required, ok, rc, attempts in results:
        badge = "✅ עודכן" if ok else ("⚠️ נכשל זמנית (נשמר קובץ קודם)" if required else "⚠️ נכשל (פורטל בעייתי, נשמר קובץ קודם)")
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
