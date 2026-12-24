"use strict";

// El dinero se calcula en centavos y las cantidades en milésimas, igual que en el
// servidor. El servidor siempre vuelve a calcular el total: aquí es solo la vista.
const $ = (id) => document.getElementById(id);
const pesos = (centavos) => "$" + (centavos / 100).toFixed(2);

const estado = {
  usuario: null,     // {nombre, rol, token} o null en venta rápida
  elegido: null,     // id del usuario marcado en la pantalla de acceso
  ticket: [],        // {producto, cantidad: texto, precio: texto o null}
  metodo: "efectivo",
  enviando: false,
};

function numero(texto) {
  const limpio = String(texto).trim().replace(",", ".");
  return /^(\d+\.?\d*|\.\d+)$/.test(limpio) ? Number(limpio) : NaN;
}
const aCentavos = (texto) => Math.round(numero(texto) * 100);
const aMilesimas = (texto) => Math.round(numero(texto) * 1000);

function crear(etiqueta, atributos = {}, ...hijos) {
  const nodo = document.createElement(etiqueta);
  Object.assign(nodo, atributos);
  nodo.append(...hijos);
  return nodo;
}

let relojAviso;
function avisar(mensaje) {
  $("aviso").textContent = mensaje;
  $("aviso").hidden = false;
  clearTimeout(relojAviso);
  relojAviso = setTimeout(() => { $("aviso").hidden = true; }, 5000);
}

async function api(ruta, { metodo = "GET", datos } = {}) {
  const cabeceras = {};
  if (datos) cabeceras["Content-Type"] = "application/json";
  if (estado.usuario) cabeceras.Authorization = "Bearer " + estado.usuario.token;
  let respuesta;
  try {
    respuesta = await fetch(ruta, { method: metodo, headers: cabeceras, body: datos && JSON.stringify(datos) });
  } catch {
    throw new Error("No hay conexión con el programa. Revisa que siga abierto.");
  }
  const cuerpo = respuesta.status === 204 ? null : await respuesta.json().catch(() => null);
  if (respuesta.ok) return cuerpo;
  // Sesión vencida (por ejemplo, se reinició el programa). El ticket se conserva.
  if (respuesta.status === 401 && estado.usuario && ruta !== "/api/sesion") {
    cerrarSesion();
    mostrarAcceso();
  }
  const detalle = cuerpo && cuerpo.detail;
  throw new Error(typeof detalle === "string" ? detalle : "Revisa los datos capturados.");
}

// Envuelve las acciones para que todo error se vea en pantalla.
const seguro = (accion) => async (evento) => {
  if (evento) evento.preventDefault();
  try { await accion(evento); } catch (error) { avisar(error.message); }
};

function mostrar(vista) {
  $("aviso").hidden = true;
  for (const id of ["vista-acceso", "vista-caja", "vista-ventas"]) $(id).hidden = id !== vista;
}

// --- Acceso y caja ---

function guardarSesion(usuario) {
  estado.usuario = usuario;
  sessionStorage.setItem("usuario", JSON.stringify(usuario));
}

function cerrarSesion() {
  estado.usuario = null;
  sessionStorage.removeItem("usuario");
}

async function mostrarAcceso() {
  mostrar("vista-acceso");
  $("pin").value = "";
  const usuarios = await api("/api/usuarios");
  $("usuarios").replaceChildren(...usuarios.map((u) => crear("button", {
    type: "button",
    className: u.id === estado.elegido ? "activo" : "",
    textContent: u.nombre,
    onclick: (e) => {
      estado.elegido = u.id;
      for (const b of $("usuarios").children) b.className = b === e.target ? "activo" : "";
      $("pin").focus();
    },
  })));
}

async function entrarAVender() {
  const caja = await api("/api/caja");
  if (!caja.abierta) {
    if (!estado.usuario) throw new Error("La caja está cerrada. Entra con tu PIN para abrirla.");
    mostrar("vista-caja");
    $("fondo").focus();
    return;
  }
  // En venta rápida no hay precios especiales.
  if (!estado.usuario) for (const linea of estado.ticket) linea.precio = null;
  $("atiende").textContent = estado.usuario ? "Atiende: " + estado.usuario.nombre : "Venta rápida";
  $("salir").textContent = estado.usuario ? "Cambiar usuario" : "Entrar con PIN";
  mostrar("vista-ventas");
  dibujarTicket();
  await cargarRapidos();
  $("buscar").focus();
}

$("form-pin").onsubmit = seguro(async () => {
  if (!estado.elegido) throw new Error("Primero toca tu nombre.");
  if (!/^\d{4}$/.test($("pin").value)) throw new Error("El PIN tiene 4 dígitos.");
  try {
    guardarSesion(await api("/api/sesion", { metodo: "POST", datos: { usuario_id: estado.elegido, pin: $("pin").value } }));
  } finally {
    $("pin").value = "";
  }
  await entrarAVender();
});

$("venta-rapida").onclick = seguro(async () => {
  cerrarSesion();
  await entrarAVender();
});

$("form-caja").onsubmit = seguro(async () => {
  const fondo = aCentavos($("fondo").value);
  if (Number.isNaN(fondo)) throw new Error("Escribe la cantidad de efectivo, por ejemplo 500.");
  await api("/api/caja/abrir", { metodo: "POST", datos: { fondo_inicial: (fondo / 100).toFixed(2) } });
  $("fondo").value = "";
  await entrarAVender();
});

$("salir").onclick = seguro(async () => {
  if (estado.usuario) await api("/api/sesion", { metodo: "DELETE" });
  cerrarSesion();
  await mostrarAcceso();
});

// --- Productos ---

function botonProducto(p) {
  return crear("button", { type: "button", className: "producto", onclick: () => agregar(p) },
    crear("span", { className: "codigo", textContent: p.codigo_corto }),
    crear("strong", { textContent: p.nombre }),
    crear("span", { className: "tenue", textContent: "$" + p.precio + (p.unidad === "kg" ? " / kg" : " c/u") }));
}

async function cargarRapidos() {
  const productos = await api("/api/productos?rapidos=true");
  $("rapidos").replaceChildren(...productos.map(botonProducto));
}

$("form-buscar").onsubmit = seguro(async () => {
  const texto = $("buscar").value.trim();
  if (!texto) return;
  // Se vacía antes de esperar, para que el siguiente escaneo no se junte con este.
  $("buscar").value = "";
  $("resultados").replaceChildren();
  const encontrados = await api("/api/productos?q=" + encodeURIComponent(texto));
  if (encontrados.length === 1) return agregar(encontrados[0]);
  if (!encontrados.length) throw new Error("No se encontró: " + texto);
  $("resultados").replaceChildren(...encontrados.map((p) => crear("button", { type: "button", onclick: () => agregar(p) },
    crear("span", { textContent: p.nombre }), crear("strong", { textContent: "$" + p.precio }))));
});

// --- Ticket ---

function iconoBasura() {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  for (const [n, v] of Object.entries({ viewBox: "0 0 24 24", width: 18, height: 18, fill: "none",
    stroke: "currentColor", "stroke-width": 2, "aria-hidden": "true" })) svg.setAttribute(n, v);
  const trazo = document.createElementNS(ns, "path");
  trazo.setAttribute("d", "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13");
  svg.append(trazo);
  return svg;
}

// Botones - y + para productos por pieza. Para quitar la línea está la basura.
function conBotones(linea) {
  const paso = (signo, nombre, delta) => crear("button", {
    type: "button", textContent: signo, ariaLabel: nombre,
    onclick: () => {
      const actual = (aMilesimas(linea.cantidad) || 0) / 1000;
      linea.cantidad = String(Math.max(1, Math.floor(actual) + delta));
      linea.campoCantidad.value = linea.cantidad;
      actualizar();
    },
  });
  return crear("div", { className: "cantidad" },
    paso("\u2212", "Quitar uno", -1), linea.campoCantidad, paso("+", "Agregar uno", 1));
}

function agregar(producto) {
  $("resultados").replaceChildren();
  $("resumen").hidden = true;
  let linea = null;
  if (producto.unidad === "pieza") {
    linea = estado.ticket.find((l) => l.producto.id === producto.id && l.precio === null);
  }
  if (linea) {
    linea.cantidad = String((aMilesimas(linea.cantidad) || 0) / 1000 + 1);
  } else {
    // A granel la cantidad queda vacía para escribir lo que marque la báscula.
    linea = { producto, cantidad: producto.unidad === "kg" ? "" : "1", precio: null };
    estado.ticket.push(linea);
  }
  dibujarTicket();
  if (producto.unidad === "kg") linea.campoCantidad.focus();
  else $("buscar").focus();
}

// Mismo criterio que el servidor: el mayoreo cuenta todas las líneas del producto.
function precioDe(linea) {
  if (linea.precio !== null) return { centavos: aCentavos(linea.precio), tipo: "especial" };
  const total = estado.ticket
    .filter((l) => l.producto.id === linea.producto.id)
    .reduce((suma, l) => suma + (aMilesimas(l.cantidad) || 0), 0);
  let centavos = aCentavos(linea.producto.precio);
  let tipo = "normal";
  for (const nivel of linea.producto.mayoreo) {
    if (total >= aMilesimas(nivel.desde)) {
      centavos = aCentavos(nivel.precio);
      tipo = "mayoreo";
    }
  }
  return { centavos, tipo };
}

function lineaValida(linea) {
  const milesimas = aMilesimas(linea.cantidad);
  if (!(milesimas > 0)) return false;
  if (linea.producto.unidad === "pieza" && milesimas % 1000) return false;
  return !Number.isNaN(precioDe(linea).centavos);
}

const importeDe = (linea) =>
  lineaValida(linea) ? Math.floor((precioDe(linea).centavos * aMilesimas(linea.cantidad) + 500) / 1000) : 0;

const totalTicket = () => estado.ticket.reduce((suma, l) => suma + importeDe(l), 0);

function dibujarTicket() {
  const filas = estado.ticket.map((linea) => {
    const esKg = linea.producto.unidad === "kg";
    linea.campoCantidad = crear("input", {
      value: linea.cantidad, inputMode: "decimal", autocomplete: "off", ariaLabel: esKg ? "Kilos" : "Cantidad",
      oninput: (e) => { linea.cantidad = e.target.value; actualizar(); },
      onkeydown: (e) => { if (e.key === "Enter") $("buscar").focus(); },
    });
    linea.campoPrecio = crear("input", {
      inputMode: "decimal", autocomplete: "off", readOnly: !estado.usuario,
      title: estado.usuario ? "Precio solo para esta venta" : "Para cambiar el precio entra con PIN",
      oninput: (e) => { linea.precio = e.target.value; actualizar(); },
      onkeydown: (e) => { if (e.key === "Enter") $("buscar").focus(); },
      // Si se borra o queda igual, vuelve al precio normal.
      onblur: () => {
        if (linea.precio === null) return;
        const normal = precioDe({ ...linea, precio: null }).centavos;
        if (linea.precio.trim() === "" || aCentavos(linea.precio) === normal) linea.precio = null;
        actualizar();
      },
    });
    linea.textoImporte = crear("span", { className: "importe" });
    linea.nota = crear("span", { className: "tenue" });
    return crear("div", { className: "linea" },
      crear("div", { className: "linea-titulo" },
        crear("span", { textContent: linea.producto.nombre }),
        crear("button", {
          type: "button", className: "quitar", ariaLabel: "Eliminar del ticket", title: "Eliminar del ticket",
          onclick: () => { estado.ticket.splice(estado.ticket.indexOf(linea), 1); dibujarTicket(); $("buscar").focus(); },
        }, iconoBasura())),
      crear("div", { className: "linea-datos" },
        esKg ? crear("label", {}, "Kilos", linea.campoCantidad)
          : crear("div", { className: "grupo" }, "Cantidad", conBotones(linea)),
        crear("label", {}, esKg ? "Precio por kg" : "Precio c/u", linea.campoPrecio),
        linea.textoImporte),
      linea.nota);
  });
  if (!filas.length) filas.push(crear("p", { className: "tenue", textContent: "Sin productos todavía." }));
  $("ticket").replaceChildren(...filas);
  actualizar();
}

// Recalcula sin redibujar, para no perder el cursor mientras se escribe.
function actualizar() {
  for (const linea of estado.ticket) {
    const { centavos, tipo } = precioDe(linea);
    if (linea.precio === null) linea.campoPrecio.value = (centavos / 100).toFixed(2);
    else if (document.activeElement !== linea.campoPrecio) linea.campoPrecio.value = linea.precio;
    linea.campoPrecio.className = tipo === "normal" ? "" : tipo;
    linea.campoCantidad.className = lineaValida(linea) ? "" : "falta";
    linea.textoImporte.textContent = pesos(importeDe(linea));
    linea.nota.textContent = tipo === "mayoreo" ? "Precio de mayoreo" : tipo === "especial" ? "Precio especial, solo en esta venta" : "";
  }
  const total = totalTicket();
  const efectivo = estado.metodo === "efectivo";
  const escrito = $("recibido").value.trim();
  const recibido = escrito ? aCentavos(escrito) : total;
  const diferencia = recibido - total;
  $("total").textContent = pesos(total);
  $("zona-efectivo").hidden = !efectivo;
  $("cambio-etiqueta").textContent = diferencia < 0 ? "Falta" : "Cambio";
  $("cambio").textContent = Number.isNaN(diferencia) ? "-" : pesos(Math.abs(diferencia));
  $("cambio").className = diferencia < 0 ? "negativo" : "";
  $("pago-efectivo").className = efectivo ? "activo" : "";
  $("pago-tarjeta").className = efectivo ? "" : "activo";
  $("cobrar").disabled = estado.enviando || !estado.ticket.length || !estado.ticket.every(lineaValida)
    || (efectivo && !(recibido >= total));
}

$("recibido").oninput = actualizar;
for (const boton of $("billetes").children) {
  boton.onclick = () => {
    // Sin data-billete es "Exacto": el total del momento.
    $("recibido").value = boton.dataset.billete || (totalTicket() / 100).toFixed(2);
    actualizar();
  };
}
$("pago-efectivo").onclick = () => { estado.metodo = "efectivo"; actualizar(); };
$("pago-tarjeta").onclick = () => { estado.metodo = "tarjeta"; actualizar(); };

function vaciar() {
  estado.ticket = [];
  estado.metodo = "efectivo";
  $("recibido").value = "";
  dibujarTicket();
  $("buscar").focus();
}
$("cancelar").onclick = () => { $("resumen").hidden = true; vaciar(); };

$("cobrar").onclick = seguro(async () => {
  if (estado.enviando) return;
  const datos = {
    metodo: estado.metodo,
    lineas: estado.ticket.map((l) => ({
      producto_id: l.producto.id,
      cantidad: (aMilesimas(l.cantidad) / 1000).toFixed(3),
      ...(l.precio === null ? {} : { precio_especial: (aCentavos(l.precio) / 100).toFixed(2) }),
    })),
  };
  if (estado.metodo === "efectivo" && $("recibido").value.trim()) {
    datos.recibido = (aCentavos($("recibido").value) / 100).toFixed(2);
  }
  estado.enviando = true;   // evita cobrar dos veces con doble clic
  actualizar();
  try {
    const venta = await api("/api/ventas", { metodo: "POST", datos });
    vaciar();
    $("resumen").textContent = `Venta ${venta.id} registrada\nTotal: $${venta.total}`
      + (venta.cambio === null ? "\nPago con tarjeta" : `\nCambio: $${venta.cambio}`);
    $("resumen").hidden = false;
    await cargarRapidos();
  } finally {
    estado.enviando = false;
    actualizar();
  }
});

// --- Inicio ---

seguro(async () => {
  const guardado = sessionStorage.getItem("usuario");
  if (guardado) {
    estado.usuario = JSON.parse(guardado);
    return entrarAVender();
  }
  await mostrarAcceso();
})();
