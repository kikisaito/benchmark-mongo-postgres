#!/usr/bin/env python3
"""Genera N órdenes JSON (JSONL) con 3 niveles de anidamiento y ~3 ítems por orden.
Uso: python3 synthetic_data_generator.py --n 500000 --out data/orders.jsonl --seed 42"""
import argparse, json, random, uuid, datetime as dt

COUNTRIES = {"MX": ["CHIS", "CDMX", "JAL", "NL"], "US": ["CA", "TX", "NY", "FL"],
             "CO": ["ANT", "BOG", "VAC"], "AR": ["BA", "CBA"], "ES": ["MAD", "BCN", "VAL"],
             "BR": ["SP", "RJ"], "CL": ["RM"], "PE": ["LIM"]}
CATEGORIES = ["electronics", "books", "home", "toys", "fashion", "sports", "beauty", "grocery", "garden", "auto"]
BRANDS = [f"brand_{i:02d}" for i in range(40)]
TIERS = ["bronze", "silver", "gold", "platinum"]
SEGMENTS = ["consumer", "smb", "enterprise"]
METHODS = ["card", "paypal", "transfer", "cash", "crypto"]
STATUSES = ["completed"] * 7 + ["pending", "failed", "refunded"]
CHANNELS = ["web", "mobile", "pos", "marketplace"]
UAS = ["Mozilla/5.0 (Windows NT 10.0)", "Mozilla/5.0 (iPhone; iOS 18)", "Mozilla/5.0 (Linux; Android 15)", "okhttp/4.12"]
T0 = dt.datetime(2025, 1, 1, tzinfo=dt.timezone.utc); SPAN = 2 * 365 * 86400  # 2025-2026

def order(r):
    country = r.choice(list(COUNTRIES)); n_items = max(1, min(6, int(r.gauss(3, 1.1) + 0.5)))
    items, sub, tax = [], 0.0, 0.0
    for _ in range(n_items):
        price = round(r.lognormvariate(3.6, 0.9), 2); qty = r.randint(1, 5); tax_pct = r.choice([0, 8, 16, 21])
        disc = [{"code": f"PROMO{r.randint(1,30)}", "pct": r.choice([5, 10, 15])}] if r.random() < 0.3 else []
        items.append({"sku": f"SKU-{r.randint(1, 50000):06d}", "category": r.choice(CATEGORIES),
                      "brand": r.choice(BRANDS), "qty": qty, "price": price, "tax_pct": tax_pct, "discounts": disc})
        sub += qty * price; tax += qty * price * tax_pct / 100
    discount = round(sub * r.choice([0, 0, 0.05, 0.1]), 2); final = round(sub + tax - discount, 2)
    ts = T0 + dt.timedelta(seconds=r.randrange(SPAN))
    return {"order_id": str(uuid.UUID(int=r.getrandbits(128), version=4)),
            "timestamp": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "customer": {"id": f"C{r.randint(1, 100000):07d}", "tier": r.choice(TIERS), "segment": r.choice(SEGMENTS),
                         "geo": {"country": country, "state": r.choice(COUNTRIES[country]), "city": f"city_{r.randint(1,200)}",
                                 "zip": f"{r.randint(10000, 99999)}",
                                 "coordinates": {"lat": round(r.uniform(-55, 50), 5), "lon": round(r.uniform(-120, 5), 5)}}},
            "items": items,
            "payment": {"method": r.choice(METHODS), "status": r.choice(STATUSES), "transaction_id": f"TX{r.getrandbits(48):012x}",
                        "gateway_latency_ms": r.randint(20, 1500),
                        "totals": {"subtotal": round(sub, 2), "tax": round(tax, 2), "discount": discount},
                        "final_total": final},
            "metadata": {"channel": r.choice(CHANNELS), "user_agent": r.choice(UAS), "session_id": f"S{r.getrandbits(64):016x}",
                         "flags": {"is_gift": r.random() < 0.1, "first_purchase": r.random() < 0.15, "fraud_check": r.random() < 0.02}}}

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--n", type=int, default=500000)
    ap.add_argument("--out", default="data/orders.jsonl"); ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args(); r = random.Random(a.seed)
    with open(a.out, "w") as f:
        for _ in range(a.n): f.write(json.dumps(order(r), separators=(",", ":")) + "\n")
