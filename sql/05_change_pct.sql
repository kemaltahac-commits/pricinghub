WITH pencere AS (
    SELECT
        product_id, price, scraped_at,
        FIRST_VALUE(price)      OVER w AS ilk_fiyat,
        FIRST_VALUE(scraped_at) OVER w AS ilk_tarih,
        LAST_VALUE(price)       OVER w AS son_fiyat,
        ROW_NUMBER() OVER (
            PARTITION BY product_id ORDER BY scraped_at DESC, id DESC
        ) AS rn
    FROM price_history
    WHERE price IS NOT NULL AND price > 0
      AND scraped_at >= date((SELECT MAX(scraped_at) FROM price_history), '-30 days')
    WINDOW w AS (
        PARTITION BY product_id ORDER BY scraped_at, id
        ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING
    )
)
SELECT
    p.name AS urun,
    date(k.ilk_tarih) AS baslangic,
    k.ilk_fiyat,
    k.son_fiyat,
    ROUND((k.son_fiyat - k.ilk_fiyat) * 100.0 / NULLIF(k.ilk_fiyat, 0), 2) AS degisim_yuzde
FROM pencere k
JOIN products p ON p.id = k.product_id
WHERE k.rn = 1
ORDER BY ABS(degisim_yuzde) DESC;