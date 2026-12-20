-- Synthetic development fixtures. Safe to run repeatedly.
START TRANSACTION;
INSERT INTO suppliers (code, name, location) VALUES ('DEMO-S1', 'Demo Components', 'Pune')
ON DUPLICATE KEY UPDATE code = suppliers.code;
INSERT INTO products (sku, name, category, price) VALUES ('DEMO-P1', 'Demo sensor', 'Electronics', 24.50)
ON DUPLICATE KEY UPDATE sku = products.sku;
INSERT INTO warehouses (code, name, location) VALUES ('DEMO-W1', 'Demo Central', 'Mumbai')
ON DUPLICATE KEY UPDATE code = warehouses.code;
COMMIT;

