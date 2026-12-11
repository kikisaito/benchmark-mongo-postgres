#!/usr/bin/env python3
"""Consolida results/measurements.csv (+ run_notes, resource_usage) y genera tablas y figuras.
Resumen por celda: MEDIANA de las 3 repeticiones (min-max como dispersión)."""
import os, json
import pandas as pd, numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__)); R = f"{HERE}/results"; F = f"{HERE}/report/figs"
os.makedirs(F, exist_ok=True)
COL = {"mongo": "#257de0", "postgres": "#f47230"}; LBL = {"mongo": "MongoDB", "postgres": "PostgreSQL JSONB"}
MK = {"mongo": "o", "postgres": "s"}
PROF = ["PROFILE_A_BASELINE", "PROFILE_B_MEDIUM", "PROFILE_C_SEVERE"]
PSHORT = {"PROFILE_A_BASELINE": "A · 4 CPU / 4 GB", "PROFILE_B_MEDIUM": "B · 2 CPU / 2 GB", "PROFILE_C_SEVERE": "C · 1 CPU / 1 GB"}
QS = ["Q1", "Q2_LOWMEM", "Q2_HIGHMEM"]
QLBL = {"Q1": "Q1 unwind+group", "Q2_LOWMEM": "Q2 Top-K · allowDiskUse:false / work_mem 4MB",
        "Q2_HIGHMEM": "Q2 Top-K · allowDiskUse:true / work_mem 64MB"}
# Documentos examinados por ejecución, tomados de los planes (explain executionStats / EXPLAIN ANALYZE):
#  Q1: ambos motores recorren los 500 000 documentos (COLLSCAN / Seq Scan).
#  Q2: MongoDB usa IXSCAN(timestamp) y examina 250 046 docs; PostgreSQL hace Seq Scan de 500 000.
DOCS_EXAMINED = {("mongo", "Q1"): 500_000, ("postgres", "Q1"): 500_000,
                 ("mongo", "Q2"): 250_046, ("postgres", "Q2"): 500_000}
def docs_examined(engine, qid): return DOCS_EXAMINED[(engine, "Q1" if qid == "Q1" else "Q2")]

plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.edgecolor": "#999", "axes.labelcolor": "#333", "xtick.color": "#555", "ytick.color": "#555",
                     "axes.grid": True, "grid.color": "#e6e6e6", "grid.linewidth": 0.6, "figure.dpi": 150})

m = pd.read_csv(f"{R}/measurements.csv"); n = pd.read_csv(f"{R}/run_notes.csv")
ru = pd.read_csv(f"{R}/resource_usage.csv") if os.path.exists(f"{R}/resource_usage.csv") else pd.DataFrame()
key = ["engine", "profile", "query_id", "concurrency"]
for c in ["latency_p50_ms", "latency_p95_ms", "latency_p99_ms"]: m[c] = pd.to_numeric(m[c], errors="coerce")

def agg(df):
    g = df.groupby(key)
    out = g.agg(reps=("run_number", "nunique"),
                qps=("throughput_qps", "median"), qps_min=("throughput_qps", "min"), qps_max=("throughput_qps", "max"),
                p50=("latency_p50_ms", "median"), p95=("latency_p95_ms", "median"), p99=("latency_p99_ms", "median"),
                p99_min=("latency_p99_ms", "min"), p99_max=("latency_p99_ms", "max"),
                throttled_s=("cpu_throttled_seconds", "median"), max_rss_mb=("max_rss_mb", "max"),
                spill_runs=("disk_spill", lambda s: int((s.astype(str).str.lower() == "true").sum())),
                statuses=("status", lambda s: "/".join(f"{k}:{v}" for k, v in s.value_counts().items())))
    return out.reset_index()
A = agg(m)
A["profile"] = pd.Categorical(A["profile"], PROF, ordered=True); A["query_id"] = pd.Categorical(A["query_id"], QS, ordered=True)
A = A.sort_values(["query_id", "profile", "concurrency", "engine"])
A.to_csv(f"{R}/consolidated.csv", index=False)

# ---- M3: huella por 1000 docs
if len(ru):
    rg = ru[ru.completed > 0].copy()
    rg["docs"] = [docs_examined(e, q) for e, q in zip(rg.engine, rg.query_id)]
    rg["cpu_ms_per_1k_docs"] = rg.cpu_seconds_window * 1000 / (rg.completed * rg.docs / 1000)
    M3 = rg.groupby(key).agg(cpu_ms_per_1k_docs=("cpu_ms_per_1k_docs", "median"), cpu_s=("cpu_seconds_window", "median"),
                             avg_rss_mb=("avg_rss_mb", "median")).reset_index()
    M3["rss_kb_per_1k_docs"] = [r * 1024 / (docs_examined(e, q) / 1000) for r, e, q in zip(M3.avg_rss_mb, M3.engine, M3.query_id)]
    M3.to_csv(f"{R}/m3_footprint.csv", index=False)
else: M3 = pd.DataFrame()

def cell(e, p, q, c, col, df=A):
    r = df[(df.engine == e) & (df.profile == p) & (df.query_id == q) & (df.concurrency == c)]
    return r[col].iloc[0] if len(r) else np.nan

def label_end(ax, x, y, e):
    if np.isfinite(y): ax.annotate(LBL[e].split()[0], (x, y), xytext=(4, 0), textcoords="offset points", va="center", fontsize=7.5, color="#333")

# ---- Fig 1: P99 vs concurrencia (filas = query, columnas = perfil)
fig, axs = plt.subplots(3, 3, figsize=(11, 8.2), sharex=True, sharey="row")
for i, q in enumerate(QS):
    for j, p in enumerate(PROF):
        ax = axs[i, j]
        for e in ["mongo", "postgres"]:
            xs = [1, 10, 50]; ys = [cell(e, p, q, c, "p99") / 1000 for c in xs]
            lo = [cell(e, p, q, c, "p99_min") / 1000 for c in xs]; hi = [cell(e, p, q, c, "p99_max") / 1000 for c in xs]
            ax.fill_between(xs, lo, hi, color=COL[e], alpha=0.13, linewidth=0)
            ax.plot(xs, ys, color=COL[e], lw=2, marker=MK[e], ms=6, mec="white", mew=1.2, label=LBL[e])
            # celdas medidas pero sin ninguna query completada en la ventana
            for c in xs:
                if not np.isfinite(cell(e, p, q, c, "p99")) and np.isfinite(cell(e, p, q, c, "qps")):
                    ax.text(c, 0.97, "×", transform=ax.get_xaxis_transform(), color=COL[e], ha="center", va="top", fontsize=11)
        has = any(np.isfinite(cell(e, p, q, c, "p99")) for e in COL for c in [1, 10, 50])
        if not has: ax.text(0.5, 0.5, "sin datos", transform=ax.transAxes, ha="center", color="#999")
        ax.set_xscale("log")
        if has: ax.set_yscale("log")
        ax.set_xlim(0.7, 75); ax.set_xticks([1, 10, 50]); ax.set_xticklabels(["1", "10", "50"])
        if i == 0: ax.set_title(PSHORT[p], fontsize=10, color="#222")
        if j == 0: ax.set_ylabel(f"{QLBL[q].split(' · ')[0]}\nP99 (s, log)")
        if i == 2: ax.set_xlabel("clientes concurrentes")
        if i == 0 and j == 0: ax.legend(frameon=False, fontsize=8, loc="upper left")
        if "Q2" in q and j == 0: ax.text(0.02, 0.02, q.replace("Q2_", ""), transform=ax.transAxes, fontsize=7, color="#666")
fig.suptitle("Latencia P99 frente a concurrencia (mediana de 3 repeticiones; banda = mín–máx)", fontsize=11, x=0.01, ha="left")
fig.tight_layout(); fig.savefig(f"{F}/fig1_p99_vs_concurrencia.png"); plt.close(fig)

# ---- Fig 2: throttling vs QPS (scatter por perfil, solo B y C tienen throttling relevante)
fig, axs = plt.subplots(1, 3, figsize=(11, 3.6), sharey=False)
for j, q in enumerate(QS):
    ax = axs[j]
    for e in ["mongo", "postgres"]:
        d = m[(m.engine == e) & (m.query_id == q)]
        for p, a in zip(PROF, [0.35, 0.65, 1.0]):
            dd = d[d.profile == p]
            ax.scatter(dd.cpu_throttled_seconds, dd.throughput_qps, s=28, color=COL[e], alpha=a, edgecolor="white", linewidth=0.8,
                       marker=MK[e], label=f"{LBL[e]} · {p.split('_')[1]}")
    ax.set_title(QLBL[q], fontsize=8.5); ax.set_xlabel("tiempo CFS throttled en ventana (s)")
    if j == 0: ax.set_ylabel("throughput (queries/s)")
    ax.set_yscale("symlog", linthresh=0.1)
h, l = axs[0].get_legend_handles_labels()
fig.legend(h, l, frameon=False, fontsize=7.5, ncol=6, loc="lower center", bbox_to_anchor=(0.5, -0.01))
fig.suptitle("Throttling CFS vs throughput (cada punto = una repetición; opacidad = perfil A→C)", fontsize=10.5, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0.07, 1, 1)); fig.savefig(f"{F}/fig2_throttling_vs_qps.png"); plt.close(fig)

# uso total de memoria del cgroup (memory.usage_in_bytes: incluye page cache y shared_buffers)
MU = ru.groupby(key).agg(max_mem_usage_mb=("max_mem_usage_mb", "max")).reset_index() if len(ru) and "max_mem_usage_mb" in ru else pd.DataFrame()
# ---- Fig 3: curva RSS (max RSS vs concurrencia, por perfil) con línea de límite
LIM = {"PROFILE_A_BASELINE": 4096, "PROFILE_B_MEDIUM": 2048, "PROFILE_C_SEVERE": 1024}
fig, axs = plt.subplots(3, 3, figsize=(11, 7.6), sharex=True)
for i, q in enumerate(QS):
    for j, p in enumerate(PROF):
        ax = axs[i, j]
        ax.axhline(LIM[p], color="#999", lw=1, ls="--"); ax.text(1, LIM[p], " límite cgroup", fontsize=6.5, color="#777", va="bottom")
        for e in ["mongo", "postgres"]:
            xs = [1, 10, 50]; ys = [cell(e, p, q, c, "max_rss_mb") for c in xs]
            ax.plot(xs, ys, color=COL[e], lw=2, marker=MK[e], ms=6, mec="white", mew=1.2, label=f"{LBL[e]} · RSS")
            if len(MU):
                us = [cell(e, p, q, c, "max_mem_usage_mb", MU) for c in xs]
                ax.plot(xs, us, color=COL[e], lw=1.4, ls=(0, (3, 2)), marker=MK[e], ms=4, mfc="white", label=f"{LBL[e]} · uso total cgroup")
        ax.set_xscale("log"); ax.set_xticks([1, 10, 50]); ax.set_xticklabels(["1", "10", "50"]); ax.set_ylim(0, LIM[p] * 1.12)
        if i == 0: ax.set_title(PSHORT[p], fontsize=10)
        if j == 0: ax.set_ylabel(f"{QLBL[q].split(' · ')[0]} {q.replace('Q2_','').replace('Q1','')}\nRSS máx (MB)")
        if i == 2: ax.set_xlabel("clientes concurrentes")
        if i == 0 and j == 0: ax.legend(frameon=False, fontsize=6.5, loc="center right")
fig.suptitle("Curva de memoria del contenedor: RSS (línea continua, memory.stat:rss) y uso total del cgroup (punteada), máx. por ventana", fontsize=11, x=0.01, ha="left")
fig.tight_layout(); fig.savefig(f"{F}/fig3_curva_rss.png"); plt.close(fig)

# ---- Fig 4: throughput por perfil (barras agrupadas, conc=10 y 50)
fig, axs = plt.subplots(1, 3, figsize=(11, 3.4))
for j, q in enumerate(QS):
    ax = axs[j]; x = np.arange(3); w = 0.18; k = 0
    for c in [1, 10, 50]:
        for e in ["mongo", "postgres"]:
            ys = [cell(e, p, q, c, "qps") for p in PROF]
            ax.bar(x + (k - 2.5) * w, ys, w * 0.9, color=COL[e], alpha={1: 0.4, 10: 0.7, 50: 1.0}[c],
                   label=f"{LBL[e]} c={c}", edgecolor="white", linewidth=0.5); k += 1
    ax.set_xticks(x); ax.set_xticklabels([PSHORT[p].split(" · ")[0] for p in PROF]); ax.set_title(QLBL[q], fontsize=8.5)
    if j == 0: ax.set_ylabel("queries/s (mediana)")
    if (A.qps > 0).any(): ax.set_yscale("log")
axs[2].legend(frameon=False, fontsize=6.5, ncol=2, loc="upper right")
fig.suptitle("Throughput por perfil y concurrencia (opacidad = concurrencia 1 → 10 → 50)", fontsize=10.5, x=0.01, ha="left")
fig.tight_layout(); fig.savefig(f"{F}/fig4_throughput.png"); plt.close(fig)

# ---- Fig 5: M3 huella CPU por 1000 docs
if len(M3):
    fig, axs = plt.subplots(1, 3, figsize=(11, 3.4))
    for j, q in enumerate(QS):
        ax = axs[j]
        for e in ["mongo", "postgres"]:
            for p, ls in zip(PROF, ["-", "--", ":"]):
                d = M3[(M3.engine == e) & (M3.profile == p) & (M3.query_id == q)].sort_values("concurrency")
                ax.plot(d.concurrency, d.cpu_ms_per_1k_docs, color=COL[e], ls=ls, lw=2, marker=MK[e], ms=5, mec="white",
                        label=f"{LBL[e].split()[0]} {p.split('_')[1]}")
        ax.set_xscale("log"); ax.set_xticks([1, 10, 50]); ax.set_xticklabels(["1", "10", "50"]); ax.set_title(QLBL[q], fontsize=8.5)
        ax.set_xlabel("clientes concurrentes")
        if j == 0: ax.set_ylabel("ms de CPU por 1 000 docs")
    axs[0].legend(frameon=False, fontsize=6.5, ncol=2)
    fig.suptitle("M3 · Huella de CPU por cada 1 000 documentos procesados (línea = perfil A/B/C)", fontsize=10.5, x=0.01, ha="left")
    fig.tight_layout(); fig.savefig(f"{F}/fig5_m3_cpu_por_1k.png"); plt.close(fig)

print(A.to_string(index=False))
if len(M3): print(M3.to_string(index=False))
