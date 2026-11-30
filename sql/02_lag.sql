SELECT
    product_id,
    scraped_at,
    price,
    prev_price,
    ROUND((price - prev_price) * 100.0 / prev_price, 2) AS change_pct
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
) t
ORDER BY product_id, scraped_at;