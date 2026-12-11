# MongoDB vs PostgreSQL JSONB bajo límites de CPU y memoria

Experimento de la materia **Bases de Datos en la Nube** (Universidad Politécnica de Chiapas, IT2iD).
Se compara MongoDB 9.0.8 con PostgreSQL 19.0 (JSONB) en agregaciones sobre órdenes JSON anidadas,
con contenedores Docker limitados por cgroups.

- **Alumno:** Jaitovich Bisnaud Jimenez · Matrícula 243831
- **Reporte final:** [`report/reporte_final.pdf`](report/reporte_final.pdf)

## Diseño

| Elemento | Valor |
|---|---|
| Dataset | 500 000 órdenes sintéticas, 3 niveles de anidamiento, semilla 42 |
| Consultas | Q1 (unwind + filtro + group by país/categoría), Q2 Top-1000 (`allowDiskUse=false` / `work_mem=4MB`), Q2 ALT (`allowDiskUse=true` / `work_mem=64MB`) |
| Perfiles | A = 4 CPU / 4096 MB · B = 2 CPU / 2048 MB · C = 1 CPU / 1024 MB, sin swap |
| Concurrencia | 1, 10 y 50 clientes, lazo cerrado |
| Repeticiones | 3 por combinación, 162 corridas en total |
| Ciclo por corrida | `drop_caches` → warmup 60 s → medición 300 s → cooldown 60 s |

## Estructura

```
docker-compose.yml            contenedores con límites cpus / mem_limit / memswap_limit
profiles/                     variables de cada perfil (A, B, C)
synthetic_data_generator.py   generador del dataset
load_data.py                  carga e índices en ambos motores
queries/                      consultas literales del playbook
benchmark_runner.py           ejecuta una corrida y escribe los CSV
run_benchmarks.sh             matriz completa (reanudable)
analyze.py                    consolidación y figuras base
build_report_final.py         figuras y PDF del reporte final
tools/                        capturas, verificación del baseline, planes, E/S
results/                      measurements.csv (esquema del playbook) y CSV auxiliares
evidencias/                   capturas, logs y planes de ejecución
logs/                         logs de la matriz y de los motores
report/                       reporte final (PDF y HTML) y figuras
```

## Reproducir

```bash
python3 synthetic_data_generator.py --n 500000 --out data/orders.jsonl --seed 42
set -a; . profiles/PROFILE_A_BASELINE.env; set +a; docker compose up -d
python3 load_data.py data/orders.jsonl
WARMUP=60 MEASURE=300 COOLDOWN=60 REPS=3 ./run_benchmarks.sh
python3 analyze.py && python3 build_report_final.py
```

Requisitos: Docker con compose, Python 3 con `pymongo`, `psycopg2`, `pandas` y `matplotlib`, y Node con Playwright (para el PDF).

## Resultados principales

- **Q1:** MongoDB fue entre 2.9 y 6.2 veces más rápido con 10 clientes. PostgreSQL vuelca a disco en todas sus corridas (~0.8 GB por consulta) por un plan que ordena documentos JSONB completos; subir `work_mem` no lo evita.
- **Q2:** ninguno de los motores vuelca a disco y las variantes de memoria no cambian el resultado. PostgreSQL es más estable bajo contención; MongoDB se degrada ~9 veces de A a C porque la caché WiredTiger se reduce con el límite de memoria.
- **Estados:** 135 ok, 23 spill, 4 error (PostgreSQL Q1 con 50 clientes, por saturación) y 0 OOM.

Desviaciones declaradas: cgroups v1 en lugar de v2 y lectura directa de contadores del cgroup en lugar de cAdvisor/Prometheus. Las correcciones de datos están en `results/correcciones.csv`.
