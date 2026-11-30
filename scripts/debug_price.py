import json
import re
from playwright.sync_api import sync_playwright

URL = "https://www.trendyol.com/xiaomi/redmi-13c-8-gb-ram-256-gb-lacivert-cep-telefonu-xiaomi-turkiye-garantili-p-789833302"

with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
    c = b.new_context(locale="tr-TR", user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
    pg = c.new_page()
    pg.goto(URL, wait_until="domcontentloaded", timeout=45000)
    pg.wait_for_timeout(6000)
    html = pg.content()
    b.close()

blocks = re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', html, re.S)
print("JSON-LD blok sayisi:", len(blocks))
for i, blk in enumerate(blocks):
    try:
        data = json.loads(blk)
    except Exception as e:
        print(f"[{i}] parse hatasi: {e}")
        continue
    txt = json.dumps(data, ensure_ascii=False)
    if "price" in txt.lower() or "offers" in txt.lower():
        print(f"[{i}] FIYAT BLOGU:")
        print(txt[:1200])
    else:
        t = data.get("@type") if isinstance(data, dict) else type(data)
        print(f"[{i}] fiyat yok, tip={t}")

for kw in ["Tükendi", "Stokta yok", "Sepete Ekle", "Stoklar Tükendi"]:
    print(kw, "->", kw in html)
