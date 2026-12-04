import http.server, json, sqlite3, urllib.parse

DB = r"research-data\sismos_dw.sqlite"

HTML = """<!doctype html>
<html lang="es"><head><meta charset="utf-8"><title>Data Warehouse Sísmico</title>
<style>
  body{font-family:system-ui,sans-serif;background:#0f172a;color:#e2e8f0;margin:0;padding:24px}
  .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:16px;margin-bottom:24px}
  .card{background:#1e293b;padding:16px;border-radius:10px;border:1px solid #334155}
  .card h3{margin:0 0 6px;font-size:13px;color:#94a3b8;text-transform:uppercase}
  .card p{margin:0;font-size:26px;font-weight:700;color:#38bdf8}
  textarea{width:100%;height:95px;background:#020617;color:#a5f3fc;border:1px solid #334155;border-radius:8px;padding:10px;font-family:monospace;font-size:14px}
  button{background:#0284c7;color:#fff;border:none;padding:10px 18px;border-radius:8px;font-weight:600;cursor:pointer;margin:10px 4px 20px 0}
  button.preset{background:#334155}
  table{width:100%;border-collapse:collapse;background:#1e293b;border-radius:8px;overflow:hidden}
  th,td{padding:10px 12px;text-align:left;border-bottom:1px solid #334155;font-size:14px}
  th{background:#020617;color:#38bdf8}
</style></head><body>
<h1>Data Warehouse Sísmico (Esquema en Estrella)</h1>
<div class="grid" id="kpis"></div>
<div>
  <button class="preset" onclick="setQ('SELECT u.estado, COUNT(*) AS total_sismos, ROUND(AVG(f.magnitud),2) AS mag_promedio, MAX(f.magnitud) AS mag_max FROM fact_sismos f JOIN dim_ubicacion u ON f.id_ubicacion=u.id_ubicacion GROUP BY u.estado ORDER BY total_sismos DESC LIMIT 12')">Top Estados</button>
  <button class="preset" onclick="setQ('SELECT t.anio, COUNT(*) AS total_sismos, ROUND(AVG(f.profundidad_km),1) AS prof_promedio_km, MAX(f.magnitud) AS mag_max FROM fact_sismos f JOIN dim_tiempo t ON f.id_tiempo=t.id_tiempo GROUP BY t.anio ORDER BY t.anio DESC')">Sismos por Año</button>
  <button class="preset" onclick="setQ('SELECT f.categoria_profundidad, COUNT(*) AS total, ROUND(AVG(f.magnitud),2) AS mag_prom FROM fact_sismos f GROUP BY f.categoria_profundidad ORDER BY total DESC')">Por Profundidad</button>
  <button class="preset" onclick="setQ('SELECT t.fecha_utc, f.hora_utc, f.magnitud, f.profundidad_km, u.referencia_completa FROM fact_sismos f JOIN dim_tiempo t ON f.id_tiempo=t.id_tiempo JOIN dim_ubicacion u ON f.id_ubicacion=u.id_ubicacion ORDER BY f.magnitud DESC LIMIT 15')">Top 15 Mayor Magnitud</button>
</div>
<textarea id="sql">SELECT u.estado, COUNT(*) AS total_sismos, ROUND(AVG(f.magnitud),2) AS mag_promedio, MAX(f.magnitud) AS mag_max FROM fact_sismos f JOIN dim_ubicacion u ON f.id_ubicacion=u.id_ubicacion GROUP BY u.estado ORDER BY total_sismos DESC LIMIT 12</textarea><br>
<button onclick="run()">Ejecutar Consulta OLAP</button>
<div id="out"></div>
<script>
function setQ(q){document.getElementById('sql').value=q;run();}
async function run(){
  const q=document.getElementById('sql').value;
  const r=await fetch('/query?sql='+encodeURIComponent(q));
  const d=await r.json();
  if(d.error){document.getElementById('out').innerHTML='<p style="color:#f87171">'+d.error+'</p>';return;}
  let h='<table><thead><tr>'+d.cols.map(c=>'<th>'+c+'</th>').join('')+'</tr></thead><tbody>';
  h+=d.rows.map(row=>'<tr>'+row.map(v=>'<td>'+(v??'')+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
  document.getElementById('out').innerHTML=h;
}
fetch('/kpis').then(r=>r.json()).then(k=>{
  document.getElementById('kpis').innerHTML=Object.entries(k).map(([t,v])=>`<div class="card"><h3>${t}</h3><p>${v}</p></div>`).join('');
  run();
});
</script></body></html>"""

class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        conn = sqlite3.connect(DB)
        if u.path == "/":
            self.send_response(200); self.send_header("Content-Type","text/html; charset=utf-8"); self.end_headers()
            self.wfile.write(HTML.encode())
        elif u.path == "/kpis":
            k = {
                "Hechos (fact_sismos)": f"{conn.execute('SELECT COUNT(*) FROM fact_sismos').fetchone()[0]:,}",
                "Dim Tiempo (días)": f"{conn.execute('SELECT COUNT(*) FROM dim_tiempo').fetchone()[0]:,}",
                "Dim Ubicación (lugares)": f"{conn.execute('SELECT COUNT(*) FROM dim_ubicacion').fetchone()[0]:,}",
                "Magnitud Máxima": conn.execute("SELECT MAX(magnitud) FROM fact_sismos").fetchone()[0]
            }
            self.send_response(200); self.send_header("Content-Type","application/json"); self.end_headers()
            self.wfile.write(json.dumps(k).encode())
        elif u.path == "/query":
            q = urllib.parse.parse_qs(u.query).get("sql",[""])[0]
            try:
                cur = conn.execute(q)
                cols = [d[0] for d in cur.description]
                rows = cur.fetchall()
                res = {"cols": cols, "rows": rows}
            except Exception as e:
                res = {"error": str(e)}
            self.send_response(200); self.send_header("Content-Type","application/json"); self.end_headers()
            self.wfile.write(json.dumps(res).encode())
        conn.close()
    def log_message(self, *a): pass

print("Visor Data Warehouse activo en http://127.0.0.1:8899/")
http.server.HTTPServer(("127.0.0.1", 8899), H).serve_forever()
