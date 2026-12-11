import json, time, pymongo, psycopg2
from decimal import Decimal
m = pymongo.MongoClient("mongodb://localhost:27017").bench.orders
pg = psycopg2.connect("host=localhost dbname=bench user=postgres password=bench"); cur = pg.cursor()
q1m = json.load(open("queries/q1_mongo.json")); q2m = json.load(open("queries/q2_mongo.json"))
q1p = open("queries/q1_postgres.sql").read(); q2p = open("queries/q2_postgres.sql").read()
t=time.time(); r1m = list(m.aggregate(q1m)); tm1=time.time()-t
t=time.time(); cur.execute(q1p); r1p = cur.fetchall(); tp1=time.time()-t
dm = {(d["_id"]["country"], d["_id"]["category"]): (round(d["total_revenue"],2), d["count"]) for d in r1m}
dp = {(r[0], r[1]): (round(float(r[2]),2), r[4]) for r in r1p}
print(f"Q1 grupos  mongo={len(dm)} postgres={len(dp)}  claves iguales={dm.keys()==dp.keys()}")
diff = max(abs(dm[k][0]-dp[k][0]) for k in dm); cnt = all(dm[k][1]==dp[k][1] for k in dm)
print(f"Q1 counts idénticos={cnt}  max |Δ total_revenue|={diff:.4f}  (redondeo float vs numeric)")
print(f"Q1 tiempo 1 ejecución: mongo={tm1:.2f}s postgres={tp1:.2f}s")
for wm in ("4MB","64MB"):
    cur.execute(f"SET work_mem='{wm}'"); t=time.time(); cur.execute(q2p); r2p=cur.fetchall(); print(f"Q2 postgres work_mem={wm}: {len(r2p)} filas {time.time()-t:.2f}s")
for adu in (False, True):
    t=time.time(); r2m=list(m.aggregate(q2m, allowDiskUse=adu)); print(f"Q2 mongo allowDiskUse={adu}: {len(r2m)} docs {time.time()-t:.2f}s")
same = [d["order_id"] for d in r2m] == [r[0] for r in r2p]
print(f"Q2 Top-1000 mismo orden de order_id en ambos motores: {same}; top-3 mongo={[d['payment']['final_total'] for d in r2m[:3]]} pg={[float(r[2]) for r in r2p[:3]]}")
tm=[d['payment']['final_total'] for d in r2m]; tp=[float(r[2]) for r in r2p]
print(f"Q2 secuencia de final_total idéntica: {tm==tp}; conjunto de order_id idéntico: {set(d['order_id'] for d in r2m)==set(r[0] for r in r2p)}")
print("   -> diferencias de orden solo entre empates de final_total (ORDER BY no desempata): OK" if tm==tp else "   -> DIFERENCIA REAL")
