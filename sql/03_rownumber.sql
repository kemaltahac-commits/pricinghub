SELECT
    p.name AS urun,
    t.scraped_at,
    t.price,
    t.rn AS sira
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
ORDER BY p.name, t.rn;