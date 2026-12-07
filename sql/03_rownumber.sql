SELECT
    p.name AS urun,
    t.scraped_at,
    t.price,
    t.prev_price,
    ROUND((t.price - t.prev_price) * 100.0 / NULLIF(t.prev_price, 0), 2) AS change_pct,
    CASE
        WHEN t.prev_price IS NULL THEN 'ilk_kayit'
        WHEN ABS((t.price - t.prev_price) * 100.0 / NULLIF(t.prev_price, 0)) > 5 THEN 'supheli'
        ELSE 'normal'
    END AS bayrak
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