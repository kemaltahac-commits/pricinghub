import random
import time
from datetime import datetime
from pathlib import Path

from scripts.scrape_one import fetch, parse_price, normalize_url, ScrapeError, SOURCE
from app.db import SessionLocal
from app.models import Product, PriceHistory

URLS = [
    "https://www.trendyol.com/xiaomi/redmi-a7-pro-4gb-128gb-siyah-xiaomi-turkiye-garantili-p-1175413438",
    "https://www.trendyol.com/xiaomi/redmi-13c-8-gb-ram-256-gb-lacivert-cep-telefonu-xiaomi-turkiye-garantili-p-789833302",
    "https://www.trendyol.com/samsung/galaxy-s26fe-8-256-gb-grafit-gri-cep-telefonu-p-1197229486?boutiqueId=689770&merchantId=968",
]

LOG_PATH = Path("data/scrape.log")
LOG_PATH.parent.mkdir(parents=True, exist_ok=True)


def log(msg: str) -> None:
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S} | {msg}"
    print(line)
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def scrape_with_retry(raw_url: str, deneme: int = 3):
    son_hata = None
    for i in range(1, deneme + 1):
        try:
            title, raw = fetch(raw_url)
            return title, parse_price(raw)
        except (ScrapeError, ValueError) as e:
            son_hata = e
            log(f"  deneme {i}/{deneme} basarisiz: {e}")
            if i < deneme:
                bekle = random.uniform(10, 20) * i
                log(f"  {bekle:.0f}s bekleniyor")
                time.sleep(bekle)
    raise ScrapeError(f"{deneme} denemede alinamadi: {raw_url}") from son_hata


basarili = 0
basarisiz = 0
log("=== scrape basladi ===")

for idx, raw_url in enumerate(URLS):
    if idx > 0:
        bekle = random.uniform(8, 15)
        log(f"urunler arasi {bekle:.0f}s bekleme")
        time.sleep(bekle)

    try:
        title, price = scrape_with_retry(raw_url)
        url = normalize_url(raw_url)

        with SessionLocal() as db:
            product = db.query(Product).filter(Product.url == url).first()
            if product is None:
                product = Product(name=title, url=url, source=SOURCE)
                db.add(product)
                db.flush()
            db.add(PriceHistory(product_id=product.id, price=price))
            db.commit()

        basarili += 1
        log(f"BASARILI: {title} | {price}")

    except (ScrapeError, ValueError) as e:
        basarisiz += 1
        log(f"HATA: {e}")
    except Exception as e:
        basarisiz += 1
        log(f"BEKLENMEYEN HATA: {type(e).__name__}: {e}")

log(f"=== bitti: {basarili} basarili, {basarisiz} basarisiz ===")