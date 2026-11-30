# PricingHub

Daily price monitoring for selected Trendyol products. Scrapes prices, stores them in SQLite, and makes price movement queryable with SQL. Runs unattended inside Docker, triggered by Windows Task Scheduler.

## Türkçe Özet

Trendyol ürün sayfası fiyatı DOM'a basmıyor — sayfadaki 100'den fazla `data-testid` değerinin hiçbirinde fiyat yok. Fiyat yalnızca sayfaya gömülen schema.org JSON-LD bloğunda duruyor. Bu yüzden selector tabanlı scraper kırılıyor: sayfa 662 KB HTML dönse, başlık doğru gelse bile `[data-testid="current-price"]` hiç var olmuyor ve 20 saniye timeout'a düşüyor.

Çözüm, fiyatı `application/ld+json` içindeki `Product.offers.price` alanından okumak. JSON-LD bir schema.org standardı; Trendyol arayüzü değişse de ayakta kalıyor, çünkü Google'ın zengin sonuçları buna bağlı.

Sistem günde bir kez 09:00'da (Europe/Istanbul) Windows Task Scheduler tarafından tetikleniyor, Docker içinde çalışıyor, sonucu SQLite'a ve log dosyasına yazıyor. Fiyat geçmişi SQL ile sorgulanabilir durumda.

## Problem

Trendyol product pages do not render price into the DOM. Of the 100+ `data-testid` attributes on the page, none carry a price — `add-to-cart-button`, `product-info`, `merchant-info` exist, but no price node. The price lives only inside an embedded schema.org JSON-LD block.

Selector-based scraping therefore fails silently: the page returns ~662 KB of HTML, the title parses correctly, but `[data-testid="current-price"]` never exists and the scraper times out after 20 seconds. The page is not empty — the price is simply not where the selector expects it.

## Solution

The price is read from the `Product` object's `offers.price` field inside `<script type="application/ld+json">`:

```json
"offers": {
  "@type": "Offer",
  "priceCurrency": "TRY",
  "price": "13849.00",
  "availability": "https://schema.org/InStock"
}
```

JSON-LD is a schema.org standard. It survives Trendyol UI changes because Google's rich results depend on it, which removes the selector fragility entirely.

Prices arrive in two formats: `13.849,00` in the DOM (Turkish convention) and `13849.00` in JSON-LD. A single `parse_price` handles both. If it encounters more than one number it raises instead of guessing — without that check, `13.849,00` would be stored as `1384900.0`, a silent error that is hard to spot later.

## Architecture

```
Windows Task Scheduler (09:00, Europe/Istanbul)
        │
        ▼
run_scrape.bat  →  docker compose run --rm app python -m scripts.scrape_all
        │
        ├── scrape_one.fetch()        Playwright + Chromium (headless)
        │       ├── JSON-LD parse     primary path
        │       └── DOM selector      fallback path
        │
        ├── retry: 3 attempts, increasing backoff, randomized user-agent
        ├── inter-product delay: 9–15 s random
        │
        ▼
SQLite (data/pricinghub.db)
        ├── products
        └── price_history
        │
        ▼
data/task_run.log
```

The inter-product delay is deliberate: consecutive requests to Trendyol are avoided to keep the request profile closer to human behaviour.

## API

A FastAPI service exposes the stored history:

```
GET /products/{id}/stats
```

Returns min / max / average price, latest price, and 30-day change for a single product.

## Measured Results

All times local (Europe/Istanbul, UTC+3). Logs printed inside the container are in UTC, so they appear 3 hours behind in the raw log (09:00 → 06:00).

2026-11-24
Manual
30 s
3/3
0
2026-11-25
Manual (Start-ScheduledTask)
1 min 50 s
2/3
0
2026-11-26
Scheduled, unattended
2 min 08 s
2/3
0
Products monitored: 3 · Successful fetches: 2/3 (67%), stable across consecutive runs

Prices fetched (2026-11-26): Xiaomi REDMI A7 Pro → 10,599.00 TRY · Samsung Galaxy S26FE → 44,599.00 TRY

Total run time is ~2 minutes for 3 products; most of it is the intentional inter-product delay.

Known Issue
Redmi 13C (p-789833302) returns fiyat bulunamadi (price not found) on all three attempts. Diagnosis via scripts/debug_price.py:

The page contains 1 JSON-LD block, type=WebPage — it carries no price field
Tükendi → True, Stoklar Tükendi → True, Sepete Ekle → True (contradictory signals)
html_len ≈ 637,000 — the page is not partially loaded; the price genuinely is not there
Interpretation: the product is likely delisted or regionally out of stock. This is a data-source issue, not a scraper bug. Candidate fix: treat the Tükendi signal as a distinct state and record it as out_of_stock rather than price_not_found.

Analysis
Price history is queryable with SQL. Daily price delta per product:

sql
Copy
WITH sirali AS (
    SELECT
        product_id,
        price,
        scraped_at,
        LAG(price) OVER (PARTITION BY product_id ORDER BY scraped_at) AS onceki_fiyat
    FROM price_history
)
SELECT
    p.name,
    s.scraped_at,
    s.price,
    s.onceki_fiyat,
    s.price - s.onceki_fiyat AS fark_tl
FROM sirali s
JOIN products p ON p.id = s.product_id
WHERE s.onceki_fiyat IS NOT NULL
ORDER BY ABS(s.price - s.onceki_fiyat) DESC;
Try:
|
SQLite does not allow window functions directly inside WHERE; the LAG() result can only be filtered in an outer query, hence the two-layer subquery.

Additional queries live under sql/:

01_daily_avg.sql
Daily average price per product
02_lag.sql
Previous-fetch comparison
03_rownumber.sql
Fetch ordering per product
04_latest.sql
Latest price per product
05_change_pct.sql
First-to-last percentage change
Run any of them with:

bash
Copy
python scripts/run_sql.py sql/01_daily_avg.sql
Try:
|
Setup
Requirements: Docker Desktop (Linux container mode), Python 3 (local development only), Windows 10/11.

bash
Copy
git clone <repo>
cd pricinghub
docker compose build
Try:
|
Running
Manual single run:

bash
Copy
docker compose run --rm app python -m scripts.scrape_all
Try:
|
Trigger the scheduled task manually (for testing):

powershell
Copy
Start-ScheduledTask -TaskName "PricingHubScrape"
Start-Sleep -Seconds 150
Get-Content data\task_run.log -Tail 40
Try:
|
Check task status:

powershell
Copy
Get-ScheduledTaskInfo -TaskName "PricingHubScrape" | Select-Object LastRunTime, LastTaskResult, NextRunTime
Try:
|
LastTaskResult = 0 means a successful run.

Diagnose a product whose price cannot be fetched:

bash
Copy
docker compose run --rm app python -m scripts.debug_price
Try:
|
This prints the page's JSON-LD blocks, stock/out-of-stock signals, and HTML length.

Registering the scheduled task:

powershell
Copy
schtasks /create /tn "PricingHubScrape" /tr "cmd /c cd /d C:\Users\kemal\Desktop\pricinghub && docker compose run --rm app python -m scripts.scrape_all" /sc daily /st 09:00 /f
Try:
|
Project Structure
pricinghub/
├── app/
│   ├── db.py           SQLAlchemy session
│   ├── models.py       Product, PriceHistory
│   └── main.py         FastAPI endpoints
├── scripts/
│   ├── scrape_one.py   fetch, parse_price, normalize_url
│   ├── scrape_all.py   retry + log + DB writes
│   ├── run_sql.py      SQL runner
│   ├── debug_price.py  page diagnostics
│   └── db_check.py     record count check
├── sql/                analysis queries
├── data/
│   ├── pricinghub.db   SQLite
│   └── task_run.log
├── Dockerfile
├── docker-compose.yml
├── run_scrape.bat
└── requirements.txt
Operational Notes
The host is configured to keep running with the lid closed: powercfg sets LIDACTION=0 and STANDBYIDLE=0.
Task settings: AllowStartIfOnBatteries, DontStopIfGoingOnBatteries, WakeToRun.
The task runs with LogonType=Interactive, so a user login is required after a reboot.
On a new network, a captive portal must be approved once; otherwise the scraper cannot reach the internet.
The host must sit on a ventilated surface, not inside a closed bag.
Limitations
Three products, one source (Trendyol), one country.
JSON-LD exposes the sale price only, not the struck-through list price.
Transitions between campaign and normal pricing appear as genuine price movement in the series; they are not flagged separately.
Roadmap
Record out_of_stock as a separate state for Redmi 13C
Persist per-run metadata (total / success / failed) to a scrape_runs table so success rate is queryable in SQL
Simple report: 7-day price change per product
Move the product list out of code into products.yaml
