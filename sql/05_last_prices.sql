SELECT urun, son_fiyat, son_olcum
FROM (
    SELECT
        p.name AS urun,
        ph.price AS son_fiyat,
        ph.scraped_at AS son_olcum,
        ROW_NUMBER() OVER (
            PARTITION BY ph.product_id
            ORDER BY ph.scraped_at DESC, ph.id DESC
        ) AS rn
    FROM price_history ph
    JOIN products p ON p.id = ph.product_id
    WHERE ph.price IS NOT NULL AND ph.price > 0
) t
WHERE rn = 1
ORDER BY urun;