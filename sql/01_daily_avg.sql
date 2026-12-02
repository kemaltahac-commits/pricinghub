SELECT
    date(ph.scraped_at) AS gun,
    p.name AS urun,
    ROUND(AVG(ph.price), 2) AS ort_fiyat,
    COUNT(*) AS kayit_sayisi
FROM price_history ph
JOIN products p ON p.id = ph.product_id
WHERE ph.price IS NOT NULL AND ph.price > 0
GROUP BY gun, p.name
ORDER BY gun DESC, p.name;