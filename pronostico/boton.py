"""Agrega el botón 'Pronóstico Barranqueras' al encabezado de index.html (idempotente)."""
from pathlib import Path
p = Path(__file__).resolve().parent.parent / "index.html"
s = p.read_text(encoding="utf-8")
MARCA = 'id="btn-pronostico"'
if MARCA in s:
    print("ya estaba"); raise SystemExit
BTN = ('<a id="btn-pronostico" href="./pronostico.html" style="font-family:var(--ff-cond);font-size:14px;font-weight:700;'
       'letter-spacing:.08em;color:#fff;background:#7A6BD6;text-decoration:none;padding:8px 16px;border-radius:999px;'
       'white-space:nowrap">PRONÓSTICO DE ALTURAS →</a>')
ANCLA = '<div class="hdr-right">'
if ANCLA not in s:
    print("no encontré el encabezado"); raise SystemExit(1)
s = s.replace(ANCLA, BTN + ANCLA, 1)
p.write_text(s, encoding="utf-8"); print("botón agregado")
