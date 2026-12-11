#!/usr/bin/env bash
# Uso: tools/explain_plans.sh <PROFILE>  -> evidencias/planes/<profile>_*.txt
P="$1"; OUT=evidencias/planes; cd "$(dirname "$0")/.."
for wm in 4MB 64MB; do
 for q in q1 q2; do
  { echo "SET work_mem='$wm';"; echo "EXPLAIN (ANALYZE, BUFFERS)"; cat queries/${q}_postgres.sql; } | \
   docker exec -i bench_postgres psql -U postgres -d bench > $OUT/${P}_${q}_postgres_workmem${wm}.txt 2>&1
 done
done
for adu in false true; do
 for q in q1 q2; do
  docker exec -i bench_mongo mongosh --quiet bench --eval "
   const p = $(cat queries/${q}_mongo.json);
   const e = db.orders.explain('executionStats').aggregate(p, {allowDiskUse: $adu});
   const s = JSON.stringify(e, null, 1);
   const used = /\"usedDisk\":\s*true/.test(s); const spills = (s.match(/\"spills\":\s*([0-9]+)/g)||[]);
   print('allowDiskUse=$adu  usedDisk=' + used + '  spills=' + spills.join(','));
   print('executionTimeMillis(aprox)=' + (s.match(/\"executionTimeMillisEstimate\":\s*[0-9]+/g)||[]).slice(-1));
   print(s);" > $OUT/${P}_${q}_mongo_allowDiskUse${adu}.txt 2>&1
 done
done
echo "Planes guardados en $OUT para $P"; ls $OUT | grep "^$P"
