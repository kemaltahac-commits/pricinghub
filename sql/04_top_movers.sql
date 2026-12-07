SELECT
    p.name AS urun,
    ROUND(MIN(ph.price), 2) AS en_dusuk,
    ROUND(MAX(ph.price), 2) AS en_yuksek,
    ROUND(MAX(ph.price) - MIN(ph.price), 2) AS fark,
    ROUND((MAX(ph.price) - MIN(ph.price)) * 100.0 / NULLIF(MIN(ph.price), 0), 2) AS fark_pct,
    COUNT(*) AS kayit_sayisi
FROM price_history ph
JOIN products p ON p.id = ph.product_id
WHERE ph.price IS NOT NULL
  AND ph.price > 0
  AND ph.scraped_at >= datetime('now', '-7 days')
GROUP BY p.id, p.name
ORDER BY fark_pct DESC;