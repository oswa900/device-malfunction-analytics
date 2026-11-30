# Documentación técnica

> **Estado:** todo el proceso se probó con datos sintéticos. **Falta la descarga
> real de openFDA**, que requiere una clave gratuita. Para instalar y ejecutar el
> proyecto, consulta el [README](../README.md).

## 1. Fuente de datos

El **30 de noviembre de 2026** se consultó la API de reportes de dispositivos
médicos de openFDA:

| Dato | Resultado |
|---|---:|
| Reportes totales | 26,849,547 |
| Reportes de fallas (`Malfunction`) | 16,796,984 |
| Todos los reportes recibidos en 2024 | 2,627,151 |

También se encontró lo siguiente:

- Las primeras consultas, de un reporte, funcionaron sin clave. Una consulta de
  1,000 reportes devolvió el error 403 `API_KEY_MISSING`. La documentación indica
  que **se necesita una clave**, por lo que se detuvieron las consultas.
- La API no permitió ordenar por `mdr_report_key`. El proyecto ordena por
  `date_received` y usa el enlace `next` de cada respuesta para pedir la siguiente
  página.
- Cada consulta admite hasta 1,000 reportes. Con una clave, se permiten 240
  consultas por minuto y 120,000 por día.
- En el reporte revisado, la lista de problemas era
  `["Gas/Air Leak", "No Flow", "Gas/Air Leak", "No Flow"]`. Contar todos los
  elementos habría duplicado los resultados.

**Otras fuentes revisadas:** la API de recalls de autos del Departamento de
Transporte de EE. UU. tenía 30,487 registros. La API de quejas de la NHTSA
requiere buscar por marca, modelo y año; sus datos completos se publican en un
archivo. La API de choques de Nueva York no respondió correctamente durante las
pruebas.

## 2. Descarga

### `client.py`: consultas seguras
| Función | Qué hace |
|---|---|
| `check_url` | Solo acepta `https://api.fda.gov/device/event.json` y rechaza direcciones que incluyan una clave |
| `_wait_turn` | Espera al menos 0.5 segundos entre consultas |
| `_get` | Reintenta errores temporales, hasta 5 veces, y respeta el límite de consultas |
| `_retry_wait` | Usa el tiempo indicado en `Retry-After` o aumenta la espera después de cada intento. Si el servidor pide esperar más de 120 segundos, se detiene |
| `_read` | Revisa la respuesta y explica el error |

- Los errores 429, 500, 502, 503 y 504 se reintentan, igual que las conexiones
  interrumpidas. Los errores 400, 401 y 403 no, porque repetir la consulta no los
  corrige.
- La clave se envía con autenticación Basic, **no en la URL**. Las redirecciones se
  bloquean para que no llegue a otro sitio.
- El límite predeterminado es de 2,000 consultas por ejecución, incluidos los
  reintentos. Esto evita una descarga demasiado grande por accidente.

### `transform.py`: solo los datos necesarios
Se guardan dos tablas:

| Tabla | Una fila representa | Campos principales |
|---|---|---|
| `reports` | Un reporte | Clave, fechas, producto, especialidad y conteos |
| `problems` | Un problema distinto de un reporte | Clave y problema |

- **No se guardan** fabricantes, contactos, pacientes ni textos libres. Tampoco se
  guarda la respuesta original de la API.
- Si falta un dato opcional, el valor queda vacío. Si una fecha de evento es
  inválida, también queda vacía y se registra el problema.
- Si un reporte no tiene clave o no corresponde a la búsqueda, **se detiene el
  mes**. Omitirlo daría totales incompletos.
- El producto y la especialidad se toman del primer dispositivo. `device_count`
  indica cuántos dispositivos tiene el reporte.

### `extract.py`: descargas que pueden continuar
Los meses se descargan por separado. Para cada página:

1. Se guardan los archivos Parquet.
2. Se guarda el avance con el enlace de la siguiente página.

Si el proceso se detiene entre ambos pasos, descarga la misma página otra vez y
**reemplaza sus archivos**. Si los pasos estuvieran al revés, se podría perder una
página.

| Estado | Significado |
|---|---|
| `in_progress` | La descarga puede continuar |
| `complete` | Los totales y archivos se comprobaron |
| `mismatch` | Algo no coincide. La siguiente ejecución empieza el mes de nuevo |

Si cambian el total o la versión de los datos durante la descarga, el mes queda
como `mismatch`. Mezclar versiones podría omitir o repetir reportes.

`verify_month` comprueba que:
- estén todos los archivos de páginas y no haya archivos adicionales;
- `esperados = descargados = guardados = claves únicas`; y
- el número de problemas guardados coincida con el de cada reporte.

Antes de cada análisis, **se comprueban otra vez** los meses completos. Los datos
reales y sintéticos no se pueden combinar.

## 3. Parquet y DuckDB

- **Parquet guarda los datos por columna.** Así, una consulta lee solo las columnas
  que necesita. También comprime bien los valores repetidos.
- **DuckDB ejecuta SQL directamente sobre los archivos.** No requiere un servidor
  ni cargar todos los datos en Python.
- El programa le entrega a DuckDB la lista exacta de archivos de los meses
  completos, para no incluir descargas incompletas por accidente.

**¿Por qué no PostgreSQL?** Es adecuado cuando varias personas consultan y
modifican datos. En este proyecto, una sola persona analiza archivos que casi no
cambian.

## 4. Análisis SQL

`sql/analysis.sql` contiene las consultas del reporte:

| Consulta | Qué muestra |
|---|---|
| `overview` | Totales y periodo |
| `monthly_trend` | Reportes por día, incluidos los meses completos sin reportes |
| `top_problems` | Reportes con cada problema |
| `top_products` | Análisis de Pareto con porcentaje acumulado |
| `product_increases` | Aumentos que conviene revisar |
| `reporting_delay` | Mediana y P90 de los días entre el evento y el reporte |
| `data_quality` | Datos vacíos, inválidos o repetidos |
| `join_warning` | Cómo un JOIN puede cambiar los totales |

### Cómo se buscan aumentos
Para cada producto y mes:
1. Se calculan los reportes por día.
2. Se obtiene la **mediana** de los 3 meses anteriores. Los valores extremos la
   afectan menos que al promedio.
3. Se marca el mes si tiene al menos **el doble** de esa mediana.

También debe haber al menos 100 reportes en el mes y 100 en los 3 meses anteriores
juntos. Los 3 meses deben ser consecutivos y la mediana debe ser mayor que cero.
Se muestran los 20 aumentos más grandes.

La consulta incluye los meses con cero reportes. Si los omitiera, compararía meses
que no son consecutivos. **Es una regla sencilla, no una prueba estadística.**

### Por qué no se calculan tasas de falla
Los datos no indican cuántos dispositivos están en uso. Por ejemplo, 1,000
reportes pueden ser pocos para un producto muy común y muchos para otro menos
usado. Además, un reporte puede estar incompleto o sin verificar, y varios pueden
tratar del mismo evento.

## 5. Página web

```text
DuckDB -> web.sql -> dashboard.json -> React
```

El archivo contiene **conteos por mes y especialidad**. Cada reporte pertenece a un
solo mes y una sola especialidad, así que estos conteos se pueden sumar sin
duplicar reportes. Los nombres se guardan una vez y las filas usan su posición en
la lista, lo que reduce el tamaño del archivo.

**Las medianas no se pueden sumar ni promediar.** DuckDB las calcula con los
reportes de cada mes, para cada especialidad y para todas juntas.

| Archivo | Qué hace |
|---|---|
| `data.ts` | Carga los datos y comprueba su formato |
| `metrics.ts` | Aplica los filtros y calcula los resultados, sin usar React |
| `format.ts` | Da formato a números y meses |
| `App.tsx` | Organiza la página y muestra los errores de carga |
| `components/LineChart.tsx` | Dibuja gráficas SVG para mouse, pantalla táctil y teclado |
| `components/BarList.tsx` | Muestra las barras con sus valores |
| `components/Card.tsx` | Contiene las tarjetas y tablas |
| `components/FilterBar.tsx` | Aplica los mismos filtros a toda la página |
| `components/ThemeButton.tsx` | Cambia y guarda el tema |

- `useMemo` repite los cálculos solo si cambian los datos o los filtros.
- `ResizeObserver` ajusta las gráficas al espacio disponible.
- Un mes faltante deja un **espacio en la línea**; no se muestra como cero ni se
  une con otros puntos.
- React muestra los nombres de la API como texto, no como HTML.
- La regla de aumentos está en SQL y TypeScript. **Si cambias una, cambia la otra.**
  Una prueba compara los resultados de los datos publicados sin filtros.
- Las gráficas lineales incluyen tablas. Los colores se comprobaron para distintos
  tipos de daltonismo. En el tema claro, el naranja tiene menos contraste; la
  leyenda y la tabla también identifican esa línea.

## 6. Pruebas

| Comprobación | Resultado |
|---|---|
| Python (`pytest`) | 58 pruebas aprobadas |
| Web (`npm test`) | 29 pruebas aprobadas |
| TypeScript y compilación | Sin errores |
| Microsoft Edge | 27 comprobaciones aprobadas |

**Python** prueba los reintentos, la protección de la clave, las interrupciones,
los cambios de versión, los archivos faltantes, los cálculos a mano y los límites
de la regla de aumentos. Las pruebas de descarga usan una API simulada y bloquean
internet.

**La web** prueba los filtros, los meses faltantes, las medianas, los datos
inválidos y que TypeScript y SQL den los mismos resultados sin filtros.

**En Edge** se revisaron cinco combinaciones de tamaño de pantalla y tema. También
se comprobaron los filtros, el teclado, los errores de carga, el tema guardado y
las solicitudes a otros sitios. Estas pruebas se ejecutaron por separado y no
están incluidas en el repositorio.

### Errores encontrados
| Error | Solución |
|---|---|
| `requests` detecta una descarga cortada dentro de `get()`, donde el código no la reintentaba | Se agregaron esos errores a los reintentos y una prueba |
| `.gitignore` también ignoraba los datos de la web | Se usó `/data/` para ignorar solo la carpeta de la raíz |
| El recuadro de la gráfica tapaba el punto seleccionado | Se colocó a un lado y se comprobaron 66 posiciones en 3 tamaños |
| Los datos de una prueba tenían muy pocos reportes para activar la regla | Se agregaron más datos, sin cambiar la regla |

## 7. Rendimiento

Medido una vez con **1,000,000 de reportes sintéticos** en un equipo con Intel Core
Ultra 5 135U y 15.5 GB de RAM:

| Paso | Tiempo | Memoria máxima de Python |
|---|---:|---:|
| Crear, limpiar, guardar y comprobar | 94.5 s | Sin medir |
| Analizar y crear el reporte | 10.9 s | 248 MB |
| Crear los datos para la web | 15.3 s | 277 MB |

En una ejecución anterior con la misma cantidad de reportes, los archivos Parquet
ocuparon **21 MB**. El JSON de la web ocupa cerca de **0.1 MB**.

**Estos resultados no incluyen la descarga.** Los datos reales son más variados y
pueden ocupar más espacio y tardar más. Con 1,000 reportes por consulta, descargar
1 millón requeriría **al menos 1,000 consultas**. La espera mínima entre ellas
suma unos 8 minutos, pero el tiempo total dependerá sobre todo del tamaño de las
respuestas y de la velocidad de la API.

## 8. Seguridad y privacidad

- La clave se guarda sin cifrar en `.env`, un archivo ignorado por Git. No se
  incluye en la web, los datos guardados ni el avance de la descarga.
- La clave se usa únicamente para consultar openFDA con HTTPS.
- La web no incluye claves de reportes, pero sí conteos pequeños por producto y
  problema. Son datos públicos y **no se presentan como anónimos**.
- El reporte y los CSV protegen los textos de la API para que no se conviertan en
  HTML, enlaces ni fórmulas de Excel.

Consulta las demás limitaciones y mejoras en el
[README](../README.md#known-limitations).
