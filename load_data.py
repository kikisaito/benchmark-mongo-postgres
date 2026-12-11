#!/usr/bin/env python3
"""Carga data/orders.jsonl en MongoDB (bench.orders) y PostgreSQL (orders(id UUID, data JSONB))."""
import json, sys, time, io, pymongo, psycopg2
SRC = sys.argv[1] if len(sys.argv) > 1 else "data/orders.jsonl"

def load_mongo():
    t = time.time(); c = pymongo.MongoClient("mongodb://localhost:27017"); col = c.bench.orders; col.drop()
    batch = []
    with open(SRC) as f:
        for line in f:
            batch.append(json.loads(line))
            if len(batch) == 10000: col.insert_many(batch, ordered=False); batch = []
    if batch: col.insert_many(batch, ordered=False)
    col.create_index("timestamp"); col.create_index("order_id")
    print(f"[mongo] {col.estimated_document_count()} docs, índices={list(col.index_information())}, {time.time()-t:.1f}s")

def load_pg():
    t = time.time(); conn = psycopg2.connect("host=localhost dbname=bench user=postgres password=bench"); cur = conn.cursor()
    cur.execute(open("queries/schema_postgres.sql").read())
    buf = io.StringIO()
    with open(SRC) as f:
        for i, line in enumerate(f, 1):
            oid = line[13:49]  # '{"order_id":"<uuid>"'
            buf.write(oid + "\t" + line.rstrip("\n").replace("\\", "\\\\") + "\n")
            if i % 50000 == 0:
                buf.seek(0); cur.copy_expert("COPY orders(id, data) FROM STDIN", buf); buf = io.StringIO()
    buf.seek(0); cur.copy_expert("COPY orders(id, data) FROM STDIN", buf)
    cur.execute(open("queries/indexes_postgres.sql").read()); conn.commit()
    cur.execute("SELECT count(*), pg_size_pretty(pg_total_relation_size('orders')) FROM orders")
    print(f"[postgres] {cur.fetchone()}, {time.time()-t:.1f}s")

load_mongo(); load_pg()
