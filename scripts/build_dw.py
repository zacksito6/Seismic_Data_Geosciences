import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path

JSON_PATH = Path("system/dist/data/catalogs/ssn-mx/events.json")
DW_PATH = Path("research-data/sismos_dw.sqlite")

def parse_place(place_str):
    m = re.match(r"(\d+(?:\.\d+)?)\s*km\s+al\s+([A-Z]+)\s+de\s+(.+),\s*([A-Z\.]+)$", str(place_str).strip())
    if m:
        return float(m.group(1)), m.group(2), m.group(3).strip(), m.group(4).strip()
    return None, None, str(place_str).strip(), "N/A"

def depth_category(d):
    if d is None: return "Desconocida"
    if d < 70: return "Superficial"
    if d <= 300: return "Intermedio"
    return "Profundo"

print("1. Leyendo events.json...")
with JSON_PATH.open("r", encoding="utf-8") as f:
    payload = json.load(f)

idx = {name: i for i, name in enumerate(payload["fields"])}
rows = payload["rows"]

if DW_PATH.exists():
    DW_PATH.unlink()

conn = sqlite3.connect(DW_PATH)
cur = conn.cursor()
cur.executescript("""
PRAGMA journal_mode = WAL;
PRAGMA synchronous = OFF;

CREATE TABLE dim_tiempo (
    id_tiempo INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha_utc TEXT UNIQUE NOT NULL,
    anio INTEGER NOT NULL,
    mes INTEGER NOT NULL,
    trimestre INTEGER NOT NULL,
    dia_semana INTEGER NOT NULL
);

CREATE TABLE dim_ubicacion (
    id_ubicacion INTEGER PRIMARY KEY AUTOINCREMENT,
    referencia_completa TEXT UNIQUE NOT NULL,
    distancia_km REAL,
    direccion TEXT,
    localidad TEXT,
    estado TEXT
);

CREATE TABLE dim_catalogo (
    id_catalogo INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo_catalogo TEXT UNIQUE NOT NULL,
    institucion TEXT NOT NULL,
    pais TEXT NOT NULL
);

CREATE TABLE dim_estatus (
    id_estatus INTEGER PRIMARY KEY AUTOINCREMENT,
    estatus TEXT UNIQUE NOT NULL
);

CREATE TABLE fact_sismos (
    id_sismo INTEGER PRIMARY KEY AUTOINCREMENT,
    event_key TEXT UNIQUE NOT NULL,
    id_tiempo INTEGER NOT NULL REFERENCES dim_tiempo(id_tiempo),
    id_ubicacion INTEGER NOT NULL REFERENCES dim_ubicacion(id_ubicacion),
    id_catalogo INTEGER NOT NULL REFERENCES dim_catalogo(id_catalogo),
    id_estatus INTEGER NOT NULL REFERENCES dim_estatus(id_estatus),
    hora_utc TEXT NOT NULL,
    magnitud REAL NOT NULL,
    profundidad_km REAL,
    latitud REAL NOT NULL,
    longitud REAL NOT NULL,
    categoria_profundidad TEXT NOT NULL
);
""")

print(f"2. Poblando dimensiones y tabla de hechos ({len(rows):,} registros)...")
cur.execute("INSERT INTO dim_catalogo (codigo_catalogo, institucion, pais) VALUES (?, ?, ?)",
            ("ssn-mx-historical", "Servicio Sismológico Nacional (UNAM)", "México"))
id_cat = cur.lastrowid

tiempo_cache = {}
ubicacion_cache = {}
estatus_cache = {}
fact_batch = []

for r in rows:
    dt = datetime.fromisoformat(r[idx["time"]].replace("Z", "+00:00"))
    fecha = dt.strftime("%Y-%m-%d")
    hora = dt.strftime("%H:%M:%S")

    if fecha not in tiempo_cache:
        trimestre = (dt.month - 1) // 3 + 1
        cur.execute("INSERT INTO dim_tiempo (fecha_utc, anio, mes, trimestre, dia_semana) VALUES (?, ?, ?, ?, ?)",
                    (fecha, dt.year, dt.month, trimestre, dt.weekday()))
        tiempo_cache[fecha] = cur.lastrowid
    id_t = tiempo_cache[fecha]

    place = r[idx["place"]] or "Sin referencia"
    if place not in ubicacion_cache:
        dist, dir_card, loc, est = parse_place(place)
        cur.execute("INSERT INTO dim_ubicacion (referencia_completa, distancia_km, direccion, localidad, estado) VALUES (?, ?, ?, ?, ?)",
                    (place, dist, dir_card, loc, est))
        ubicacion_cache[place] = cur.lastrowid
    id_u = ubicacion_cache[place]

    est_str = r[idx["status"]] or "desconocido"
    if est_str not in estatus_cache:
        cur.execute("INSERT INTO dim_estatus (estatus) VALUES (?)", (est_str,))
        estatus_cache[est_str] = cur.lastrowid
    id_e = estatus_cache[est_str]

    prof = r[idx["depth"]]
    fact_batch.append((
        r[idx["id"]], id_t, id_u, id_cat, id_e,
        hora, r[idx["mag"]], prof, r[idx["latitude"]], r[idx["longitude"]],
        depth_category(prof)
    ))

cur.executemany("""
    INSERT INTO fact_sismos (
        event_key, id_tiempo, id_ubicacion, id_catalogo, id_estatus,
        hora_utc, magnitud, profundidad_km, latitud, longitud, categoria_profundidad
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
""", fact_batch)

print("3. Creando índices analíticos OLAP...")
cur.executescript("""
CREATE INDEX idx_fact_tiempo ON fact_sismos(id_tiempo);
CREATE INDEX idx_fact_ubicacion ON fact_sismos(id_ubicacion);
CREATE INDEX idx_fact_magnitud ON fact_sismos(magnitud);
CREATE INDEX idx_ubicacion_estado ON dim_ubicacion(estado);
CREATE INDEX idx_tiempo_anio ON dim_tiempo(anio);
""")

conn.commit()
conn.close()
print(f"Listo: Data Warehouse creado en {DW_PATH} ({DW_PATH.stat().st_size / (1024*1024):.2f} MB)")
