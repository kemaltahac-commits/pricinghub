import json
import random
import re
from urllib.parse import urlsplit

from playwright.sync_api import Error as PlaywrightError, sync_playwright

from app.db import SessionLocal
from app.models import Product, PriceHistory

VERSION = "jsonld-2"

URL = "https://www.trendyol.com/xiaomi/olmayan-urun-p-999999999"
SOURCE = "trendyol"

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
]

PRICE_SELECTORS = ['[data-testid="current-price"]', ".prc-dsc", '[class*="price"]']


class ScrapeError(Exception):
    pass


def parse_price(text: str) -> float:
    """Tek fiyat bekler. Birden fazla sayi gorurse tahmin etmez, hata verir."""
    tokens = re.findall(r"\d[\d.,]*\d|\d", text)
    if not tokens:
        raise ValueError(f"fiyat bulunamadi: {text!r}")
    if len(tokens) > 1:
        raise ValueError(f"belirsiz fiyat (cok sayi): {text!r}")

    cleaned = tokens[0].rstrip(".,")
    if "," in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", cleaned):
        cleaned = cleaned.replace(".", "")

    try:
        return float(cleaned)
    except ValueError:
        raise ValueError(f"fiyat cozulemedi: {text!r}")


def normalize_url(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}{parts.path}"


def _price_from_jsonld(page):
    try:
        page.wait_for_selector(
            'script[type="application/ld+json"]', state="attached", timeout=20000
        )
    except PlaywrightError:
        return None

    for blk in page.locator('script[type="application/ld+json"]').all_inner_texts():
        try:
            data = json.loads(blk)
        except json.JSONDecodeError:
            continue

        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict) or item.get("@type") != "Product":
                continue

            offers = item.get("offers")
            if isinstance(offers, list):
                offers = offers[0] if offers else None
            if not isinstance(offers, dict):
                continue

            price = offers.get("price")
            name = item.get("name")
            if price and name:
                return str(name).strip(), str(price).strip()

    return None


def _price_from_dom(page):
    for sel in PRICE_SELECTORS:
        try:
            page.wait_for_selector(sel, timeout=6000)
            text = page.locator(sel).first.inner_text().strip()
            if len(re.findall(r"\d[\d.,]\d|\d", text)) != 1:
                continue
            title = page.title().replace(" - Fiyatı", "").strip()
            if title:
                return title, text
        except PlaywrightError:
            continue
    return None


def fetch(url: str):
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
            ],
        )
        context = None
        try:
            context = browser.new_context(
                user_agent=random.choice(USER_AGENTS),
                locale="tr-TR",
                timezone_id="Europe/Istanbul",
                viewport={"width": 1366, "height": 768},
                extra_http_headers={"Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8"},
            )
            context.add_init_script(
                "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
                "Object.defineProperty(navigator, 'languages', {get: () => ['tr-TR','tr','en']});"
                "Object.defineProperty(navigator, 'plugins', {get: () => [1,2,3,4,5]});"
                "window.chrome = { runtime: {} };"
            )
            page = context.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=45000)

            result = _price_from_jsonld(page)
            if result is None:
                result = _price_from_dom(page)

            if result is None:
                title = ""
                html_len = 0
                try:
                    title = page.title()
                    html_len = len(page.content())
                except Exception:
                    pass
                raise ScrapeError(
                    f"fiyat bulunamadi: {url} | title={title!r} | html_len={html_len}"
                )

            return result

        except PlaywrightError as e:
            raise ScrapeError(f"sayfa alinamadi: {url}") from e
        finally:
            try:
                if context is not None:
                    context.close()
            except Exception:
                pass
            try:
                browser.close()
            except Exception:
                pass


def main() -> int:
    try:
        title, raw = fetch(URL)
        price = parse_price(raw)
    except (ScrapeError, ValueError) as e:
        print(f"HATA: {e}")
        return 1

    url = normalize_url(URL)
    print(f"TITLE: {title}")
    print(f"RAW  : {raw!r} -> {price}")

    with SessionLocal() as db:
        product = db.q