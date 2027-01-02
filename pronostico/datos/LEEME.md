# Datos del pronóstico

- `hidro_historico.csv`: alturas y caudales diarios (00 h) del INA/Prefectura. Se actualiza solo.
- `lluvia_cuencas.csv`: lluvia diaria promedio por cuenca (ERA5 hasta oct-2026, después análisis GFS/ECMWF). Se actualiza solo y **no pisa valores existentes**, así que se puede corregir a mano con lluvia medida.
- `cuencas.json`: puntos de cada cuenca.

## Correcciones con lluvia medida
- 13/12/2026, cuenca Chaco_E (bajo Bermejo / riachos, este del Chaco): 135,7 mm (promedio de estaciones APA, MPDES, SMN y Red Comunitaria de Bermejo, ventana 09 h 13/12 – 09 h 14/12). GFS/ECMWF estimaban 21 mm.
- 13–18/12/2026: PR_medio, PY_medio, Iguazu y Chaco_E (18/12) corregidas con lluvia SYNOP de Ogimet (Resistencia, Corrientes, Posadas, Encarnación, Oberá, Asunción, Concepción, Formosa, P. J. Caballero, Iguazú Aero). Mezcla 70 % estaciones / 30 % modelo con 3 o más estaciones; 50/50 con 1–2.
- 19/12/2026: caudal Yacyretá 38.800 m³/s (afluente previsto por la EBY, resumen ejecutivo N° 6176; el embalse viene bajando, así que lo erogado es igual o mayor).
- 19–20/12/2026: lluvia corregida con Ogimet (poca lluvia; Concepción 164 mm el 19/12).
- 21/12/2026: caudal Yacyretá 37.900 m³/s (erogado, reporte diario INA). EBY prevé afluencia en descenso: 39.800 hoy y 39.000–35.000 los próximos días.
- 23/12/2026: fila manual con el parte de Prefectura de las 08–10 h (se reemplaza con el dato oficial del INA).
- 25/12/2026: fila manual con el parte de Prefectura de las 08–09 h (se reemplaza con el dato oficial del INA).
- 28/12/2026: fila manual con el parte de Prefectura de las 09–10 h (se reemplaza con el dato oficial del INA).
- 29/12/2026: fila manual con el parte de Prefectura de las 06 h (se reemplaza con el dato oficial del INA).
- 30/12/2026: fila manual con el parte de Prefectura de las 08–09 h (se reemplaza con el dato oficial del INA).
- 31/12/2026: fila manual con el parte de Prefectura de las 06 h (se reemplaza con el dato oficial del INA).
- PY_medio 29/12 = 14 mm y 30/12 = 45 mm: corregido con SYNOP (Pilar 69/71, Concepción 0/68, Mcal. Estigarribia 0/41, Formosa 7/31, Asunción 0/22). El análisis de modelos daba 2 y 10 mm.
- 01/01/2027: fila manual con el parte de Prefectura de la noche (18–21 h), se reemplaza con el dato oficial del INA.
