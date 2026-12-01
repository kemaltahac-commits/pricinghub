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

All times local (Europe/Istanbul, UTC+3). Logs printed inside the container are in UTC, so they appear 3 hours behind in the raw log (09:00 → 06:00).
