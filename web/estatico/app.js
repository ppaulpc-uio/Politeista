/* Politeísta: la página.
   Sin bibliotecas ni herramientas de compilación: un archivo que el navegador lee tal cual.
   Todo el texto se inserta con textContent (nunca innerHTML): ni las respuestas del modelo ni lo
   que escribe un usuario pueden inyectar código en la página. */
"use strict";

const IDIOMAS = ["es", "en", "pt"];
const VOZ = { es: "es-ES", en: "en-US", pt: "pt-BR" };
const TEMAS_PERFIL = {   // claves de agente/idioma.py (temas para profundizar)
  es: { amor: "Amor", trabajo: "Trabajo", perdon: "Perdón", empatia: "Empatía", el_otro: "El otro" },
  en: { amor: "Love", trabajo: "Work", perdon: "Forgiveness", empatia: "Empathy", el_otro: "The other" },
  pt: { amor: "Amor", trabajo: "Trabalho", perdon: "Perdão", empatia: "Empatia", el_otro: "O outro" },
};

const estado = {
  idioma: idiomaInicial(),
  yo: null,
  opciones: null,
  correo: "",                                   // último correo usado (para reenviar la verificación)
  conv: { consulta: null, meditacion: null },   // id de la conversación en curso
  hilo: { consulta: [], meditacion: [] },       // turnos mostrados (solo en esta pestaña)
  elegidas: [],                                 // tradiciones elegidas para la Consulta
  enviando: false,
  ruta: "",
};

const principal = document.getElementById("principal");

// ---------- Utilidades ----------

function idiomaInicial() {
  try {
    const guardado = localStorage.getItem("politeista_idioma");
    if (IDIOMAS.includes(guardado)) return guardado;
  } catch (_) { /* almacenamiento no disponible */ }
  const nav = (navigator.language || "es").slice(0, 2);
  return IDIOMAS.includes(nav) ? nav : "es";
}

function t(clave, valores) {
  let s = window.TEXTOS[estado.idioma][clave] ?? window.TEXTOS.es[clave] ?? clave;
  if (valores && typeof s === "string") for (const [k, v] of Object.entries(valores)) s = s.replace(`{${k}}`, v);
  return s;
}
function error(codigo) {
  const e = window.TEXTOS[estado.idioma].errores;
  return e[codigo] || e.otro;
}
function nombreTradicion(clave) {
  const tr = window.TRADICIONES[clave];
  return tr ? tr[estado.idioma] : clave;
}
function colorTradicion(clave) {
  return (window.TRADICIONES[clave] || {}).color || "var(--vela)";
}

/** Crea un elemento: el("p", {class: "x"}, "texto", otroNodo). */
function el(etiqueta, atributos = {}, ...hijos) {
  const n = document.createElement(etiqueta);
  for (const [k, v] of Object.entries(atributos || {})) {
    if (v === false || v === null || v === undefined) continue;
    if (k === "on") for (const [ev, fn] of Object.entries(v)) n.addEventListener(ev, fn);
    else if (k === "estilo") for (const [p, val] of Object.entries(v)) n.style.setProperty(p, val);
    else n.setAttribute(k, v === true ? "" : v);
  }
  for (const h of hijos.flat(Infinity)) if (h !== null && h !== undefined && h !== false)
    n.append(h instanceof Node ? h : document.createTextNode(String(h)));
  return n;
}

async function api(metodo, ruta, cuerpo) {
  let r;
  try {
    r = await fetch(`/api/${ruta}`, {
      method: metodo,
      credentials: "same-origin",
      headers: { "X-Politeista": "1", ...(cuerpo ? { "Content-Type": "application/json" } : {}) },
      body: cuerpo ? JSON.stringify(cuerpo) : undefined,
    });
  } catch (_) {
    throw { codigo: "red" };
  }
  let datos = {};
  try { datos = await r.json(); } catch (_) { /* respuesta sin cuerpo */ }
  if (!r.ok) throw { codigo: datos.error || "otro", campos: datos.campos || [], estado: r.status };
  return datos;
}

function ir(ruta) { location.hash = `#/${ruta}`; }

function pintar(...nodos) {
  detenerVoz();
  actualizarBarra(estado.ruta);
  principal.replaceChildren(...nodos);
  const titulo = principal.querySelector("h1");
  if (titulo) { titulo.setAttribute("tabindex", "-1"); titulo.focus({ preventScroll: true }); }
  window.scrollTo(0, 0);
}

function caja(mensaje, tipo = "") {
  return el("p", { class: `mensaje ${tipo}`, role: tipo === "error" ? "alert" : "status" }, mensaje);
}

async function cargarYo() {
  try { estado.yo = await api("GET", "yo"); }
  catch (_) { estado.yo = null; }
  if (estado.yo && IDIOMAS.includes(estado.yo.idioma)) cambiarIdioma(estado.yo.idioma, false);
  return estado.yo;
}

async function cargarOpciones() {
  if (!estado.opciones) {
    try { estado.opciones = await api("GET", "opciones"); }
    catch (_) { estado.opciones = { tradiciones_consulta: [], tradiciones_meditacion: [] }; }
  }
  return estado.opciones;
}

// ---------- Idioma y chrome ----------

function cambiarIdioma(nuevo, guardar = true) {
  estado.idioma = nuevo;
  document.documentElement.lang = nuevo;
  document.getElementById("selector-idioma").value = nuevo;
  try { localStorage.setItem("politeista_idioma", nuevo); } catch (_) { /* nada */ }
  if (guardar && estado.yo) api("PATCH", "yo", { idioma: nuevo }).catch(() => {});
  for (const n of document.querySelectorAll("[data-t]")) n.textContent = t(n.dataset.t);
  document.title = `${t("marca")} · Politeísta`;
}

document.getElementById("selector-idioma").addEventListener("change", (e) => {
  cambiarIdioma(e.target.value);
  enrutar();
});

function actualizarBarra(nombreRuta) {
  const barra = document.getElementById("barra");
  barra.hidden = !estado.yo;
  for (const a of barra.querySelectorAll("a[data-ruta]")) {
    if (a.dataset.ruta === nombreRuta) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
}

// ---------- Formularios ----------

/** campos: [{nombre, tipo, etiqueta, ayuda, autocompletar}]; enviar(datos) devuelve una promesa. */
function formulario({ campos, boton, enviar, extra = [] }) {
  const zonaMensaje = el("div", { "aria-live": "polite" });
  const entradas = {};
  const filas = campos.map((c) => {
    if (c.tipo === "checkbox") {
      const input = el("input", { type: "checkbox", name: c.nombre, required: c.requerido });
      entradas[c.nombre] = input;
      return el("label", { class: "casilla" }, input, el("span", {}, c.etiqueta));
    }
    const input = el("input", {
      type: c.tipo || "text", name: c.nombre, required: true, autocomplete: c.autocompletar || "off",
      minlength: c.minimo, maxlength: c.maximo || 254, value: c.valor || "",
    });
    entradas[c.nombre] = input;
    return el("label", { class: "campo", "data-campo": c.nombre }, c.etiqueta, input,
      c.ayuda ? el("span", {}, c.ayuda) : null);
  });
  const botonEnviar = el("button", { class: "boton", type: "submit" }, boton);
  const form = el("form", { class: "formulario", novalidate: true }, ...filas, zonaMensaje,
    el("div", { class: "acciones" }, botonEnviar), ...extra);

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    for (const f of form.querySelectorAll(".invalido")) f.classList.remove("invalido");
    const datos = {};
    for (const [k, input] of Object.entries(entradas)) datos[k] = input.type === "checkbox" ? input.checked : input.value;
    botonEnviar.disabled = true;
    zonaMensaje.replaceChildren();
    try {
      await enviar(datos, zonaMensaje);
    } catch (err) {
      for (const campo of err.campos || []) form.querySelector(`[data-campo="${campo}"]`)?.classList.add("invalido");
      zonaMensaje.replaceChildren(caja(error(err.codigo), "error"));
      if (err.codigo === "correo_sin_verificar") zonaMensaje.append(botonReenviar());
    } finally {
      botonEnviar.disabled = false;
    }
  });
  return form;
}

function botonReenviar() {
  const b = el("button", { class: "boton claro", type: "button" }, t("reenviar"));
  b.addEventListener("click", async () => {
    b.disabled = true;
    try { await api("POST", "reenviar-verificacion", { correo: estado.correo }); } catch (_) { /* respuesta genérica */ }
    b.replaceWith(caja(t("revisa_correo")));
  });
  return b;
}

// ---------- Pantallas públicas ----------

function hilosSVG() {
  // 13 hilos, uno por tradición, que bajan y se encuentran en un nudo.
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("class", "hilos");
  svg.setAttribute("viewBox", "0 0 700 300");
  svg.setAttribute("aria-hidden", "true");
  const claves = Object.keys(window.TRADICIONES);
  claves.forEach((clave, i) => {
    const x = 40 + i * (620 / (claves.length - 1));
    const p = document.createElementNS(ns, "path");
    p.setAttribute("d", `M ${x} 0 C ${x} 120, ${350 + (x - 350) * 0.25} 200, 350 262`);
    p.setAttribute("stroke", colorTradicion(clave));
    svg.append(p);
  });
  const nudo = document.createElementNS(ns, "circle");
  nudo.setAttribute("class", "nudo");
  nudo.setAttribute("cx", "350"); nudo.setAttribute("cy", "266"); nudo.setAttribute("r", "7");
  svg.append(nudo);
  return svg;
}

function portada() {
  if (estado.yo) return ir("conversar");
  const que = t("que_es");
  pintar(
    el("section", { class: "portada" },
      hilosSVG(),
      el("h1", {}, t("marca")),
      el("p", { class: "firma" }, "Politeísta"),
      el("p", { class: "lema" }, t("lema")),
      el("p", { class: "corta" }, t("entrada_corta")),
      el("div", { class: "acciones" },
        el("a", { class: "boton", href: "#/registro" }, t("crear_cuenta")),
        el("a", { class: "boton claro", href: "#/entrar" }, t("entrar"))),
      el("p", { class: "gratis" }, t("gratis"))),
    el("section", { class: "hoja" },
      el("h2", {}, t("que_es_titulo")),
      el("dl", { class: "lista-espacios" }, que.map(([titulo, texto]) => [el("dt", {}, titulo), el("dd", {}, texto)])),
      el("p", { class: "aviso-crisis" }, t("no_es"))),
  );
}

function pantallaCuenta(titulo, ...contenido) {
  pintar(el("section", { class: "hoja" }, el("h1", {}, titulo), ...contenido));
}

function registro() {
  const enlaceNormas = el("a", { href: "#/normas", target: "_blank", rel: "noopener" }, t("acepto_normas_2"));
  const form = formulario({
    campos: [
      { nombre: "nombre", etiqueta: t("nombre"), autocompletar: "given-name", maximo: 80 },
      { nombre: "correo", tipo: "email", etiqueta: t("correo"), autocompletar: "email" },
      { nombre: "contrasena", tipo: "password", etiqueta: t("contrasena"), ayuda: t("contrasena_ayuda"),
        autocompletar: "new-password", minimo: 8, maximo: 200 },
      { nombre: "mayor_de_edad", tipo: "checkbox", etiqueta: t("mayor_edad"), requerido: true },
      { nombre: "acepta_normas", tipo: "checkbox", etiqueta: "", requerido: true },
    ],
    boton: t("registrarme"),
    enviar: async (d) => {
      estado.correo = d.correo;
      const r = await api("POST", "registro", { ...d, idioma: estado.idioma });
      ir(r.estado === "listo" ? "entrar" : "revisa-correo");
    },
    extra: [el("p", { class: "enlaces-form" }, el("a", { href: "#/entrar" }, t("ya_tengo")))],
  });
  // La casilla de normas lleva un enlace dentro del texto.
  form.querySelector('input[name="acepta_normas"]').nextElementSibling.replaceChildren(t("acepto_normas_1"), enlaceNormas, ".");
  pantallaCuenta(t("crear_cuenta"), form);
}

function entrar() {
  pantallaCuenta(t("entrar"), formulario({
    campos: [
      { nombre: "correo", tipo: "email", etiqueta: t("correo"), autocompletar: "email", valor: estado.correo },
      { nombre: "contrasena", tipo: "password", etiqueta: t("contrasena"), autocompletar: "current-password", maximo: 200 },
    ],
    boton: t("entrar"),
    enviar: async (d) => {
      estado.correo = d.correo;
      await api("POST", "entrar", d);
      await cargarYo();
      ir("conversar");
    },
    extra: [el("p", { class: "enlaces-form" },
      el("a", { href: "#/olvide" }, t("olvide")),
      el("a", { href: "#/registro" }, t("no_tengo")))],
  }));
}

function olvide() {
  pantallaCuenta(t("olvide"), formulario({
    campos: [{ nombre: "correo", tipo: "email", etiqueta: t("correo"), autocompletar: "email", valor: estado.correo }],
    boton: t("enviar_enlace"),
    enviar: async (d) => { await api("POST", "olvide", d); ir("revisa-correo"); },
  }));
}

function revisaCorreo() {
  pantallaCuenta(t("revisa_correo_titulo"), el("p", {}, t("revisa_correo")),
    estado.correo ? botonReenviar() : null);
}

function quitarTokenDeLaDireccion(ruta) {
  // El código del enlace no debe quedar en el historial del navegador.
  history.replaceState(null, "", `#/${ruta}`);
}

async function verificar(params) {
  const token = params.get("token") || "";
  quitarTokenDeLaDireccion("verificar");
  pantallaCuenta(t("verificando"));
  try {
    await api("POST", "verificar", { token });
    await cargarYo();
    pantallaCuenta(t("verificado"), el("a", { class: "boton", href: "#/conversar" }, t("ir_conversar")));
  } catch (err) {
    pantallaCuenta(t("verificando"), caja(error(err.codigo), "error"),
      el("a", { href: "#/entrar" }, t("entrar")));
  }
}

function nuevaClave(params) {
  const token = params.get("token") || "";
  quitarTokenDeLaDireccion("nueva-clave");
  pantallaCuenta(t("contrasena_nueva"), formulario({
    campos: [{ nombre: "contrasena", tipo: "password", etiqueta: t("contrasena_nueva"), ayuda: t("contrasena_ayuda"),
               autocompletar: "new-password", minimo: 8, maximo: 200 }],
    boton: t("guardar_contrasena"),
    enviar: async (d) => {
      await api("POST", "restablecer", { token, contrasena: d.contrasena });
      await cargarYo();
      pantallaCuenta(t("clave_cambiada"), el("a", { class: "boton", href: "#/conversar" }, t("ir_conversar")));
    },
  }));
}

function normas() {
  const secciones = window.NORMAS[estado.idioma] || window.NORMAS.es;
  pintar(el("section", { class: "hoja" },
    el("h1", {}, t("normas")),
    secciones.map(([titulo, parrafos]) => [el("h2", {}, titulo), parrafos.map((p) => el("p", {}, p))])));
}

// ---------- Conversar ----------

function textoRestantes() {
  const r = (estado.yo && estado.yo.restantes) || {};
  return t("restantes", { c: r.consulta ?? "–", m: r.meditacion ?? "–" });
}

function selectorTradiciones(lista, bloqueado) {
  const tope = (estado.yo && estado.yo.max_tradiciones) || 1;
  const ayuda = el("p", { class: "ayuda", id: "ayuda-trad" }, t("tradiciones_ayuda", { n: tope }));
  const botones = lista.map((clave) => {
    const b = el("button", {
      type: "button", class: "hebra", "aria-pressed": String(estado.elegidas.includes(clave)),
      disabled: bloqueado, estilo: { "--hilo": colorTradicion(clave) },
    }, nombreTradicion(clave));
    b.addEventListener("click", () => {
      const i = estado.elegidas.indexOf(clave);
      if (i >= 0) estado.elegidas.splice(i, 1);
      else if (estado.elegidas.length < tope) estado.elegidas.push(clave);
      else { ayuda.textContent = t("tradiciones_tope", { n: tope }); return; }
      ayuda.textContent = t("tradiciones_ayuda", { n: tope });
      b.setAttribute("aria-pressed", String(estado.elegidas.includes(clave)));
    });
    return b;
  });
  return el("fieldset", { class: "selector", "aria-describedby": "ayuda-trad" },
    el("legend", {}, t("tradiciones_titulo")), ayuda, el("div", { class: "hebras" }, botones));
}

function parrafos(texto) {
  return texto.split(/\n{2,}/).map((p) => p.trim()).filter(Boolean).map((p) => el("p", {}, p));
}

function vistaTurno(turno, espacio) {
  if (turno.tipo === "usuario") return el("div", { class: "turno-usuario" }, el("b", {}, t("tu")), turno.texto);
  if (turno.tipo === "pensando") return el("p", { class: "respuesta pensando", "aria-live": "polite" }, t("pensando"));
  if (turno.tipo === "error") return caja(turno.texto, "error");

  const colores = (turno.citas || []).map((c) => colorTradicion(c.tradicion));
  const trama = el("span", { class: "trama", "aria-hidden": "true" },
    (colores.length ? colores : ["var(--vela)"]).map((c) => el("span", { estilo: { "--hilo": c } })));

  const herramientas = el("div", { class: "herramientas" });
  if ("speechSynthesis" in window && turno.texto) {
    herramientas.append(botonVoz(turno.texto, turno.idioma));
  }

  const conOpciones = turno.opciones && turno.opciones.length;
  // Con opciones de meditación, los botones reemplazan la lista numerada del texto fijo.
  const nodo = el("article", { class: "respuesta" }, trama,
    el("div", { class: "texto" }, conOpciones ? [] : parrafos(turno.texto)));
  if (conOpciones) {
    nodo.append(el("p", {}, t("elige_meditacion")), el("div", { class: "opciones-meditacion" },
      turno.opciones.map((op) => {
        const b = el("button", { type: "button", class: "hebra", estilo: { "--hilo": colorTradicion(op) } },
          nombreTradicion(op));
        b.addEventListener("click", () => enviarMensaje(espacio, "", op));
        return b;
      })));
  } else {
    nodo.append(herramientas);
  }
  if (turno.citas && turno.citas.length) {
    nodo.append(el("details", {},
      el("summary", {}, t("citas")),
      el("ul", { class: "citas" }, turno.citas.map((c) =>
        el("li", { estilo: { "--hilo": colorTradicion(c.tradicion) } },
          `${nombreTradicion(c.tradicion)}: ${c.obra}, ${c.capitulo}`)))));
  }
  return nodo;
}

function pintarHilo(espacio) {
  const zona = document.getElementById("hilo");
  if (!zona) return;
  zona.replaceChildren(...estado.hilo[espacio].map((tu) => vistaTurno(tu, espacio)));
}

async function conversar(espacio) {
  if (!estado.yo) return ir("entrar");
  const op = await cargarOpciones();
  const hayConversacion = estado.hilo[espacio].length > 0;
  const area = el("textarea", { id: "pregunta", maxlength: "2000", placeholder: t(`ejemplo_${espacio}`), rows: "4" });
  const botonEnviar = el("button", { class: "boton", type: "submit" }, t("enviar"));
  const nueva = el("button", { class: "boton-texto", type: "button", hidden: !hayConversacion }, t("nueva_conversacion"));
  nueva.addEventListener("click", () => {
    estado.conv[espacio] = null;
    estado.hilo[espacio] = [];
    conversar(espacio);
  });
  const form = el("form", { class: "redactar" },
    el("label", { for: "pregunta" }, t(`pregunta_${espacio}`)), area,
    el("div", { class: "acciones" }, nueva, botonEnviar));
  form.addEventListener("submit", (e) => { e.preventDefault(); enviarMensaje(espacio, area.value); });
  area.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); enviarMensaje(espacio, area.value); }
  });

  pintar(el("section", { class: "conversar" },
    el("h1", { class: "solo-lector" }, t(espacio)),
    el("p", { class: "restantes", id: "restantes" }, textoRestantes()),
    espacio === "consulta" ? selectorTradiciones(op.tradiciones_consulta, hayConversacion) : null,
    el("div", { class: "hilo-conversacion", id: "hilo" }),
    form));
  pintarHilo(espacio);
  if (!hayConversacion) area.focus();
}

async function enviarMensaje(espacio, texto, eleccion = null) {
  texto = (texto || "").trim();
  if (estado.enviando || (!texto && !eleccion)) return;
  estado.enviando = true;
  const hilo = estado.hilo[espacio];
  if (texto) hilo.push({ tipo: "usuario", texto });
  hilo.push({ tipo: "pensando" });
  for (const tu of hilo) if (tu.opciones) tu.opciones = [];   // una elección, una vez
  const area = document.getElementById("pregunta");
  if (area && texto) area.value = "";
  // Con la conversación empezada, las tradiciones quedan fijas hasta «Nueva conversación».
  for (const b of document.querySelectorAll(".selector .hebra")) b.disabled = true;
  document.querySelector(".redactar .boton-texto")?.removeAttribute("hidden");
  pintarHilo(espacio);

  try {
    if (!estado.conv[espacio]) {
      const c = await api("POST", "conversaciones", { espacio, tradiciones: espacio === "consulta" ? estado.elegidas : [] });
      estado.conv[espacio] = c.id;
    }
    const r = await api("POST", `conversaciones/${estado.conv[espacio]}/mensajes`,
      eleccion ? { texto: "", eleccion } : { texto });
    hilo.pop();
    hilo.push({ tipo: "politeista", texto: r.texto, idioma: r.idioma, citas: r.citas, opciones: r.opciones });
    if (estado.yo) estado.yo.restantes = r.restantes;
    const nodoRestantes = document.getElementById("restantes");
    if (nodoRestantes) nodoRestantes.textContent = textoRestantes();
  } catch (err) {
    hilo.pop();
    if (err.codigo === "conversacion_terminada") estado.conv[espacio] = null;
    if (err.codigo === "sin_sesion") { estado.yo = null; estado.enviando = false; return ir("entrar"); }
    hilo.push({ tipo: "error", texto: error(err.codigo) });
  }
  estado.enviando = false;
  pintarHilo(espacio);
  const ultimo = document.getElementById("hilo")?.lastElementChild;
  if (ultimo) ultimo.scrollIntoView({ behavior: "smooth", block: "start" });
}

// ---------- Voz (la del navegador: gratis y sin enviar el texto a nadie) ----------

let botonHablando = null;

// Íconos dibujados aquí mismo (la política de seguridad no deja cargar imágenes de fuera).
const SVG = "http://www.w3.org/2000/svg";
function iconoVoz(hablando) {
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("class", "icono");
  const trazos = hablando
    ? ["M7 6h3v12H7z", "M14 6h3v12h-3z"]                                        // pausa
    : ["M4 9v6h4l5 4V5L8 9H4z", "M16 8.5a4.5 4.5 0 0 1 0 7", "M18.5 6a8 8 0 0 1 0 12"];  // altavoz
  trazos.forEach((d, i) => {
    const path = document.createElementNS(SVG, "path");
    path.setAttribute("d", d);
    if (hablando || i === 0) path.setAttribute("fill", "currentColor");   // pausa y cuerpo del altavoz, rellenos
    svg.append(path);
  });
  return svg;
}

function pintarBotonVoz(boton, hablando) {
  boton.replaceChildren(iconoVoz(hablando), el("span", {}, t(hablando ? "detener" : "escuchar")));
  boton.setAttribute("aria-pressed", hablando ? "true" : "false");
}

// Botón «Escuchar» con su ícono de altavoz; texto es lo que se lee en voz alta.
function botonVoz(texto, idioma) {
  const b = el("button", { type: "button", class: "boton-voz" });
  pintarBotonVoz(b, false);
  b.addEventListener("click", () => alternarVoz(texto, idioma, b));
  return b;
}

function detenerVoz() {
  if ("speechSynthesis" in window) speechSynthesis.cancel();
  if (botonHablando) pintarBotonVoz(botonHablando, false);
  botonHablando = null;
}

function alternarVoz(texto, idioma, boton) {
  if (botonHablando === boton) return detenerVoz();
  detenerVoz();
  const lang = VOZ[idioma] || VOZ.es;
  const voz = speechSynthesis.getVoices().find((v) => v.lang && v.lang.toLowerCase().startsWith(idioma));
  // Frases cortas: algunos navegadores cortan las lecturas largas a los 15 segundos.
  const frases = texto.replace(/\s+/g, " ").match(/[^.!?;:]+[.!?;:»"]*\s*/g) || [texto];
  frases.forEach((f, i) => {
    const u = new SpeechSynthesisUtterance(f.trim());
    u.lang = lang;
    if (voz) u.voice = voz;
    u.rate = 0.95;
    if (i === frases.length - 1) u.onend = () => { if (botonHablando === boton) detenerVoz(); };
    speechSynthesis.speak(u);
  });
  pintarBotonVoz(boton, true);
  botonHablando = boton;
}

// ---------- Mi cuenta ----------

async function cuenta() {
  if (!estado.yo) return ir("entrar");
  let perfil = { temas: {}, tradiciones: {} };
  try { perfil = await api("GET", "perfil"); } catch (_) { /* se muestra vacío */ }
  const temas = Object.keys(perfil.temas || {}).map((k) => (TEMAS_PERFIL[estado.idioma] || {})[k] || k);
  const trads = Object.keys(perfil.tradiciones || {}).map(nombreTradicion);
  const zonaTemas = el("div", { "aria-live": "polite" });

  const borrarTemas = el("button", { class: "boton claro", type: "button" }, t("borrar_temas"));
  borrarTemas.addEventListener("click", async () => {
    try { await api("DELETE", "perfil"); zonaTemas.replaceChildren(caja(t("temas_borrados"))); }
    catch (err) { zonaTemas.replaceChildren(caja(error(err.codigo), "error")); }
  });

  const salir = el("button", { class: "boton", type: "button" }, t("salir"));
  salir.addEventListener("click", async () => {
    try { await api("POST", "salir"); } catch (_) { /* se sale igual */ }
    estado.yo = null;
    estado.conv = { consulta: null, meditacion: null };
    estado.hilo = { consulta: [], meditacion: [] };
    ir("");
  });

  const formBorrar = formulario({
    campos: [{ nombre: "contrasena", tipo: "password", etiqueta: t("contrasena"), autocompletar: "current-password", maximo: 200 }],
    boton: t("borrar_cuenta"),
    enviar: async (d) => {
      await api("DELETE", "cuenta", { contrasena: d.contrasena });
      estado.yo = null;
      pantallaCuenta(t("cuenta_borrada"), el("a", { href: "#/" }, t("volver_inicio")));
    },
  });
  formBorrar.querySelector("button[type=submit]").classList.add("peligro");

  pintar(el("section", { class: "hoja" },
    el("h1", {}, t("mi_cuenta")),
    el("p", {}, estado.yo.nombre, el("br"), el("span", { class: "secundario" }, estado.yo.correo)),
    el("div", { class: "acciones" }, salir),
    el("h2", {}, t("lo_que_guardamos")),
    el("p", {}, t("lo_que_guardamos_texto")),
    temas.length || trads.length
      ? el("p", {}, `${t("temas")}: ${temas.join(", ") || "—"}`, el("br"),
           `${t("tradiciones")}: ${trads.join(", ") || "—"}`)
      : el("p", { class: "secundario" }, t("sin_temas")),
    zonaTemas,
    el("div", { class: "acciones" }, borrarTemas),
    el("h2", {}, t("borrar_cuenta")),
    el("p", {}, t("borrar_cuenta_texto")),
    formBorrar));
}

// ---------- Biblioteca ----------
// Los capítulos son archivos Markdown en estatico/biblioteca/<idioma>/<id>.md, listados en
// estatico/biblioteca/indice.json: {"es": [{"id": "capitulo_1", "titulo": "…"}], "en": […], "pt": […]}

function enLinea(texto) {
  // **negrita** y *cursiva*, construidas como nodos (nunca HTML).
  const nodos = [];
  const rx = /(\*\*[^*]+\*\*|\*[^*]+\*)/g;
  let ultimo = 0, m;
  while ((m = rx.exec(texto))) {
    if (m.index > ultimo) nodos.push(texto.slice(ultimo, m.index));
    const marca = m[0].startsWith("**") ? "strong" : "em";
    nodos.push(el(marca, {}, m[0].replace(/^\*+|\*+$/g, "")));
    ultimo = rx.lastIndex;
  }
  if (ultimo < texto.length) nodos.push(texto.slice(ultimo));
  return nodos;
}

function markdown(md) {
  return md.replace(/\r/g, "").split(/\n{2,}/).map((bloque) => {
    const b = bloque.trim();
    if (!b) return null;
    const h = b.match(/^(#{1,3})\s+(.*)$/);
    if (h) return el(`h${h[1].length}`, {}, enLinea(h[2]));
    if (b.startsWith(">")) return el("blockquote", {}, el("p", {}, enLinea(b.replace(/^>\s?/gm, ""))));
    if (/^(-{3,}|\*{3,})$/.test(b)) return el("hr");
    return el("p", {}, enLinea(b.replace(/\n/g, " ")));
  });
}

async function biblioteca(resto) {
  let indice = {};
  try {
    const r = await fetch("biblioteca/indice.json", { cache: "no-cache" });
    if (r.ok) indice = await r.json();
  } catch (_) { /* sin índice */ }
  const capitulos = indice[estado.idioma] || [];
  const id = resto[0];

  if (id && capitulos.some((c) => c.id === id)) {
    let texto = "";
    try {
      const r = await fetch(`biblioteca/${estado.idioma}/${encodeURIComponent(id)}.md`);
      if (r.ok) texto = await r.text();
    } catch (_) { /* se muestra vacío */ }
    const leible = texto.replace(/^#+\s*/gm, "").replace(/[*_>`]/g, "");
    return pintar(el("article", { class: "hoja capitulo" },
      texto && "speechSynthesis" in window ? el("div", { class: "herramientas arriba" }, botonVoz(leible, estado.idioma)) : null,
      texto ? markdown(texto) : caja(error("red"), "error"),
      el("p", {}, el("a", { href: "#/biblioteca" }, t("volver_biblioteca")))));
  }
  pintar(el("section", { class: "hoja" },
    el("h1", {}, t("biblioteca")),
    el("div", { class: "libro" },
      el("img", { class: "portada-libro", src: `biblioteca/portada_${estado.idioma}.jpg`, alt: t("portada_alt"), width: "800", height: "1200" }),
      el("div", {},
        el("p", { class: "secundario" }, t("biblioteca_texto")),
        capitulos.length ? el("p", { class: "secundario" }, t("biblioteca_nota")) : null,
        capitulos.length
          ? el("ol", { class: "indice" }, capitulos.map((c) => el("li", {}, el("a", { href: `#/biblioteca/${c.id}` }, c.titulo))))
          : el("p", {}, t("biblioteca_vacia"))))));
}

// ---------- Rutas ----------

const RUTAS = {
  "": portada, entrar, registro, olvide, "revisa-correo": revisaCorreo, verificar, "nueva-clave": nuevaClave,
  normas, conversar: () => conversar("consulta"), meditar: () => conversar("meditacion"), cuenta, biblioteca,
};

function enrutar() {
  const h = location.hash.replace(/^#\/?/, "");
  const [camino, consulta] = h.split("?");
  const partes = camino.split("/");
  const nombre = RUTAS[partes[0]] ? partes[0] : "";
  estado.ruta = nombre;
  RUTAS[nombre](nombre === "biblioteca" ? partes.slice(1) : new URLSearchParams(consulta || ""));
}

window.addEventListener("hashchange", enrutar);

(async function iniciar() {
  cambiarIdioma(estado.idioma, false);
  await cargarYo();
  enrutar();
})();
