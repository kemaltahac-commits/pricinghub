SELECT
    date(ph.scraped_at) AS gun,
    COUNT(*) AS kayit_sayisi,
    COUNT(DISTINCT ph.product_id) AS urun_sayisi,
    ROUND(COUNT(*) * 100.0 / (SELECT COUNT(*) FROM products), 1) AS kapsama_pct
FROM price_history ph
WHERE ph.price IS NOT NULL AND ph.price > 0
GROUP BY date(ph.scraped_at)
ORDER BY gun DESC;