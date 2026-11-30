SELECT
    product_id,
    scraped_at,
    price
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
) t
WHERE rn = 1
ORDER BY product_id;