# Datos del pronóstico

- `hidro_historico.csv`: alturas y caudales diarios (00 h) del INA/Prefectura. Se actualiza solo.
- `lluvia_cuencas.csv`: lluvia diaria promedio por cuenca (ERA5 hasta oct-2026, después análisis GFS/ECMWF). Se actualiza solo y **no pisa valores existentes**, así que se puede corregir a mano con lluvia medida.
- `cuencas.json`: puntos de cada cuenca.

## Correcciones con lluvia medida
- 13/12/2026, cuenca Chaco_E (bajo Bermejo / riachos, este del Chaco): 135,7 mm (promedio de estaciones APA, MPDES, SMN y Red Comunitaria de Bermejo, ventana 09 h 13/12 – 09 h 14/12). GFS/ECMWF estimaban 21 mm.
