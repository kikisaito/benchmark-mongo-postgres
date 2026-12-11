#!/usr/bin/env python3
"""Runner de una celda de la matriz (motor x perfil x query x concurrencia x repetición).

Carga en lazo cerrado: N clientes (hilos, una conexión cada uno) ejecutan la query sin pausa.
Ciclo: flush de caché -> warmup -> medición -> (cancelación de lo pendiente) -> cooldown.
Solo cuentan las queries que TERMINAN dentro de la ventana de medición.

Telemetría (equivalente a lo que cAdvisor exporta, leída directamente de cgroups a 1 s):
  cpu_throttled_seconds = delta de cpu.stat:throttled_time durante la ventana
  max_rss_mb            = máximo de memory.stat:rss muestreado cada 1 s en la ventana
  disk_spill            = Mongo: delta serverStatus.metrics.query.{sort.spillToDisk, group.spills}
                          Postgres: delta pg_stat_database.temp_files
  oom                   = State.OOMKilled del contenedor o reinicio del motor

Escribe UNA fila al CSV (esquema fijo del playbook §8.2) y una fila de notas a results/run_notes.csv.
"""
import argparse, csv, json, os, subprocess, threading, time
import numpy as np, pymongo, psycopg2

HERE = os.path.dirname(os.path.abspath(__file__))
CSV_COLS = ["timestamp_epoch", "engine", "profile", "query_id", "concurrency", "run_number",
            "throughput_qps", "latency_p50_ms", "latency_p95_ms", "latency_p99_ms",
            "cpu_throttled_seconds", "max_rss_mb", "disk_spill", "status"]
NOTE_COLS = ["timestamp_epoch", "engine", "profile", "query_id", "concurrency", "run_number",
             "variant", "completed", "errors", "error_sample", "spill_detail", "oom_killed",
             "warmup_s", "measure_s", "cooldown_s", "cpu_nr_throttled", "cpu_nr_periods"]
CONTAINER = {"mongo": "bench_mongo", "postgres": "bench_postgres"}
PG_DSN = "host=localhost dbname=bench user=postgres password=bench application_name=bench"
MONGO_URI = "mongodb://localhost:27017/?appname=bench"

# query_id -> (archivo base, variante Mongo, variante Postgres)
VARIANTS = {
    "Q1":         ("q1", {"allowDiskUse": True},  None),        # defaults de cada motor
    "Q2_LOWMEM":  ("q2", {"allowDiskUse": False}, "4MB"),
    "Q2_HIGHMEM": ("q2", {"allowDiskUse": True},  "64MB"),
}

def sh(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout.strip()

class Cgroup:
    def __init__(self, name):
        cid = sh(f"docker inspect -f '{{{{.Id}}}}' {name}")
        self.cpu = f"/sys/fs/cgroup/cpu/docker/{cid}/cpu.stat"
        self.mem = f"/sys/fs/cgroup/memory/docker/{cid}/memory.stat"
        self.acct = f"/sys/fs/cgroup/cpuacct/docker/{cid}/cpuacct.usage"
    def cpu_usage_s(self):
        return int(open(self.acct).read()) / 1e9
    def cpu_stat(self):
        return {l.split()[0]: int(l.split()[1]) for l in open(self.cpu)}
    def usage(self):
        return int(open(self.mem.replace("memory.stat", "memory.usage_in_bytes")).read())
    def rss(self):
        for l in open(self.mem):
            k, v = l.split()
            if k == "rss": return int(v)
        return 0

def container_state(name):
    s = json.loads(sh(f"docker inspect -f '{{{{json .State}}}}' {name}") or "{}")
    return s.get("OOMKilled", False), s.get("StartedAt", ""), s.get("Running", False)

# ---------------- motores ----------------
class MongoEngine:
    def __init__(self, qbase, variant):
        self.pipeline = json.load(open(f"{HERE}/queries/{qbase}_mongo.json")); self.opts = variant
    def client(self):
        c = pymongo.MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000, socketTimeoutMS=0)
        return c
    def run(self, c):
        list(c.bench.orders.aggregate(self.pipeline, comment="bench", **self.opts))
    def spill_counters(self):
        try:
            c = pymongo.MongoClient(MONGO_URI, serverSelectionTimeoutMS=3000)
            m = c.admin.command("serverStatus")["metrics"]["query"]; c.close()
            return {"sort_spills": int(m["sort"]["spillToDisk"]), "group_spills": int(m["group"]["spills"])}
        except Exception: return None
    def cancel_all(self):
        try:
            c = pymongo.MongoClient(MONGO_URI, serverSelectionTimeoutMS=3000)
            for op in c.admin.aggregate([{"$currentOp": {}}, {"$match": {"command.comment": "bench"}}]):
                c.admin.command("killOp", op=op["opid"])
            c.close()
        except Exception: pass

class PgEngine:
    def __init__(self, qbase, work_mem):
        self.sql = open(f"{HERE}/queries/{qbase}_postgres.sql").read(); self.work_mem = work_mem
    def client(self):
        c = psycopg2.connect(PG_DSN); c.autocommit = True
        if self.work_mem:
            with c.cursor() as cur: cur.execute(f"SET work_mem = '{self.work_mem}'")
        return c
    def run(self, c):
        with c.cursor() as cur: cur.execute(self.sql); cur.fetchall()
    def spill_counters(self):
        try:
            c = psycopg2.connect(PG_DSN); cur = c.cursor()
            cur.execute("SELECT temp_files, temp_bytes FROM pg_stat_database WHERE datname='bench'")
            f, b = cur.fetchone(); c.close(); return {"temp_files": int(f), "temp_bytes": int(b)}
        except Exception: return None
    def live_temp_bytes(self):
        """Bytes en archivos temporales ACTIVOS (detecta spill aunque ninguna query termine)."""
        try:
            if not hasattr(self, "_mon"):
                self._mon = psycopg2.connect(PG_DSN.replace("application_name=bench", "application_name=mon")); self._mon.autocommit = True
            cur = self._mon.cursor(); cur.execute("SELECT coalesce(sum(size),0) FROM pg_ls_tmpdir()")
            return int(cur.fetchone()[0])
        except Exception: return 0
    def cancel_all(self):
        try:
            c = psycopg2.connect(PG_DSN.replace("application_name=bench", "application_name=ctl")); c.autocommit = True
            c.cursor().execute("SELECT pg_cancel_backend(pid) FROM pg_stat_activity WHERE application_name='bench' AND pid<>pg_backend_pid()")
            c.close()
        except Exception: pass

# ---------------- ejecución ----------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", required=True, choices=["mongo", "postgres"])
    ap.add_argument("--profile", required=True)
    ap.add_argument("--query", required=True, choices=list(VARIANTS))
    ap.add_argument("--concurrency", type=int, required=True)
    ap.add_argument("--run", type=int, required=True)
    ap.add_argument("--warmup", type=float, default=60); ap.add_argument("--measure", type=float, default=300)
    ap.add_argument("--cooldown", type=float, default=60)
    ap.add_argument("--csv", default=f"{HERE}/results/measurements.csv")
    ap.add_argument("--notes", default=f"{HERE}/results/run_notes.csv")
    ap.add_argument("--no-flush", action="store_true")
    a = ap.parse_args()

    qbase, mv, pv = VARIANTS[a.query]
    eng = MongoEngine(qbase, mv) if a.engine == "mongo" else PgEngine(qbase, pv)
    variant = json.dumps(mv) if a.engine == "mongo" else f"work_mem={pv or 'default(4MB)'}"
    cname = CONTAINER[a.engine]; cg = Cgroup(cname)
    _, started0, _ = container_state(cname)

    if not a.no_flush:  # Flush de caché del host (page cache)
        os.system("sync; echo 3 > /proc/sys/vm/drop_caches")

    results, lock, stop = [], threading.Lock(), threading.Event()
    clients = []
    for _ in range(a.concurrency):
        try: clients.append(eng.client())
        except Exception as e: clients.append(None)

    def worker(c):
        while not stop.is_set():
            t0 = time.monotonic(); err = None
            try:
                if c is None: raise RuntimeError("no connection")
                eng.run(c)
            except Exception as e:
                err = f"{type(e).__name__}: {str(e)[:160]}"
                if c is None or "connect" in str(e).lower(): time.sleep(1)
            t1 = time.monotonic()
            with lock: results.append((t0, t1, err))

    t_start = time.monotonic()
    threads = [threading.Thread(target=worker, args=(c,), daemon=True) for c in clients]
    for t in threads: t.start()

    time.sleep(a.warmup)
    # --- ventana de medición ---
    ws = time.monotonic(); epoch = int(time.time())
    cpu0 = cg.cpu_stat(); acct0 = cg.cpu_usage_s(); sp0 = eng.spill_counters(); rss_max = [cg.rss()]; usage_max = [cg.usage()]; live_tmp = [0]
    def sampler():
        while time.monotonic() < ws + a.measure:
            try: rss_max.append(cg.rss()); usage_max.append(cg.usage())
            except Exception: pass
            if hasattr(eng, "live_temp_bytes"): live_tmp.append(eng.live_temp_bytes())
            time.sleep(1.0)
    st = threading.Thread(target=sampler, daemon=True); st.start()
    time.sleep(a.measure)
    we = time.monotonic()
    try: cpu1 = cg.cpu_stat(); acct1 = cg.cpu_usage_s()
    except Exception: cpu1 = cpu0; acct1 = acct0
    sp1 = eng.spill_counters()
    # fin: no se lanzan más queries; se cancelan las pendientes
    stop.set(); eng.cancel_all()
    for t in threads: t.join(timeout=30)
    oom, started1, running = container_state(cname)
    restarted = started1 != started0 or not running

    win = [r for r in results if ws <= r[1] <= we]
    ok = [(r[1] - r[0]) * 1000 for r in win if r[2] is None]
    errs = [r for r in win if r[2] is not None]
    spill_detail = ""
    if sp0 and sp1:
        d = {k: sp1[k] - sp0[k] for k in sp0}; spill_detail = json.dumps(d)
        spill = (d.get("sort_spills", 0) + d.get("group_spills", 0) + d.get("temp_files", 0)) > 0
    else:
        spill = False; spill_detail = "unavailable"
    if max(live_tmp) > 0:   # archivos temporales vivos observados durante la ventana
        spill = True; spill_detail += f" | max_live_temp_mb={max(live_tmp) // 1048576}"

    if oom or restarted: status = "oom"
    elif not ok: status = "error"   # 0 queries completadas en la ventana (fallo o saturación > ventana)
    elif spill: status = "spill"
    elif errs: status = "error"
    else: status = "ok"
    pct = (lambda p: round(float(np.percentile(ok, p)), 2)) if ok else (lambda p: "")
    row = {"timestamp_epoch": epoch, "engine": a.engine, "profile": a.profile, "query_id": a.query,
           "concurrency": a.concurrency, "run_number": a.run,
           "throughput_qps": round(len(ok) / (we - ws), 4),
           "latency_p50_ms": pct(50), "latency_p95_ms": pct(95), "latency_p99_ms": pct(99),
           "cpu_throttled_seconds": round((cpu1["throttled_time"] - cpu0["throttled_time"]) / 1e9, 3),
           "max_rss_mb": round(max(rss_max) / 1048576, 1), "disk_spill": str(spill).lower(), "status": status}
    note = {"timestamp_epoch": epoch, "engine": a.engine, "profile": a.profile, "query_id": a.query,
            "concurrency": a.concurrency, "run_number": a.run, "variant": variant, "completed": len(ok),
            "errors": len(errs), "error_sample": errs[0][2] if errs else ("0 queries completadas en la ventana: latencia > ventana de medición (saturación)" if not ok else ""), "spill_detail": spill_detail,
            "oom_killed": str(oom or restarted).lower(), "warmup_s": a.warmup, "measure_s": a.measure,
            "cooldown_s": a.cooldown, "cpu_nr_throttled": cpu1["nr_throttled"] - cpu0["nr_throttled"],
            "cpu_nr_periods": cpu1["nr_periods"] - cpu0["nr_periods"]}
    for path, cols, r in ((a.csv, CSV_COLS, row), (a.notes, NOTE_COLS, note)):
        new = not os.path.exists(path)
        with open(path, "a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            if new: w.writeheader()
            w.writerow(r)
    # Huella de recursos (M3): archivo aparte para no alterar el esquema CSV fijo
    rpath = os.path.join(os.path.dirname(a.csv), "resource_usage.csv"); newr = not os.path.exists(rpath)
    with open(rpath, "a", newline="") as f:
        w = csv.writer(f)
        if newr: w.writerow(["timestamp_epoch", "engine", "profile", "query_id", "concurrency", "run_number",
                             "cpu_seconds_window", "completed", "avg_rss_mb", "max_rss_mb", "max_mem_usage_mb"])
        w.writerow([epoch, a.engine, a.profile, a.query, a.concurrency, a.run, round(acct1 - acct0, 3), len(ok),
                    round(sum(rss_max) / len(rss_max) / 1048576, 1), row["max_rss_mb"], round(max(usage_max) / 1048576, 1)])
    print(" ".join(f"{k}={v}" for k, v in row.items()), f"| n={len(ok)} err={len(errs)} spill={spill_detail}", flush=True)
    for c in clients:
        try: c.close()
        except Exception: pass
    time.sleep(a.cooldown)

if __name__ == "__main__":
    main()
