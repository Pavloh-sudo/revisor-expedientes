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
  const opciones = [...document.querySelectorAll(".observaciones h3 a, .filas a.fila, .expediente, a.cita[data-ver-pagina]")];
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

// Una línea une el dato elegido con el lugar de la página de donde salió.
function trazarHilo(animar) {
  const trabajo = document.getElementById("trabajo");
  trabajo?.querySelector(".hilo")?.remove();
  const dato = trabajo?.querySelector(".fila[aria-current] mark, .cita[aria-current] mark")?.getClientRects()[0];
  const cita = trabajo?.querySelector(".marca-texto");
  if (!dato || !cita || matchMedia("(max-width: 60rem)").matches) return;
  const base = trabajo.getBoundingClientRect();
  const fin = { x: cita.offsetLeft + cita.offsetParent.getBoundingClientRect().left - base.left - 4 };
  fin.y = cita.offsetParent.getBoundingClientRect().top + cita.offsetTop + cita.offsetHeight / 2 - base.top;
  const ini = { x: dato.right - base.left + 4, y: dato.top + dato.height / 2 - base.top };
  // En la conversación sale recta hasta el borde, para no cruzar el texto.
  const borde = trabajo.querySelector(".conversacion")?.getBoundingClientRect().right - base.left;
  const sale = Math.max(borde || 0, ini.x);
  const medio = Math.max((fin.x - sale) * 0.55, 40);
  trabajo.insertAdjacentHTML("beforeend", `<svg class="hilo${animar ? " animado" : ""}" aria-hidden="true">
    <path pathLength="1" d="M${ini.x} ${ini.y} H${sale} C${sale + medio} ${ini.y} ${fin.x - medio} ${fin.y} ${fin.x} ${fin.y}"/>
    <circle cx="${fin.x}" cy="${fin.y}" r="4"/></svg>`);
}
// Durante el fundido la línea quedaría debajo de los paneles: se dibuja al terminar.
function trazarAlTerminar() {
  document.querySelector(".hilo")?.remove();
  const fundido = document.activeViewTransition?.finished.catch(() => {});
  Promise.all([fundido, document.fonts.ready]).then(() => trazarHilo(true));
}
addEventListener("pageshow", trazarAlTerminar);
let cuadro;
for (const evento of ["scroll", "resize"]) {
  addEventListener(evento, () => {
    cancelAnimationFrame(cuadro);
    cuadro = requestAnimationFrame(() => trazarHilo(false));
  }, { passive: true });
}

// Miniaturas: la que está bajo el cursor crece y sus vecinas la acompañan en curva de campana.
const quieto = matchMedia("(prefers-reduced-motion: reduce)");
document.addEventListener("pointermove", (e) => {
  const tira = e.pointerType === "mouse" && !quieto.matches && e.target.closest?.(".tira");
  for (const a of document.querySelectorAll(".tira a")) {
    if (!tira) { a.style.removeProperty("--s"); continue; }
    const r = a.getBoundingClientRect();
    const d = (e.clientX - (r.left + r.width / 2)) / 70;
    a.style.setProperty("--s", (1 + 0.8 * Math.exp(-d * d)).toFixed(3));
  }
});

// Las pestañas del renglón elegido viajan a la columna de documentos, y regresan.
function nombrarPestanas(url, transicion) {
  const pk = url && new URL(url).pathname.match(/^\/expedientes\/(\d+)\/$/)?.[1];
  const pestanas = document.querySelectorAll(`#expediente-${pk || 0} [data-doc]`);
  for (const p of pestanas) p.style.viewTransitionName = `doc-${p.dataset.doc}`;
  transicion.finished.catch(() => {}).finally(() => {
    for (const p of pestanas) p.style.viewTransitionName = "";
  });
}
addEventListener("pageswap", (e) => {
  if (e.viewTransition) nombrarPestanas(e.activation?.entry?.url, e.viewTransition);
});
addEventListener("pagereveal", (e) => {
  if (!e.viewTransition) return;
  e.viewTransition.ready.catch(() => {}); // el navegador puede saltársela
  nombrarPestanas(window.navigation?.activation?.from?.url, e.viewTransition);
});

// Al enviarse bien, el campo queda listo para la siguiente pregunta.
document.addEventListener("htmx:afterRequest", (e) => {
  if (e.detail.successful && e.target.id === "preguntar") e.target.reset();
});

// La conversación se abre y avanza hasta la última pregunta.
function irALaUltima() {
  const turno = document.querySelector(".turno[data-ultimo]");
  turno?.scrollIntoView({ block: turno.offsetHeight > innerHeight * 0.6 ? "start" : "center" });
}
if (!location.search) irALaUltima();
document.addEventListener("htmx:afterSwap", (e) => {
  if (e.detail.requestConfig?.verb === "post") irALaUltima();
});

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
  trazarAlTerminar();
});

// Un PDF dañado no tiene vista previa: queda la hoja en blanco.
document.addEventListener("error", (e) => {
  if (e.target.matches?.(".escaneo img")) e.target.remove();
}, true);
