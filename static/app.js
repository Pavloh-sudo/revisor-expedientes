// Muestra los archivos elegidos y avisa antes de subir si alguno no sirve.
const MAX_MB = 10;
document.addEventListener("change", (e) => {
  if (e.target.type !== "file") return;
  const archivos = [...e.target.files];
  const lista = document.createElement("ul");
  lista.className = "elegidos";
  let malos = 0;
  for (const a of archivos) {
    const mb = a.size / 1024 / 1024;
    const falla = !/\.pdf$/i.test(a.name) ? "no es un PDF" : mb > MAX_MB ? `pesa más de ${MAX_MB} MB` : "";
    const li = document.createElement("li");
    li.textContent = `${a.name}, ${falla || `${mb < 0.1 ? "menos de 0.1" : mb.toFixed(1)} MB`}`;
    if (falla) { li.className = "falla"; malos++; }
    lista.append(li);
  }
  e.target.setCustomValidity(malos ? "Quita los archivos marcados y elige de nuevo." : "");
  if (archivos.length) e.target.closest(".soltar").querySelector("[data-elegidos]").replaceChildren(lista);
});

// Al enviar, el botón dice qué pasa y no se puede enviar dos veces.
document.addEventListener("submit", (e) => {
  const boton = e.submitter;
  if (!boton?.dataset.ocupado || e.defaultPrevented) return;
  boton.dataset.antes = boton.textContent;
  boton.textContent = boton.dataset.ocupado;
  setTimeout(() => (boton.disabled = true));
});
addEventListener("pageshow", () => {
  for (const b of document.querySelectorAll("[data-antes]")) {
    b.textContent = b.dataset.antes;
    b.disabled = false;
  }
});

for (const evento of ["htmx:sendError", "htmx:responseError"]) {
  document.addEventListener(evento, () => {
    const avisos = document.getElementById("avisos");
    if (avisos.querySelector('[data-nivel="error"]')) return;
    avisos.append(document.getElementById("sin-conexion").content.cloneNode(true));
  });
}

// Atajos de una tecla. Se pueden apagar en la ayuda.
const usarAtajos = document.getElementById("usar-atajos");
usarAtajos.checked = localStorage.getItem("atajos") !== "no";
usarAtajos.addEventListener("change", () => {
  localStorage.setItem("atajos", usarAtajos.checked ? "si" : "no");
});
function mover(paso) {
  const opciones = [...document.querySelectorAll(".observaciones h3 a, .filas a.fila, .expediente")];
  if (!opciones.length) return;
  let actual = opciones.indexOf(document.activeElement);
  if (actual < 0) actual = opciones.findIndex((o) => o.ariaCurrent === "true");
  const destino = opciones[Math.min(Math.max(actual + paso, 0), opciones.length - 1)];
  destino.focus();
  if (!destino.matches(".expediente")) destino.click();
}
document.addEventListener("keydown", (e) => {
  if (!usarAtajos.checked || e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.target.closest("input, textarea, select, dialog")) return;
  if (e.key === "j" || e.key === "k") return mover(e.key === "j" ? 1 : -1);
  const boton = document.querySelector(`[data-atajo="${CSS.escape(e.key)}"]`);
  if (!boton) return;
  e.preventDefault();
  if (boton.matches("input")) boton.focus();
  else boton.click();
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
