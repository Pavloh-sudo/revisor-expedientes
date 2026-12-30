# Revisor de expedientes

Subes los documentos de un mismo asunto y la aplicación saca sus datos y avisa qué falta o qué no coincide. Cada dato se puede ver resaltado en la página de donde salió.

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="capturas/revision-dark.webp">
  <img src="capturas/demo.webp" width="1020" alt="Al abrir un expediente se ve que el total de la factura no coincide con la cotización. Una línea une cada valor con el lugar de la página de donde salió.">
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
- Filtra y busca expedientes, y se puede usar solo con el teclado.
- Registra modelo, tokens, costo estimado y duración de cada lectura.

Aún no responde preguntas, no tiene inicio de sesión y no lee escaneos.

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
  G --> H[Reglas: qué falta o no coincide]
  H --> I[Una persona decide]
```

El modelo lee e interpreta; el código decide. El modelo no escribe en la base ni ejecuta nada.

| Carpeta | Contenido |
|---|---|
| `expedientes/` | Modelos, pantallas, lectura de PDF, comprobación y reglas |
| `ia/` | Interfaz común y un archivo por proveedor |
| `ejemplos/` | Generador de expedientes inventados |
| `tests/` | Pruebas |
