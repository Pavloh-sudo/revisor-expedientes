// Muestra los archivos elegidos y lleva a la página citada en pantallas angostas.
document.addEventListener("change", (e) => {
  if (e.target.type !== "file") return;
  const nombres = [...e.target.files].map((f) => f.name);
  const texto = e.target.closest(".soltar").querySelector("[data-elegidos]");
  if (nombres.length) texto.textContent = `${nombres.length} PDF: ${nombres.join(", ")}`;
});

// En pantallas angostas los documentos van en una fila: deja a la vista el elegido.
function mostrarElegido() {
  const elegido = document.querySelector("#documentos [aria-current]");
  const fila = elegido?.closest("ul");
  if (fila) fila.scrollLeft = elegido.offsetLeft - (fila.clientWidth - elegido.offsetWidth) / 2;
}
mostrarElegido();

// Descartar pide un motivo antes de enviar.
document.addEventListener("click", (e) => {
  const boton = e.target.closest(".decidir button");
  if (boton) boton.form.nota.required = "pideMotivo" in boton.dataset;
});

// Los avisos se van solos, salvo los errores o si la persona está sobre ellos.
document.addEventListener("click", (e) => {
  if (e.target.closest("[data-cerrar]")) e.target.closest(".aviso-flotante").remove();
});
for (const aviso of document.querySelectorAll('.aviso-flotante:not([data-nivel="error"])')) {
  const cerrar = () => {
    if (aviso.matches(":hover, :focus-within")) setTimeout(cerrar, 3000);
    else aviso.remove();
  };
  setTimeout(cerrar, 12000);
}

let irAPagina = false;
document.addEventListener("click", (e) => {
  irAPagina = Boolean(e.target.closest("[data-ver-pagina]"));
});
document.addEventListener("htmx:afterSettle", () => {
  mostrarElegido();
  if (irAPagina && matchMedia("(max-width: 60rem)").matches) {
    document.getElementById("visor")?.scrollIntoView({ block: "start" });
  }
  irAPagina = false;
});
