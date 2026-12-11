-- B-Tree sobre timestamp extraído del JSONB (texto ISO-8601, ordenable lexicográficamente)
CREATE INDEX IF NOT EXISTS orders_ts_idx ON orders ((data->>'timestamp'));
ANALYZE orders;
