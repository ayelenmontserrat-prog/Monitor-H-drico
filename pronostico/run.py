"""Pronóstico de altura del río Paraná en Barranqueras a 7 días.

Corre una vez por día (GitHub Actions). Pasos:
1. Actualiza las series de alturas/caudales del INA (últimos 90 días) sobre el histórico guardado.
2. Actualiza la lluvia por cuenca (ERA5 + análisis reciente de Open-Meteo) y baja el pronóstico GFS/ECMWF.
3. Entrena dos modelos (solo ríos / ríos + lluvia pronosticada) y escribe pronostico.json.
"""
import io, json, time, datetime as dt
from pathlib import Path
import numpy as np, pandas as pd, requests, lightgbm as lgb
from sklearn.linear_model import Ridge

BASE = Path(__file__).resolve().parent
DATOS = BASE / "datos"
SALIDA = BASE.parent / "pronostico.json"
TZ = "America/Argentina/Cordoba"
INA = "https://alerta.ina.gob.ar/pub/datos/datos"
# columna: (siteCode, varId)   varId 2 = altura, 4 = caudal
SERIES = {"H_Barr": (20, 2), "H_Ctes": (19, 2), "H_PPatria": (18, 2), "H_Itati": (17, 2),
          "H_Ituz": (15, 2), "Q_YacEf": (88, 4), "H_Pilco": (55, 2), "H_PIguazu": (9, 2), "H_Posadas": (14, 2),
          "H_Bermejo": (58, 2), "H_Formosa": (57, 2)}
LP_ULTIMA = None  # (fecha_hora, altura) última lectura horaria de Las Palmas
LP_SITE = 6511   # Paraguay - Las Palmas (RHN, horaria): se toma el promedio de 07 a 09 h
ALERTA, EVAC = 6.00, 6.50
HORIZ = range(1, 15)          # 14 días (el INA publica semana 1 y semana 2)
S = requests.Session(); S.headers["User-Agent"] = "monitor-hidrico-nea"


def get(url, **kw):
    for i in range(4):
        try:
            r = S.get(url, timeout=180, **kw); r.raise_for_status(); return r
        except Exception as e:
            if i == 3: raise
            time.sleep(20 * (i + 1))


def actualizar_hidro(hoy):
    H = pd.read_csv(DATOS / "hidro_historico.csv", index_col=0, parse_dates=True)
    ini = (hoy - dt.timedelta(days=90)).isoformat()
    for col, (site, var) in SERIES.items():
        url = f"{INA}&timeStart={ini}&timeEnd={(hoy + dt.timedelta(days=1)).isoformat()}&siteCode={site}&varId={var}&format=csv"
        lines = [l for l in get(url).text.splitlines() if l[:1].isdigit()]
        if not lines: print("sin datos", col); continue
        d = pd.read_csv(io.StringIO("\n".join(lines)), header=None)
        s = pd.Series(d[3].values, index=pd.to_datetime(d[1]).dt.normalize()).groupby(level=0).mean()
        H = H.reindex(H.index.union(s.index)); H.loc[s.index, col] = s.values
    try:
        url = f"{INA}&timeStart={ini}&timeEnd={(hoy + dt.timedelta(days=1)).isoformat()}&siteCode={LP_SITE}&varId=2&format=csv"
        lines = [l for l in get(url).text.splitlines() if l[:1].isdigit()]
        d = pd.read_csv(io.StringIO("\n".join(lines)), header=None)
        t = pd.to_datetime(d[1]); v = pd.Series(d[3].values, index=t)
        global LP_ULTIMA
        LP_ULTIMA = (v.index[-1], float(v.iloc[-1])) if len(v) else None
        v = v[(v.index.hour >= 7) & (v.index.hour <= 9)]
        s = v.groupby(v.index.normalize()).mean()
        H = H.reindex(H.index.union(s.index)); H.loc[s.index, "H_LP"] = s.values
    except Exception as e:
        print("Las Palmas sin datos:", str(e)[:100])
    H = H.sort_index().asfreq("D")
    H.to_csv(DATOS / "hidro_historico.csv", float_format="%.3f")
    return H


FUT = DATOS / "lluvia_pronostico.csv"


def lluvia(hoy):
    try:
        R, fut = lluvia_api(hoy)
        pd.concat({b: pd.DataFrame(v) for b, v in fut.items()}, axis=1).to_csv(FUT, float_format="%.2f")
        return R, fut
    except Exception as e:                                   # Open-Meteo caído o limitando: usar el último pronóstico guardado
        print("Open-Meteo no respondió, uso el último pronóstico de lluvia guardado:", str(e)[:120])
        R = pd.read_csv(DATOS / "lluvia_cuencas.csv", index_col=0, parse_dates=True).asfreq("D")
        F = pd.read_csv(FUT, index_col=0, header=[0, 1], parse_dates=True)
        F = F[F.index >= pd.Timestamp(hoy)]
        fut = {b: {c: F[(b, c)] for c in F[b].columns} for b in F.columns.get_level_values(0).unique()}
        for b in fut:
            if b not in R: continue
        return R, fut


def lluvia_api(hoy):
    R = pd.read_csv(DATOS / "lluvia_cuencas.csv", index_col=0, parse_dates=True)
    B = json.load(open(DATOS / "cuencas.json"))
    rec, fut = {}, {}
    for b, pts in B.items():
        lat = ",".join(str(p[0]) for p in pts); lon = ",".join(str(p[1]) for p in pts)
        # análisis reciente (últimos 60 días) + pronóstico 8 días, GFS y ECMWF
        js = {}
        for m in ["gfs_seamless", "ecmwf_ifs025"]:
            j = get("https://api.open-meteo.com/v1/forecast", params=dict(latitude=lat, longitude=lon, daily="precipitation_sum",
                    models=m, past_days=10, forecast_days=15, timezone=TZ)).json()
            j = j if isinstance(j, list) else [j]
            js[m] = pd.Series(np.nanmean(np.array([x["daily"]["precipitation_sum"] for x in j], dtype=float), 0),
                              index=pd.to_datetime(j[0]["daily"]["time"]))
            time.sleep(2)
        prom = pd.concat(js, axis=1).mean(axis=1)
        rec[b] = prom[prom.index < pd.Timestamp(hoy)]
        fut[b] = {"prom": prom[prom.index >= pd.Timestamp(hoy)], **{m: js[m][js[m].index >= pd.Timestamp(hoy)] for m in js}}
    # el histórico ERA5 manda; los días que faltan se completan con el análisis reciente
    Rr = pd.DataFrame(rec)
    R = R.reindex(R.index.union(Rr.index))
    R = R.fillna(Rr.reindex(R.index))
    R.to_csv(DATOS / "lluvia_cuencas.csv", float_format="%.2f")
    return R.asfreq("D"), fut


def feats(D):
    X = pd.DataFrame(index=D.index)
    for c, lags in [("H_Barr", [0, 1, 2, 3, 5, 7]), ("H_Ctes", [0, 1, 3]), ("H_PPatria", [0, 1, 3]), ("H_Itati", [0, 1, 3]),
                    ("H_Ituz", [0, 1, 2, 3, 5]), ("Q_YacEf", [0, 1, 2, 3, 5, 7]), ("H_Pilco", [0, 1, 3, 7]),
                    ("H_PIguazu", [0, 1, 2, 3, 5]), ("H_Posadas", [0, 1, 3])]:
        for l in lags: X[f"{c}_l{l}"] = D[c].shift(l)
    for c in ["H_Barr", "H_Ituz", "H_Pilco", "H_PIguazu", "H_Posadas"]:
        for k in [1, 3, 7]: X[f"d{k}_{c}"] = D[c] - D[c].shift(k)
    X["dQ_Yac3"] = D["Q_YacEf"] - D["Q_YacEf"].shift(3); X["dQ_Yac7"] = D["Q_YacEf"] - D["Q_YacEf"].shift(7)
    doy = D.index.dayofyear; X["sin"] = np.sin(2 * np.pi * doy / 365.25); X["cos"] = np.cos(2 * np.pi * doy / 365.25)
    return X


def rain_past(R):
    P = pd.DataFrame(index=R.index)
    for b in R:
        for w in [3, 7, 15, 30]: P[f"P{w}_{b}"] = R[b].rolling(w).sum()
    return P


def rain_fut(R, k):
    return pd.DataFrame({f"F_{b}": sum(R[b].shift(-i) for i in range(1, k + 1)) for b in R}, index=R.index)


def modelos():
    return (Ridge(1.0), lgb.LGBMRegressor(n_estimators=600, learning_rate=0.03, num_leaves=31, min_child_samples=30,
                                          subsample=0.8, subsample_freq=1, colsample_bytree=0.8, verbose=-1))


def pronosticar(X, y, x0, H):
    """Ajusta con datos hasta 2017 para estimar errores (rango 80% en aguas altas) y con todo para pronosticar."""
    ok = X.notna().all(1) & y.notna() & (X.index >= "1995-01-01")
    tr, te = ok & (X.index < "2018-01-01"), ok & (X.index >= "2018-01-01")
    r, g = modelos(); r.fit(X[tr], y[tr]); g.fit(X[tr], y[tr])
    e = y[te] - (r.predict(X[te]) + g.predict(X[te])) / 2
    e_alta = e[H.reindex(e.index) >= 5]
    lo, hi = np.quantile(e_alta, [0.1, 0.9]); mae = float(np.mean(np.abs(e)))
    r, g = modelos(); r.fit(X[ok], y[ok]); g.fit(X[ok], y[ok])
    p = (r.predict(x0)[0] + g.predict(x0)[0]) / 2
    return p, lo, hi, mae


HIST = DATOS / "historial_pronosticos.csv"
VENTANA_DIAS, MIN_CASOS, TOPE = 10, 3, 0.40


def correccion(H, hoy_dato):
    """Sesgo y dispersión recientes del modelo (crudo) por escenario y días de anticipación."""
    if not HIST.exists(): return {}
    h = pd.read_csv(HIST, parse_dates=["dato", "fecha"])
    h = h[(h.dato < hoy_dato) & (h.dato >= hoy_dato - pd.Timedelta(days=VENTANA_DIAS))]
    h["obs"] = H.reindex(h.fecha).values
    h = h.dropna(subset=["obs"]); h["err"] = h.altura - h.obs
    out = {}
    for (esc, k), g in h.groupby(["esc", "dias"]):
        n = len(g)
        if n < MIN_CASOS: continue
        w = 0.5 ** ((hoy_dato - g.dato).dt.days / 3.0)      # los errores recientes pesan más (vida media 3 días)
        m = float(np.average(g.err, weights=w))
        peso = n / (n + 2)                                  # con pocos casos se corrige menos
        sesgo = float(np.clip(m * peso, -TOPE, TOPE))
        if k >= 5:
            # a 5+ días el error reciente vino de lluvia subestimada y de subas de Yacyretá sin aviso;
            # como ahora la lluvia medida se carga en el modelo, se corrige solo la mitad y con tope de 15 cm
            sesgo = float(np.clip(sesgo * 0.5, -0.15, 0.15))
        disp = float(np.sqrt(np.average((g.err - m) ** 2, weights=w) + (m - sesgo) ** 2))
        out[(esc, int(k))] = dict(sesgo=sesgo, disp=disp, n=n)
    return out


def guardar_historial(dato, emitido, crudos):
    filas = [dict(emitido=emitido, dato=dato, esc=esc, fecha=e["fecha"], dias=e["dias"], altura=e["altura"], min=e["min"], max=e["max"])
             for esc, v in crudos.items() for e in v]
    nuevo = pd.DataFrame(filas)
    if HIST.exists():
        viejo = pd.read_csv(HIST)
        nuevo = pd.concat([viejo[viejo.dato != dato], nuevo])
    nuevo.sort_values(["dato", "esc", "fecha"]).to_csv(HIST, index=False)


LECT = DATOS / "lectura_reciente.json"
HORA_DATO = 8   # el valor diario que publica el INA coincide con la lectura de Prefectura de las 08 h


def ajuste_lectura(t0, h0, serie):
    """Si hay una lectura de Barranqueras posterior a las 00 h del último dato, compara con la trayectoria
    pronosticada a esa hora y corrige los primeros días (100 % día 1, 50 % día 2, 25 % día 3)."""
    if not LECT.exists(): return None
    L = json.load(open(LECT))
    t = pd.Timestamp(L["fecha_hora"])
    base = t0 + pd.Timedelta(hours=HORA_DATO)            # el dato diario del INA corresponde a la lectura de las 08 h
    if not (base < t < base + pd.Timedelta(days=1)) or not serie: return None
    frac = (t - base) / pd.Timedelta(days=1)
    esperado = h0 + (serie[0]["altura"] - h0) * frac
    desvio = L["altura"] - esperado
    return dict(fecha_hora=L["fecha_hora"], altura=L["altura"], esperado=round(esperado, 2), desvio=desvio)


def lectura_py(nombre, t0, h0, serie):
    """Lectura intradiaria (posterior a las 08 h del último dato) para Bermejo o Las Palmas.
    Las Palmas la toma sola de los datos horarios del INA; Bermejo, de lectura_reciente.json (clave "bermejo").
    Corrige 100 % el día 1, 50 % el día 2 y 25 % el día 3."""
    L = None
    if nombre == "laspalmas" and LP_ULTIMA: L = dict(fecha_hora=str(LP_ULTIMA[0])[:16], altura=LP_ULTIMA[1])
    elif LECT.exists(): L = json.load(open(LECT)).get(nombre)
    if not L or not serie: return {}
    t = pd.Timestamp(L["fecha_hora"]); base = t0 + pd.Timedelta(hours=HORA_DATO)
    if not (base + pd.Timedelta(hours=2) <= t < base + pd.Timedelta(days=1)): return {}
    frac = (t - base) / pd.Timedelta(days=1)
    esperado = h0 + (serie[0]["altura"] - h0) * frac
    dv = float(np.clip(L["altura"] - esperado, -0.3, 0.3))
    for e in serie:
        w = {1: 1.0, 2: 0.5, 3: 0.25}.get(e["dias"], 0)
        if w: e.update(altura=round(e["altura"] + w * dv, 2), min=round(e["min"] + w * dv, 2), max=round(e["max"] + w * dv, 2))
    return dict(fecha_hora=L["fecha_hora"], altura=L["altura"], esperado=round(esperado, 2), desvio_cm=round(dv * 100))


PY_EST = {"bermejo": dict(nombre="Puerto Bermejo", rio="Paraguay", alerta=6.50, evacuacion=7.00, col="H_Bermejo"),
          "laspalmas": dict(nombre="Las Palmas", rio="Paraguay", alerta=6.50, evacuacion=7.00, col="H_LP")}


def feats_py(D):
    T = "H_Bermejo"; X = pd.DataFrame(index=D.index)
    for c, lags in [(T, [0, 1, 2, 3, 5, 7]), ("H_Formosa", [0, 1, 3]), ("H_Pilco", [0, 1, 3, 7]), ("H_Barr", [0, 1, 3]), ("Q_YacEf", [0, 3, 7])]:
        for l in lags: X[f"{c}_l{l}"] = D[c].shift(l)
    for c in [T, "H_Formosa", "H_Pilco", "H_Barr"]:
        for k in [1, 3]: X[f"d{k}_{c}"] = D[c] - D[c].shift(k)
    doy = D.index.dayofyear; X["sin"] = np.sin(2 * np.pi * doy / 365.25); X["cos"] = np.cos(2 * np.pi * doy / 365.25)
    return X


def guardar_estacion(clave, cfg, t0, h0, filas, Dobs, emitido, lect, nota):
    obs = Dobs.loc[t0 - pd.Timedelta(days=20):t0].dropna()
    res = dict(estacion=cfg["nombre"], rio=cfg["rio"], alerta=cfg["alerta"], evacuacion=cfg["evacuacion"], emitido=emitido,
               ultimo_dato=t0.date().isoformat(), ultima_altura=round(float(h0), 2), nota=nota,
               observado=[dict(fecha=i.date().isoformat(), altura=round(float(v), 2)) for i, v in obs.items()],
               escenarios=dict(con_lluvia=filas), etiquetas=dict(con_lluvia="Pronóstico"))
    if lect: res["lectura"] = lect
    json.dump(res, open(BASE.parent / f"pronostico_{clave}.json", "w"), ensure_ascii=False, indent=1)


def pronostico_paraguay(Draw, D, RR, barr, emitido):
    """Puerto Bermejo: modelo propio. Las Palmas: encadenada a Barranqueras y Bermejo."""
    cuencas = [b for b in ["PY_medio", "PY_alto", "Chaco_E"] if b in RR]
    RP = RR[cuencas]
    # --- Puerto Bermejo ---
    B = D["H_Bermejo"]; tB = Draw["H_Bermejo"].last_valid_index()
    X0 = feats_py(D); idx = X0.index.union(RP.index)
    XP = pd.concat([X0.reindex(idx), rain_past(RP).reindex(idx)], axis=1)
    fb = []
    for k in HORIZ:
        y = (B.shift(-k) - B).reindex(idx); X = pd.concat([XP, rain_fut(RP, k).reindex(idx)], axis=1)
        x0 = X.loc[[tB]]
        if x0.isna().any(axis=None): continue
        p, lo, hi, mae = pronosticar(X, y, x0, B)
        b0 = float(B[tB])
        fb.append(dict(fecha=(tB + pd.Timedelta(days=k)).date().isoformat(), dias=k, altura=round(b0 + p, 2), min=round(b0 + p + lo, 2), max=round(b0 + p + hi, 2), error_medio_cm=round(mae * 100)))
    # días 1 a 3: el modelo de Bermejo es débil a muy corto plazo, se combina con la tendencia reciente,
    # amortiguada según cuánto se frena la suba (último cambio diario / anterior)
    ob = Draw["H_Bermejo"].dropna()
    ult = ob[ob.index > tB - pd.Timedelta(days=4)]
    if len(ult) >= 3:
        dd = ult.diff().dropna()
        d1 = float(dd.iloc[-1]); d0 = float(dd.iloc[-2]) if len(dd) > 1 else d1
        r = float(np.clip(d1 / d0, 0, 1)) if d0 * d1 > 0 else 0.5
        d1 = float(np.clip(d1, -0.4, 0.4))
        for e in fb:
            w = {1: 0.7, 2: 0.5, 3: 0.3}.get(e["dias"], 0)
            if w:
                t = float(B[tB]) + sum(d1 * r ** j for j in range(1, e["dias"] + 1)); dlt = w * (t - e["altura"])
                e.update(altura=round(e["altura"] + dlt, 2), min=round(e["min"] + dlt, 2), max=round(e["max"] + dlt, 2))
    lect_b = lectura_py("bermejo", tB, float(B[tB]), fb)
    guardar_estacion("bermejo", PY_EST["bermejo"], tB, B[tB], fb, Draw["H_Bermejo"], emitido, lect_b,
                     "Modelo propio entrenado con alturas de Prefectura desde 1990 (Bermejo, Formosa, Pilcomayo), Barranqueras, Yacyretá y lluvia en las cuencas del Paraguay y el este del Chaco.")
    # --- Las Palmas (encadenada) ---
    L = Draw["H_LP"]; tL = L.last_valid_index()
    if tL is None or not fb: return
    def serie(obs, pron):
        s = obs.dropna().copy()
        for e in pron: s.loc[pd.Timestamp(e["fecha"])] = e["altura"]
        return s.sort_index()
    def semi(pron):
        return {pd.Timestamp(e["fecha"]): (e["max"] - e["min"]) / 2 for e in pron}
    SB, SBa = serie(Draw["H_Bermejo"], fb), serie(Draw["H_Barr"], barr)
    hB, hBa = semi(fb), semi(barr)
    Di = D.loc["2023-02-01":]
    fl = []
    for k in HORIZ:
        d = pd.DataFrame({"LP": Di["H_LP"].shift(-k) - Di["H_LP"], "B": Di["H_Bermejo"].shift(-k) - Di["H_Bermejo"],
                          "Ba": Di["H_Barr"].shift(-k) - Di["H_Barr"]}).dropna()
        if len(d) < 200: continue
        A = np.c_[d.B, d.Ba, np.ones(len(d))]; coef, *_ = np.linalg.lstsq(A, d.LP.values, rcond=None)
        r = d.LP.values - A @ coef; sd = float(np.std(r)); mae_r = float(np.mean(np.abs(r)))
        f = tL + pd.Timedelta(days=k)
        if f not in SB.index or f not in SBa.index or tL not in SB.index or tL not in SBa.index: continue
        dl = coef[0] * (SB[f] - SB[tL]) + coef[1] * (SBa[f] - SBa[tL]) + coef[2]
        a = float(L[tL]) + dl
        half = 1.28 * sd + abs(coef[0]) * hB.get(f, 0) + abs(coef[1]) * hBa.get(f, 0)
        err = np.sqrt(mae_r ** 2 + (coef[0] * hB.get(f, 0) / 1.28) ** 2 + (coef[1] * hBa.get(f, 0) / 1.28) ** 2)
        fl.append(dict(fecha=f.date().isoformat(), dias=k, altura=round(a, 2), min=round(a - half, 2), max=round(a + half, 2), error_medio_cm=round(err * 100)))
    lect_l = lectura_py("laspalmas", tL, float(L[tL]), fl)
    guardar_estacion("laspalmas", PY_EST["laspalmas"], tL, L[tL], fl, Draw["H_LP"], emitido, lect_l,
                     "Pronóstico encadenado: la variación de Las Palmas se calcula con la de Barranqueras (efecto de remanso del Paraná) y la de Puerto Bermejo, ajustada con los datos horarios de Las Palmas desde 2023.")


def main():
    hoy = dt.datetime.now(dt.timezone(dt.timedelta(hours=-3))).date()
    D = actualizar_hidro(hoy)
    Draw = D.copy()
    for c in D: D[c] = D[c].interpolate(limit=3, limit_area="inside")
    # si a una estación de aguas arriba le falta el dato del día, se usa el último disponible (hasta 2 días)
    ultimo = D["H_Barr"].last_valid_index()
    for c in D:
        if c != "H_Barr": D.loc[:ultimo, c] = D.loc[:ultimo, c].ffill(limit=2)
    R, fut = lluvia(hoy)
    X0 = feats(D); H = D["H_Barr"]
    t0 = X0.dropna().index.max()                      # último día con dato en Barranqueras (y aguas arriba)
    # lluvia: histórico + pronóstico (promedio GFS/ECMWF) para armar acumulados futuros
    F = pd.DataFrame({b: fut[b]["prom"] for b in fut})
    R2 = pd.concat([R[R.index < F.index.min()], F]).asfreq("D")
    idx = X0.index.union(R2.index)
    XP = pd.concat([X0.reindex(idx), rain_past(R2).reindex(idx)], axis=1)
    out = {"solo_rios": [], "con_lluvia": []}
    for k in HORIZ:
        y = (H.shift(-k) - H).reindex(idx)
        fecha = (t0 + pd.Timedelta(days=k)).date().isoformat()
        for nombre, X in [("solo_rios", X0.reindex(idx)), ("con_lluvia", pd.concat([XP, rain_fut(R2, k).reindex(idx)], axis=1))]:
            x0 = X.loc[[t0]]
            if x0.isna().any(axis=None): continue
            p, lo, hi, mae = pronosticar(X, y, x0, H)
            h0 = float(H[t0])
            out[nombre].append(dict(fecha=fecha, dias=k, altura=round(h0 + p, 2), min=round(h0 + p + lo, 2),
                                    max=round(h0 + p + hi, 2), error_medio_cm=round(mae * 100)))
    # --- corrección por errores recientes y rango ensanchado ---
    emitido = dt.datetime.now(dt.timezone(dt.timedelta(hours=-3))).strftime("%Y-%m-%d %H:%M")
    guardar_historial(t0.date().isoformat(), emitido, out)
    C = correccion(H, t0)
    corr_info = {}
    for nombre, v in out.items():
        for e in v:
            c = C.get((nombre, e["dias"]))
            if not c: continue
            a = e["altura"] - c["sesgo"]
            half_lo, half_hi = e["altura"] - e["min"], e["max"] - e["altura"]
            ext = 1.28 * c["disp"]
            e.update(altura=round(a, 2), min=round(a - max(half_lo, ext), 2), max=round(a + max(half_hi, ext), 2))
            if nombre == "con_lluvia": corr_info[e["dias"]] = dict(sesgo_cm=round(c["sesgo"] * 100), n=c["n"])
    lect = {}
    for nombre, v in out.items():
        a = ajuste_lectura(t0, float(H[t0]), v)
        if not a: continue
        for e in v:
            f = {1: 1.0, 2: 0.5, 3: 0.25}.get(e["dias"], 0)
            if f: e.update(altura=round(e["altura"] + f * a["desvio"], 2), min=round(e["min"] + f * a["desvio"], 2), max=round(e["max"] + f * a["desvio"], 2))
        if nombre == "con_lluvia": lect = dict(a, desvio_cm=round(a["desvio"] * 100)); lect.pop("desvio")
    obs = H.loc[t0 - pd.Timedelta(days=20):t0].dropna()
    res = dict(
        estacion="Barranqueras", rio="Paraná", alerta=ALERTA, evacuacion=EVAC,
        emitido=emitido, correccion=corr_info, lectura=lect,
        ultimo_dato=t0.date().isoformat(), ultima_altura=round(float(H[t0]), 2),
        observado=[dict(fecha=i.date().isoformat(), altura=round(float(v), 2)) for i, v in obs.items()],
        escenarios=out,
        lluvia_7d_mm={b: dict(promedio=round(float(fut[b]["prom"].iloc[:7].sum())),
                              gfs=round(float(fut[b]["gfs_seamless"].iloc[:7].sum())),
                              ecmwf=round(float(fut[b]["ecmwf_ifs025"].iloc[:7].sum()))) for b in fut},
    )
    json.dump(res, open(SALIDA, "w"), ensure_ascii=False, indent=1)
    try:
        pronostico_paraguay(Draw, D, R2, out["con_lluvia"], emitido)
    except Exception as e:
        print("No se pudo pronosticar el Paraguay:", e)
    print(json.dumps(res["escenarios"], indent=1))


if __name__ == "__main__":
    main()
