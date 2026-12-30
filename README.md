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
- Registra modelo, tokens, costo estimado y duración de cada llamada al modelo.

Aún no mide sus aciertos con un conjunto de prueba y no lee escaneos.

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

Lo que no garantiza: una cita verdadera puede no responder justo lo que se preguntó. Por eso siempre se puede abrir.

| Carpeta | Contenido |
|---|---|
| `expedientes/` | Modelos, pantallas, lectura de PDF, comprobación, reglas, búsqueda y agente |
| `ia/` | Interfaz común y un archivo por proveedor |
| `ejemplos/` | Generador de expedientes inventados |
| `tests/` | Pruebas |
