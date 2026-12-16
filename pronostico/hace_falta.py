"""Sale con código 0 si hay que correr el pronóstico (no hay uno de hoy con el dato de hoy)."""
import json, datetime as dt, sys
from pathlib import Path
ahora = dt.datetime.now(dt.timezone(dt.timedelta(hours=-3)))
try:
    j = json.load(open(Path(__file__).resolve().parent.parent / "pronostico.json"))
    emitido = dt.datetime.strptime(j["emitido"], "%Y-%m-%d %H:%M").replace(tzinfo=ahora.tzinfo)
except Exception:
    sys.exit(0)
hoy = ahora.date().isoformat()
if j.get("manual") and ahora.hour >= 8: print("hay un ajuste manual: correr el modelo con datos del día"); sys.exit(0)
if j["ultimo_dato"] >= hoy: print("ya hay pronóstico con el dato de hoy"); sys.exit(1)
if ahora.hour < 8: print("todavía no es hora (el dato de las 00 h llega a la mañana)"); sys.exit(1)
if (ahora - emitido).total_seconds() < 3 * 3600: print("se intentó hace menos de 3 h"); sys.exit(1)
print("hace falta correr"); sys.exit(0)
