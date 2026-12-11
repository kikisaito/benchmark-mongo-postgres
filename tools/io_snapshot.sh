#!/usr/bin/env bash
# Espera a que corra la celda indicada y captura 30 s de E/S (vmstat + blkio del cgroup del contenedor).
# Uso: tools/io_snapshot.sh <engine> <query> <conc> <id_captura>
E=$1; Q=$2; C=$3; ID=$4; P=${5:-}; cd "$(dirname "$0")/.."
until pgrep -f "engine $E --profile $P.*--query $Q --concurrency $C " >/dev/null; do sleep 10; done
sleep 120   # ya dentro de la ventana de medición
CT=bench_$E; [ $E = postgres ] && CT=bench_postgres
CID=$(docker inspect -f '{{.Id}}' $CT)
OUT=/tmp/claude-0/s/070607060458/scratchpad/io_$ID.txt
{
 echo "Celda en curso: $(pgrep -fa benchmark_runner | grep -oE '\-\-engine.*--run [0-9]+')"
 B0=$(awk '/Write/{s+=$3} END{print s}' /sys/fs/cgroup/blkio/docker/$CID/blkio.throttle.io_service_bytes 2>/dev/null)
 echo "== vmstat 1 30 (wa = % CPU esperando E/S, bo = bloques escritos/s) =="
 vmstat -w 1 30
 B1=$(awk '/Write/{s+=$3} END{print s}' /sys/fs/cgroup/blkio/docker/$CID/blkio.throttle.io_service_bytes 2>/dev/null)
 echo; echo "== blkio del contenedor $CT: bytes escritos en 30 s = $(( (B1-B0)/1048576 )) MB ($(( (B1-B0)/1048576/30 )) MB/s) =="
 echo; echo "== Procesos de PostgreSQL activos =="
 docker exec bench_postgres psql -U postgres -d bench -c "SELECT state, wait_event_type, wait_event, count(*) FROM pg_stat_activity WHERE application_name='bench' GROUP BY 1,2,3 ORDER BY 4 DESC" 2>/dev/null
} > $OUT 2>&1
node tools/render_capture.js "E/S durante $E $Q c=$C (cuello de botella por spill)" $OUT evidencias/$ID.png; cp $OUT evidencias/$ID.log
