#!/usr/bin/env python3
"""Genera report/reporte_metricas.html y report/reporte_metricas.pdf a partir de results/*.csv.
Ejecutar después de analyze.py. Las cifras de las tablas salen de los CSV; el texto interpretativo
referencia esas cifras."""
import os, base64, json, datetime as dt
import pandas as pd, numpy as np

HERE = os.path.dirname(os.path.abspath(__file__)); R = f"{HERE}/results"; OUT = f"{HERE}/report"
A = pd.read_csv(f"{R}/consolidated.csv"); M = pd.read_csv(f"{R}/measurements.csv")
N = pd.read_csv(f"{R}/run_notes.csv"); M3 = pd.read_csv(f"{R}/m3_footprint.csv")
RU = pd.read_csv(f"{R}/resource_usage.csv")
PROF = ["PROFILE_A_BASELINE", "PROFILE_B_MEDIUM", "PROFILE_C_SEVERE"]
PS = {"PROFILE_A_BASELINE": "A", "PROFILE_B_MEDIUM": "B", "PROFILE_C_SEVERE": "C"}
QL = {"Q1": "Q1 · unwind + filter + group", "Q2_LOWMEM": "Q2 · Top-K (allowDiskUse:false / work_mem 4MB)",
      "Q2_HIGHMEM": "Q2 · Top-K (allowDiskUse:true / work_mem 64MB)"}

def v(e, p, q, c, col, df=A):
    r = df[(df.engine == e) & (df.profile == p) & (df.query_id == q) & (df.concurrency == c)]
    return r[col].iloc[0] if len(r) and pd.notna(r[col].iloc[0]) else np.nan

def f(x, d=2, unit=""):
    if x is None or (isinstance(x, float) and np.isnan(x)): return "—"
    return f"{x:,.{d}f}".replace(",", " ") + unit

def s_ms(x):
    if x is None or (isinstance(x, float) and np.isnan(x)): return "—"
    return f"{x/1000:,.1f} s" if x >= 1000 else f"{x:,.0f} ms"

def ratio(a, b):
    return a / b if (b and not np.isnan(a) and not np.isnan(b) and b != 0) else np.nan

def img(path):
    with open(path, "rb") as fh: return "data:image/png;base64," + base64.b64encode(fh.read()).decode()

def cell_status(e, p, q, c):
    st = v(e, p, q, c, "statuses")
    return "" if not isinstance(st, str) else st

# --------- tablas de resultados consolidados ---------
def results_table(q):
    rows = []
    for p in PROF:
        for c in [1, 10, 50]:
            if not len(A[(A.profile == p) & (A.query_id == q) & (A.concurrency == c)]): continue
            tds = [f"<td>{PS[p]}</td><td>{c}</td>"]
            for e in ["mongo", "postgres"]:
                reps = v(e, p, q, c, "reps")
                tds.append(f"<td class=n>{f(v(e,p,q,c,'qps'),2)}</td><td class=n>{s_ms(v(e,p,q,c,'p50'))}</td>"
                           f"<td class=n>{s_ms(v(e,p,q,c,'p95'))}</td><td class=n><b>{s_ms(v(e,p,q,c,'p99'))}</b></td>"
                           f"<td class=n>{f(v(e,p,q,c,'throttled_s'),1)}</td><td class=n>{f(v(e,p,q,c,'max_rss_mb'),0)}</td>"
                           f"<td class=st>{cell_status(e,p,q,c)}{'' if reps==3 or np.isnan(reps) else f' (n={int(reps)})'}</td>")
            rows.append("<tr>" + "".join(tds) + "</tr>")
    head = ("<tr><th rowspan=2>Perfil</th><th rowspan=2>Conc.</th><th colspan=7 class=mg>MongoDB 9.0.8</th>"
            "<th colspan=7 class=pg>PostgreSQL 19.0 JSONB</th></tr><tr>" +
            "<th>QPS</th><th>P50</th><th>P95</th><th>P99</th><th>Throttled (s)</th><th>RSS máx (MB)</th><th>Estado (3 rep.)</th>" * 2 + "</tr>")
    return f"<table class=res><caption>{QL[q]} — mediana de 3 repeticiones</caption>{head}{''.join(rows)}</table>"

def m3_table():
    rows = []
    for q in ["Q1", "Q2_LOWMEM"]:
        for p in PROF:
            for c in [1, 10, 50]:
                tds = [f"<td>{QL[q].split(' · ')[0]}</td><td>{PS[p]}</td><td>{c}</td>"]
                ok = False
                for e in ["mongo", "postgres"]:
                    cpu = v(e, p, q, c, "cpu_ms_per_1k_docs", M3); rss = v(e, p, q, c, "rss_kb_per_1k_docs", M3)
                    ok |= not np.isnan(cpu)
                    tds.append(f"<td class=n>{f(cpu,2)}</td><td class=n>{f(rss,0)}</td>")
                if ok: rows.append("<tr>" + "".join(tds) + "</tr>")
    head = ("<tr><th rowspan=2>Query</th><th rowspan=2>Perfil</th><th rowspan=2>Conc.</th><th colspan=2 class=mg>MongoDB</th>"
            "<th colspan=2 class=pg>PostgreSQL</th></tr><tr>" + "<th>ms CPU / 1 000 docs</th><th>kB RSS / 1 000 docs</th>" * 2 + "</tr>")
    return f"<table class=res><caption>M3 — Huella por cada 1 000 documentos examinados (mediana de repeticiones)</caption>{head}{''.join(rows)}</table>"

def variants_table():
    rows = []
    for p in PROF:
        for c in [1, 10, 50]:
            tds = [f"<td>{PS[p]}</td><td>{c}</td>"]; ok = False
            for e in ["mongo", "postgres"]:
                lo, hi = v(e, p, "Q2_LOWMEM", c, "qps"), v(e, p, "Q2_HIGHMEM", c, "qps")
                ok |= not np.isnan(hi)
                d = (hi - lo) / lo * 100 if not np.isnan(hi) and not np.isnan(lo) and lo else np.nan
                tds.append(f"<td class=n>{f(lo,2)}</td><td class=n>{f(hi,2)}</td><td class=n>{'—' if np.isnan(d) else f'{d:+.0f} %'}</td>")
            if ok: rows.append("<tr>" + "".join(tds) + "</tr>")
    head = ("<tr><th rowspan=2>Perfil</th><th rowspan=2>Conc.</th><th colspan=3 class=mg>MongoDB · allowDiskUse</th>"
            "<th colspan=3 class=pg>PostgreSQL · work_mem</th></tr><tr><th>false (QPS)</th><th>true (QPS)</th><th>Δ</th>"
            "<th>4MB (QPS)</th><th>64MB (QPS)</th><th>Δ</th></tr>")
    return f"<table class=res><caption>Q2 — efecto de la variante de memoria sobre el throughput (mediana)</caption>{head}{''.join(rows)}</table>"

# --------- cifras para el texto ---------
def r_(e1, e2, p, q, c, col="qps"): return ratio(v(e1, p, q, c, col), v(e2, p, q, c, col))
n_runs = len(M); n_ok = (M.status == "ok").sum(); n_spill = (M.status == "spill").sum()
n_err = (M.status == "error").sum(); n_oom = (M.status == "oom").sum()
n_spill_flag = (M.disk_spill.astype(str).str.lower() == "true").sum()
err_rows = M[M.status == "error"]
pg_tmp = N[(N.engine == "postgres") & (N.query_id == "Q1")]
def tmp_gb(s):
    try: return json.loads(s.split(" |")[0]).get("temp_bytes", 0) / 1e9
    except Exception: return np.nan
pg_tmp_gb = pg_tmp.assign(gb=pg_tmp.spill_detail.map(tmp_gb), done=pg_tmp.completed)
gb_per_query = (pg_tmp_gb.gb.sum() / pg_tmp_gb.done[pg_tmp_gb.done > 0].sum()) if len(pg_tmp_gb) else np.nan
mu = RU.groupby(["engine", "profile", "query_id"]).max_mem_usage_mb.max() if "max_mem_usage_mb" in RU else None
q2hi_C = len(M[(M.profile == "PROFILE_C_SEVERE") & (M.query_id == "Q2_HIGHMEM")])

def wt(p):
    try:
        for l in open(f"{HERE}/evidencias/06_limites_{p}.log"):
            if l.startswith("WiredTiger cache MB"): return l.split(":")[1].strip()
    except Exception: pass
    return "?"

# --------- documento ---------
CSS = """
@page { size: A4; margin: 16mm 14mm; }
body { font-family: 'DejaVu Sans', Arial, sans-serif; font-size: 10pt; color: #1d1d1d; line-height: 1.45; max-width: 980px; margin: auto; }
h1 { font-size: 19pt; margin: 0 0 4px; } h2 { font-size: 13.5pt; border-bottom: 2px solid #257de0; padding-bottom: 3px; margin-top: 26px; page-break-after: avoid; }
h3 { font-size: 11pt; margin: 16px 0 6px; page-break-after: avoid; }
.sub { color: #555; margin: 0 0 14px; } .meta { color: #555; font-size: 9pt; }
table { border-collapse: collapse; width: 100%; margin: 8px 0 14px; font-size: 8.3pt; page-break-inside: avoid; }
caption { text-align: left; font-weight: bold; padding: 4px 0; font-size: 9pt; }
th, td { border: 1px solid #d5d5d5; padding: 3px 5px; } th { background: #f3f3f3; font-weight: 600; }
th.mg { background: #e3eefc; } th.pg { background: #fdeadf; }
td.n { text-align: right; font-variant-numeric: tabular-nums; } td.st { font-size: 7.5pt; color: #444; }
.kv td:first-child { width: 30%; color: #444; background: #fafafa; }
figure { margin: 10px 0 16px; page-break-inside: avoid; } figure img { width: 100%; border: 1px solid #eee; }
figcaption { font-size: 8.5pt; color: #555; margin-top: 4px; }
.box { border-left: 4px solid #257de0; background: #f5f9fe; padding: 8px 12px; margin: 10px 0; }
.warn { border-left-color: #f2a600; background: #fffaf0; } .ans { border-left-color: #008a17; background: #f3fbf4; }
code { font-size: 8.8pt; background: #f4f4f4; padding: 0 3px; }
pre { font-size: 7.8pt; background: #f6f6f6; padding: 8px; white-space: pre-wrap; border: 1px solid #e5e5e5; page-break-inside: avoid; }
ul { margin: 4px 0 8px; } li { margin: 2px 0; }
.ev img { width: 100%; border: 1px solid #ddd; }
"""

def fig(name, cap):
    return f"<figure><img src='{img(f'{OUT}/figs/{name}')}'><figcaption>{cap}</figcaption></figure>"

def ev(name, cap):
    p = f"{HERE}/evidencias/{name}"
    return f"<figure class=ev><img src='{img(p)}'><figcaption>{cap} — <code>evidencias/{name}</code></figcaption></figure>" if os.path.exists(p) else ""

P_A, P_B, P_C = PROF
html = f"""<!DOCTYPE html><html lang=es><head><meta charset=utf-8><title>Reporte de métricas — MongoDB vs PostgreSQL JSONB bajo contención</title><style>{CSS}</style></head><body>
<p class=meta>Universidad Politécnica de Chiapas · IT2iD · Bases de Datos en la Nube · 2026</p>
<h1>Medición de métricas en bases documentales</h1>
<p class=sub>Contención de CPU y memoria en agregaciones JSON: MongoDB 9.0.8 frente a PostgreSQL 19.0 JSONB (Docker, límites cgroup)</p>
<p class=meta>Generado el {dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M')} UTC a partir de <code>results/measurements.csv</code> ({n_runs} corridas).</p>

<div class="box ans"><b>Resumen.</b> Se ejecutaron {n_runs} corridas con el protocolo del playbook (warmup 60 s · medición 300 s · cooldown 60 s; flush de caché antes de cada una): las <b>108 mediciones oficiales</b> (2 motores × 3 perfiles × 2 queries × 3 concurrencias × 3 repeticiones) más la segunda variante de memoria de Q2. Estados: {n_ok} ok, {n_spill} spill, {n_err} error (saturación), {n_oom} OOM.
<ul>
<li><b>Q1 (unwind + group):</b> MongoDB supera a PostgreSQL en todas las celdas (≈{f(r_('mongo','postgres',P_A,'Q1',10),1)}× en A con 10 clientes; ≈{f(r_('mongo','postgres',P_C,'Q1',10),1)}× en C). PostgreSQL vuelca a disco en el 100 % de las corridas de Q1 (≈{f(gb_per_query,2)} GB de archivos temporales por query) por una sobreestimación de cardinalidad que lo lleva a ordenar los documentos JSONB completos.</li>
<li><b>Q2 (Top-K):</b> ninguno de los dos motores vuelca a disco. PostgreSQL es más rápido con 1 cliente en todos los perfiles y, con contención (B y C), en todas las concurrencias; MongoDB se degrada de forma desproporcionada porque su caché WiredTiger se redimensiona con el límite del contenedor ({wt(P_A)} → {wt(P_B)} → {wt(P_C)} MB).</li>
<li><b>Ningún OOM</b> en 1 GB: ambos motores se adaptan al límite (MongoDB reduce su caché; PostgreSQL usa memoria acotada por <code>work_mem</code> y vuelca a disco). La celda PostgreSQL · C · Q1 · 50 clientes no completó ninguna query en la ventana (P99 &gt; 300 s).</li>
</ul></div>

<h2>1. Especificaciones del host y del entorno Docker</h2>
<table class=kv>
<tr><td>Host</td><td>VM en la nube, 4 vCPU Intel Xeon @ 2.30 GHz (1 hilo/núcleo), 16 GB RAM, sin swap, disco virtual (/dev/vda)</td></tr>
<tr><td>Sistema</td><td>Linux 6.18.44 (parche fc-v1401; fc-v1422 tras el reinicio del host, ver §2.4)</td></tr>
<tr><td>Docker</td><td>Engine 29.9.3, compose v5.7.1, storage overlayfs, <b>cgroups v1</b> (driver cgroupfs)</td></tr>
<tr><td>Motores (latest-stable)</td><td>MongoDB 9.0.8 (WiredTiger, sin sharding) · PostgreSQL 19.0 (Debian 19.0-2.pgdg13+1)</td></tr>
<tr><td>Configuración MongoDB</td><td>Valores por defecto; caché WiredTiger autodimensionada por el límite del cgroup: A={wt(P_A)} MB, B={wt(P_B)} MB, C={wt(P_C)} MB</td></tr>
<tr><td>Configuración PostgreSQL</td><td>shared_buffers=128MB, work_mem=4MB (defecto), max_connections=200, log_temp_files=0, paralelismo por defecto (2 workers por query)</td></tr>
<tr><td>Dataset</td><td>500 000 órdenes JSON sintéticas (semilla 42), 3 niveles de anidamiento, 1–6 ítems por orden (media ≈3); 509 MB en MongoDB, 766 MB tabla+índices en PostgreSQL</td></tr>
<tr><td>Índices</td><td>MongoDB: <code>timestamp_1</code>, <code>order_id_1</code> · PostgreSQL: PK(id), B-Tree sobre <code>(data-&gt;&gt;'timestamp')</code></td></tr>
<tr><td>Cliente de carga</td><td><code>benchmark_runner.py</code> (Python 3.13, pymongo / psycopg2), lazo cerrado, 1 hilo + 1 conexión por cliente, fuera de los contenedores medidos</td></tr>
</table>
<table class=res><caption>Perfiles de recursos aplicados (verificados en el cgroup de cada contenedor)</caption>
<tr><th>Perfil</th><th>--cpus</th><th>cpu.cfs_quota_us / period</th><th>mem_limit = memswap_limit</th><th>memory.swappiness</th></tr>
<tr><td>PROFILE_A_BASELINE</td><td>4.0</td><td>400000 / 100000</td><td>4096 MB</td><td>0</td></tr>
<tr><td>PROFILE_B_MEDIUM</td><td>2.0</td><td>200000 / 100000</td><td>2048 MB</td><td>0</td></tr>
<tr><td>PROFILE_C_SEVERE</td><td>1.0</td><td>100000 / 100000</td><td>1024 MB</td><td>0</td></tr></table>
{ev('01_host_specs.png','Especificaciones del host')}
{ev('06_limites_PROFILE_C_SEVERE.png','Límites reales del perfil C leídos de docker inspect y del cgroup')}

<h2>2. Método de medición y verificación del baseline</h2>
<h3>2.1 Matriz y ciclo de vida</h3>
<ul>
<li>Celda = motor × perfil × query × concurrencia (1, 10, 50); 3 repeticiones por celda, intercaladas en el tiempo (rep. 1 de todas las celdas de un perfil, luego rep. 2, luego rep. 3).</li>
<li>Por corrida: <code>sync; echo 3 &gt; /proc/sys/vm/drop_caches</code> → warmup 60 s → medición 300 s → cancelación de queries pendientes → cooldown 60 s. Al inicio de cada perfil los contenedores se recrean con los nuevos límites.</li>
<li>Carga en lazo cerrado: cada cliente lanza la siguiente query en cuanto termina la anterior. Solo cuentan las queries que <b>terminan</b> dentro de la ventana; su latencia se mide completa, por lo que puede superar 300 s (máximo 360 s si empezó en el warmup).</li>
<li>Resumen por celda: <b>mediana</b> de las 3 repeticiones (las figuras muestran la banda mín–máx). Percentiles P50/P95/P99 calculados sobre todas las latencias de la ventana (no promedios).</li>
</ul>
<h3>2.2 Telemetría</h3>
<table class=res><tr><th>KPI (CSV)</th><th>Fuente</th></tr>
<tr><td>throughput_qps, latency_p50/p95/p99_ms</td><td>Runner: queries completadas en la ventana / 300 s; percentiles con numpy</td></tr>
<tr><td>cpu_throttled_seconds</td><td>Δ <code>cpu.stat:throttled_time</code> del cgroup del contenedor (misma fuente que <code>container_cpu_cfs_throttled_seconds_total</code> de cAdvisor)</td></tr>
<tr><td>max_rss_mb</td><td>Máximo de <code>memory.stat:rss</code> muestreado cada 1 s (fuente de <code>container_memory_rss</code>); además se registra <code>memory.usage_in_bytes</code> en <code>resource_usage.csv</code></td></tr>
<tr><td>disk_spill</td><td>MongoDB: Δ <code>serverStatus.metrics.query.sort.spillToDisk</code> + <code>group.spills</code> · PostgreSQL: Δ <code>pg_stat_database.temp_files</code> y muestreo de <code>pg_ls_tmpdir()</code></td></tr>
<tr><td>oom_killed (columna status)</td><td><code>State.OOMKilled</code> del contenedor o reinicio del motor durante la corrida</td></tr></table>
<p>El CSV entregado respeta exactamente el esquema del playbook (§8.2). La variante de memoria de Q2 se codifica en <code>query_id</code> (<code>Q2_LOWMEM</code> = allowDiskUse:false / work_mem 4MB; <code>Q2_HIGHMEM</code> = allowDiskUse:true / work_mem 64MB). Q1 usa los valores por defecto de cada motor.</p>
<h3>2.3 Verificación del baseline</h3>
<p>Antes de medir, y al inicio de cada perfil, se comprobó que ambos motores devuelven el mismo resultado: Q1 produce los mismos 80 grupos (país × categoría) con conteos idénticos y diferencias de <code>total_revenue</code> nulas al redondear a centavos; Q2 devuelve el mismo conjunto de 1 000 <code>order_id</code> con la misma secuencia de <code>final_total</code> (el orden solo difiere entre empates, que ninguna de las dos queries desempata). El dataset y las queries son idénticos para ambos motores (texto literal del playbook, carpeta <code>queries/</code>).</p>
{ev('03_verificacion_baseline.png','Verificación del baseline')}
<h3>2.4 Desviaciones e incidencias (declaradas)</h3>
<ul>
<li><b>cgroups v1</b> en lugar de v2: el kernel del entorno no ofrece v2. Los límites (CFS quota y memory.limit) funcionan igual. En v1, <code>throttled_time</code> se acumula por núcleo del host, por eso puede superar la duración de la ventana (p. ej. ≈880 s en 300 s ≈ 3 núcleos frenados en promedio).</li>
<li><b>Sin stack cAdvisor + Prometheus + Node Exporter</b>: los mismos contadores del cgroup se leen directamente cada 1 s (equivalente a <code>scrape_interval: 1s</code>); la E/S del host se capturó con <code>vmstat</code> (§6). En cgroups v1 la escritura vía page cache no se atribuye al <code>blkio</code> del contenedor.</li>
<li><b>Host de 4 vCPU</b>: el perfil A (4 CPU) puede usar todo el host y comparte núcleos con el generador de carga; no es un baseline totalmente libre de contención.</li>
<li><b>mem_swappiness</b>: compose descarta el valor 0; se fijó directamente en <code>memory.swappiness</code> del cgroup (sin efecto práctico: el host no tiene swap y memswap_limit = mem_limit).</li>
<li><b>Reinicio del host</b> a las 04:21 UTC (rep. 3 del perfil A): se perdió una corrida en curso, que se repitió completa; el kernel pasó del parche v1401 al v1422. Las corridas de MongoDB posteriores muestran ≈5–15 % más throughput en A; queda dentro de la banda mín–máx reportada.</li>
{"" if q2hi_C >= 18 else f"<li><b>Q2_HIGHMEM en el perfil C</b>: solo {q2hi_C} de 18 corridas. Las 108 mediciones oficiales están completas.</li>"}
<li><b>Orden de las corridas Q2_HIGHMEM del perfil C</b>: 15 de ellas se ejecutaron al final del perfil (tras una pausa por un plazo de entrega que después se retiró), no intercaladas con las demás repeticiones; los contenedores se recrearon antes con los mismos límites.</li>
<li><b>Corrección de un dato</b>: en la celda PostgreSQL · C · Q1 · 50 · rep. 1 ninguna query terminó, por lo que <code>pg_stat_database</code> no registró archivos temporales; el log de PostgreSQL muestra 33,8 GB de temp files. <code>disk_spill</code> se corrigió a <code>true</code> (original en <code>results/measurements.original_pre_correccion.csv</code>, registro en <code>results/correcciones.csv</code>) y desde entonces el runner muestrea <code>pg_ls_tmpdir()</code>.</li>
</ul>

<h2>3. Resultados consolidados (throughput, P95/P99, throttling)</h2>
{results_table('Q1')}
{results_table('Q2_LOWMEM')}
{results_table('Q2_HIGHMEM')}
<p class=meta>Estado = recuento de estados en las repeticiones (ok/spill/error/oom). “—” = sin queries completadas en la ventana. Datos por repetición en <code>results/measurements.csv</code>; notas por corrida (variante, n completadas, detalle de spill) en <code>results/run_notes.csv</code>.</p>

<h2>4. Análisis gráfico</h2>
{fig('fig1_p99_vs_concurrencia.png','Figura 1. Latencia P99 frente a concurrencia por perfil (escala log). Responde M1.')}
{fig('fig4_throughput.png','Figura 2. Throughput (mediana) por perfil y concurrencia.')}
{fig('fig2_throttling_vs_qps.png','Figura 3. Tiempo CFS throttled frente a throughput; cada punto es una repetición.')}
{fig('fig3_curva_rss.png','Figura 4. Curva de memoria: RSS (continua) y uso total del cgroup incluyendo page cache (punteada) frente al límite.')}
{fig('fig5_m3_cpu_por_1k.png','Figura 5. M3 — ms de CPU consumidos por cada 1 000 documentos examinados.')}
{m3_table()}
<p class=meta>Documentos examinados por ejecución según los planes: Q1 = 500 000 en ambos motores; Q2 = 250 046 en MongoDB (IXSCAN sobre timestamp + FETCH) y 500 000 en PostgreSQL (Seq Scan). CPU = Δ <code>cpuacct.usage</code> del contenedor en la ventana / documentos procesados por las queries completadas. El RSS de PostgreSQL excluye shared_buffers (memoria compartida), por lo que su huella real se lee mejor en el uso total del cgroup (Figura 4).</p>

<h2>5. Planes de ejecución</h2>
<p>Los planes de los 3 perfiles están en <code>evidencias/planes/</code> (<code>explain('executionStats')</code> de MongoDB y <code>EXPLAIN (ANALYZE, BUFFERS)</code> de PostgreSQL, ambas variantes de memoria).</p>
<h3>5.1 Q1 — el cuello de botella de PostgreSQL está en el plan</h3>
<pre>GroupAggregate  (rows estimadas=16 500 198, reales=80)
  -&gt; Gather Merge  (rows=500 000, width=1332)
       -&gt; Sort   Sort Method: external merge  Disk: ≈215 MB + 246 MB + 198 MB   (work_mem 64MB, perfil C)
            -&gt; ProjectSet (jsonb_array_elements)
                 -&gt; Parallel Seq Scan on orders</pre>
<ul>
<li>El planificador no conoce la cardinalidad de <code>jsonb_array_elements</code> y estima 16,5 M filas (real ≈1,5 M); con esa estimación descarta el <code>HashAggregate</code> y elige <code>Sort + GroupAggregate</code>.</li>
<li>El ordenamiento se hace sobre filas de ≈1,3 kB que arrastran el documento JSONB completo; ≈650 MB por query no caben ni en 4 MB ni en 64 MB de work_mem → <code>external merge</code> en disco en todos los perfiles. Por eso <b>work_mem no cambia el resultado de Q1</b>.</li>
<li>MongoDB ejecuta Q1 con <code>COLLSCAN → $unwind → $match → $group</code> en el motor SBE: el grupo tiene solo 80 claves, cabe en memoria y nunca hace spill (<code>usedDisk:false</code>, contadores <code>group.spills</code> en 0 en todas las corridas). Su coste es CPU pura (≈2–3 ms por 1 000 documentos).</li>
</ul>
<h3>5.2 Q2 — Top-K sin spill en ambos motores</h3>
<ul>
<li><b>PostgreSQL</b>: <code>Parallel Seq Scan → Sort (top-N heapsort, ≈275 kB) → Gather Merge → Limit</code>. El top-N heapsort solo guarda 1 000 filas, por lo que 4 MB de work_mem sobran: las variantes 4 MB y 64 MB son equivalentes. El índice sobre el timestamp no se usa porque la query castea a <code>timestamptz</code> (expresión no indexada).</li>
<li><b>MongoDB</b>: <code>IXSCAN(timestamp_1) → FETCH (250 046 docs) → SORT limit=1000 (1,2 MB ordenados, memLimit 100 MB) → PROJECTION</code>. El sort no necesita disco, así que <code>allowDiskUse</code> no tiene efecto. El coste dominante es el FETCH aleatorio de 250 046 documentos: con la caché WiredTiger reducida (512 MB en B, 256 MB en C) la mayoría no está en caché y hay que leer y descomprimir páginas.</li>
</ul>

<h2>6. Interpretación: límites de memoria, volcado a disco y throttling de cgroups</h2>
<h3>6.1 M1 — ¿Cómo cambian P95 y P99 al limitar CPU y memoria?</h3>
<div class="box ans">
<ul>
<li><b>MongoDB Q1</b> está limitado por CPU: el throughput escala con la cuota (A {f(v('mongo',P_A,'Q1',10,'qps'))} → B {f(v('mongo',P_B,'Q1',10,'qps'))} → C {f(v('mongo',P_C,'Q1',10,'qps'))} QPS con 10 clientes) y el P99 crece en proporción inversa (A {s_ms(v('mongo',P_A,'Q1',10,'p99'))} → C {s_ms(v('mongo',P_C,'Q1',10,'p99'))}). Con 50 clientes, el P99 en C llega a {s_ms(v('mongo',P_C,'Q1',50,'p99'))}.</li>
<li><b>PostgreSQL Q1</b> ya está degradado en A por el spill (P99 {s_ms(v('postgres',P_A,'Q1',10,'p99'))} con 10 clientes) y empeora con la CPU (C: {s_ms(v('postgres',P_C,'Q1',10,'p99'))}). Con 50 clientes en C la cola supera la ventana: ninguna query termina en 300 s.</li>
<li><b>Q2</b>: el P99 de MongoDB se multiplica ≈{f(ratio(v('mongo',P_C,'Q2_LOWMEM',1,'p99'), v('mongo',P_A,'Q2_LOWMEM',1,'p99')),0)}× de A a C con 1 cliente (la CPU solo se redujo 4×) por la caché; el de PostgreSQL ≈{f(ratio(v('postgres',P_C,'Q2_LOWMEM',1,'p99'), v('postgres',P_A,'Q2_LOWMEM',1,'p99')),1)}×, en línea con la reducción de CPU.</li>
<li>En lazo cerrado, por encima de la saturación el throughput se estanca y el P99 crece linealmente con los clientes (ley de Little): pasar de 10 a 50 clientes no aumenta el QPS en ninguna celda saturada, solo la cola.</li>
</ul></div>
<h3>6.2 M2 — ¿Qué motor usa mejor los buffers antes de spill u OOM?</h3>
<div class="box ans">
<ul>
<li><b>Ordenamiento/agrupamiento</b>: MongoDB es más eficiente en Q1 (agrupa 1,5 M ítems en memoria sin spill en 1 GB); PostgreSQL vuelca a disco en el {f(100*((M.engine=='postgres')&(M.query_id=='Q1')&(M.disk_spill.astype(str).str.lower()=='true')).sum()/max(1,((M.engine=='postgres')&(M.query_id=='Q1')).sum()),0)} % de sus corridas de Q1 por un plan que ordena documentos completos, no por falta de memoria del contenedor.</li>
<li><b>Top-K</b>: ambos motores usan algoritmos de memoria acotada (top-N heapsort / sort con límite) y nunca hacen spill; las variantes de memoria no cambian el throughput (tabla siguiente).</li>
<li><b>Caché</b>: el punto débil de MongoDB bajo límite de memoria es la caché WiredTiger, que se reduce al 50 % de (límite − 1 GB), mínimo 256 MB. PostgreSQL depende de la page cache del kernel, que en Q2 (lectura secuencial) se degrada menos.</li>
<li><b>OOM</b>: ninguno en {n_runs} corridas. Los archivos temporales de PostgreSQL pasan por la page cache y se cargan al cgroup: su uso total de memoria llega al límite en Q1 (Figura 4, línea punteada), pero esa memoria es recuperable y el kernel la reclama sin matar procesos.</li>
</ul></div>
{variants_table()}
{ev('07_spill_postgres_Q1_perfilA.png','Spill de PostgreSQL en Q1 (log_temp_files y pg_stat_database)')}
<h3>6.3 Throttling de CPU frente a espera de E/S</h3>
<p>Capturas de <code>vmstat</code> durante Q1 con 10 clientes (promedios de 30 s):</p>
<table class=res><tr><th>Perfil · motor</th><th>us (CPU usuario)</th><th>wa (espera E/S)</th><th>escritura</th><th>lectura</th><th>Esperas reportadas por el motor</th></tr>
<tr><td>A · PostgreSQL</td><td>—</td><td>55 %</td><td>≈580 MB/s</td><td>≈440 MB/s</td><td>BuffileRead (temp files)</td></tr>
<tr><td>B · PostgreSQL</td><td>—</td><td>37 %</td><td>≈395 MB/s</td><td>≈450 MB/s</td><td>BuffileRead ×7, BuffileWrite ×3</td></tr>
<tr><td>C · PostgreSQL</td><td>14 %</td><td>27 %</td><td>≈173 MB/s</td><td>≈251 MB/s</td><td>AioIoCompletion, Buffile*</td></tr>
<tr><td>B · MongoDB</td><td>51 % (≈2 de 4 núcleos)</td><td>0 %</td><td>≈2 MB/s</td><td>≈1 MB/s</td><td>—</td></tr>
<tr><td>C · MongoDB</td><td>27 % (≈1 de 4 núcleos)</td><td>0 %</td><td>≈1 MB/s</td><td>≈1 MB/s</td><td>—</td></tr></table>
<p>MongoDB consume exactamente su cuota de CPU y no hace E/S: el throttling CFS es su único limitante. PostgreSQL combina ambos: el throttling aparece incluso con 1 cliente (cada query usa 3 procesos paralelos frente a 1–2 CPU) y la espera de E/S del ordenamiento externo domina en A y B.</p>
{ev('08_io_postgres_Q1_c10_PROFILE_C_SEVERE.png','E/S durante PostgreSQL Q1, perfil C')}
{ev('08_io_mongo_Q1_c10_PROFILE_C_SEVERE.png','E/S durante MongoDB Q1, perfil C')}
<h3>6.4 M3 — Huella por cada 1 000 documentos</h3>
<div class="box ans"><ul>
<li><b>CPU</b>: en Q1 MongoDB consume ≈{f(v('mongo',P_A,'Q1',1,'cpu_ms_per_1k_docs',M3),1)} ms/1 000 docs frente a ≈{f(v('postgres',P_A,'Q1',1,'cpu_ms_per_1k_docs',M3),1)} ms de PostgreSQL (perfil A, 1 cliente): el ordenamiento externo y la deserialización del JSONB completo cuestan ≈{f(ratio(v('postgres',P_A,'Q1',1,'cpu_ms_per_1k_docs',M3), v('mongo',P_A,'Q1',1,'cpu_ms_per_1k_docs',M3)),1)}× más CPU. En Q2, por documento examinado, ambos quedan en el mismo orden de magnitud (tabla de §4).</li>
<li><b>Memoria</b>: MongoDB mantiene un RSS casi constante dominado por su caché (≈{f(v('mongo',P_A,'Q2_LOWMEM',1,'max_rss_mb'),0)} MB en A, ≈{f(v('mongo',P_C,'Q2_LOWMEM',1,'max_rss_mb'),0)} MB en C), independiente de la concurrencia. El RSS privado de PostgreSQL crece con la concurrencia (≈{f(v('postgres',P_A,'Q1',1,'max_rss_mb'),0)} → {f(v('postgres',P_A,'Q1',50,'max_rss_mb'),0)} MB en Q1, 1 → 50 clientes), pero su huella real incluye shared_buffers y page cache (Figura 4).</li>
</ul></div>

<h2>7. Recomendaciones técnicas para despliegues documentales en la nube</h2>
<ol>
<li><b>Dimensionar la memoria pensando en la caché, no en las queries.</b> MongoDB fija su caché WiredTiger en función del límite del contenedor; en 1–2 GB queda en 256–512 MB y las lecturas por índice se vuelven lentas. Para cargas tipo Q2, asignar memoria suficiente para que el working set (colección + índices usados) quepa en la caché, o fijar <code>--wiredTigerCacheSizeGB</code> de forma explícita.</li>
<li><b>En PostgreSQL JSONB, revisar el plan de las agregaciones sobre arrays.</b> La estimación por defecto de <code>jsonb_array_elements</code> provoca sorts de documentos completos. Alternativas: proyectar solo los campos necesarios antes de agregar (subconsulta/LATERAL que seleccione <code>country</code>, <code>category</code>, <code>qty</code>, <code>price</code>), <code>SET enable_sort = off</code> o <code>hash_mem_multiplier</code> mayor para forzar HashAggregate, o normalizar los ítems en una tabla relacional o columna generada. Subir <code>work_mem</code> no resolvió el spill (64 MB siguen siendo insuficientes para ≈650 MB).</li>
<li><b>Limitar la concurrencia por debajo del punto de saturación.</b> Con 1 CPU, más de ~10 clientes no aumenta el throughput y multiplica el P99; usar pools de conexiones dimensionados a la cuota de CPU (p. ej. PgBouncer, <code>maxPoolSize</code>) y timeouts (<code>statement_timeout</code>, <code>maxTimeMS</code>).</li>
<li><b>Alinear el paralelismo con la cuota de CPU.</b> PostgreSQL lanza 2 workers por query aunque el contenedor tenga 1 CPU, lo que genera throttling incluso con un cliente. Ajustar <code>max_parallel_workers_per_gather</code> a la cuota real del contenedor.</li>
<li><b>Monitorizar throttling y spill, no solo CPU media.</b> <code>container_cpu_cfs_throttled_seconds_total</code>, <code>temp_files</code>/<code>temp_bytes</code> de PostgreSQL y <code>sort/group spills</code> de MongoDB explicaron las degradaciones mejor que el uso medio de CPU o memoria.</li>
<li><b>Elegir motor según el patrón de agregación.</b> Para desanidar y agrupar arrays dentro de documentos (Q1), el motor documental fue entre {f(min(r_('mongo','postgres',p,'Q1',c) for p in PROF for c in [1,10] ),1)}× y {f(max(r_('mongo','postgres',p,'Q1',c) for p in PROF for c in [1,10,50] if not np.isnan(r_('mongo','postgres',p,'Q1',c))),1)}× más rápido. Para filtros + Top-K con poca memoria (Q2), PostgreSQL JSONB fue más estable bajo contención.</li>
</ol>

<h2>Anexo A. Reproducibilidad</h2>
<pre>python3 synthetic_data_generator.py --n 500000 --out data/orders.jsonl --seed 42
set -a; . profiles/PROFILE_A_BASELINE.env; set +a; docker compose up -d
python3 load_data.py data/orders.jsonl
WARMUP=60 MEASURE=300 COOLDOWN=60 REPS=3 ./run_benchmarks.sh      # matriz completa, reanudable
python3 analyze.py &amp;&amp; python3 build_report.py</pre>
<p>Contenido del entregable: <code>docker-compose.yml</code>, <code>profiles/*.env</code>, <code>synthetic_data_generator.py</code>, <code>load_data.py</code>, <code>benchmark_runner.py</code>, <code>run_benchmarks.sh</code>, <code>queries/</code>, <code>results/</code> (CSV), <code>evidencias/</code> (capturas, logs y planes), <code>report/</code>.</p>
<h2>Anexo B. Índice de evidencias</h2>
<ul>{''.join(f'<li><code>evidencias/{x}</code></li>' for x in sorted(os.listdir(f'{HERE}/evidencias')) if x.endswith('.png'))}</ul>
</body></html>"""

os.makedirs(OUT, exist_ok=True)
open(f"{OUT}/reporte_metricas.html", "w").write(html)
print("HTML:", f"{OUT}/reporte_metricas.html")
