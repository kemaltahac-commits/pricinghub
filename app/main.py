from fastapi import FastAPI, HTTPException
from sqlalchemy import text

from app.db import SessionLocal

app = FastAPI(title="PricingHub API", version="1.0")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/products")
def products():
    with SessionLocal() as db:
        rows = db.execute(
            text("SELECT id, name, url, source FROM products ORDER BY id")
        ).mappings().all()
    return [dict(r) for r in rows]


@app.get("/prices/latest")
def latest():
    with SessionLocal() as db:
        rows = db.execute(
            text(
                """
                SELECT p.name, ph.price, ph.currency, ph.scraped_at
                FROM price_history ph
                JOIN products p ON p.id = ph.product_id
                WHERE ph.id IN (
                    SELECT MAX(id) FROM price_history GROUP BY product_id
                )
                ORDER BY p.name
                """
            )
        ).mappings().all()
    return [dict(r) for r in rows]


@app.get("/products/{product_id}/prices")
def prices(product_id: int, limit: int = 30):
    with SessionLocal() as db:
        rows = db.execute(
            text(
                """
                SELECT price, currency, scraped_at
                FROM price_history
                WHERE product_id = :pid
                ORDER BY scraped_at DESC
                LIMIT :lim
                """
            ),
            {"pid": product_id, "lim": limit},
        ).mappings().all()
    if not rows:
        raise HTTPException(status_code=404, detail="kayit yok")
    return [dict(r) for r in rows]