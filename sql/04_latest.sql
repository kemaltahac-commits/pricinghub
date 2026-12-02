SELECT
    p.name AS urun,
    t.price AS son_fiyat,
    t.scraped_at AS son_cekim
FROM (
    SELECT
        product_id,
        scraped_at,
        price,
        ROW_NUMBER() OVER (
            PARTITION BY product_id
            ORDER BY scraped_at DESC, id DESC
        ) AS rn
    FROM price_history
    WHERE price IS NOT NULL AND price > 0
) t
JOIN products p ON p.id = t.product_id
WHERE t.rn = 1
ORDER BY p.name;