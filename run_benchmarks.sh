#!/usr/bin/env bash
# Automatiza la matriz: 2 motores x 3 perfiles x 3 queries (Q1, Q2_LOWMEM, Q2_HIGHMEM) x 3 concurrencias x REPS.
# Reanudable: omite combinaciones ya presentes en results/run_notes.csv.
# Uso: WARMUP=60 MEASURE=300 COOLDOWN=60 ./run_benchmarks.sh [PERFIL ...]
set -u
cd "$(dirname "$0")"
WARMUP=${WARMUP:-60}; MEASURE=${MEASURE:-300}; COOLDOWN=${COOLDOWN:-60}; REPS=${REPS:-3}
PROFILES=${*:-"PROFILE_A_BASELINE PROFILE_B_MEDIUM PROFILE_C_SEVERE"}
ENGINES="mongo postgres"; QUERIES=${QUERIES:-"Q1 Q2_LOWMEM Q2_HIGHMEM"}; CONCS="1 10 50"
mkdir -p results logs evidencias
done_run() { grep -q "^[0-9]*,$1,$2,$3,$4,$5," results/run_notes.csv 2>/dev/null; }

for P in $PROFILES; do
  echo "=== $(date -u +%FT%TZ) Perfil $P ==="
  set -a; . profiles/$P.env; set +a
  docker compose up -d --force-recreate >/dev/null 2>&1
  for i in $(seq 1 60); do
    docker exec bench_postgres pg_isready -U postgres >/dev/null 2>&1 && \
    docker exec bench_mongo mongosh --quiet --eval 'db.runCommand({ping:1}).ok' >/dev/null 2>&1 && break; sleep 2; done
  # mem_swappiness: compose descarta el valor 0, se fija directamente en el cgroup v1
  for c in bench_mongo bench_postgres; do ID=$(docker inspect -f '{{.Id}}' $c); echo 0 > /sys/fs/cgroup/memory/docker/$ID/memory.swappiness 2>/dev/null; done
  # Evidencia: límites Docker reales aplicados + versión de motores
  tools/capture.sh "06_limites_${P}" "Límites Docker reales y versiones - $P" \
   'for c in bench_mongo bench_postgres; do docker inspect -f "{{.Name}} NanoCpus={{.HostConfig.NanoCpus}} CpuQuota={{.HostConfig.CpuQuota}} Memory={{.HostConfig.Memory}} MemorySwap={{.HostConfig.MemorySwap}} Swappiness={{.HostConfig.MemorySwappiness}} OOMKilled={{.State.OOMKilled}}" $c; ID=$(docker inspect -f "{{.Id}}" $c); echo "  cgroup cpu.cfs_quota_us=$(cat /sys/fs/cgroup/cpu/docker/$ID/cpu.cfs_quota_us) period=$(cat /sys/fs/cgroup/cpu/docker/$ID/cpu.cfs_period_us) memory.limit_in_bytes=$(cat /sys/fs/cgroup/memory/docker/$ID/memory.limit_in_bytes) memory.swappiness=$(cat /sys/fs/cgroup/memory/docker/$ID/memory.swappiness)"; done; echo; docker exec bench_mongo mongod --version | head -1; docker exec bench_postgres psql -U postgres -tAc "select version()"; docker exec bench_mongo mongosh --quiet --eval "print(\"WiredTiger cache MB: \" + db.serverStatus().wiredTiger.cache[\"maximum bytes configured\"]/1048576)"; docker exec bench_postgres psql -U postgres -tAc "show shared_buffers" ; docker exec bench_postgres psql -U postgres -tAc "show work_mem"' >/dev/null
  # warm del buffer pool tras el reinicio (no se mide)
  python3 tools/verify_baseline.py > logs/verify_$P.log 2>&1
  tools/explain_plans.sh "$P" >/dev/null 2>&1
  for R in $(seq 1 "$REPS"); do
    for E in $ENGINES; do for Q in $QUERIES; do for C in $CONCS; do
      if done_run "$E" "$P" "$Q" "$C" "$R"; then continue; fi
      # Si el contenedor murió (OOM), se vuelve a levantar antes de la siguiente celda
      for c in bench_mongo bench_postgres; do [ "$(docker inspect -f '{{.State.Running}}' $c)" = true ] || { echo "!! $c caído, reiniciando"; docker start $c >/dev/null; sleep 10; }; done
      echo -n "[$(date -u +%T)] $E $P $Q c=$C r=$R -> "
      python3 benchmark_runner.py --engine "$E" --profile "$P" --query "$Q" --concurrency "$C" --run "$R" \
        --warmup "$WARMUP" --measure "$MEASURE" --cooldown "$COOLDOWN" 2>>logs/runner_errors.log | sed -u 's/^timestamp_epoch=[0-9]* //'
    done; done; done
    docker stats --no-stream > "logs/docker_stats_${P}_r${R}.txt" 2>&1
  done
  docker logs bench_postgres 2>&1 | grep -c "temporary file" > "logs/pg_tempfile_count_$P.txt"
  docker logs bench_postgres 2>&1 | grep "temporary file" | tail -20 > "logs/pg_tempfile_sample_$P.log"
  docker logs bench_mongo 2>&1 | grep -iE "spill|exceeded memory|OOM|QueryExceededMemoryLimit" | tail -20 > "logs/mongo_mem_events_$P.log"
done
echo "=== FIN $(date -u +%FT%TZ) ==="
