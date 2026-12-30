# Revisor de expedientes

Subes los documentos de un mismo asunto y la aplicación saca sus datos. Cada dato indica de qué página salió y se puede ver resaltado en el documento.

Todos los documentos de ejemplo son inventados.

## Qué hace hoy

- Recibe varios PDF y los lee en segundo plano.
- Reconoce seis tipos de documento de un alta de proveedor.
- Extrae los datos con una salida de estructura fija.
- Comprueba con código que cada dato esté en la página citada. Si no, lo deja por revisar.
- Registra modelo, tokens, costo estimado y duración de cada lectura.

Aún no revisa faltantes ni diferencias entre documentos, no responde preguntas y no lee escaneos.

## Cómo usarlo

Necesitas Docker.

```
docker compose up -d --wait
```

Abre http://localhost:8010 y elige un ejemplo.

Sin llave usa un lector simulado que solo entiende los ejemplos. Para leer con Gemini, copia `.env.example` como `.env`, pon tu llave y vuelve a ejecutar el comando. En la capa gratis, Google puede usar lo que envías: sube solo documentos inventados.

Para tener los PDF de ejemplo en `ejemplos/salida`:

```
docker compose exec web python manage.py generar_ejemplos
```

## Pruebas

```
docker compose exec web python -m pytest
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
```

El modelo lee e interpreta; el código decide. El modelo no escribe en la base ni ejecuta nada.

| Carpeta | Contenido |
|---|---|
| `expedientes/` | Modelos, pantallas, lectura de PDF y comprobación |
| `ia/` | Interfaz común y un archivo por proveedor |
| `ejemplos/` | Generador de expedientes inventados |
| `tests/` | Pruebas |
