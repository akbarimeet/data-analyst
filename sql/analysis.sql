-- The headline numbers of the case study, in plain SQL on the star schema (orders + customers + products).
-- Written for SQLite. tests/test_crosscheck.py runs this file and compares the answers with the app.

-- name: kpis
-- Last three full months against the same months one year earlier.
SELECT CASE WHEN order_date >= '2026-09-01' THEN 'this_year' ELSE 'last_year' END AS period,
       SUM(sales) AS sales, SUM(sales - cost) AS profit,
       ROUND(1.0 * SUM(sales - cost) / SUM(sales), 4) AS margin,
       COUNT(DISTINCT order_id) AS orders, COUNT(DISTINCT customer_id) AS customers
FROM orders
WHERE order_date BETWEEN '2026-09-01' AND '2026-11-30' OR order_date BETWEEN '2025-09-01' AND '2025-11-30'
GROUP BY period;

-- name: hidden_drop
-- City x channel change between the two periods; the first row is the reason sales look flat.
WITH p AS (
  SELECT c.city, o.channel,
         SUM(CASE WHEN o.order_date >= '2026-09-01' THEN o.sales ELSE 0 END) AS now_sales,
         SUM(CASE WHEN o.order_date <  '2026-01-01' THEN o.sales ELSE 0 END) AS before_sales
  FROM orders o JOIN customers c USING (customer_id)
  WHERE o.order_date BETWEEN '2026-09-01' AND '2026-11-30' OR o.order_date BETWEEN '2025-09-01' AND '2025-11-30'
  GROUP BY c.city, o.channel)
SELECT city, channel, before_sales, now_sales, now_sales - before_sales AS change
FROM p ORDER BY change LIMIT 5;

-- name: furniture_discount
-- Furniture margin by discount band, last 12 full months.
SELECT CASE WHEN o.discount_pct = 0 THEN '0%' WHEN o.discount_pct <= 10 THEN '1-10%' WHEN o.discount_pct <= 20 THEN '11-20%'
            WHEN o.discount_pct <= 30 THEN '21-30%' ELSE '31%+' END AS band,
       COUNT(*) AS lines, SUM(o.sales - o.cost) AS profit, ROUND(1.0 * SUM(o.sales - o.cost) / SUM(o.sales), 4) AS margin
FROM orders o JOIN products p USING (product_id)
WHERE p.category = 'Furniture' AND o.order_date BETWEEN '2025-12-01' AND '2026-11-30'
GROUP BY band ORDER BY MIN(o.discount_pct);

-- name: discount_cap
-- What the same furniture lines would have earned with the discount capped at 20 %.
SELECT COUNT(*) AS lines, SUM(sales - cost) AS profit_was,
       ROUND(SUM(sales / (1 - discount_pct / 100.0) * 0.80 - cost)) AS profit_at_20
FROM orders JOIN products USING (product_id)
WHERE category = 'Furniture' AND discount_pct > 20 AND order_date BETWEEN '2025-12-01' AND '2026-11-30';

-- name: returns
-- Return rate by category x channel, last 12 full months.
SELECT p.category, o.channel, COUNT(*) AS lines, ROUND(AVG(o.returned = 'Yes'), 4) AS return_rate
FROM orders o JOIN products p USING (product_id)
WHERE o.order_date BETWEEN '2025-12-01' AND '2026-11-30'
GROUP BY p.category, o.channel ORDER BY return_rate DESC LIMIT 3;

-- name: yoy_by_month
-- Month over the same month last year with a window function.
WITH m AS (SELECT substr(order_date, 1, 7) AS month, SUM(sales) AS sales FROM orders GROUP BY month)
SELECT month, sales, LAG(sales, 12) OVER (ORDER BY month) AS last_year,
       ROUND(1.0 * sales / LAG(sales, 12) OVER (ORDER BY month) - 1, 4) AS yoy
FROM m ORDER BY month;

-- name: laptop_bag
-- How often a laptop order also contains a laptop bag.
SELECT COUNT(DISTINCT l.order_id) AS laptop_orders, COUNT(DISTINCT b.order_id) AS with_bag
FROM orders l LEFT JOIN orders b ON b.order_id = l.order_id AND b.product_id = 'P04'
WHERE l.product_id = 'P01';
