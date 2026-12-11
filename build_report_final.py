#!/usr/bin/env python3
"""Reporte técnico final (estructura de la plantilla del curso).

Lee results/*.csv y evidencias/, genera figuras en report/figs_final/, arma
report/reporte_final.html (+ portada) y produce report/reporte_final.pdf con índice paginado.

Datos del alumno por variables de entorno:
  ALUMNO="Nombre Apellido" MATRICULA="000000" python3 build_report_final.py
"""
import os, re, json, base64, subprocess, tempfile
import pandas as pd, numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

HERE = os.path.dirname(os.path.abspath(__file__)); R = f"{HERE}/results"; OUT = f"{HERE}/report"
FIG = f"{OUT}/figs_final"; os.makedirs(FIG, exist_ok=True)
ALUMNO = os.environ.get("ALUMNO", "Jaitovich Bisnaud Jimenez"); MATRICULA = os.environ.get("MATRICULA", "243831")
FECHA = os.environ.get("FECHA", "11 de diciembre de 2026")

M = pd.read_csv(f"{R}/measurements.csv"); N = pd.read_csv(f"{R}/run_notes.csv")
RU = pd.read_csv(f"{R}/resource_usage.csv"); M3 = pd.read_csv(f"{R}/m3_footprint.csv")
CORR = open(f"{R}/correcciones.csv").read().strip().splitlines()
PROF = ["PROFILE_A_BASELINE", "PROFILE_B_MEDIUM", "PROFILE_C_SEVERE"]
PS = dict(zip(PROF, "ABC")); CONC = [1, 10, 50]
QS = ["Q1", "Q2_LOWMEM", "Q2_HIGHMEM"]; QN = {"Q1": "Q1", "Q2_LOWMEM": "Q2", "Q2_HIGHMEM": "Q2 ALT"}
EN = {"mongo": "MongoDB", "postgres": "PostgreSQL"}
COL = {"mongo": "#257de0", "postgres": "#f47230"}; MK = {"mongo": "o", "postgres": "s"}
LS = {"PROFILE_A_BASELINE": "-", "PROFILE_B_MEDIUM": (0, (5, 2.5)), "PROFILE_C_SEVERE": (0, (1.2, 1.8))}
PMK = {"PROFILE_A_BASELINE": "o", "PROFILE_B_MEDIUM": "s", "PROFILE_C_SEVERE": "^"}
ST_COL = {"ok": "#3c9d6e", "spill": "#e5a23a", "error": "#d65f5f", "oom": "#7b5ea7"}

# ---------------- resumen por combinación (mediana de registros ok/spill) ----------------
M["valid"] = M.status.isin(["ok", "spill"])
def summarize():
    rows = []
    for (e, p, q, c), d in M.groupby(["engine", "profile", "query_id", "concurrency"]):
        v = d[d.valid]
        lat = v.dropna(subset=["latency_p99_ms"])
        cnt = d.status.value_counts()
        st = ", ".join(f"{k} ({cnt[k]}/{len(d)})" for k in ["ok", "spill", "error", "oom"] if k in cnt)
        rows.append(dict(engine=e, profile=p, query_id=q, concurrency=c, n=len(d), n_valid=len(lat),
                         qps=lat.throughput_qps.median() if len(lat) else np.nan,
                         p50=lat.latency_p50_ms.median() / 1000 if len(lat) else np.nan,
                         p95=lat.latency_p95_ms.median() / 1000 if len(lat) else np.nan,
                         p99=lat.latency_p99_ms.median() / 1000 if len(lat) else np.nan,
                         thr=lat.cpu_throttled_seconds.median() if len(lat) else np.nan,
                         rss=lat.max_rss_mb.median() if len(lat) else np.nan, estado=st))
    return pd.DataFrame(rows)
S = summarize()
def V(e, p, q, c, col, df=S):
    r = df[(df.engine == e) & (df.profile == p) & (df.query_id == q) & (df.concurrency == c)]
    return r[col].iloc[0] if len(r) else np.nan
def fx(x, d=2):
    return "s/d" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:.{d}f}"
def pct(a, b): return (a - b) / b * 100
A_, B_, C_ = PROF

# ---------------- figuras ----------------
plt.rcParams.update({"font.family": "Liberation Sans", "font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.edgecolor": "#9a9a9a", "axes.labelcolor": "#333", "xtick.color": "#555", "ytick.color": "#555",
                     "axes.grid": True, "grid.color": "#e8e8e8", "grid.linewidth": 0.6, "axes.titleweight": "bold",
                     "axes.titlesize": 10.5, "axes.titlecolor": "#1b3550", "savefig.dpi": 200, "savefig.bbox": "tight"})

def legend_engine_profile(fig, marker_by_profile=False):
    h = []
    for e in ["mongo", "postgres"]:
        for p in PROF:
            if marker_by_profile:
                h.append(Line2D([], [], ls="none", marker=PMK[p], color=COL[e], mec="white", ms=7, label=f"{EN[e]} {PS[p]}"))
            else:
                h.append(Line2D([], [], color=COL[e], ls=LS[p], lw=2, marker=MK[e], ms=5, mec="white", label=f"{EN[e]} {PS[p]}"))
    fig.legend(handles=h, ncol=6, frameon=False, fontsize=8, loc="lower center", bbox_to_anchor=(0.5, -0.06))

def fig_lines(col, ylabel, fname, logy):
    fig, axs = plt.subplots(1, 3, figsize=(10.5, 3.3))
    for ax, q in zip(axs, QS):
        for e in ["mongo", "postgres"]:
            for p in PROF:
                ys = [V(e, p, q, c, col) for c in CONC]
                ax.plot(CONC, ys, color=COL[e], ls=LS[p], lw=1.9, marker=MK[e], ms=5, mec="white", mew=0.8)
        ax.set_xscale("log"); ax.set_xticks(CONC); ax.set_xticklabels(["1", "10", "50"]); ax.minorticks_off()
        if logy: ax.set_yscale("log")
        ax.set_title(QN[q]); ax.set_xlabel("Clientes")
    axs[0].set_ylabel(ylabel)
    legend_engine_profile(fig); fig.tight_layout(); fig.savefig(f"{FIG}/{fname}"); plt.close(fig)

fig_lines("p99", "P99 (s, escala logarítmica)", "f1_p99.png", True)
fig_lines("rss", "RSS máximo (MB)", "f3_rss.png", False)

# throttling vs QPS (cada registro ok/spill)
fig, axs = plt.subplots(1, 3, figsize=(10.5, 3.3))
for ax, q in zip(axs, QS):
    for e in ["mongo", "postgres"]:
        for p in PROF:
            d = M[(M.engine == e) & (M.profile == p) & (M.query_id == q) & M.valid]
            ax.scatter(d.cpu_throttled_seconds, d.throughput_qps, marker=PMK[p], color=COL[e], s=30, edgecolor="white", linewidth=0.7, alpha=0.9)
    ax.set_title(QN[q]); ax.set_xlabel("Throttling acumulado (s)")
axs[0].set_ylabel("QPS")
legend_engine_profile(fig, marker_by_profile=True); fig.tight_layout(); fig.savefig(f"{FIG}/f2_throttling.png"); plt.close(fig)

# estados por consulta y motor
fig, ax = plt.subplots(figsize=(10.5, 3.0))
labels, bottoms = [], None
groups = [(q, e) for q in QS for e in ["mongo", "postgres"]]
x = np.arange(len(groups)); bottom = np.zeros(len(groups))
for st in ["ok", "spill", "error", "oom"]:
    vals = np.array([((M.query_id == q) & (M.engine == e) & (M.status == st)).sum() for q, e in groups])
    ax.bar(x, vals, 0.6, bottom=bottom, color=ST_COL[st], label=st, edgecolor="white", linewidth=0.8)
    for xi, (b, v) in enumerate(zip(bottom, vals)):
        if v: ax.text(xi, b + v / 2, str(v), ha="center", va="center", color="white", fontsize=8, fontweight="bold")
    bottom += vals
ax.set_xticks(x); ax.set_xticklabels([f"{QN[q]}\n{EN[e]}" for q, e in groups], fontsize=8.5)
ax.set_ylabel("Registros"); ax.set_ylim(0, 30); ax.grid(axis="x", visible=False)
ax.legend(ncol=4, frameon=False, loc="upper center", bbox_to_anchor=(0.5, 1.16), fontsize=8.5)
fig.tight_layout(); fig.savefig(f"{FIG}/f4_estados.png"); plt.close(fig)

# M3: CPU por 1000 documentos
fig, axs = plt.subplots(1, 3, figsize=(10.5, 3.3))
for ax, q in zip(axs, QS):
    for e in ["mongo", "postgres"]:
        for p in PROF:
            ys = [V(e, p, q, c, "cpu_ms_per_1k_docs", M3) for c in CONC]
            ax.plot(CONC, ys, color=COL[e], ls=LS[p], lw=1.9, marker=MK[e], ms=5, mec="white", mew=0.8)
    ax.set_xscale("log"); ax.set_xticks(CONC); ax.set_xticklabels(["1", "10", "50"]); ax.minorticks_off()
    ax.set_title(QN[q]); ax.set_xlabel("Clientes")
axs[0].set_ylabel("ms de CPU por 1000 documentos")
legend_engine_profile(fig); fig.tight_layout(); fig.savefig(f"{FIG}/f5_m3_cpu.png"); plt.close(fig)

# ---------------- cifras para el texto ----------------
cnt = M.status.value_counts(); n_tot = len(M)
n_ok, n_sp, n_er, n_oom = (int(cnt.get(k, 0)) for k in ["ok", "spill", "error", "oom"])
n_empty = int(M.latency_p99_ms.isna().sum())
pg_q1 = N[(N.engine == "postgres") & (N.query_id == "Q1")].copy()
pg_q1["gb"] = pg_q1.spill_detail.map(lambda s: json.loads(s.split(" |")[0]).get("temp_bytes", 0) / 1e9)
gb_per_q = pg_q1.gb.sum() / pg_q1.completed[pg_q1.completed > 0].sum()
MU = RU.groupby(["engine", "profile", "query_id", "concurrency"]).max_mem_usage_mb.max().reset_index()
def mu(e, p, q, c): return V(e, p, q, c, "max_mem_usage_mb", MU)
dq = []  # diferencias Q2 ALT vs Q2 en QPS
for e in ["mongo", "postgres"]:
    for p in PROF:
        for c in CONC:
            dq.append((e, pct(V(e, p, "Q2_HIGHMEM", c, "qps"), V(e, p, "Q2_LOWMEM", c, "qps"))))
dmax = {e: max(abs(d) for ee, d in dq if ee == e) for e in ["mongo", "postgres"]}
spill_q2 = int(((M.query_id != "Q1") & (M.disk_spill.astype(str).str.lower() == "true")).sum())

def wt(p):
    for l in open(f"{HERE}/evidencias/06_limites_{p}.log"):
        if l.startswith("WiredTiger cache MB"): return l.split(":")[1].strip()
    return "?"

def img(path):
    with open(path, "rb") as fh: return "data:image/png;base64," + base64.b64encode(fh.read()).decode()

# ---------------- tablas ----------------
def tabla(q):
    rows = []
    for p in PROF:
        for c in CONC:
            for e in ["mongo", "postgres"]:
                rows.append(f"<tr><td>{EN[e]}</td><td>{PS[p]}</td><td>{c}</td><td class=n>{fx(V(e,p,q,c,'qps'),3)}</td>"
                            f"<td class=n>{fx(V(e,p,q,c,'p95'))}</td><td class=n>{fx(V(e,p,q,c,'p99'))}</td>"
                            f"<td class=n>{fx(V(e,p,q,c,'thr'),1)}</td><td class=n>{fx(V(e,p,q,c,'rss'),1)}</td>"
                            f"<td>{V(e,p,q,c,'estado')}</td></tr>")
    return ("<table class=t><thead><tr><th>Motor</th><th>Perfil</th><th>Clientes</th><th>QPS</th><th>P95<br>(s)</th><th>P99<br>(s)</th>"
            "<th>Throttling<br>(s)</th><th>RSS máx.<br>(MB)</th><th>Estado</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>")

def tabla_m3():
    rows = []
    for q in QS:
        for e in ["mongo", "postgres"]:
            docs = 250046 if (e == "mongo" and q != "Q1") else 500000
            rows.append(f"<tr><td>{QN[q]}</td><td>{EN[e]}</td><td class=n>{docs:,}".replace(",", " ") +
                        f"</td><td class=n>{fx(V(e,A_,q,1,'cpu_ms_per_1k_docs',M3))}</td><td class=n>{fx(V(e,C_,q,1,'cpu_ms_per_1k_docs',M3))}</td>"
                        f"<td class=n>{fx(V(e,A_,q,1,'rss_kb_per_1k_docs',M3),0)}</td><td class=n>{fx(V(e,C_,q,1,'rss_kb_per_1k_docs',M3),0)}</td></tr>")
    return ("<table class=t><thead><tr><th>Consulta</th><th>Motor</th><th>Documentos examinados<br>por ejecución</th>"
            "<th>ms CPU / 1000 docs<br>perfil A</th><th>ms CPU / 1000 docs<br>perfil C</th><th>kB RSS / 1000 docs<br>perfil A</th>"
            "<th>kB RSS / 1000 docs<br>perfil C</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>")

def tabla_mem():
    rows = []
    for q in QS:
        for e in ["mongo", "postgres"]:
            rows.append(f"<tr><td>{QN[q]}</td><td>{EN[e]}</td>" + "".join(
                f"<td class=n>{fx(max(mu(e,p,q,c) for c in CONC),0)}</td>" for p in PROF) + "</tr>")
    return ("<table class=t><thead><tr><th>Consulta</th><th>Motor</th><th>Perfil A<br>(límite 4096)</th><th>Perfil B<br>(límite 2048)</th>"
            "<th>Perfil C<br>(límite 1024)</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>")

def tabla_var():
    rows = []
    for p in PROF:
        for c in CONC:
            t = f"<tr><td>{PS[p]}</td><td>{c}</td>"
            for e in ["mongo", "postgres"]:
                lo, hi = V(e, p, "Q2_LOWMEM", c, "qps"), V(e, p, "Q2_HIGHMEM", c, "qps")
                t += f"<td class=n>{fx(lo,3)}</td><td class=n>{fx(hi,3)}</td><td class=n>{pct(hi,lo):+.1f} %</td>"
            rows.append(t + "</tr>")
    return ("<table class=t><thead><tr><th>Perfil</th><th>Clientes</th><th>MongoDB Q2<br>QPS</th><th>MongoDB Q2 ALT<br>QPS</th><th>Δ</th>"
            "<th>PostgreSQL Q2<br>QPS</th><th>PostgreSQL Q2 ALT<br>QPS</th><th>Δ</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>")

def figura(n, f, cap):
    return f"<figure><img src='{img(f'{FIG}/{f}')}'><figcaption>Figura {n}: {cap}</figcaption></figure>"

def diag(n, f, cap, w=100):
    return f"<figure><img style='width:{w}%;display:block;margin:auto' src='{img(f'{OUT}/diagramas/{f}')}'><figcaption>Diagrama {n}: {cap}</figcaption></figure>"

def evid(n, f, cap):
    return (f"<figure class=ev><img src='{img(f'{HERE}/evidencias/{f}')}'><figcaption>Evidencia {n}: {cap} "
            f"(<code>evidencias/{f}</code>).</figcaption></figure>")

# ---------------- índice ----------------
TOC = [("intro", 1, "Introducción"), ("specs", 1, "Especificaciones del entorno y perfiles de recursos"),
       ("metodo", 1, "Método de análisis y comparación con el baseline"),
       ("m-consultas", 2, "Consultas y estructura de la matriz"), ("m-lectura", 2, "Lectura de las métricas y tratamiento de valores vacíos"),
       ("m-baseline", 2, "Verificación del baseline e incidencias"),
       ("res", 1, "Resultados consolidados"), ("r-q1", 2, "Q1 Desanidar filtrar y agrupar"),
       ("r-q2", 2, "Q2 Ordenamiento con tratamiento base"), ("r-q2alt", 2, "Q2 ALT Ordenamiento con tratamiento alternativo"),
       ("graf", 1, "Análisis gráfico"), ("g-p99", 2, "P99 frente a concurrencia"), ("g-thr", 2, "Throttling frente a throughput"),
       ("g-rss", 2, "RSS máximo frente a concurrencia"), ("g-est", 2, "Estados por consulta y motor"),
       ("planes", 1, "Planes de ejecución e interpretación de las consultas"),
       ("interp", 1, "Interpretación de memoria disco y throttling"),
       ("i-m1", 2, "M1 Cambios en P95 y P99 al limitar CPU y memoria"), ("i-m2", 2, "M2 Buffers antes de spill u OOM"),
       ("i-io", 2, "Throttling de CPU frente a espera de disco"),
       ("i-m3", 2, "M3 Huella de CPU y memoria por mil documentos"),
       ("recom", 1, "Recomendaciones técnicas para despliegues documentales en la nube"),
       ("refs", 1, "Referencias"), ("anexos", 1, "Anexos")]
TITLE = {k: t for k, _, t in TOC}
def H(k, lvl=None):
    l = [x for x in TOC if x[0] == k][0][1]
    return f"<h{l+1} id={k}>{TITLE[k]}</h{l+1}>"
def toc_html(pages):
    out = []
    for k, l, t in TOC:
        cls = "l1" if l == 1 else "l2"
        out.append(f"<div class='toc {cls}'><span class=tt>{t}</span><span class=dots></span><span class=pg>{pages.get(k,'')}</span></div>")
    return "".join(out)

# ---------------- CSS ----------------
CSS = """
@page { size: A4; margin: 24mm 22mm 22mm 22mm; }
body { font-family: 'Liberation Sans', Arial, Helvetica, sans-serif; font-size: 10.6pt; color: #111; line-height: 1.55; margin: 0; }
p { text-align: justify; margin: 0 0 9px; hyphens: auto; }
h2 { font-size: 15pt; margin: 22px 0 12px; page-break-after: avoid; }
h3 { font-size: 12pt; margin: 18px 0 9px; page-break-after: avoid; }
.pb { page-break-before: always; }
h1.toc-h { font-size: 15pt; margin: 0 0 22px; }
.toc { display: flex; align-items: baseline; margin: 0 0 9px; }
.toc.l1 { font-weight: bold; margin-top: 16px; } .toc.l2 { padding-left: 22px; font-size: 10.2pt; }
.toc .dots { flex: 1; margin: 0 6px; } .toc.l2 .dots { border-bottom: 1.5px dotted #555; }
table.t { border-collapse: collapse; margin: 8px auto 14px; font-size: 8.4pt; page-break-inside: avoid; }
table.t th { text-align: left; font-weight: bold; padding: 2px 9px 5px 4px; vertical-align: bottom; }
table.t td { padding: 1.5px 9px 1.5px 4px; } td.n { font-variant-numeric: tabular-nums; } table.io td, table.io th { white-space: nowrap; }
table.kv { border-collapse: collapse; font-size: 9.2pt; margin: 8px 0 14px; width: 100%; }
table.kv td { padding: 3px 6px; vertical-align: top; border-bottom: 1px solid #e6e6e6; } table.kv td:first-child { font-weight: bold; width: 27%; }
figure { margin: 10px 0 14px; page-break-inside: avoid; } figure img { width: 100%; }
figcaption { font-size: 9pt; line-height: 1.35; margin-top: 6px; text-align: justify; }
figure.ev img { border: 1px solid #ccc; } figure.ev figcaption { text-align: left; }
pre { font-family: 'Liberation Mono', monospace; font-size: 7.6pt; background: #f5f6f8; border: 1px solid #e1e4e8; padding: 7px 9px;
      white-space: pre-wrap; page-break-inside: avoid; line-height: 1.35; }
code { font-family: 'Liberation Mono', monospace; font-size: 8.8pt; }
ul, ol { margin: 0 0 9px; padding-left: 22px; } li { margin: 0 0 5px; text-align: justify; }
.ref p { padding-left: 22px; text-indent: -22px; text-align: left; }
.note { font-size: 9pt; color: #333; }
"""

COVER_CSS = """
@page { size: A4; margin: 0; }
body { margin: 0; font-family: 'Liberation Sans', Arial, sans-serif; }
.page { width: 210mm; height: 297mm; position: relative; overflow: hidden; }
.band { background: #14304d; height: 99mm; position: relative; overflow: hidden; color: #fff; text-align: center; border-bottom: 2mm solid #1e9a9a; }
.c1 { position: absolute; right: -18mm; top: -22mm; width: 58mm; height: 58mm; border-radius: 50%; background: #1d5a66; }
.c2 { position: absolute; right: -22mm; top: 52mm; width: 60mm; height: 60mm; border-radius: 50%; background: #2a4a68; }
.c3 { position: absolute; right: -6mm; top: 69mm; width: 42mm; height: 42mm; border-radius: 50%; border: 0.5mm solid #c9d3de; }
.c4 { position: absolute; right: 23mm; top: 77mm; width: 14mm; height: 14mm; border-radius: 50%; background: #e3a23b; }
.u { padding-top: 15mm; font-size: 15pt; letter-spacing: .3px; } .car { font-size: 10pt; margin-top: 1mm; }
.rule { width: 46mm; height: 0.6mm; background: #e3a23b; margin: 5mm auto 7mm; }
.u, .car, .rule, .title, .sub, .kind { position: relative; z-index: 2; }
.title { font-size: 21pt; font-weight: bold; margin: 0 10mm; white-space: nowrap; } .sub { font-size: 12.5pt; margin: 12mm 20mm 0; }
.kind { font-size: 10.5pt; margin-top: 10mm; letter-spacing: .4px; }
.course { text-align: center; color: #14304d; font-size: 16.5pt; font-weight: bold; margin-top: 44mm; }
.box { width: 124mm; margin: 9mm auto 0; border: 0.4mm solid #9fcfd0; background: #eff5f7; border-radius: 4mm; text-align: center; padding: 6mm 0 5mm; }
.box .lbl { color: #1e8c8c; font-size: 10pt; letter-spacing: .4px; } .box .nm { font-size: 14.5pt; font-weight: bold; margin-top: 5mm; }
.box .mt { font-size: 11pt; margin-top: 1mm; }
.foot { position: absolute; bottom: 28mm; width: 100%; text-align: center; color: #14304d; font-size: 10pt; }
"""
cover = f"""<!DOCTYPE html><html lang=es><head><meta charset=utf-8><style>{COVER_CSS}</style></head><body><div class=page>
<div class=band><div class=c1></div><div class=c2></div><div class=c3></div><div class=c4></div>
<div class=u>UNIVERSIDAD POLITÉCNICA DE CHIAPAS</div><div class=car>Ingeniería en Tecnologías de la Información e Innovación Digital</div>
<div class=rule></div><div class=title>Comparación de MongoDB y PostgreSQL JSONB</div>
<div class=sub>Agregaciones sobre órdenes JSON anidadas bajo límites de CPU y memoria</div>
<div class=kind>REPORTE TÉCNICO EXPERIMENTAL</div></div>
<div class=course>Bases de Datos en la Nube</div>
<div class=box><div class=lbl>DATOS DEL ALUMNO</div><div class=nm>{ALUMNO}</div><div class=mt>Matrícula: {MATRICULA}</div></div>
<div class=foot>Suchiapa, Chiapas, México &nbsp;&nbsp;•&nbsp;&nbsp; {FECHA}</div></div></body></html>"""

# ---------------- cuerpo ----------------
def body(pages):
    q1r = {p: V("mongo", p, "Q1", 10, "qps") / V("postgres", p, "Q1", 10, "qps") for p in PROF}
    return f"""<!DOCTYPE html><html lang=es><head><meta charset=utf-8><style>{CSS}</style></head><body>
<h1 class=toc-h>Índice</h1>{toc_html(pages)}

<div class=pb></div>{H('intro')}
<p>Una plataforma de comercio electrónico guarda cada orden como un documento JSON con tres niveles de anidamiento: el cliente y su ubicación, la lista de artículos comprados y el resumen del pago. Sobre este tipo de documentos hay dos operaciones habituales. La primera desanida el arreglo de artículos, filtra y agrupa para obtener ingresos por país y categoría. La segunda selecciona las órdenes completadas en un periodo y devuelve las mil de mayor importe. Aunque ambas leen el mismo dominio, su costo de CPU, memoria y disco es distinto.</p>
<p>El propósito de este reporte es medir cómo cambian la latencia, el throughput, el throttling de CPU, la memoria residente y el volcado a disco de MongoDB 9.0.8 y PostgreSQL 19.0 (JSONB) cuando se ejecutan en contenedores Docker con límites estrictos de CPU y memoria aplicados por cgroups. La comparación distingue los perfiles de recursos A, B y C, las concurrencias de 1, 10 y 50 clientes y tres cargas: Q1 (desanidar, filtrar y agrupar), Q2 (Top-1000 con tratamiento de memoria base) y Q2 ALT (Top-1000 con tratamiento de memoria ampliado).</p>
<p>El experimento se ejecutó completo siguiendo el playbook del curso: {n_tot} corridas con calentamiento de 60 s, medición de 300 s y enfriamiento de 60 s. Además del CSV de métricas se conservaron los planes de ejecución, los contadores del cgroup, muestras de E/S del host y los registros de los motores. Por ello, el análisis no solo describe las cifras, sino que también puede atribuir parte de las diferencias a un mecanismo concreto (plan, caché o disco). El documento sigue los apartados del playbook y responde las preguntas M1, M2 y M3.</p>

{H('specs')}
<p>Los tres perfiles del playbook se aplicaron a ambos contenedores con <code>cpus</code>, <code>mem_limit</code> y <code>memswap_limit</code> en <code>docker-compose.yml</code>. Los límites efectivos se verificaron al inicio de cada perfil leyendo <code>docker inspect</code> y los archivos del cgroup. MongoDB ajusta automáticamente su caché WiredTiger al límite del contenedor; la última columna muestra el valor que reportó el servidor.</p>
<table class=t><thead><tr><th>Perfil</th><th>CPU</th><th>RAM</th><th>Swap</th><th>Clasificación</th><th>Caché WiredTiger</th></tr></thead><tbody>
<tr><td>A</td><td>4</td><td>4096 MB</td><td>0</td><td>Baseline</td><td>{wt(A_)} MB</td></tr>
<tr><td>B</td><td>2</td><td>2048 MB</td><td>0</td><td>Contención media</td><td>{wt(B_)} MB</td></tr>
<tr><td>C</td><td>1</td><td>1024 MB</td><td>0</td><td>Contención severa</td><td>{wt(C_)} MB</td></tr></tbody></table>
<table class=kv>
<tr><td>Host</td><td>Máquina virtual en la nube: 4 vCPU Intel Xeon a 2.30 GHz (1 hilo por núcleo), 16 GB de RAM, sin swap, disco virtual.</td></tr>
<tr><td>Sistema y Docker</td><td>Linux 6.18.44; Docker Engine 29.9.3 con compose v5.7.1; almacenamiento overlayfs; cgroups v1 con driver cgroupfs.</td></tr>
<tr><td>Motores</td><td>MongoDB 9.0.8 (WiredTiger, sin sharding) y PostgreSQL 19.0 (Debian 19.0-2.pgdg13+1), ambos con imagen oficial.</td></tr>
<tr><td>Configuración PostgreSQL</td><td>shared_buffers 128 MB, work_mem 4 MB por defecto, max_connections 200, log_temp_files 0 y paralelismo por defecto (2 workers por consulta).</td></tr>
<tr><td>Dataset</td><td>500 000 órdenes sintéticas (semilla 42) con 1 a 6 artículos por orden (≈3 en promedio). Ocupa 509 MB en MongoDB y 766 MB (tabla e índices) en PostgreSQL.</td></tr>
<tr><td>Índices</td><td>MongoDB: <code>timestamp_1</code> y <code>order_id_1</code>. PostgreSQL: llave primaria y B-Tree sobre <code>(data-&gt;&gt;'timestamp')</code>.</td></tr>
<tr><td>Generador de carga</td><td><code>benchmark_runner.py</code> (Python 3.13, pymongo y psycopg2) fuera de los contenedores medidos: un hilo y una conexión por cliente, en lazo cerrado.</td></tr></table>
{diag(1,'d1_arquitectura.png','arquitectura del experimento. Ambos contenedores comparten el host, pero en cada corrida solo uno recibe carga. Los límites los aplica el cgroup de cada contenedor y el generador de carga, fuera de ellos, lee sus contadores cada segundo.')}
<p>El diagrama muestra una decisión de diseño importante: el generador de carga corre fuera de los contenedores medidos. Así, la CPU que consume para lanzar consultas y calcular latencias no se descuenta de la cuota de MongoDB ni de PostgreSQL, y los contadores de throttling y memoria corresponden solo al motor.</p>
<p>Hay cuatro desviaciones respecto al entorno ideal del playbook, y ninguna cambia los límites aplicados:</p>
<ul>
<li><b>cgroups v1.</b> El kernel del entorno no ofrece cgroups v2. La cuota CFS y el límite de memoria funcionan igual.</li>
<li><b>Sin cAdvisor ni Prometheus.</b> En su lugar se leyeron cada segundo los mismos contadores del cgroup que esas herramientas exponen.</li>
<li><b>Host compartido.</b> El host tiene 4 vCPU que comparte con el generador de carga, de modo que el perfil A no está completamente libre de contención.</li>
<li><b>Swappiness.</b> Docker Compose descarta el valor <code>mem_swappiness: 0</code>, así que se escribió directamente en el cgroup. No tiene efecto práctico porque el host no tiene swap.</li>
</ul>
<p>Como en cualquier diseño de perfiles, CPU y memoria cambian juntas entre A, B y C. Los planes y los contadores de E/S son los que permiten separar qué parte de la degradación corresponde a cada recurso.</p>

<div class=pb></div>{H('metodo')}
{H('m-consultas')}
<p>Las consultas se tomaron literalmente del playbook (carpeta <code>queries/</code>) y son idénticas para ambos motores.</p>
<ul>
<li><b>Q1</b> desanida <code>items</code>, conserva los artículos con <code>price</code> mayor que 50 y agrupa por país del cliente y categoría. Calcula el conteo y la suma de <code>qty × price</code>, y produce 80 grupos. Usa la configuración por defecto de cada motor.</li>
<li><b>Q2</b> selecciona órdenes con <code>payment.status = "completed"</code> y <code>timestamp</code> desde el 1 de enero de 2026, ordena por <code>payment.final_total</code> de forma descendente y limita la salida a 1000 documentos. El tratamiento base utiliza <code>allowDiskUse=false</code> en MongoDB y <code>work_mem=4MB</code> en PostgreSQL.</li>
<li><b>Q2 ALT</b> repite Q2 con <code>allowDiskUse=true</code> y <code>work_mem=64MB</code>. En el CSV aparecen como <code>Q2_LOWMEM</code> y <code>Q2_HIGHMEM</code>.</li>
</ul>
<p>El archivo contiene {n_tot} registros: dos motores, tres perfiles, tres consultas o variantes, tres concurrencias y tres repeticiones. Al agrupar por motor, perfil, consulta y concurrencia se obtienen 54 combinaciones con tres registros cada una. Las repeticiones se intercalaron en el tiempo: primero la repetición 1 de todas las combinaciones de un perfil, después la 2 y después la 3.</p>
<p>Cada corrida siguió el mismo ciclo: vaciado de la caché del sistema de archivos (<code>drop_caches</code>), 60 s de calentamiento, 300 s de medición, cancelación de las consultas pendientes y 60 s de enfriamiento. La carga es de lazo cerrado: cada cliente lanza la siguiente consulta en cuanto termina la anterior.</p>
{diag(2,'d2_ciclo.png','ciclo de vida de una corrida. Las franjas marcan el calentamiento de 60 s, que no se registra, y la ventana de medición de 300 s; al final se toman las diferencias de los contadores del cgroup y del motor.', 88)}
<p>Vaciar la caché antes de cada corrida hace que todas empiecen en las mismas condiciones, y el calentamiento deja que cada motor cargue sus propias cachés antes de medir. Solo cuentan las consultas que terminan dentro de los 300 s; las que siguen en curso se cancelan para que no interfieran con la corrida siguiente.</p>

{H('m-lectura')}
<p>El throughput se expresa en consultas completadas por segundo dentro de la ventana de 300 s. P50, P95 y P99 se calculan sobre todas las latencias de las consultas que terminaron en la ventana, y las tablas los muestran en segundos. Como una consulta iniciada durante el calentamiento se mide completa, una latencia puede superar los 300 s (hasta 360 s).</p>
<p>Cada tabla muestra la mediana de las repeticiones con estado ok o spill. Un registro spill conserva valor analítico porque la consulta terminó, aunque usando disco temporal. Un registro error indica que ninguna consulta terminó dentro de la ventana, porque la cola de latencia superó los 300 s; no hubo errores de conexión ni de ejecución. Los registros error y oom se cuentan en la columna Estado y se comentan por separado. Si una combinación no tiene registros admitidos, aparece como s/d. Hay {n_empty} registros sin percentiles, que se conservan como datos ausentes en lugar de convertirse en cero.</p>
<p>Las tres métricas de recursos salen de contadores distintos:</p>
<ul>
<li><b>cpu_throttled_seconds</b> es el incremento de <code>throttled_time</code> del cgroup del contenedor durante la ventana. En cgroups v1 este contador se acumula por cada núcleo frenado, por lo que puede superar los 300 s de la ventana. No equivale a la CPU consumida; esa se tomó de <code>cpuacct.usage</code> y se usa en M3.</li>
<li><b>max_rss_mb</b> es el pico de <code>memory.stat:rss</code>, muestreado cada segundo. El uso total del cgroup (<code>memory.usage_in_bytes</code>, que incluye la caché de páginas) se registró aparte.</li>
<li><b>disk_spill</b> se obtiene de los contadores de cada motor. En MongoDB se usan <code>metrics.query.sort.spillToDisk</code> y <code>metrics.query.group.spills</code>. En PostgreSQL se usan <code>temp_files</code> de <code>pg_stat_database</code> y un muestreo de <code>pg_ls_tmpdir()</code>.</li>
</ul>

{H('m-baseline')}
<p>Antes de medir, y al inicio de cada perfil, se comprobó que ambos motores devuelven el mismo resultado. Q1 produce los mismos 80 grupos con conteos idénticos. Q2 devuelve el mismo conjunto de 1000 órdenes con la misma secuencia de importes; el orden solo difiere entre empates, que ninguna de las dos consultas desempata. La comparación, por tanto, mide el costo de producir un resultado equivalente.</p>
<p>Durante la campaña hubo tres incidencias:</p>
<ul>
<li><b>Reinicio del host.</b> El host se reinició una vez durante la repetición 3 del perfil A. La corrida en curso se repitió completa, y el protocolo es reanudable.</li>
<li><b>Orden de Q2 ALT en el perfil C.</b> Quince corridas de Q2 ALT del perfil C se ejecutaron al final del perfil, tras recrear los contenedores con los mismos límites, en lugar de intercaladas.</li>
<li><b>Dos registros corregidos</b> ({len(CORR)} filas en <code>results/correcciones.csv</code>; el original está en <code>measurements.original_pre_correccion.csv</code>). Ambos son de PostgreSQL Q1 con 50 clientes, donde no terminó ninguna consulta:
<ul>
<li>En el perfil C, <code>disk_spill</code> pasó a true. El registro del servidor muestra 33.8 GB de archivos temporales.</li>
<li>En el perfil B, repetición 2, el estado pasó de ok a error, aplicando la misma regla que al resto. Su <code>disk_spill</code> se dejó como se registró (false), aunque probablemente es un falso negativo: las otras dos repeticiones de esa combinación escribieron 42.3 y 39.2 GB.</li>
</ul></li>
</ul>

<div class=pb></div>{H('res')}
<p>La distribución de estados es de {n_ok} ok, {n_sp} spill, {n_er} error y {n_oom} oom. Los registros ok y spill representan {n_ok+n_sp} de {n_tot} filas ({(n_ok+n_sp)/n_tot*100:.2f} %). Los {n_er} errores pertenecen a PostgreSQL Q1 con 50 clientes ({n_er-1} en el perfil C y 1 en el B) y no hubo ningún OOM. Todos los spill corresponden a PostgreSQL Q1; ni MongoDB ni Q2 registraron volcado a disco.</p>
{H('r-q1')}
{tabla('Q1')}
<p>Con un cliente, MongoDB presenta QPS medianos de {fx(V('mongo',A_,'Q1',1,'qps'),3)}, {fx(V('mongo',B_,'Q1',1,'qps'),3)} y {fx(V('mongo',C_,'Q1',1,'qps'),3)} en los perfiles A, B y C. PostgreSQL registra {fx(V('postgres',A_,'Q1',1,'qps'),3)}, {fx(V('postgres',B_,'Q1',1,'qps'),3)} y {fx(V('postgres',C_,'Q1',1,'qps'),3)}. MongoDB es más rápido en todas las combinaciones de Q1.</p>
<p>La diferencia crece con la concurrencia. Con diez clientes MongoDB entrega {q1r[A_]:.1f}, {q1r[B_]:.1f} y {q1r[C_]:.1f} veces el throughput de PostgreSQL en A, B y C. MongoDB escala con la cuota de CPU: pasa de {fx(V('mongo',A_,'Q1',10,'qps'),3)} QPS en A a {fx(V('mongo',B_,'Q1',10,'qps'),3)} en B y {fx(V('mongo',C_,'Q1',10,'qps'),3)} en C. PostgreSQL, en cambio, no gana throughput al pasar de 1 a 10 clientes en ningún perfil, porque su límite es el disco y no la CPU (apartado de throttling frente a espera de disco).</p>
<p>Con cincuenta clientes, MongoDB conserva valores en los tres perfiles, con P99 de {fx(V('mongo',A_,'Q1',50,'p99'),1)}, {fx(V('mongo',B_,'Q1',50,'p99'),1)} y {fx(V('mongo',C_,'Q1',50,'p99'),1)} s. PostgreSQL llega a colas de {fx(V('postgres',A_,'Q1',50,'p99'),1)} s en A y {fx(V('postgres',B_,'Q1',50,'p99'),1)} s en B; en B una de las tres repeticiones y en C las tres no completaron ninguna consulta dentro de la ventana. Todas las corridas de PostgreSQL Q1 con consultas completadas escribieron archivos temporales: en promedio, ≈{gb_per_q:.2f} GB por consulta.</p>

<div class=pb></div>{H('r-q2')}
{tabla('Q2_LOWMEM')}
<p>Con un cliente PostgreSQL es más rápido en los tres perfiles: {fx(V('postgres',A_,'Q2_LOWMEM',1,'qps'),3)} frente a {fx(V('mongo',A_,'Q2_LOWMEM',1,'qps'),3)} QPS en A ({V('postgres',A_,'Q2_LOWMEM',1,'qps')/V('mongo',A_,'Q2_LOWMEM',1,'qps'):.1f} veces), {V('postgres',B_,'Q2_LOWMEM',1,'qps')/V('mongo',B_,'Q2_LOWMEM',1,'qps'):.1f} veces en B y {V('postgres',C_,'Q2_LOWMEM',1,'qps')/V('mongo',C_,'Q2_LOWMEM',1,'qps'):.1f} veces en C. Sus P99 son {fx(V('postgres',A_,'Q2_LOWMEM',1,'p99'))} s y {fx(V('mongo',A_,'Q2_LOWMEM',1,'p99'))} s en A.</p>
<p>En el perfil A con diez y cincuenta clientes la relación se invierte. MongoDB alcanza {fx(V('mongo',A_,'Q2_LOWMEM',10,'qps'),3)} y {fx(V('mongo',A_,'Q2_LOWMEM',50,'qps'),3)} QPS, mientras PostgreSQL alcanza {fx(V('postgres',A_,'Q2_LOWMEM',10,'qps'),3)} y {fx(V('postgres',A_,'Q2_LOWMEM',50,'qps'),3)}. Con cuatro CPU y una caché de {wt(A_)} MB, el acceso por índice de MongoDB aprovecha mejor la concurrencia.</p>
<p>En B y C, PostgreSQL mantiene la ventaja en todas las concurrencias. En C con cincuenta clientes registra {fx(V('postgres',C_,'Q2_LOWMEM',50,'qps'),3)} QPS y P99 de {fx(V('postgres',C_,'Q2_LOWMEM',50,'p99'),1)} s; MongoDB registra {fx(V('mongo',C_,'Q2_LOWMEM',50,'qps'),3)} QPS y P99 de {fx(V('mongo',C_,'Q2_LOWMEM',50,'p99'),1)} s. En las combinaciones saturadas, pasar de diez a cincuenta clientes no aumenta el throughput: solo alarga la cola, como corresponde a un sistema de lazo cerrado.</p>

<div class=pb></div>{H('r-q2alt')}
{tabla('Q2_HIGHMEM')}
<p>Q2 ALT reproduce casi exactamente a Q2. La diferencia de throughput entre ambos tratamientos no supera el {dmax['mongo']:.1f} % en MongoDB ni el {dmax['postgres']:.1f} % en PostgreSQL en ninguna combinación (tabla de M2), y su signo cambia entre perfiles y concurrencias. Esa variación tiene la misma magnitud que la dispersión entre repeticiones.</p>
<p>La razón está en los planes. Ninguna de las {54*2} corridas de Q2 y Q2 ALT escribió a disco ({spill_q2} registros con <code>disk_spill=true</code>), porque ambos motores resuelven el Top-1000 con un ordenamiento acotado que ocupa menos de 1.5 MB. Ampliar <code>work_mem</code> o habilitar <code>allowDiskUse</code> no tiene efecto cuando el operador nunca se acerca al límite. Q2 ALT funciona así como una réplica de Q2 y confirma la estabilidad de las mediciones.</p>

<div class=pb></div>{H('graf')}
{H('g-p99')}
{figura(1,'f1_p99.png','P99 mediano por consulta y concurrencia. La escala vertical es logarítmica. Los círculos corresponden a MongoDB (azul) y los cuadrados a PostgreSQL (naranja); el trazo distingue los perfiles A (continuo), B (discontinuo) y C (punteado). Los huecos representan combinaciones sin registros admitidos.')}
<p>En Q1, las curvas de PostgreSQL quedan por encima de las de MongoDB en todos los perfiles. Además, su pendiente entre uno y diez clientes es mayor: en A, el P99 de PostgreSQL pasa de {fx(V('postgres',A_,'Q1',1,'p99'))} a {fx(V('postgres',A_,'Q1',10,'p99'))} s, y el de MongoDB de {fx(V('mongo',A_,'Q1',1,'p99'))} a {fx(V('mongo',A_,'Q1',10,'p99'))} s. La curva de PostgreSQL en C se interrumpe en cincuenta clientes porque ninguna consulta terminó dentro de la ventana.</p>
<p>En Q2 y Q2 ALT, las curvas de MongoDB se separan mucho más entre perfiles que las de PostgreSQL. Con un cliente, el P99 de MongoDB pasa de {fx(V('mongo',A_,'Q2_LOWMEM',1,'p99'))} s en A a {fx(V('mongo',C_,'Q2_LOWMEM',1,'p99'))} s en C ({V('mongo',C_,'Q2_LOWMEM',1,'p99')/V('mongo',A_,'Q2_LOWMEM',1,'p99'):.1f} veces), aunque la CPU solo se redujo cuatro veces. El de PostgreSQL pasa de {fx(V('postgres',A_,'Q2_LOWMEM',1,'p99'))} a {fx(V('postgres',C_,'Q2_LOWMEM',1,'p99'))} s ({V('postgres',C_,'Q2_LOWMEM',1,'p99')/V('postgres',A_,'Q2_LOWMEM',1,'p99'):.1f} veces).</p>

<div class=pb></div>{H('g-thr')}
{figura(2,'f2_throttling.png','Relación entre throttling acumulado y QPS en registros ok o spill. La forma representa el perfil (círculo A, cuadrado B, triángulo C) y el color distingue el motor. Cada punto utiliza los dos valores del mismo renglón.')}
<p>En MongoDB los puntos forman tres grupos definidos por el perfil. En A el throttling es prácticamente nulo; en B se ubica alrededor de 580 s y en C alrededor de 885 s por ventana de 300 s, en cuanto hay más de un cliente. Esto indica que MongoDB consume toda la CPU que se le asigna y que su throughput lo fija la cuota.</p>
<p>PostgreSQL Q1 muestra el patrón opuesto: en A no registra throttling y aun así tiene menor QPS que MongoDB, porque sus procesos esperan al disco. En Q2, PostgreSQL acumula throttling incluso con un cliente (≈{fx(V('postgres',B_,'Q2_LOWMEM',1,'thr'),0)} s en B y ≈{fx(V('postgres',C_,'Q2_LOWMEM',1,'thr'),0)} s en C), porque cada consulta lanza tres procesos paralelos (el líder y dos workers) sobre una cuota de dos o una CPU. El contador puede superar los 300 s de la ventana, ya que cgroups v1 suma el tiempo frenado de cada núcleo; no debe leerse como segundos de reloj ni como CPU consumida.</p>

<div class=pb></div>{H('g-rss')}
{figura(3,'f3_rss.png','Mediana del RSS máximo por consulta, motor, perfil y concurrencia. La curva resume picos por registro (muestreo de 1 s); no representa la evolución temporal dentro de una ventana.')}
<p>El RSS de MongoDB es alto y casi independiente de la concurrencia, porque está dominado por la caché WiredTiger. Ronda los 680–860 MB en A y B y los 400–590 MB en C, de modo que baja con el límite del contenedor.</p>
<p>El RSS privado de PostgreSQL es bajo y crece con el número de conexiones: en Q2 pasa de ≈{fx(V('postgres',A_,'Q2_LOWMEM',1,'rss'),0)} MB con un cliente a ≈{fx(V('postgres',A_,'Q2_LOWMEM',50,'rss'),0)} MB con cincuenta, y en Q1 de ≈{fx(V('postgres',A_,'Q1',1,'rss'),0)} a ≈{fx(V('postgres',A_,'Q1',50,'rss'),0)} MB. Este valor excluye shared_buffers, que es memoria compartida, y la caché de páginas del kernel.</p>
<p>El uso total del cgroup cuenta una historia distinta (tabla de M2). Durante Q1, PostgreSQL llega al límite del contenedor en los tres perfiles, porque los archivos temporales pasan por la caché de páginas y esta se carga al cgroup. Esa memoria es recuperable: el kernel la reclama sin terminar procesos, y por eso no hubo OOM.</p>

<div class=pb></div>{H('g-est')}
{figura(4,'f4_estados.png','Conteo de estados en cada grupo de consulta y motor. Cada barra reúne 27 registros. Los estados adversos se mantienen visibles aunque no contribuyan a las medianas de rendimiento.')}
<p>La figura separa un resultado favorable de una combinación estable. MongoDB terminó con estado ok los 81 registros de las tres cargas. PostgreSQL reúne todos los spill y todos los errores en Q1, mientras en Q2 y Q2 ALT tiene estado ok en sus 54 registros. Ningún motor registró OOM. Bajo estos límites, el riesgo dominante no es que el proceso muera por memoria, sino que la cola de latencia supere el tiempo útil de la consulta.</p>

<div class=pb></div>{H('planes')}
<p>Los planes se capturaron en los tres perfiles con <code>explain("executionStats")</code> en MongoDB y <code>EXPLAIN (ANALYZE, BUFFERS)</code> en PostgreSQL, para ambos tratamientos de memoria (<code>evidencias/planes/</code>). El diagrama siguiente resume el plan de Q1 en PostgreSQL (perfil C, work_mem de 64 MB; ejecución aislada de 7.0 s). Se lee de izquierda a derecha, en el orden en que fluyen las filas.</p>
{diag(3,'d3_plan_q1_pg.png','plan de ejecución de Q1 en PostgreSQL. En rojo, el operador que escribe a disco; en naranja, la estimación de cardinalidad que lleva al planificador a elegir ese orden de operaciones.')}
<p><b>Q1 en PostgreSQL.</b> El planificador no conoce la cardinalidad de <code>jsonb_array_elements</code> y supone 33 elementos por orden (16.5 millones de filas en total, frente a ≈1.5 millones reales). Con esa estimación prefiere ordenar antes de desanidar, así que ordena las 500 000 filas por país arrastrando el documento JSONB completo (≈1.3 kB por fila). Eso son ≈660 MB por consulta, que no caben ni en 4 MB ni en 64 MB de work_mem, y el resultado es un <code>external merge</code> en disco en los tres perfiles. Esto explica que todas las corridas de Q1 hagan spill y que ampliar work_mem no lo evite.</p>
<p><b>Q1 en MongoDB.</b> El plan es <code>COLLSCAN → $unwind → $match → $group</code>: proyecta solo <code>customer.geo.country</code> e <code>items</code> y agrupa en memoria las 80 claves resultantes. No necesita disco (<code>usedDisk: false</code> y contadores de spill en cero en las 27 corridas), de modo que su costo es casi solo CPU.</p>
<p><b>Q2 en PostgreSQL.</b> El plan es <code>Parallel Seq Scan → Sort (top-N heapsort, ≈275 kB) → Gather Merge → Limit</code>. El top-N heapsort conserva solo mil filas, así que 4 MB de work_mem sobran. El índice sobre el timestamp no se usa porque la consulta convierte el campo a <code>timestamptz</code>, una expresión distinta de la indexada.</p>
<p><b>Q2 en MongoDB.</b> El plan es <code>IXSCAN(timestamp_1) → FETCH → SORT(limit 1000) → PROJECTION</code>. Examina 250 046 claves y documentos, conserva 175 011 tras el filtro de estado y ordena 1.2 MB con un límite de 100 MB; nunca necesita disco. El costo dominante es el FETCH aleatorio de 250 046 documentos. Con caché de {wt(B_)} MB o {wt(C_)} MB, la mayoría no está en memoria y hay que leer y descomprimir páginas: en C la ejecución aislada tarda ≈6.5 s, frente a ≈1.1 s de PostgreSQL.</p>

{H('interp')}
{H('i-m1')}
<p>En MongoDB Q1, P95 y P99 crecen casi en proporción inversa a la cuota de CPU. Con diez clientes, el P99 pasa de {fx(V('mongo',A_,'Q1',10,'p99'))} s en A a {fx(V('mongo',B_,'Q1',10,'p99'))} s en B y {fx(V('mongo',C_,'Q1',10,'p99'))} s en C, mientras el throughput cae de {fx(V('mongo',A_,'Q1',10,'qps'),3)} a {fx(V('mongo',C_,'Q1',10,'qps'),3)} QPS. La degradación se explica por CPU: la memoria no interviene porque el agrupamiento cabe en RAM.</p>
<p>PostgreSQL Q1 ya está degradado en el perfil A por el ordenamiento externo, con P99 de {fx(V('postgres',A_,'Q1',10,'p99'))} s con diez clientes. Empeora poco con la CPU ({fx(V('postgres',C_,'Q1',10,'p99'))} s en C) y mucho con la concurrencia, porque cincuenta consultas compiten por el mismo disco.</p>
<p>En Q2 el efecto dominante es el límite de memoria. El P99 de MongoDB con un cliente se multiplica por {V('mongo',C_,'Q2_LOWMEM',1,'p99')/V('mongo',A_,'Q2_LOWMEM',1,'p99'):.1f} de A a C, más que la reducción de CPU (4 veces), porque la caché WiredTiger baja de {wt(A_)} a {wt(C_)} MB. Su CPU por documento también se multiplica (tabla de M3). El P99 de PostgreSQL crece {V('postgres',C_,'Q2_LOWMEM',1,'p99')/V('postgres',A_,'Q2_LOWMEM',1,'p99'):.1f} veces, en línea con la CPU disponible.</p>
<p>Por encima del punto de saturación, en todos los casos el throughput se estanca y el P99 crece casi linealmente con el número de clientes, como predice la ley de Little para un sistema de lazo cerrado.</p>

{H('i-m2')}
<p>En agrupamiento (Q1), MongoDB usa mejor sus buffers: agrupa ≈1.5 millones de artículos desanidados en memoria, sin spill, incluso con 1 GB. PostgreSQL vuelca a disco en todas sus corridas con consultas completadas. La causa no es la falta de memoria del contenedor, sino un plan que ordena documentos completos debido a una mala estimación de cardinalidad.</p>
<p>En Top-K (Q2), ambos motores usan algoritmos de memoria acotada y ninguno hace spill, por lo que las variantes de memoria no cambian el resultado:</p>
{tabla_var()}
<p>El punto débil de MongoDB bajo límite de memoria es la caché WiredTiger. Por defecto ocupa el 50 % de (RAM − 1 GB), con un mínimo de 256 MB, y en este experimento se ajustó sola al límite del cgroup. PostgreSQL depende de shared_buffers y de la caché de páginas del kernel, que en una lectura secuencial como la de Q2 se degrada menos.</p>
<p>No hubo OOM en {n_tot} corridas. La tabla siguiente muestra el uso máximo de memoria del cgroup (MB), que incluye caché de páginas y shared_buffers:</p>
{tabla_mem()}
<p>PostgreSQL alcanza el límite del contenedor en Q1 en los tres perfiles, y en C también en Q2, por la caché de páginas de los archivos temporales y de la tabla. MongoDB se mantiene por debajo, porque su caché está acotada desde el arranque.</p>

{H('i-io')}
<p>Durante Q1 con diez clientes se registró <code>vmstat</code> del host a mitad de la ventana de medición (promedios de 30 s):</p>
<table class='t io'><thead><tr><th>Perfil y motor</th><th>us (CPU usuario)</th><th>wa (espera de E/S)</th><th>Escritura</th><th>Lectura</th><th>Esperas reportadas por el motor</th></tr></thead><tbody>
<tr><td>A · PostgreSQL</td><td>s/d</td><td>55 %</td><td>≈580 MB/s</td><td>≈440 MB/s</td><td>BufFileRead (archivos temporales)</td></tr>
<tr><td>B · PostgreSQL</td><td>s/d</td><td>37 %</td><td>≈395 MB/s</td><td>≈450 MB/s</td><td>BufFileRead ×7, BufFileWrite ×3</td></tr>
<tr><td>C · PostgreSQL</td><td>14 %</td><td>27 %</td><td>≈173 MB/s</td><td>≈251 MB/s</td><td>AioIoCompletion, BufFile*</td></tr>
<tr><td>B · MongoDB</td><td>51 % (≈2 de 4 núcleos)</td><td>0 %</td><td>≈2 MB/s</td><td>≈1 MB/s</td><td>s/d</td></tr>
<tr><td>C · MongoDB</td><td>27 % (≈1 de 4 núcleos)</td><td>0 %</td><td>≈1 MB/s</td><td>≈1 MB/s</td><td>s/d</td></tr></tbody></table>
<p>MongoDB consume exactamente su cuota de CPU y prácticamente no hace E/S, de modo que el throttling de CFS es su único limitante. PostgreSQL combina ambos factores: la espera por el ordenamiento externo domina en A y B, y en C se suma el throttling. En cgroups v1 la escritura a través de la caché de páginas no se atribuye al <code>blkio</code> del contenedor, por eso la E/S se midió a nivel host.</p>

<div class=pb></div>{H('i-m3')}
<p>La CPU por mil documentos se calculó como la CPU consumida por el contenedor en la ventana (<code>cpuacct.usage</code>) dividida entre los documentos examinados por las consultas completadas. Los documentos examinados por ejecución se tomaron de los planes: 500 000 en Q1 para ambos motores, 250 046 en Q2 para MongoDB (IXSCAN y FETCH) y 500 000 en Q2 para PostgreSQL (recorrido secuencial). La memoria por mil documentos divide el RSS promedio de la ventana entre esos mismos documentos. La tabla usa un cliente en los perfiles A y C.</p>
{tabla_m3()}
{figura(5,'f5_m3_cpu.png','Milisegundos de CPU consumidos por cada mil documentos examinados, por consulta, perfil y concurrencia (mediana de las repeticiones con consultas completadas).')}
<p><b>CPU.</b> En Q1, MongoDB consume {fx(V('mongo',A_,'Q1',1,'cpu_ms_per_1k_docs',M3))} ms por mil documentos y PostgreSQL {fx(V('postgres',A_,'Q1',1,'cpu_ms_per_1k_docs',M3))} ms en A: el ordenamiento externo y la deserialización del JSONB completo cuestan ≈{V('postgres',A_,'Q1',1,'cpu_ms_per_1k_docs',M3)/V('mongo',A_,'Q1',1,'cpu_ms_per_1k_docs',M3):.1f} veces más CPU. En Q2 la relación se invierte. PostgreSQL se mantiene cerca de 1.5–1.8 ms en todos los perfiles, mientras MongoDB pasa de {fx(V('mongo',A_,'Q2_LOWMEM',1,'cpu_ms_per_1k_docs',M3))} ms en A a {fx(V('mongo',C_,'Q2_LOWMEM',1,'cpu_ms_per_1k_docs',M3))} ms en C: con una caché pequeña, cada FETCH implica leer, descomprimir y desalojar páginas.</p>
<p><b>Memoria.</b> MongoDB mantiene ≈1–3 MB de RSS por mil documentos, dominados por su caché. PostgreSQL usa decenas de kB de memoria privada, pero ese valor excluye shared_buffers y la caché de páginas que, como mostró M2, sí ocupan el cgroup. La huella de PostgreSQL es más elástica y la de MongoDB más predecible.</p>

<div class=pb></div>{H('recom')}
<ol>
<li><b>Elegir el motor según la operación predominante.</b> Para desanidar y agrupar arreglos dentro de documentos (Q1), MongoDB fue entre {min(q1r.values()):.1f} y {max(q1r.values()):.1f} veces más rápido con diez clientes, sin spill ni errores. Para filtros con Top-K sobre JSONB (Q2), PostgreSQL fue más estable bajo contención: hasta {V('postgres',C_,'Q2_LOWMEM',50,'qps')/V('mongo',C_,'Q2_LOWMEM',50,'qps'):.1f} veces más throughput y un P99 {V('mongo',C_,'Q2_LOWMEM',50,'p99')/V('postgres',C_,'Q2_LOWMEM',50,'p99'):.1f} veces menor en el perfil C.</li>
<li><b>Dimensionar la memoria de MongoDB pensando en la caché.</b> En contenedores de 1–2 GB, WiredTiger queda en 256–512 MB y las lecturas por índice se degradan de forma desproporcionada. Conviene asignar memoria suficiente para que el conjunto de trabajo quepa en la caché, o fijar <code>--wiredTigerCacheSizeGB</code> de forma explícita.</li>
<li><b>Revisar el plan de las agregaciones sobre arreglos JSONB en PostgreSQL.</b> Subir work_mem no resolvió el spill: 64 MB siguen siendo insuficientes para ≈660 MB por consulta. Es más eficaz proyectar solo los campos necesarios antes de agrupar, mediante una subconsulta o <code>LATERAL</code> que seleccione país, categoría, cantidad y precio. Otras opciones son normalizar los artículos en una tabla o columnas generadas, o dar al planificador mejor información de cardinalidad.</li>
<li><b>Alinear el paralelismo de PostgreSQL con la cuota de CPU.</b> Con dos workers por consulta en un contenedor de una CPU aparece throttling incluso con un cliente. <code>max_parallel_workers_per_gather</code> debe ajustarse a la cuota real, no a los núcleos del host.</li>
<li><b>Limitar la concurrencia por debajo del punto de saturación.</b> Con una CPU, pasar de diez a cincuenta clientes no aumentó el throughput en ninguna combinación y multiplicó el P99. Ayudan los pools de conexiones dimensionados a la cuota de CPU (por ejemplo PgBouncer o <code>maxPoolSize</code>) y los tiempos máximos por consulta (<code>statement_timeout</code> y <code>maxTimeMS</code>).</li>
<li><b>Monitorear throttling, spill y uso total del cgroup, además de la CPU media.</b> <code>container_cpu_cfs_throttled_seconds_total</code>, <code>temp_files</code> y <code>temp_bytes</code> de PostgreSQL y los contadores de spill de MongoDB explicaron las degradaciones mejor que el uso promedio. El RSS por sí solo subestima la huella de PostgreSQL.</li>
<li><b>Definir el objetivo de latencia y el máximo de errores antes de elegir el tamaño de instancia.</b> Una combinación que mantiene throughput a costa de una cola de varios minutos puede servir para trabajo diferido, pero no para una solicitud interactiva.</li>
</ol>

{H('refs')}
<div class=ref>
<p>Universidad Politécnica de Chiapas. (2026). <i>Medición de métricas en bases documentales</i> [Playbook y sesión 1]. Bases de Datos en la Nube, IT2iD.</p>
<p>MongoDB, Inc. (2026). <i>WiredTiger storage engine</i>. MongoDB Manual. https://www.mongodb.com/docs/manual/core/wiredtiger/</p>
<p>MongoDB, Inc. (2026). <i>db.collection.aggregate()</i> y <i>Explain results</i>. MongoDB Manual. https://www.mongodb.com/docs/manual/reference/explain-results/</p>
<p>The PostgreSQL Global Development Group. (2026). <i>Resource consumption</i> (work_mem, hash_mem_multiplier). PostgreSQL Documentation. https://www.postgresql.org/docs/current/runtime-config-resource.html</p>
<p>The PostgreSQL Global Development Group. (2026). <i>Using EXPLAIN</i> y <i>JSON types</i>. PostgreSQL Documentation. https://www.postgresql.org/docs/current/using-explain.html</p>
<p>Docker, Inc. (2026). <i>Resource constraints</i>. Docker Docs. https://docs.docker.com/engine/containers/resource_constraints/</p>
<p>The Linux Kernel documentation. (2026). <i>CFS bandwidth control</i> y <i>Memory resource controller (cgroup v1)</i>. https://docs.kernel.org/scheduler/sched-bwc.html</p>
</div>

<div class=pb></div>{H('anexos')}
<p><b>Reproducibilidad.</b> El repositorio contiene <code>docker-compose.yml</code>, <code>profiles/*.env</code>, <code>synthetic_data_generator.py</code>, <code>load_data.py</code>, <code>benchmark_runner.py</code>, <code>run_benchmarks.sh</code>, <code>queries/</code>, los CSV de <code>results/</code>, las evidencias y los scripts de análisis. El dataset no se incluye por su tamaño (474 MB), pero se regenera idéntico con la semilla 42:</p>
<pre>python3 synthetic_data_generator.py --n 500000 --out data/orders.jsonl --seed 42
set -a; . profiles/PROFILE_A_BASELINE.env; set +a; docker compose up -d
python3 load_data.py data/orders.jsonl
WARMUP=60 MEASURE=300 COOLDOWN=60 REPS=3 ./run_benchmarks.sh      # matriz completa, reanudable
python3 analyze.py &amp;&amp; python3 build_report_final.py</pre>
<p><b>Evidencias.</b> Las capturas siguientes se tomaron durante la ejecución; el resto de logs, planes y capturas está en <code>evidencias/</code> y <code>logs/</code>.</p>
{evid(1,'01_host_specs.png','especificaciones del host y versión de Docker')}
{evid(2,'06_limites_PROFILE_C_SEVERE.png','límites efectivos del perfil C leídos de docker inspect y del cgroup')}
{evid(3,'03_verificacion_baseline.png','verificación de resultados equivalentes entre motores')}
{evid(4,'07_spill_postgres_Q1_perfilA.png','archivos temporales de PostgreSQL durante Q1 en el perfil A')}
{evid(5,'08_io_postgres_Q1_c10_PROFILE_C_SEVERE.png','E/S del host durante PostgreSQL Q1 con diez clientes en el perfil C')}
{evid(6,'08_io_mongo_Q1_c10_PROFILE_C_SEVERE.png','E/S del host durante MongoDB Q1 con diez clientes en el perfil C')}
</body></html>"""

# ---------------- render ----------------
JS = r"""
const { chromium } = require('playwright');
(async () => { const [inp, out, footer] = process.argv.slice(2);
  const b = await chromium.launch(); const p = await b.newPage();
  await p.goto('file://' + inp, { waitUntil: 'load' });
  const opt = { path: out, format: 'A4', printBackground: true, preferCSSPageSize: true };
  if (footer === '1') { opt.displayHeaderFooter = true; opt.headerTemplate = '<span></span>';
    opt.footerTemplate = '<div style="font-family:Liberation Sans,Arial;font-size:10px;width:100%;text-align:center;color:#111"><span class="pageNumber"></span></div>'; }
  await p.pdf(opt); await b.close(); })();
"""
tmp = tempfile.mkdtemp(); js = f"{tmp}/r.js"; open(js, "w").write(JS)
def render(html, pdf, footer):
    h = f"{tmp}/{os.path.basename(pdf)}.html"; open(h, "w").write(html)
    subprocess.run(["node", js, h, pdf, "1" if footer else "0"], check=True, cwd=HERE)

render(cover, f"{tmp}/cover.pdf", False)
pages = {}
for it in range(3):
    render(body(pages), f"{tmp}/body.pdf", True)
    txt = subprocess.run(["pdftotext", "-layout", f"{tmp}/body.pdf", "-"], capture_output=True, text=True).stdout.split("\f")
    new = {}
    for k, _, t in TOC:
        for i, pg in enumerate(txt[1:], start=2):
            if any(l.strip() == t or (len(l.strip()) > 30 and t.startswith(l.strip()) and len(t) > 55) for l in pg.splitlines()): new[k] = i; break
    if new == pages: break
    pages = new
missing = [k for k, _, _ in TOC if k not in pages]
if missing: print("AVISO: títulos sin página:", missing)
subprocess.run(["pdfunite", f"{tmp}/cover.pdf", f"{tmp}/body.pdf", f"{OUT}/reporte_final.pdf"], check=True)
open(f"{OUT}/reporte_final.html", "w").write(body(pages))
print("PDF:", f"{OUT}/reporte_final.pdf", "páginas índice:", pages)
