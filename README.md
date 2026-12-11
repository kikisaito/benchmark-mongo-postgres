# MongoDB vs PostgreSQL JSONB bajo límites de CPU y memoria

> Benchmark reproducible de agregaciones sobre documentos JSON anidados en **MongoDB 9.0.8** y **PostgreSQL 19.0 (JSONB)**, ejecutados en contenedores Docker con límites estrictos de CPU y memoria (cgroups).

| | |
|---|---|
| **Materia** | Bases de Datos en la Nube — Universidad Politécnica de Chiapas (IT2iD) |
| **Alumno** | Jaitovich Bisnaud Jimenez · Matrícula 243831 |
| **Reporte final** | [`report/reporte_final.pdf`](report/reporte_final.pdf) (24 páginas) |
| **Corridas** | 162 (2 motores × 3 perfiles × 3 cargas × 3 concurrencias × 3 repeticiones) |
| **Tiempo de medición** | ≈19 h de ejecución continua (60 s warmup + 300 s medición + 60 s cooldown por corrida) |

---

## Índice

1. [Objetivo y preguntas de investigación](#1-objetivo-y-preguntas-de-investigación)
2. [Arquitectura del experimento](#2-arquitectura-del-experimento)
3. [Modelo de datos](#3-modelo-de-datos)
4. [Consultas](#4-consultas)
5. [Perfiles de recursos](#5-perfiles-de-recursos)
6. [Matriz experimental](#6-matriz-experimental)
7. [Ciclo de vida de una corrida](#7-ciclo-de-vida-de-una-corrida)
8. [Métricas y fuentes de telemetría](#8-métricas-y-fuentes-de-telemetría)
9. [Resultados](#9-resultados)
10. [Planes de ejecución: por qué pasa lo que pasa](#10-planes-de-ejecución-por-qué-pasa-lo-que-pasa)
11. [Respuestas a M1, M2 y M3](#11-respuestas-a-m1-m2-y-m3)
12. [Recomendaciones](#12-recomendaciones)
13. [Estructura del repositorio](#13-estructura-del-repositorio)
14. [Cómo reproducir](#14-cómo-reproducir)
15. [Desviaciones, incidencias y correcciones](#15-desviaciones-incidencias-y-correcciones)

---

## 1. Objetivo y preguntas de investigación

Medir cómo cambian **latencia (P50/P95/P99), throughput, throttling de CPU, memoria residente y volcado a disco (spill)** de dos motores documentales cuando se reducen CPU y memoria de su contenedor, y responder las tres preguntas del playbook:

| Pregunta | Enunciado |
|---|---|
| **M1** | ¿Cómo cambian P95 y P99 al limitar CPU y memoria? |
| **M2** | ¿Qué motor administra mejor sus buffers antes de hacer spill a disco u OOM? |
| **M3** | ¿Cuál es la huella de CPU y memoria por cada 1 000 documentos procesados? |

---

## 2. Arquitectura del experimento

```mermaid
flowchart LR
    subgraph HOST["Host: VM 4 vCPU · 16 GB RAM · sin swap · Linux 6.18 · cgroups v1"]
        direction LR
        subgraph CLIENT["Generador de carga (fuera de los contenedores)"]
            RUN["run_benchmarks.sh<br/>orquestador reanudable"]
            BR["benchmark_runner.py<br/>N hilos = N clientes<br/>1 conexión por cliente"]
            SMP["Muestreador 1 s<br/>cgroup: cpu.stat, memory.stat,<br/>cpuacct.usage, pg_ls_tmpdir()"]
            RUN --> BR
            BR --- SMP
        end
        subgraph DOCKER["Docker Engine 29.9 · compose"]
            MG[("bench_mongo<br/>MongoDB 9.0.8<br/>WiredTiger")]
            PG[("bench_postgres<br/>PostgreSQL 19.0<br/>JSONB")]
        end
        CG["cgroup del contenedor<br/>cpu.cfs_quota_us<br/>memory.limit_in_bytes<br/>memory.swappiness = 0"]
        BR -- "pymongo" --> MG
        BR -- "psycopg2" --> PG
        SMP -. lee .-> CG
        CG -. limita .-> MG
        CG -. limita .-> PG
    end
    BR --> CSV["results/measurements.csv<br/>run_notes.csv<br/>resource_usage.csv"]
    CSV --> AN["analyze.py"] --> REP["build_report_final.py<br/>→ report/reporte_final.pdf"]
```

- Ambos motores corren **al mismo tiempo pero sólo uno recibe carga** en cada corrida; el otro queda en reposo.
- Los límites se aplican con `cpus`, `mem_limit` y `memswap_limit` en [`docker-compose.yml`](docker-compose.yml), y se **verifican** leyendo el cgroup al inicio de cada perfil ([`evidencias/06_limites_*.png`](evidencias/)).
- El generador de carga vive fuera de los contenedores, así que su CPU no cuenta contra la cuota de los motores.

---

## 3. Modelo de datos

500 000 órdenes de comercio electrónico generadas por [`synthetic_data_generator.py`](synthetic_data_generator.py) con semilla fija (`--seed 42`), de modo que el dataset es idéntico en cada regeneración.

```mermaid
classDiagram
    direction LR
    class Order {
        order_id : UUID
        timestamp : ISO-8601 (2025–2026)
    }
    class Customer {
        id
        tier
        segment
    }
    class Geo {
        country (8 valores)
        state
        city
        zip
    }
    class Coordinates {
        lat
        lon
    }
    class Item {
        sku
        category (10 valores)
        brand
        qty
        price
        tax_pct
        discounts[]
    }
    class Payment {
        method
        status (≈70 % completed)
        transaction_id
        gateway_latency_ms
        final_total
    }
    class Totals {
        subtotal
        tax
        discount
    }
    class Metadata {
        channel
        user_agent
        session_id
        flags
    }
    Order *-- Customer
    Customer *-- Geo
    Geo *-- Coordinates
    Order *-- "1..6 (≈3)" Item
    Order *-- Payment
    Payment *-- Totals
    Order *-- Metadata
```

<details>
<summary>Ejemplo de documento</summary>

```json
{
  "order_id": "89463e85-759c-4e66-bacf-b3d00b1f9163",
  "timestamp": "2026-09-19T21:57:41Z",
  "customer": {
    "id": "C0016362", "tier": "platinum", "segment": "consumer",
    "geo": { "country": "US", "state": "NY", "city": "city_161", "zip": "91070",
             "coordinates": { "lat": 37.97243, "lon": -74.79562 } }
  },
  "items": [
    { "sku": "SKU-002083", "category": "electronics", "brand": "brand_05", "qty": 5, "price": 7.23, "tax_pct": 0, "discounts": [] },
    { "sku": "SKU-045963", "category": "garden", "brand": "brand_26", "qty": 1, "price": 15.21, "tax_pct": 8, "discounts": [] }
  ],
  "payment": {
    "method": "paypal", "status": "completed", "transaction_id": "TXa9480bbb2599", "gateway_latency_ms": 486,
    "totals": { "subtotal": 69.87, "tax": 2.24, "discount": 3.49 }, "final_total": 68.62
  },
  "metadata": { "channel": "pos", "user_agent": "Mozilla/5.0 (Windows NT 10.0)", "session_id": "S3b982ef8daf61a26",
                "flags": { "is_gift": false, "first_purchase": false, "fraud_check": false } }
}
```
</details>

**Almacenamiento en cada motor**

| | MongoDB | PostgreSQL |
|---|---|---|
| Contenedor | colección `bench.orders` (BSON) | tabla `orders(id UUID PRIMARY KEY, data JSONB)` |
| Tamaño en disco | 509 MB | 766 MB (tabla + índices) |
| Índices | `timestamp_1`, `order_id_1` | PK(`id`), B-Tree sobre `(data->>'timestamp')` |
| Carga | `insert_many` por lotes | `COPY` + `ANALYZE` |

---

## 4. Consultas

Las consultas son las del playbook, literales, en la carpeta [`queries/`](queries/). Ambos motores devuelven **el mismo resultado** (verificado antes de cada perfil con [`tools/verify_baseline.py`](tools/verify_baseline.py)).

### Q1 — Desanidar, filtrar y agrupar

```mermaid
flowchart LR
    A["500 000 órdenes"] -->|"unwind items"| B["≈1.5 M artículos"]
    B -->|"price > 50"| C["≈550 k artículos"]
    C -->|"group by país × categoría<br/>sum/avg(qty·price), count"| D["80 grupos"]
```

<table><tr><td>

**MongoDB** ([`q1_mongo.json`](queries/q1_mongo.json))
```js
[
  { $unwind: "$items" },
  { $match: { "items.price": { $gt: 50 } } },
  { $group: {
      _id: { country: "$customer.geo.country",
             category: "$items.category" },
      total_revenue: { $sum: { $multiply: ["$items.qty", "$items.price"] } },
      avg_revenue:   { $avg: { $multiply: ["$items.qty", "$items.price"] } },
      count: { $sum: 1 } } }
]
```
</td><td>

**PostgreSQL** ([`q1_postgres.sql`](queries/q1_postgres.sql))
```sql
SELECT data->'customer'->'geo'->>'country' AS country,
       item->>'category' AS category,
       SUM((item->>'qty')::numeric * (item->>'price')::numeric),
       AVG((item->>'qty')::numeric * (item->>'price')::numeric),
       COUNT(*)
FROM orders, jsonb_array_elements(data->'items') AS item
WHERE (item->>'price')::numeric > 50
GROUP BY 1, 2;
```
</td></tr></table>

### Q2 — Top-1000 por importe

```mermaid
flowchart LR
    A["500 000 órdenes"] -->|"status = completed<br/>timestamp ≥ 2026-01-01"| B["175 011 órdenes"]
    B -->|"ORDER BY final_total DESC"| C["LIMIT 1000"]
```

**PostgreSQL** ([`q2_postgres.sql`](queries/q2_postgres.sql)):
```sql
SELECT data->>'order_id', data->'customer'->>'id', (data->'payment'->>'final_total')::numeric AS final_total
FROM orders
WHERE data->'payment'->>'status' = 'completed'
  AND (data->>'timestamp')::timestamptz >= '2026-01-01 00:00:00Z'
ORDER BY (data->'payment'->>'final_total')::numeric DESC
LIMIT 1000;
```

### Variantes de memoria

| Carga | `query_id` en el CSV | MongoDB | PostgreSQL |
|---|---|---|---|
| Q1 | `Q1` | `allowDiskUse: true` | `work_mem = 4MB` (defecto) |
| Q2 (tratamiento base) | `Q2_LOWMEM` | `allowDiskUse: false` | `work_mem = 4MB` |
| Q2 ALT (tratamiento ampliado) | `Q2_HIGHMEM` | `allowDiskUse: true` | `work_mem = 64MB` |

---

## 5. Perfiles de recursos

```mermaid
flowchart LR
    A["<b>Perfil A · Baseline</b><br/>4 CPU · 4096 MB<br/>caché WiredTiger 1536 MB"]
    B["<b>Perfil B · Contención media</b><br/>2 CPU · 2048 MB<br/>caché WiredTiger 512 MB"]
    C["<b>Perfil C · Contención severa</b><br/>1 CPU · 1024 MB<br/>caché WiredTiger 256 MB"]
    A -- "÷2 CPU · ÷2 RAM" --> B -- "÷2 CPU · ÷2 RAM" --> C
    style A fill:#e7f1fc,stroke:#257de0
    style B fill:#fff4e5,stroke:#e5a23a
    style C fill:#fdeaea,stroke:#d65f5f
```

| Perfil | Archivo | `cpus` | `cfs_quota_us / period` | `mem_limit = memswap_limit` | `swappiness` |
|---|---|---|---|---|---|
| A | [`profiles/PROFILE_A_BASELINE.env`](profiles/PROFILE_A_BASELINE.env) | 4.0 | 400000 / 100000 | 4096 MB | 0 |
| B | [`profiles/PROFILE_B_MEDIUM.env`](profiles/PROFILE_B_MEDIUM.env) | 2.0 | 200000 / 100000 | 2048 MB | 0 |
| C | [`profiles/PROFILE_C_SEVERE.env`](profiles/PROFILE_C_SEVERE.env) | 1.0 | 100000 / 100000 | 1024 MB | 0 |

> MongoDB dimensiona su caché WiredTiger como `max(50 % × (RAM − 1 GB), 256 MB)` usando el límite del contenedor. Esto resultó ser la causa principal de su degradación en Q2 (sección 10).

---

## 6. Matriz experimental

```mermaid
flowchart TD
    R["3 repeticiones<br/>(intercaladas en el tiempo)"] --> P["3 perfiles<br/>A · B · C"]
    P --> E["2 motores<br/>MongoDB · PostgreSQL"]
    E --> Q["3 cargas<br/>Q1 · Q2 · Q2 ALT"]
    Q --> K["3 concurrencias<br/>1 · 10 · 50 clientes"]
    K --> T["<b>162 corridas</b><br/>54 combinaciones × 3 repeticiones"]
```

Orden real de ejecución (por perfil): repetición 1 de todas las combinaciones → repetición 2 → repetición 3. Así una perturbación puntual del host no afecta a las tres repeticiones de la misma combinación.

---

## 7. Ciclo de vida de una corrida

```mermaid
sequenceDiagram
    autonumber
    participant O as run_benchmarks.sh
    participant R as benchmark_runner.py
    participant K as Kernel / cgroup
    participant DB as Motor (Mongo o PG)
    O->>K: sync + drop_caches (vacía la page cache)
    O->>R: engine, perfil, query, concurrencia, repetición
    R->>K: lee contadores iniciales (throttled_time, cpuacct, spill)
    loop Warmup 60 s
        R->>DB: N clientes en lazo cerrado (no se registran)
    end
    loop Medición 300 s
        R->>DB: cada cliente lanza la siguiente consulta al terminar la anterior
        DB-->>R: latencia de cada consulta completada
        R->>K: muestreo cada 1 s (RSS, uso total, temp files)
    end
    R->>DB: cancela consultas pendientes (killOp / pg_cancel_backend)
    R->>K: lee contadores finales → Δ
    R->>R: QPS, P50/P95/P99, estado (ok / spill / error / oom)
    R-->>O: fila en measurements.csv + run_notes + resource_usage
    Note over O,DB: Cooldown 60 s antes de la siguiente corrida
```

**Reglas de cálculo**

- **QPS** = consultas completadas dentro de la ventana ÷ 300 s.
- **Percentiles** sobre todas las latencias de la ventana. Una consulta que empezó en el warmup se mide completa, por eso una latencia puede llegar a 360 s.
- **Estado** de la corrida:

```mermaid
flowchart TD
    S{"¿OOMKilled o<br/>reinicio del motor?"} -->|sí| OOM["oom"]
    S -->|no| Z{"¿0 consultas<br/>completadas?"}
    Z -->|sí| ERR["error<br/>(cola > ventana)"]
    Z -->|no| SP{"¿Spill detectado?"}
    SP -->|sí| SPILL["spill"]
    SP -->|no| X{"¿Errores de<br/>consulta?"}
    X -->|sí| ERR2["error"]
    X -->|no| OK["ok"]
```

---

## 8. Métricas y fuentes de telemetría

El CSV principal [`results/measurements.csv`](results/measurements.csv) respeta exactamente el esquema del playbook (§8.2):

```
timestamp_epoch,engine,profile,query_id,concurrency,run_number,throughput_qps,
latency_p50_ms,latency_p95_ms,latency_p99_ms,cpu_throttled_seconds,max_rss_mb,disk_spill,status
```

| Columna | Fuente | Notas |
|---|---|---|
| `throughput_qps` | runner | completadas / 300 s |
| `latency_p50/p95/p99_ms` | runner (numpy) | sobre todas las latencias de la ventana |
| `cpu_throttled_seconds` | Δ `cpu.stat:throttled_time` del cgroup | en cgroups v1 se acumula por núcleo: puede superar 300 s |
| `max_rss_mb` | máx. de `memory.stat:rss` muestreado cada 1 s | no incluye page cache ni shared_buffers |
| `disk_spill` | MongoDB: Δ `metrics.query.sort.spillToDisk` + `group.spills` · PostgreSQL: Δ `pg_stat_database.temp_files` + muestreo `pg_ls_tmpdir()` | |
| `status` | `State.OOMKilled`, reinicios, conteo de completadas | ver diagrama de la sección 7 |

CSV auxiliares:

| Archivo | Contenido |
|---|---|
| [`results/run_notes.csv`](results/run_notes.csv) | variante, consultas completadas, errores, detalle del spill (bytes temporales), `nr_throttled`, tiempos reales |
| [`results/resource_usage.csv`](results/resource_usage.csv) | CPU consumida (`cpuacct.usage`), RSS promedio/máximo, uso total del cgroup |
| [`results/consolidated.csv`](results/consolidated.csv) | mediana, mínimo y máximo por combinación |
| [`results/m3_footprint.csv`](results/m3_footprint.csv) | ms de CPU y kB de RSS por 1 000 documentos |
| [`results/correcciones.csv`](results/correcciones.csv) | correcciones aplicadas al CSV original (sección 15) |

---

## 9. Resultados

Valores = **mediana de las repeticiones con estado ok o spill**. `s/d` = ninguna repetición completó consultas dentro de la ventana.

### Distribución de estados

```mermaid
pie showData
    title Estados de las 162 corridas
    "ok" : 135
    "spill (PostgreSQL Q1)" : 23
    "error (PostgreSQL Q1, 50 clientes)" : 4
    "oom" : 0
```

![Estados por consulta y motor](report/figs_final/f4_estados.png)

### Tablas por carga

#### Q1

| Perfil | Clientes | MongoDB QPS | PostgreSQL QPS | MongoDB P99 (s) | PostgreSQL P99 (s) |
|---|---|---|---|---|---|
| A | 1 | 0.883 | 0.440 | 1.31 | 2.67 |
| A | 10 | 2.823 | 0.453 | 4.25 | 37.39 |
| A | 50 | 2.712 | 0.341 | 20.09 | 183.33 |
| B | 1 | 0.607 | 0.373 | 2.11 | 3.17 |
| B | 10 | 1.156 | 0.273 | 10.82 | 43.54 |
| B | 50 | 1.012 | 0.171 | 52.35 | 248.04 |
| C | 1 | 0.547 | 0.150 | 2.31 | 7.61 |
| C | 10 | 0.483 | 0.167 | 25.36 | 74.04 |
| C | 50 | 0.498 | s/d | 109.93 | s/d |

#### Q2

| Perfil | Clientes | MongoDB QPS | PostgreSQL QPS | MongoDB P99 (s) | PostgreSQL P99 (s) |
|---|---|---|---|---|---|
| A | 1 | 1.433 | 4.586 | 0.87 | 0.27 |
| A | 10 | 6.596 | 5.469 | 2.08 | 3.46 |
| A | 50 | 6.267 | 5.815 | 9.75 | 11.38 |
| B | 1 | 0.463 | 2.450 | 2.51 | 0.48 |
| B | 10 | 1.013 | 2.466 | 11.78 | 7.28 |
| B | 50 | 0.829 | 2.638 | 67.22 | 25.44 |
| C | 1 | 0.160 | 1.099 | 7.34 | 1.00 |
| C | 10 | 0.273 | 1.162 | 41.90 | 15.32 |
| C | 50 | 0.163 | 1.254 | 352.06 | 58.16 |

#### Q2 ALT

| Perfil | Clientes | MongoDB QPS | PostgreSQL QPS | MongoDB P99 (s) | PostgreSQL P99 (s) |
|---|---|---|---|---|---|
| A | 1 | 1.480 | 4.710 | 0.87 | 0.29 |
| A | 10 | 6.115 | 5.539 | 2.29 | 3.18 |
| A | 50 | 6.108 | 6.218 | 10.52 | 10.59 |
| B | 1 | 0.447 | 2.276 | 2.57 | 0.50 |
| B | 10 | 1.090 | 2.192 | 11.98 | 8.12 |
| B | 50 | 0.830 | 2.491 | 63.50 | 26.39 |
| C | 1 | 0.157 | 1.216 | 7.32 | 0.94 |
| C | 10 | 0.267 | 1.176 | 51.64 | 14.81 |
| C | 50 | 0.157 | 1.132 | 356.57 | 56.78 |

### Latencia P99 frente a concurrencia

![P99 frente a concurrencia](report/figs_final/f1_p99.png)

*Azul = MongoDB, naranja = PostgreSQL. Trazo continuo = A, discontinuo = B, punteado = C. Escala logarítmica.*

### Throttling frente a throughput

![Throttling frente a throughput](report/figs_final/f2_throttling.png)

### RSS máximo frente a concurrencia

![RSS máximo](report/figs_final/f3_rss.png)

### Hallazgos principales

```mermaid
flowchart LR
    subgraph Q1["Q1 · unwind + group"]
        direction TB
        Q1M["<b>MongoDB gana</b><br/>2.9× – 6.2× más QPS (10 clientes)<br/>0 spill · 0 errores<br/>limitado sólo por CPU"]
        Q1P["<b>PostgreSQL</b><br/>spill en el 100 % de las corridas<br/>≈0.78 GB temporales por consulta<br/>4 corridas sin completar (50 clientes)"]
    end
    subgraph Q2["Q2 / Q2 ALT · Top-1000"]
        direction TB
        Q2P["<b>PostgreSQL gana en B y C</b><br/>hasta 7.7× más QPS en C<br/>P99 6.1× menor en C con 50 clientes"]
        Q2M["<b>MongoDB</b><br/>gana sólo en A con 10 y 50 clientes<br/>se degrada ≈9× de A a C<br/>(caché WiredTiger 1536 → 256 MB)"]
    end
    subgraph MEM["Memoria"]
        direction TB
        M1["0 OOM en 162 corridas"]
        M2["Q2 ALT ≈ Q2: diferencias ≤ 11 %<br/>(ningún motor hace spill en Q2)"]
    end
```

---

## 10. Planes de ejecución: por qué pasa lo que pasa

Los planes completos de los tres perfiles están en [`evidencias/planes/`](evidencias/planes/) (`explain("executionStats")` y `EXPLAIN (ANALYZE, BUFFERS)`).

### Q1 en PostgreSQL — spill causado por el plan, no por falta de memoria

```mermaid
flowchart BT
    S["Parallel Seq Scan on orders<br/>500 000 filas · width 1332 B"] --> SO["Sort por país<br/><b>external merge en disco</b><br/>≈215–223 MB por proceso × 3"]
    SO --> GM["Gather Merge"]
    GM --> NL["Nested Loop"]
    F["Function Scan jsonb_array_elements<br/><b>estimado 33 filas/orden</b> · real ≈1.1"] --> NL
    NL --> IS["Incremental Sort<br/>(país, categoría)"]
    IS --> GA["GroupAggregate<br/>estimado 16.5 M filas · real 80"]
    style SO fill:#fdeaea,stroke:#d65f5f
    style F fill:#fff4e5,stroke:#e5a23a
```

1. El planificador no conoce cuántos elementos devuelve `jsonb_array_elements` y supone **33 por orden** (16.5 M filas en total; en realidad ≈1.5 M).
2. Con esa estimación prefiere **ordenar antes de desanidar**, arrastrando el documento JSONB completo (≈1.3 kB por fila).
3. Eso son **≈660 MB por consulta**, que no caben ni en 4 MB ni en 64 MB de `work_mem` → `external merge` en disco en todos los perfiles.
4. Por eso subir `work_mem` **no elimina el spill** de Q1.

### Q1 en MongoDB — todo en memoria

```mermaid
flowchart LR
    C["COLLSCAN<br/>500 000 docs<br/>proyecta country + items"] --> U["$unwind<br/>1 506 791 docs"] --> M["$match<br/>price > 50"] --> G["$group<br/>80 claves en memoria<br/><b>usedDisk: false</b>"]
    style G fill:#e7f5ee,stroke:#3c9d6e
```

### Q2 — Top-K acotado en ambos motores

```mermaid
flowchart LR
    subgraph PG["PostgreSQL"]
        direction LR
        P1["Parallel Seq Scan<br/>500 000 filas"] --> P2["Sort<br/><b>top-N heapsort ≈275 kB</b>"] --> P3["Gather Merge"] --> P4["Limit 1000"]
    end
    subgraph MG["MongoDB"]
        direction LR
        M1["IXSCAN timestamp_1<br/>250 046 claves"] --> M2["FETCH<br/><b>250 046 docs aleatorios</b>"] --> M3["SORT limit 1000<br/>1.2 MB · usedDisk: false"] --> M4["PROJECTION"]
    end
    style M2 fill:#fdeaea,stroke:#d65f5f
    style P2 fill:#e7f5ee,stroke:#3c9d6e
```

- PostgreSQL no usa el índice porque la consulta convierte el campo a `timestamptz` (expresión distinta a la indexada); hace un recorrido secuencial, que se lleva bien con la page cache del kernel.
- MongoDB usa el índice, pero luego hace **250 046 lecturas aleatorias**. Con caché de 256 MB (perfil C) la mayoría no está en memoria: en C la ejecución aislada tarda **≈6.5 s** frente a **≈1.1 s** de PostgreSQL.
- Ninguno de los dos se acerca a su límite de memoria de ordenamiento, por eso **`allowDiskUse` y `work_mem` no cambian nada en Q2**.

### Dónde se va el tiempo (vmstat del host, Q1 con 10 clientes)

| Perfil · motor | CPU usuario | Espera de E/S | Escritura | Lectura |
|---|---|---|---|---|
| A · PostgreSQL | s/d | **55 %** | ≈580 MB/s | ≈440 MB/s |
| B · PostgreSQL | s/d | **37 %** | ≈395 MB/s | ≈450 MB/s |
| C · PostgreSQL | 14 % | **27 %** | ≈173 MB/s | ≈251 MB/s |
| B · MongoDB | 51 % (≈2 de 4 núcleos) | 0 % | ≈2 MB/s | ≈1 MB/s |
| C · MongoDB | 27 % (≈1 de 4 núcleos) | 0 % | ≈1 MB/s | ≈1 MB/s |

MongoDB está limitado **sólo por CPU** (consume exactamente su cuota); PostgreSQL Q1 está limitado **por disco** y, en C, además por CPU.

---

## 11. Respuestas a M1, M2 y M3

### M1 — P95 y P99 al limitar CPU y memoria

| Caso | A → C | Factor | Causa dominante |
|---|---|---|---|
| MongoDB Q1, 10 clientes, P99 | 4.25 s → 25.36 s | ×6.0 | CPU (cuota ÷4) |
| PostgreSQL Q1, 10 clientes, P99 | 37.39 s → 74.04 s | ×2.0 | ya degradado en A por spill a disco |
| MongoDB Q2, 1 cliente, P99 | 0.87 s → 7.34 s | **×8.4** | memoria (caché WiredTiger ÷6) — más que la CPU |
| PostgreSQL Q2, 1 cliente, P99 | 0.27 s → 1.00 s | ×3.7 | CPU, en línea con la cuota |

Por encima de la saturación, el throughput se estanca y el P99 crece casi linealmente con los clientes (ley de Little en lazo cerrado).

### M2 — Buffers antes de spill u OOM

- **Agrupamiento:** MongoDB agrupa ≈1.5 M artículos en memoria sin spill incluso con 1 GB. PostgreSQL vuelca a disco siempre, por el plan.
- **Top-K:** ambos usan ordenamientos acotados; nunca hay spill.
- **OOM:** ninguno. PostgreSQL llega al límite del cgroup en Q1 porque los archivos temporales pasan por la page cache, pero esa memoria es recuperable.

| Uso total máximo del cgroup (MB) | A (4096) | B (2048) | C (1024) |
|---|---|---|---|
| MongoDB Q1 | 952 | 1031 | 805 |
| PostgreSQL Q1 | **4096** | **2048** | **1024** |
| MongoDB Q2 | 921 | 982 | 769 |
| PostgreSQL Q2 | 1080 | 1068 | **1024** |

### M3 — Huella por 1 000 documentos (1 cliente)

| Consulta | Motor | Docs examinados | ms CPU / 1k docs (A) | ms CPU / 1k docs (C) |
|---|---|---|---|---|
| Q1 | MongoDB | 500 000 | 2.27 | 3.66 |
| Q1 | PostgreSQL | 500 000 | 6.87 | 12.49 |
| Q2 | MongoDB | 250 046 | 2.79 | **24.99** |
| Q2 | PostgreSQL | 500 000 | 1.49 | 1.81 |

![M3 CPU por 1000 documentos](report/figs_final/f5_m3_cpu.png)

---

## 12. Recomendaciones

1. **Elegir motor por patrón de consulta:** agregaciones sobre arreglos → MongoDB; filtros + Top-K bajo contención → PostgreSQL JSONB.
2. **Dimensionar la memoria de MongoDB pensando en la caché**, o fijar `--wiredTigerCacheSizeGB` explícitamente.
3. **En PostgreSQL, proyectar sólo los campos necesarios antes de agrupar** (subconsulta / `LATERAL`) o normalizar los artículos; subir `work_mem` no resuelve el spill de Q1.
4. **Alinear `max_parallel_workers_per_gather` con la cuota de CPU** del contenedor (con 1 CPU hay throttling incluso con un cliente).
5. **Limitar la concurrencia** con pools de conexiones y `statement_timeout` / `maxTimeMS`; más clientes no dieron más throughput en ninguna combinación saturada.
6. **Monitorear throttling, spill y uso total del cgroup**, no sólo la CPU media ni el RSS.

---

## 13. Estructura del repositorio

```
benchmark-mongo-postgres/
├── docker-compose.yml              # 2 contenedores con cpus / mem_limit / memswap_limit / swappiness
├── profiles/
│   ├── PROFILE_A_BASELINE.env      # CPUS=4.0  MEM=4096m
│   ├── PROFILE_B_MEDIUM.env        # CPUS=2.0  MEM=2048m
│   └── PROFILE_C_SEVERE.env        # CPUS=1.0  MEM=1024m
├── synthetic_data_generator.py     # 500 000 órdenes, semilla 42 → data/orders.jsonl
├── load_data.py                    # carga en ambos motores + índices
├── queries/                        # consultas literales del playbook
│   ├── q1_mongo.json   q1_postgres.sql
│   ├── q2_mongo.json   q2_postgres.sql
│   └── schema_postgres.sql   indexes_postgres.sql
├── benchmark_runner.py             # una corrida: carga, muestreo de cgroup, CSV
├── run_benchmarks.sh               # matriz completa, reanudable
├── analyze.py                      # consolidación + m3_footprint.csv
├── build_report_final.py           # figuras + PDF del reporte final
├── tools/
│   ├── verify_baseline.py          # resultados equivalentes entre motores
│   ├── explain_plans.sh            # planes de ejecución por perfil
│   ├── io_snapshot.sh              # vmstat / blkio / wait events durante una corrida
│   ├── capture.sh  render_capture.js   # capturas de evidencia (.log → .png)
│   └── html2pdf.js
├── results/                        # measurements.csv y CSV auxiliares
├── evidencias/                     # capturas .png/.log y planes/
├── logs/                           # matriz, docker stats, temp files de PG
└── report/
    ├── reporte_final.pdf           # ← entregable
    ├── reporte_final.html
    ├── diagramas/                 # diagramas del reporte (.mmd fuente + .png)
    └── figs_final/
```

```mermaid
flowchart LR
    G["synthetic_data_generator.py"] --> D[("data/orders.jsonl")]
    D --> L["load_data.py"] --> DB[("MongoDB + PostgreSQL")]
    Qs["queries/"] --> BR
    P["profiles/*.env"] --> RB["run_benchmarks.sh"]
    RB --> BR["benchmark_runner.py"] --> DB
    BR --> CSV["results/*.csv"]
    RB --> EV["evidencias/ · logs/"]
    CSV --> AN["analyze.py"] --> CSV2["consolidated.csv<br/>m3_footprint.csv"]
    CSV2 --> BRF["build_report_final.py"] --> PDF["report/reporte_final.pdf"]
    EV --> BRF
```

---

## 14. Cómo reproducir

**Requisitos:** Docker con compose v2+, Python 3.10+ (`pymongo`, `psycopg2-binary`, `pandas`, `numpy`, `matplotlib`), Node.js con `playwright` (sólo para el PDF), `poppler-utils` (`pdftotext`, `pdfunite`). Se necesita acceso root para `drop_caches` y para leer el cgroup.

```bash
# 1. Dataset (474 MB, no incluido en el repositorio)
python3 synthetic_data_generator.py --n 500000 --out data/orders.jsonl --seed 42
```

```bash
# 2. Levantar los motores con un perfil y cargar datos
set -a; . profiles/PROFILE_A_BASELINE.env; set +a
docker compose up -d
python3 load_data.py data/orders.jsonl
```

```bash
# 3. Matriz completa (≈19 h; reanudable si se interrumpe)
WARMUP=60 MEASURE=300 COOLDOWN=60 REPS=3 ./run_benchmarks.sh
```

```bash
# 3b. Sólo un perfil o sólo algunas consultas
QUERIES="Q1" ./run_benchmarks.sh PROFILE_C_SEVERE
```

```bash
# 4. Análisis y reporte
python3 analyze.py && python3 build_report_final.py
```

> `run_benchmarks.sh` recrea los contenedores al cambiar de perfil, fija `memory.swappiness=0` en el cgroup, verifica el baseline, captura los planes y salta las corridas que ya están en `results/run_notes.csv`.

---

## 15. Desviaciones, incidencias y correcciones

**Desviaciones respecto al playbook** (declaradas en el reporte):

| Desviación | Motivo | Efecto |
|---|---|---|
| cgroups **v1** en lugar de v2 | el kernel del entorno no ofrece v2 | límites idénticos; `throttled_time` se acumula por núcleo |
| sin cAdvisor + Prometheus | se leen los mismos contadores del cgroup cada 1 s | misma fuente de datos |
| E/S medida con `vmstat` del host | en v1 la escritura vía page cache no se atribuye al `blkio` del contenedor | E/S a nivel host |
| `mem_swappiness` escrito directo en el cgroup | compose descarta el valor 0 | sin efecto: el host no tiene swap |
| host de 4 vCPU compartido con el generador | infraestructura disponible | el perfil A no está 100 % libre de contención |

**Incidencias durante la ejecución**

- El host se reinició una vez (repetición 3 del perfil A). La corrida en curso se repitió completa.
- 15 corridas de Q2 ALT del perfil C se ejecutaron al final del perfil, tras recrear los contenedores con los mismos límites.

**Correcciones al CSV** ([`results/correcciones.csv`](results/correcciones.csv); original en `results/measurements.original_pre_correccion.csv`)

| Fila | Cambio | Motivo |
|---|---|---|
| PostgreSQL · C · Q1 · 50 · rep 1 | `disk_spill` false → true | `pg_stat_database` no cuenta temp files de consultas no terminadas; el log del servidor muestra 33.8 GB |
| PostgreSQL · B · Q1 · 50 · rep 2 | `status` ok → error | 0 consultas completadas; misma regla que el resto de la matriz |

---

<sub>Las corridas con tiempos recortados de una primera prueba se conservan aparte en `results/descartadas_tiempos_recortados/` y no se usan en ningún resultado.</sub>
