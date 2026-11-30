# PricingHub

 HEAD
Trendyol'daki üç telefonun fiyatını günde bir kez toplayıp SQLite'a yazan, fiyat hareketini SQL ile sorgulanabilir hale getiren fiyat izleme sistemi.

## Problem

Trendyol ürün sayfası fiyatı DOM'a basmıyor. Sayfadaki 100'den fazla `data-testid` değerinin hiçbirinde fiyat yok — `add-to-cart-button`, `product-info`, `merchant-info` var ama fiyat yok. Fiyat yalnızca sayfaya gömülen schema.org JSON-LD bloğunda duruyor.

Bu yüzden selector tabanlı scraper kırılıyor: sayfa 662 KB HTML dönse, başlık doğru gelse bile `[data-testid="current-price"]` hiç var olmuyor ve 20 saniye timeout'a düşüyor. Sayfa "boş" değil, sadece fiyat orada değil.

## Çözüm

Fiyat, `<script type="application/ld+json">` içindeki `Product` nesnesinin `offers.price` alanından okunuyor:

```json
"offers": {
  "@type": "Offer",
  "priceCurrency": "TRY",
  "price": "13849.00",
  "availability": "https://schema.org/InStock"
}
```

JSON-LD bir schema.org standardı. Trendyol arayüzü değişse de ayakta kalıyor, çünkü Google'ın zengin sonuçları buna bağlı. Selector kırılganlığı ortadan kalkıyor.

Fiyat iki formatta geliyor: DOM'da `13.849,00` (TR), JSON-LD'de `13849.00`. Tek bir `parse_price` ikisini de tanıyor; birden fazla sayı görürse tahmin etmiyor, hata veriyor. Bu kontrol olmadan `13.849,00` değeri `1384900.0` olarak kaydedilir — sessiz, fark edilmesi zor bir hata.

## Mimari

```
Windows Task Scheduler (09:00)
        │
        ▼
docker compose run --rm app python -m scripts.scrape_all
        │
        ├── scrape_one.fetch()        Playwright + Chromium (headless)
        │       ├── JSON-LD parse     birincil yol
        │       └── DOM selector      yedek yol
        │
        ├── retry: 3 deneme, artan bekleme, rastgele user-agent
        ├── ürünler arası 8-15s rastgele bekleme
        │
        ▼
SQLite (data/pricinghub.db)
        ├── products
        └── price_history
        │
        ▼
data/scrape.log
```

## Ölçülmüş Sonuç

24 Kasım 2026, manuel çalıştırma:

```
2026-11-24 06:45:40 | === scrape basladi ===
2026-11-24 06:45:42 | BASARILI: Xiaomi REDMI A7 Pro 4GB+128GB Siyah | 10599.0
2026-11-24 06:45:42 | urunler arasi 10s bekleme
2026-11-24 06:45:54 | BASARILI: Xiaomi Redmi 13C 8 GB RAM 256 GB Lacivert | 13849.0
2026-11-24 06:45:54 | urunler arasi 14s bekleme
2026-11-24 06:46:10 | BASARILI: Samsung Galaxy S26FE 8/256 GB Grafit Gri | 44839.0
2026-11-24 06:46:10 | === bitti: 3 basarili, 0 basarisiz ===
```

Üç ürün, 30 saniye, sıfır hata. Sürenin çoğu ürünler arası kasıtlı bekleme — Trendyol'a art arda istek atmamak için.

## Analiz

Fiyat geçmişi SQL ile sorgulanabilir. Günlük fiyat farkı:

```sql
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
```

SQLite'ta pencere fonksiyonu doğrudan `WHERE` içinde kullanılamıyor; `LAG()` sonucu ancak dış sorguda filtrelenebiliyor, bu yüzden iki katmanlı subquery.

## Kurulum

```bash
docker compose build
docker compose run --rm app python -m scripts.scrape_all
```

Otomatik çalıştırma (Windows):

```bat
schtasks /create /tn "PricingHubScrape" /tr "cmd /c cd /d C:\Users\kemal\Desktop\pricinghub && docker compose run --rm app python -m scripts.scrape_all" /sc daily /st 09:00 /f
```

## Proje Yapısı

```
pricinghub/
├── app/
│   ├── db.py           SQLAlchemy session
│   └── models.py       Product, PriceHistory
├── scripts/
│   ├── scrape_one.py   fetch, parse_price, normalize_url
│   ├── scrape_all.py   retry + log + DB yazımı
│   └── db_check.py     kayıt sayısı kontrolü
├── data/
│   ├── pricinghub.db   SQLite (Docker volume)
│   └── scrape.log
├── Dockerfile
├── docker-compose.yml
└── requirements.txt
```

## Sınırlar

Üç ürün, tek kaynak (Trendyol), tek ülke. JSON-LD satış fiyatını veriyor, üstü çizili liste fiyatını değil. Kampanya dönemi ile normal dönem arasındaki geçişler seride gerçek fiyat hareketi olarak görünür, ayrıca işaretlenmiyor.

A price monitoring system that collects the prices of selected products from
Trendyol daily, runs inside Docker, and is triggered unattended by Windows
Task Scheduler.

## What it does

- Visits the defined product list in sequence and fetches the current price.
- Waits a random 9–13 seconds between products (to keep the request profile closer to human behaviour).
- If a price cannot be retrieved for a product, retries 3 times with increasing backoff.
- Writes every run line by line to `data/task_run.log`.
- The task fires every morning at 09:00 (Europe/Istanbul) without user intervention.

## Architecture

    Windows Task Scheduler  →  run_scrape.bat  →  docker compose run --rm app
                                                        │
                                                        ├─ scraper (Python)
                                                        └─ data/task_run.log

- **Scheduler:** Windows task named `PricingHubScrape`, daily at 09:00.
- **Runner:** `run_scrape.bat` — waits for the Docker daemon to be ready, then starts the container.
- **Application:** the `app` service, which runs the scraper via `python -m ...`.
- **Output:** log file under `data/`. The container runs with `--rm`, so every run starts clean.

## Setup

Requirements: Docker Desktop (Linux container mode), Python 3 (local development only), Windows 10/11.

    git clone <repo>
    cd pricinghub
    docker compose build

## Running

Manual, single run:

    docker compose run --rm app python -m scripts.scraper

Triggering the scheduled task manually (for testing):

    Start-ScheduledTask -TaskName "PricingHubScrape"
    Start-Sleep -Seconds 150
    Get-Content data\task_run.log -Tail 40

Checking task status:

    Get-ScheduledTaskInfo -TaskName "PricingHubScrape" | Select-Object LastRunTime, LastTaskResult, NextRunTime

`LastTaskResult = 0` means a successful run.

Diagnosing a product whose price cannot be fetched:

    docker compose run --rm app python -m scripts.debug_price

This script prints the page's JSON-LD blocks, stock/out-of-stock signals, and HTML length.

## Measurements

All times are local (Europe/Istanbul, UTC+3). Logs printed inside the container are in
UTC, so they appear 3 hours behind in the raw log (e.g. 09:00 → 06:00).

2026-11-25 12:07	Manual (Start-ScheduledTask)	1 min 50 s	2/3 successful, exit code 0
2026-11-26 09:00	Scheduled, unattended	2 min 08 s	2/3 successful, exit code 0

Products monitored: 3
Successful price fetches: 2/3 (67%), stable across two consecutive runs
Prices fetched (2026-11-26): Xiaomi REDMI A7 Pro → 10,599.00 TRY · Samsung Galaxy S26FE → 44,599.00 TRY
Inter-product delay: 9–13 s (random); on failure, 3 attempts with increasing backoff
Total run time: ~2 minutes (for 3 products)

Known issue: Redmi 13C (p-789833302)
fiyat bulunamadi (price not found) on all three attempts. Diagnosis (scripts/debug_price.py):

The page contains 1 JSON-LD block, type=WebPage — it carries no price field
Tükendi → True, Stoklar Tükendi → True, Sepete Ekle → True (contradictory signals)
html_len ≈ 637,000 — the page is not partially loaded; the price genuinely is not there
Interpretation: the product is likely delisted or regionally out of stock. This is not a scraper
bug but a data-source issue. Candidate fix: treat the Tükendi signal as a separate state and
record it as out_of_stock instead of price_not_found.

Portability notes
The system was configured to run on a different network with the lid closed:

powercfg disables lid-close action and idle sleep (LIDACTION=0, STANDBYIDLE=0).
Task settings: AllowStartIfOnBatteries, DontStopIfGoingOnBatteries, WakeToRun.
The task runs with LogonType=Interactive — if the machine reboots, a user login is required.
Windows Update should therefore be paused for the duration of the trip.
A captive portal must be approved on first connection to a new network, otherwise the scraper
cannot reach the internet.
The laptop must sit on a ventilated surface, not inside a closed bag.
Roadmap
 Record out_of_stock as a separate state for Redmi 13C
 Persist price history to SQLite (currently log only)
 Simple report: 7-day price change per product
 Move the product list out of code into products.yaml
 e2c39a5 (docs: update readme)
