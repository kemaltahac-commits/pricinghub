"""
metrics.py — PricingHub log analizcisi

data/task_run.log dosyasini okur, calisma bloklarini ayirir,
scrape_runs / scrape_products tablolarina yazar ve guvenilirlik raporu basar.

Kullanim:
    python scripts/metrics.py
    python scripts/metrics.py --dry-run     # DB'ye yazmadan sadece rapor
"""

from __future__ import annotations

import argparse
import re
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG_PATH = ROOT / "data" / "task_run.log"

# --- Zaman dilimi -----------------------------------------------------------
# 25 Kasim 2026'ya kadar log YEREL saat (UTC+3) yazdi.
# 26 Kasim 2026'dan itibaren UTC yaziyor.
TZ_CUTOVER = date(2026, 11, 26)
LOCAL_OFFSET = timedelta(hours=3)

# --- Log satir kaliplari ----------------------------------------------------
RE_LINE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) \| ?(.*)$")
RE_START = re.compile(r"^=+ scrape basladi =+$")
RE_END = re.compile(r"^=+ bitti: (\d+) basarili, (\d+) basarisiz =+$")
RE_OK = re.compile(r"^BASARILI: (.+?) \| ([\d.,]+)$")
RE_RETRY = re.compile(r"^\s*deneme (\d+)/(\d+) basarisiz: (.+)$")
RE_FAIL = re.compile(r"^HATA: (\d+) denemede alinamadi: (\S+)$")

TITLE_SUFFIXES = (" - Fiyatı", " - Fiyat", " | Trendyol")


# --- Yardimcilar ------------------------------------------------------------
def read_log(path: Path) -> str:
    """Iki log dosyasi farkli encoding'de: UTF-8 dene, olmazsa cp1254, sonra latin-1."""
    raw = path.read_bytes()
    for enc in ("utf-8", "cp1254", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def parse_price(s: str) -> float:
    """'13.849,00' ve '13849.00' formatlarini tek fonksiyonda normalize eder."""
    s = s.strip()
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    return float(s)


def clean_title(t: str) -> str:
    for suf in TITLE_SUFFIXES:
        if t.endswith(suf):
            t = t[: -len(suf)]
    return t.strip()


def resolve_db() -> Path:
    default = ROOT / "data" / "pricinghub.db"
    if default.exists():
        return default
    for cand in sorted((ROOT / "data").glob("*.db")) + sorted(ROOT.glob("*.db")):
        return cand
    return default


# --- Parser -----------------------------------------------------------------
def parse_runs(text: str) -> list[dict]:
    runs: list[dict] = []
    cur: dict | None = None
    retries: dict[str, dict] = {}

    def new_run(ts: datetime, inferred: bool) -> dict:
        return {"start": ts, "end": None, "ok": 0, "fail": 0,
                "products": [], "inferred_start": inferred}

    for raw in text.splitlines():
        m = RE_LINE.match(raw.lstrip("\ufeff"))
        if not m:
            continue
        ts = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
        body = m.group(2)

        if RE_START.match(body):
            if cur:
                runs.append(cur)
            cur, retries = new_run(ts, False), {}
            continue

        if cur is None:
            # 'basladi' satiri log rotasyonunda kaybolmus olabilir
            cur, retries = new_run(ts, True), {}

        me = RE_END.match(body)
        if me:
            cur["ok"] = int(me.group(1))
            cur["fail"] = int(me.group(2))
            cur["end"] = ts
            runs.append(cur)
            cur, retries = None, {}
            continue

        mo = RE_OK.match(body)
        if mo:
            cur["products"].append({
                "product": mo.group(1).strip(),
                "price": parse_price(mo.group(2)),
                "status": "ok", "attempts": 1, "error": None,
            })
            continue

        mr = RE_RETRY.match(body)
        if mr:
            parts = [p.strip() for p in mr.group(3).split(" | ")]
            reason, _, url = parts[0].partition(": ")
            title = next((p[6:].strip().strip("'") for p in parts[1:]
                          if p.startswith("title=")), "")
            retries[url] = {"title": title, "reason": reason,
                            "attempt": int(mr.group(1))}
            continue

        mf = RE_FAIL.match(body)
        if mf:
            url = mf.group(2)
            info = retries.get(url, {})
            cur["products"].append({
                "product": clean_title(info.get("title", "")) or url,
                "price": None,
                "status": "failed",
                "attempts": int(mf.group(1)),
                "error": info.get("reason", "bilinmeyen"),
            })
            continue

    if cur:
        runs.append(cur)
    return runs


def normalize(run: dict) -> dict:
    """Ham timestamp'i TR yerel saatine cevirir."""
    d = run["start"].date()
    if d < TZ_CUTOVER:
        local_start, local_end = run["start"], run["end"]
    else:
        local_start = run["start"] + LOCAL_OFFSET
        local_end = run["end"] + LOCAL_OFFSET if run["end"] else None

    duration = int((local_end - local_start).total_seconds()) if local_end else None

    if run["end"] is None:
        status = "INCOMPLETE"
    elif run["fail"] == 0 and run["ok"] > 0:
        status = "OK"
    elif run["ok"] > 0:
        status = "PARTIAL"
    else:
        status = "FAILED"

    return {
        "run_date": local_start.date().isoformat(),
        "started_at": local_start.strftime("%Y-%m-%d %H:%M:%S"),
        "finished_at": local_end.strftime("%Y-%m-%d %H:%M:%S") if local_end else None,
        "duration_s": duration,
        "products_ok": run["ok"],
        "products_failed": run["fail"],
        "status": status,
        "products": run["products"],
        "inferred_start": run["inferred_start"],
    }


# --- Veritabani -------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS scrape_runs (
    run_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_date        TEXT NOT NULL,
    started_at      TEXT NOT NULL,
    finished_at     TEXT,
    duration_s      INTEGER,
    products_ok     INTEGER NOT NULL DEFAULT 0,
    products_failed INTEGER NOT NULL DEFAULT 0,
    status          TEXT NOT NULL,
    UNIQUE (run_date, started_at)
);

CREATE TABLE IF NOT EXISTS scrape_products (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    run_date   TEXT NOT NULL,
    started_at TEXT NOT NULL,
    product    TEXT NOT NULL,
    price      REAL,
    status     TEXT NOT NULL,
    attempts   INTEGER,
    error      TEXT
);

CREATE INDEX IF NOT EXISTS idx_runs_date ON scrape_runs (run_date);
CREATE INDEX IF NOT EXISTS idx_products_date ON scrape_products (run_date);
"""


def write_db(db_path: Path, runs: list[dict]) -> None:
    con = sqlite3.connect(db_path)
    try:
        con.executescript(SCHEMA)
        for r in runs:
            con.execute(
                """INSERT OR REPLACE INTO scrape_runs
                   (run_date, started_at, finished_at, duration_s,
                    products_ok, products_failed, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (r["run_date"], r["started_at"], r["finished_at"],
                 r["duration_s"], r["products_ok"], r["products_failed"],
                 r["status"]),
            )
            con.execute(
                "DELETE FROM scrape_products WHERE run_date = ? AND started_at = ?",
                (r["run_date"], r["started_at"]),
            )
            con.executemany(
                """INSERT INTO scrape_products
                   (run_date, started_at, product, price, status, attempts, error)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                [(r["run_date"], r["started_at"], p["product"], p["price"],
                  p["status"], p["attempts"], p["error"]) for p in r["products"]],
            )
        con.commit()
    finally:
        con.close()


# --- Rapor ------------------------------------------------------------------
def report(runs: list[dict]) -> None:
    if not runs:
        print("Log'da calisma blogu bulunamadi.")
        return

    first = date.fromisoformat(runs[0]["run_date"])
    last = date.fromisoformat(runs[-1]["run_date"])
    expected = (last - first).days + 1
    seen = len({r["run_date"] for r in runs})

    attempts = sum(r["products_ok"] + r["products_failed"] for r in runs)
    ok = sum(r["products_ok"] for r in runs)
    failed = sum(r["products_failed"] for r in runs)
    durations = [r["duration_s"] for r in runs if r["duration_s"] is not None]

    print("=== PricingHub Guvenilirlik Raporu ===")
    print(f"Donem          : {first} -> {last} ({expected} gun)")
    print(f"Calisma        : {len(runs)}")
    print(f"Gun kapsami    : {seen}/{expected} gun (%{seen * 100 / expected:.1f})")
    print(f"Urun denemesi  : {attempts} ({ok} basarili, {failed} basarisiz)")
    if attempts:
        print(f"Cekim basarisi : %{ok * 100 / attempts:.1f}")
    if durations:
        print(f"Ortalama sure  : {sum(durations) / len(durations):.0f} s")
    print()

    print(f"{'Tarih':<12}{'Baslangic':<11}{'Sure':>6}{'OK':>5}{'FAIL':>6}  Durum")
    for r in runs:
        dur = f"{r['duration_s']}s" if r["duration_s"] is not None else "-"
        flag = " *" if r["inferred_start"] else ""
        print(f"{r['run_date']:<12}{r['started_at'][11:]:<11}{dur:>6}"
              f"{r['products_ok']:>5}{r['products_failed']:>6}  {r['status']}{flag}")

    errors: dict[str, int] = {}
    for r in runs:
        for p in r["products"]:
            if p["status"] == "failed":
                errors[p["error"] or "bilinmeyen"] = errors.get(p["error"] or "bilinmeyen", 0) + 1
    if errors:
        print("\nHata dagilimi:")
        for err, n in sorted(errors.items(), key=lambda kv: -kv[1]):
            print(f"  {err}: {n}")

    if any(r["inferred_start"] for r in runs):
        print("\n* 'basladi' satiri yok; sure ilk olaydan itibaren hesaplandi.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="DB'ye yazma")
    ap.add_argument("--log", default=str(LOG_PATH))
    args = ap.parse_args()

    log_path = Path(args.log)
    if not log_path.exists():
        raise SystemExit(f"Log bulunamadi: {log_path}")

    runs = [normalize(r) for r in parse_runs(read_log(log_path))]
    report(runs)

    if not args.dry_run:
        db = resolve_db()
        write_db(db, runs)
        print(f"\n{len(runs)} calisma yazildi -> {db}")


if __name__ == "__main__":
    main()