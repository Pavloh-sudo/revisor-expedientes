"""Lee PDF: texto por página, imagen de una página y posición de un texto."""

import io
from contextlib import contextmanager
from threading import Lock

import pypdfium2 as pdfium

# PDFium no admite uso simultáneo desde varios hilos del mismo proceso.
_candado = Lock()
MARGEN = 1.5


class PdfNoLegible(Exception):
    """El mensaje se muestra a la persona."""


@contextmanager
def _abrir(archivo):
    with _candado:
        try:
            pdf = pdfium.PdfDocument(archivo)
        except pdfium.PdfiumError as e:
            raise PdfNoLegible("El archivo está dañado o tiene contraseña.") from e
        try:
            yield pdf
        finally:
            pdf.close()


def leer_paginas(archivo, max_paginas):
    with _abrir(archivo) as pdf:
        if len(pdf) > max_paginas:
            raise PdfNoLegible(f"Tiene {len(pdf)} páginas y el máximo es {max_paginas}.")
        textos = []
        for pagina in pdf:
            texto = pagina.get_textpage().get_text_bounded()
            textos.append(texto.replace("\r\n", "\n").replace("\x00", "").strip())
    if not any(textos):
        raise PdfNoLegible(
            "No tiene texto que se pueda seleccionar. Los documentos escaneados aún no se admiten."
        )
    return textos


def dibujar_pagina(archivo, numero, escala=2):
    with _abrir(archivo) as pdf:
        if not 1 <= numero <= len(pdf):
            raise PdfNoLegible("Esa página no existe.")
        salida = io.BytesIO()
        pdf[numero - 1].render(scale=escala).to_pil().save(salida, "PNG")
        return salida.getvalue()


def ubicar(archivo, numero, texto):
    """Tamaño de la página y rectángulos donde está el texto, en porcentaje."""
    with _abrir(archivo) as pdf:
        pagina = pdf[numero - 1]
        ancho, alto = pagina.get_size()
        hoja = pagina.get_textpage()
        cajas = []
        for inicio, cuenta in _buscar(hoja, texto):
            for i in range(hoja.count_rects(inicio, cuenta)):
                izq, abajo, der, arriba = hoja.get_rect(i)
                cajas.append(
                    {
                        "x": round((izq - MARGEN) / ancho * 100, 2),
                        "y": round((alto - arriba - MARGEN) / alto * 100, 2),
                        "ancho": round((der - izq + 2 * MARGEN) / ancho * 100, 2),
                        "alto": round((arriba - abajo + 2 * MARGEN) / alto * 100, 2),
                    }
                )
        return {"ancho": round(ancho * 2), "alto": round(alto * 2), "cajas": cajas}


def _buscar(hoja, texto):
    """Busca el texto completo; si está partido en renglones, por tramos largos."""
    palabras = texto.split()
    inicio = 0
    while inicio < len(palabras):
        for fin in range(len(palabras), inicio, -1):
            tramo = " ".join(palabras[inicio:fin])
            if len(tramo) < 6 and fin - inicio < len(palabras):
                continue
            hallado = hoja.search(tramo).get_next()
            if hallado:
                yield hallado
                inicio = fin
                break
        else:
            inicio += 1
