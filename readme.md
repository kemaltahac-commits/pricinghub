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
        ├── inter-product delay: 8–15 s random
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

### Data coverage
First record	2026-10-28
Last record	2026-12-01
Total price records	35
Distinct days with data	12
Products tracked	3

Coverage is uneven by product: REDMI A7 Pro has been tracked since 28 October, Galaxy S26FE since 2 November, Redmi 13C only since 21 November (added to the product list later).
Scheduled runs observed in task_run.log
All times local (Europe/Istanbul, UTC+3). Logs printed inside the container are in UTC, so they appear 3 hours behind in the raw log (09:00 → 06:00).

2026-11-24
Manual
30 s
3/3
0
2026-11-26
Scheduled
2 min 08 s
2/3
0
2026-11-28
Scheduled
28 s
3/3
0
2026-11-30
Scheduled
33 s
3/3
0
2026-12-01
Scheduled
52 s
3/3
0
Fetches: 14/15 successful (93%). Scheduled days: 4/6 (67%) — see Operational Notes.


Run duration dropped from ~2 minutes to under a minute once the retry path stopped triggering. Most of the remaining time is the intentional inter-product delay.


Earlier manual runs (21, 24, 25, 28, 30, 31 October and 21, 24, 25 November) are visible in the database but fall outside the retained log excerpt.

## Price series (TRY)

Xiaomi REDMI A7 Pro
11,350
11,299
10,599
10,499
10,799
10,799
Xiaomi Redmi 13C
—
10,999
13,849
14,990
15,390
15,390
Samsung Galaxy S26FE
48,000
44,999
44,839
42,799
43,699
43,999
Where a day contains more than one run, the last recorded price is shown. On 24 November REDMI A7 Pro moved from 11,299 to 10,599 within the same day — a 6.2% intraday drop captured because two runs happened to overlap.

## Change over the last 30 days
Xiaomi Redmi 13C
2026-11-21
10,999
15,390
+39.92%
Samsung Galaxy S26FE
2026-11-02
48,000
43,999
−8.34%
Xiaomi REDMI A7 Pro
2026-11-02
11,350
10,799
−4.85%
The baseline column matters. Redmi 13C was only added to the product list on 21 November, so its figure covers 10 days while the other two cover 29. The query restricts all products to a common 30-day window and reports the actual first date per product, rather than comparing a 10-day move against a 34-day move.

The Redmi 13C series is the clearest signal in the dataset: 10,999 → 13,849 in three days (+25.9%), then 14,990, then 15,390. A jump of that size over a weekend is consistent with a promotional price ending, but the scraper does not record campaign state, so the cause is not verifiable from this data.

## Stock Status
A product can be present on the page but carry no price. This happened to Redmi 13C on 25 and 26 November: the page returned ~637,000 characters of HTML, one JSON-LD block of type=WebPage with no price field, and contradictory stock signals (Tükendi → True, Stoklar Tükendi → True, Sepete Ekle → True).

The scraper correctly reports this as fiyat bulunamadi (price not found) rather than storing a wrong value. The product returned on 28 November at 14,990 — higher than its pre-absence price — confirming the cause was a temporary stock-out, not a parsing bug.

Current behaviour treats a stock-out and a genuine fetch failure identically. Recording out_of_stock as a distinct state is on the roadmap.

## Analysis
Price history is queryable with SQL. Daily price delta per product:
SELECT
    p.name AS urun,
    t.scraped_at,
    t.price,
    t.prev_price,
    ROUND((t.price - t.prev_price) * 100.0 / NULLIF(t.prev_price, 0), 2) AS change_pct
FROM (
    SELECT
        product_id,
        scraped_at,
        price,
        LAG(price) OVER (
            PARTITION BY product_id
            ORDER BY scraped_at, id
        ) AS prev_price
    FROM price_history
    WHERE price IS NOT NULL AND price > 0
) t
JOIN products p ON p.id = t.product_id
ORDER BY p.name, t.scraped_at;

Three details are load-bearing. ORDER BY scraped_at, id keeps the ordering deterministic when two runs land in the same second. NULLIF(prev_price, 0) prevents a division by zero from silently producing NULL. * 100.0 forces floating-point division — in SQLite, integer division would return 0 for every percentage.

Additional queries live under sql/:
01_daily_avg.sql	Daily average price per product
02_lag.sql	Previous-fetch comparison
03_rownumber.sql	Fetch ordering per product
04_latest.sql	Latest price per product
05_change_pct.sql	30-day window percentage change

03 and 04 share the same ROW_NUMBER() skeleton; 03 returns every row with its rank, 04 filters to rn = 1. Keeping them separate documents the ranking step before it is used.

Run any of them with:
python scripts/run_sql.py sql/01_daily_avg.sql
Or all at once:
Get-ChildItem sql\*.sql | ForEach-Object {
    Write-Host "`n=== $($_.Name) ===" -ForegroundColor Cyan
    python scripts/run_sql.py $_.FullName
}
## Setup
Requirements: Docker Desktop (Linux container mode), Python 3 (local development only), Windows 10/11.
git clone https://github.com/kemaltahac-commits/pricinghub.git
cd pricinghub
docker compose build
## Running
Manual single run:
docker compose run --rm app python -m scripts.scrape_all
Trigger the scheduled task manually (for testing):
Start-ScheduledTask -TaskName "PricingHubScrape"
Start-Sleep -Seconds 150
Get-Content data\task_run.log -Tail 40 -Encoding UTF8
Check task status:
Get-ScheduledTaskInfo -TaskName "PricingHubScrape" | Select-Object LastRunTime, LastTaskResult, NextRunTime

LastTaskResult = 0 means a successful run.

Diagnose a product whose price cannot be fetched:
docker compose run --rm app python -m scripts.debug_price

This prints the page's JSON-LD blocks, stock/out-of-stock signals, and HTML length.

Registering the scheduled task:
schtasks /create /tn "PricingHubScrape" /tr "cmd /c cd /d C:\Users\kemal\Desktop\pricinghub && docker compose run --rm app python -m scripts.scrape_all" /sc daily /st 09:00 /f
## Project Structure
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
##  Operational Notes
The host is configured to keep running with the lid closed: powercfg sets LIDACTION=0 and STANDBYIDLE=0.
Task settings: AllowStartIfOnBatteries, DontStopIfGoingOnBatteries, WakeToRun.
The task runs with LogonType=Interactive, so a user login is required after a reboot.
On a new network, a captive portal must be approved once; otherwise the scraper cannot reach the internet.
The host must sit on a ventilated surface, not inside a closed bag.
Missed days are expected, not an error. Between 2026-11-26 and 2026-12-01 the task did not fire on 27 November or 29 November — no gorev basladi line at all, meaning the host was off or asleep. Day-level coverage was 4/6. A production deployment would need a wake timer or a cloud host; this is a known limitation of running the scheduler on a personal laptop.
Multiple runs per day are possible. Manual runs and scheduled runs can overlap, producing two records for the same product on the same day. Daily analysis should group by date(scraped_at); 01_daily_avg.sql does this, 02_lag.sql deliberately does not, because it compares consecutive fetches.
 ## Limitations
Three products, one source (Trendyol), one country.
JSON-LD exposes the sale price only, not the struck-through list price.
Campaign state is not recorded, so a promotional price ending is indistinguishable from a genuine price increase.
Transitions between campaign and normal pricing appear as ordinary price movement in the series.
Per-run success counts are not persisted to the database; they exist only in the log file.
Scheduled runs depend on the host being powered on and logged in.
 ## Roadmap
 Record out_of_stock as a separate state instead of price_not_found
 Persist per-run metadata (total / success / failed) to a scrape_runs table so success rate is queryable in SQL
 Capture the struck-through list price alongside the sale price
 Simple report: 7-day price change per product
 Move the product list out of code into products.yaml
