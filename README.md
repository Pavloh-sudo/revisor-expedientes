# Revisor de expedientes

Subes los documentos de un mismo asunto y la aplicación saca sus datos y avisa qué falta o qué no coincide. También puedes preguntarle. Cada dato y cada respuesta se pueden ver resaltados en la página de donde salieron.

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="capturas/revision-dark.webp">
  <img src="capturas/demo.webp" width="1020" alt="Al abrir un expediente se ve que el total de la factura no coincide con la cotización. Una línea une cada valor con el lugar de la página de donde salió.">
</picture>

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="capturas/preguntar-dark.webp">
  <img src="capturas/preguntar.webp" width="1020" alt="Al preguntar cuándo termina el contrato se iluminan las páginas que se consultan. Después, la página citada pasa al frente con la frase resaltada.">
</picture>

Todos los documentos de ejemplo son inventados.

## Qué hace hoy

- Recibe varios PDF y los lee en segundo plano.
- Reconoce seis tipos de documento de un alta de proveedor.
- Extrae los datos con una salida de estructura fija.
- Comprueba con código que cada dato esté en la página citada. Si no, lo deja por revisar.
- Revisa con reglas documentos faltantes, sumas, totales, RFC, nombres, domicilios y vigencias.
- Una persona confirma, corrige o descarta cada observación, y queda en el historial.
- Toda decisión se puede deshacer.
- Responde preguntas sobre un expediente o sobre todos, con citas que abren la página.
- Si no hay sustento en los documentos, dice que no lo encontró.
- Cada cuenta ve solo lo suyo, también al preguntar. Se puede probar sin registro, en un espacio que se borra solo.
- Filtra y busca expedientes, y se puede usar solo con el teclado.
- Descarga un reporte en Excel. También se puede pedir en el chat: el agente lo propone y la persona lo descarga.
- Registra tokens, costo y duración de cada llamada al modelo, y se detiene al llegar a un límite diario.
- Mide sus aciertos contra respuestas conocidas.

Todavía no lee escaneos ni fotos.

## Resultados

Medido con `gemini-3.5-flash-lite` el 30 de diciembre de 2026. El costo es estimado; en la capa gratis no se cobra.

| | Formato conocido | Formato nuevo | Total |
|---|---|---|---|
| Datos bien leídos | 150 de 150 (100%) | 89 de 92 (97%) | 239 de 242 (99%) |
| Errores sembrados que detectó | 5 de 5 (100%) | 4 de 4 (100%) | 9 de 9 (100%) |
| Respuestas correctas | 17 de 18 (94%) | 8 de 8 (100%) | 27 de 30 (90%) |
| Citas que abren el lugar correcto | 13 de 13 (100%) | 7 de 7 (100%) | 22 de 22 (100%) |
| Dijo «no lo encontré» cuando no estaba | 4 de 4 (100%) | 1 de 1 (100%) | 5 de 6 (83%) |
| Datos mal leídos que pasaron sin aviso | 0 | 0 | 0 |
| Falsas alarmas | 0 | 2 | 2 |
| Por expediente | 0.0073 USD, 26.7 s | 0.0073 USD, 22.5 s | 0.0073 USD, 25.1 s |
| Por pregunta | 0.0013 USD, 6.1 s | 0.0016 USD, 6.3 s | 0.0018 USD, 6.7 s |

Cómo leerlos:

- Son ocho expedientes y treinta preguntas, todos inventados. Sirven para saber si un cambio mejora o empeora, no para prometer lo mismo con documentos reales.
- El formato nuevo usa otras palabras, otro orden y datos que confunden: el RFC del cliente, un anticipo, una multa. El sistema se construyó sin verlo; después solo se corrigió la lectura de fechas abreviadas.
- Los 3 datos que faltan son de un comprobante de domicilio que el modelo no reconoció. La aplicación lo avisó, y de ahí salen las 2 falsas alarmas. En una medición anterior sí lo reconoció: el resultado cambia un poco entre corridas.
- De las 3 respuestas marcadas mal, una es una falla: dio el nombre de un expediente que tiene otro casi igual, sin aclarar cuál. El código le pasaba al modelo los nombres sin comillas; ya se corrigió y se comprobó con esas preguntas, pero la tabla es de antes del arreglo. Las otras dos eran correctas, pero el calificador esperaba otras palabras. Ya las acepta y la tabla se dejó como salió.

Qué cambió al medir. La primera corrida dio 242 de 242 datos y 29 de 30 respuestas, pero también 9 falsas alarmas: el código no entendía fechas como «07-sep-2026» y mandaba a revisar datos correctos. Además, al preguntar si una identificación seguía sirviendo, daba la fecha sin decir que ya venció, y el calificador lo aceptaba. Se corrigieron las dos cosas, se hizo más clara una pregunta y se volvió a medir.

Califica el código, comparando valores y páginas. No se usa otro modelo como juez.

Para repetirla (unos diez minutos, por el límite de la capa gratis):

```
docker compose exec web python manage.py medir
```

Los resultados aparecen en la página **Aciertos** conforme avanza.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="capturas/aciertos-dark.webp">
  <img src="capturas/aciertos-light.webp" width="1020" alt="Pantalla de aciertos: una casilla por cada prueba. 239 de 242 datos bien leídos, con las tres fallas marcadas, y 9 de 9 errores detectados.">
</picture>

## Cómo usarlo

Necesitas Docker.

```
docker compose up -d --wait
```

Abre http://localhost:8010, presiona «Entrar en esta computadora» y elige un ejemplo.

Sin llave usa un lector simulado que solo entiende los ejemplos. Para leer con Gemini, copia `.env.example` como `.env`, pon tu llave y vuelve a ejecutar el comando. En la capa gratis, Google puede usar lo que envías: sube solo documentos inventados.

Para tener los PDF de ejemplo en `ejemplos/salida`:

```
docker compose exec web python manage.py generar_ejemplos
```

Si ya tenías expedientes o cambias de modelo de vectores, prepáralos para la búsqueda:

```
docker compose exec web python manage.py indexar
```

## Pruebas

```
docker compose exec web python -m pytest -n 4
```

## Cómo está hecho

```mermaid
flowchart LR
  A[Subir PDF] --> B[Validar]
  B --> C[Cola de Celery]
  C --> D[Leer texto por página]
  D --> E[Modelo: tipo y datos]
  E --> F[Código: comprobar cita y valor]
  F --> G[(PostgreSQL)]
  G --> H[Reglas: qué falta o no coincide]
  H --> I[Una persona decide]
```

El modelo lee e interpreta; el código decide. El modelo no escribe en la base ni ejecuta nada.

### Preguntas

```mermaid
flowchart LR
  P[Pregunta] --> M[Modelo: elige herramienta]
  M --> T[Buscar, ver datos u observaciones]
  T --> M
  M --> C{Código: ¿la cita existe y tiene esas cifras?}
  C -- no --> M
  C -- sí --> R[Respuesta con citas]
```

- El recorrido es un grafo de LangGraph con límite de vueltas. Si falla una llamada, repite solo ese paso.
- La búsqueda junta dos listas: por significado, con vectores en pgvector, y por palabras, con el texto completo de PostgreSQL.
- Las herramientas solo leen. En el chat de un expediente, el código impide ver los demás.
- Una frase se descarta si su cita no está en la página o si trae una cantidad, fecha o RFC que la cita no tiene.
- El texto de los PDF se trata como información. Hay una prueba con un documento que intenta dar órdenes.

- Cada cuenta busca solo en sus expedientes: ese límite lo pone el código, no el modelo.

Lo que no garantiza: una cita verdadera puede no responder justo lo que se preguntó. Por eso siempre se puede abrir.

## Publicarlo en un servidor

Con Docker, un dominio y un archivo `.env` con las claves que explica `.env.example`:

```
docker compose -f compose.prod.yaml up -d --build --wait
```

- Sin sus claves no arranca. Usa HTTPS, cookies seguras y una política de contenido sin código en línea.
- `COMPOSE_PROFILES=https` enciende Caddy, que consigue el certificado. Si el servidor ya tiene un proxy, apúntalo a `127.0.0.1:8010` y que envíe `X-Forwarded-Proto` y `X-Forwarded-For`.
- Las cuentas se crean con `python manage.py crear_cuenta ana --nombre "Ana Ruiz"`. No hay registro abierto: quien solo quiera probar entra como invitado, con límites, y su espacio se borra a las 24 horas.

En cada cambio, GitHub Actions corre las pruebas y arranca la versión de producción. Si el repositorio tiene `DESPLEGAR=si`, después entra al servidor y ejecuta `publicar.sh`, que respalda la base, actualiza y regresa a la versión anterior si algo falla.

## Carpetas

| Carpeta | Contenido |
|---|---|
| `expedientes/` | Modelos, cuentas, pantallas, lectura de PDF, reglas, búsqueda, agente, reporte y medición |
| `ia/` | Interfaz común y un archivo por proveedor |
| `ejemplos/` | Expedientes inventados en dos formatos y preguntas con su respuesta |
| `tests/` | Pruebas |
