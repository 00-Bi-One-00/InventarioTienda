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
  pin: "",
  pesando: null,     // producto a granel que se está pesando
  clientes: [],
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
function avisar(mensaje, bien = false) {
  $("aviso").classList.toggle("bien", bien);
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
  // El dueño quitó esta caja: hay que volver a vincularla.
  if (respuesta.status === 403 && cuerpo?.detail === "Esta caja no está vinculada") await revisarEquipo();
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
  for (const id of ["vista-acceso", "vista-inicial", "vista-recuperar", "vista-vincular", "vista-codigo", "vista-importar", "vista-caja", "vista-ventas", "vista-fiado", "vista-corte", "vista-efectivo",
    "vista-entradas", "vista-inventario", "vista-precios", "vista-producto",
    "vista-devoluciones", "vista-dashboard", "vista-ajustes", "vista-notas"]) $(id).hidden = id !== vista;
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

const roles = { dueno: "Dueño", vendedor: "Vendedor" };

function ponerPin(pin) {
  estado.pin = pin.slice(0, 4);
  [...$("puntos").children].forEach((punto, i) => { punto.className = i < estado.pin.length ? "lleno" : ""; });
  $("puntos").ariaLabel = estado.pin.length + " de 4 dígitos";
}

async function mostrarAcceso() {
  // La primera vez no hay nadie: se crea la cuenta del dueño.
  if ((await api("/api/configurar")).necesaria) {
    cerrarSesion();
    mostrar("vista-inicial");
    $("inicial-nombre").focus();
    return;
  }
  mostrar("vista-acceso");
  ponerPin("");
  await ponerNombreTienda();
  const usuarios = await api("/api/usuarios");
  if (!usuarios.some((u) => u.id === estado.elegido)) estado.elegido = usuarios[0]?.id;
  const marcar = () => {
    for (const boton of $("usuarios").children) {
      boton.classList.toggle("elegido", Number(boton.value) === estado.elegido);
    }
    const u = usuarios.find((x) => x.id === estado.elegido);
    $("titulo-pin").textContent = u ? "PIN de " + u.nombre : "PIN";
  };
  $("usuarios").replaceChildren(...usuarios.map((u) => crear("button", {
    type: "button", value: u.id,
    onclick: () => { estado.elegido = u.id; ponerPin(""); marcar(); },
  },
    crear("span", { className: "inicial", textContent: u.nombre.replace("Don ", "")[0] }),
    crear("span", {}, crear("strong", { textContent: u.nombre }),
      crear("span", { className: "tenue", textContent: roles[u.rol] })))));
  marcar();
}

$("teclado").replaceChildren(...["1", "2", "3", "4", "5", "6", "7", "8", "9", "Borrar", "0", "OK"].map((tecla) =>
  crear("button", {
    type: tecla === "OK" ? "submit" : "button", textContent: tecla,
    onclick: tecla === "OK" ? null
      : () => ponerPin(tecla === "Borrar" ? estado.pin.slice(0, -1) : estado.pin + tecla),
  })));

// El PIN también se puede escribir con el teclado.
document.addEventListener("keydown", (e) => {
  if ($("vista-acceso").hidden) return;
  if (/^\d$/.test(e.key)) ponerPin(estado.pin + e.key);
  else if (e.key === "Backspace") ponerPin(estado.pin.slice(0, -1));
  else if (e.key === "Enter" && estado.pin.length === 4) { e.preventDefault(); $("form-pin").requestSubmit(); }
});

async function entrarAVender() {
  const caja = await api("/api/caja");
  if (!caja.abierta) {
    if (!estado.usuario) throw new Error("La caja está cerrada. Entra con tu PIN para abrirla.");
    const ahora = new Date().toLocaleString("es-MX", { weekday: "long", day: "2-digit", month: "2-digit",
      year: "numeric", hour: "numeric", minute: "2-digit" });
    $("caja-fecha").textContent = ahora[0].toUpperCase() + ahora.slice(1) + " · Atiende: " + estado.usuario.nombre;
    $("ultimo-corte").hidden = !caja.ultimo_contado;
    $("ultimo-corte").textContent = `El último corte contó $${caja.ultimo_contado} en la caja.`;
    mostrar("vista-caja");
    $("fondo").focus();
    return;
  }
  // En venta rápida no hay precios especiales ni fiado.
  if (!estado.usuario) {
    for (const linea of estado.ticket) linea.precio = null;
    if (estado.metodo === "fiado") estado.metodo = "efectivo";
  }
  for (const nodo of document.querySelectorAll(".atiende")) {
    nodo.textContent = estado.usuario ? "Atiende: " + estado.usuario.nombre : "Venta rápida";
  }
  for (const boton of document.querySelectorAll(".salir")) {
    boton.textContent = estado.usuario ? "Cambiar usuario" : "Entrar con PIN";
  }
  mostrar("vista-ventas");
  dibujarTicket();
  await Promise.all([cargarRapidos(), cargarEspera()]);
  if (estado.metodo === "fiado") await cargarClientes();
  $("buscar").focus();
}

$("form-pin").onsubmit = seguro(async () => {
  if (estado.pin.length !== 4) throw new Error("El PIN tiene 4 dígitos.");
  const datos = { usuario_id: estado.elegido, pin: estado.pin };
  ponerPin("");
  guardarSesion(await api("/api/sesion", { metodo: "POST", datos }));
  await entrarAVender();
});

$("venta-rapida").onclick = seguro(async () => {
  cerrarSesion();
  await entrarAVender();
});

// --- Apertura de caja ---

$("denominaciones").replaceChildren(...[500, 200, 100, 50, 20, 10, 5, 2, 1, 0.5].map((valor) => {
  const nombre = valor >= 20 ? "Billete $" + valor : valor >= 1 ? "Moneda $" + valor : "Moneda 50¢";
  const campo = crear("input", { inputMode: "numeric", autocomplete: "off", placeholder: "0", oninput: contar });
  campo.dataset.valor = valor;
  return crear("label", {}, crear("span", { textContent: nombre }), "×", campo);
}));

function contar() {
  let centavos = 0;
  for (const campo of $("denominaciones").querySelectorAll("input")) {
    centavos += (parseInt(campo.value, 10) || 0) * Math.round(campo.dataset.valor * 100);
  }
  $("fondo").value = (centavos / 100).toFixed(2);
  rotularAbrir();
}

function rotularAbrir() {
  const fondo = aCentavos($("fondo").value);
  $("abrir").textContent = Number.isNaN(fondo) ? "Abrir caja y empezar a vender"
    : "Abrir caja con " + pesos(fondo) + " y empezar a vender";
}
$("fondo").oninput = rotularAbrir;

$("form-caja").onsubmit = seguro(async () => {
  const fondo = aCentavos($("fondo").value);
  if (Number.isNaN(fondo)) throw new Error("Escribe la cantidad de efectivo, por ejemplo 500.");
  await api("/api/caja/abrir", { metodo: "POST", datos: { fondo_inicial: (fondo / 100).toFixed(2) } });
  $("form-caja").reset();
  rotularAbrir();
  await entrarAVender();
});

for (const boton of document.querySelectorAll(".salir")) {
  boton.onclick = seguro(async () => {
    if (estado.usuario) await api("/api/sesion", { metodo: "DELETE" });
    cerrarSesion();
    await mostrarAcceso();
  });
}

// --- Productos ---

function botonProducto(p) {
  const boton = crear("button", { type: "button", className: "producto", onclick: () => agregar(p) },
    crear("span", { className: "codigo", textContent: p.codigo_corto }),
    crear("strong", { textContent: p.nombre }),
    crear("span", { className: "tenue", textContent: "$" + p.precio + (p.unidad === "kg" ? " / kg" : " c/u") }));
  boton.dataset.id = p.id;
  return boton;
}

async function cargarRapidos() {
  const productos = await api("/api/productos?rapidos=true");
  $("rapidos").replaceChildren(...productos.map(botonProducto));
}

// Buscador de Ventas y Entradas. Muestra la lista mientras se escribe o al tocar Buscar;
// Enter (lo que manda la pistola lectora) agrega directo si solo hay uno.
function buscador({ forma, campo, boton, lista, detalle, agregar, sinResultados }) {
  let pedido = 0;   // para ignorar respuestas de lo que ya se borró o cambió
  let reloj;

  function limpiar() {
    pedido += 1;
    clearTimeout(reloj);
    lista.replaceChildren();
  }

  async function buscar(directo) {
    const texto = campo.value.trim();
    limpiar();
    if (!texto) return;
    const este = pedido;
    // Se vacía antes de esperar, para que el siguiente escaneo no se junte con este.
    if (directo) campo.value = "";
    const encontrados = await api("/api/productos?q=" + encodeURIComponent(texto));
    if (directo && encontrados.length === 1) return agregar(encontrados[0]);
    if (!directo && este !== pedido) return;
    lista.replaceChildren(...encontrados.map((p) => crear("button", {
      type: "button",
      onclick: seguro(async () => { limpiar(); campo.value = ""; await agregar(p); }),
    },
      crear("span", { textContent: p.nombre }),
      crear("span", { className: "tenue", textContent: detalle(p) }),
      crear("span", { className: "etiqueta-agregar", textContent: "+ Agregar" }))));
    if (!encontrados.length) lista.append(sinResultados(texto));
  }

  forma.onsubmit = seguro(() => buscar(true));
  campo.oninput = () => {
    limpiar();
    reloj = setTimeout(seguro(() => buscar(false)), 250);
  };
  boton.onclick = seguro(async () => {
    campo.focus();
    if (!campo.value.trim()) throw new Error("Escribe el nombre o código que buscas.");
    await buscar(false);
  });
}

buscador({
  forma: $("form-buscar"), campo: $("buscar"), boton: $("boton-buscar"), lista: $("resultados"),
  detalle: (p) => "$" + p.precio + (p.unidad === "kg" ? " / kg" : " c/u"),
  agregar: (p) => agregar(p),
  sinResultados: (texto) => crear("p", { className: "tenue", textContent: "No se encontró: " + texto }),
});

// --- Agregar y báscula ---

// Lo que va a granel pasa primero por el panel de la báscula.
function agregar(producto) {
  $("resultados").replaceChildren();
  $("resumen").hidden = true;
  if (producto.unidad === "kg") return pesar(producto);
  cerrarBascula();
  const linea = estado.ticket.find((l) => l.producto.id === producto.id && l.precio === null);
  if (linea) linea.cantidad = String((aMilesimas(linea.cantidad) || 0) / 1000 + 1);
  else estado.ticket.push({ producto, cantidad: "1", precio: null });
  dibujarTicket();
  $("buscar").focus();
}

function pesar(producto) {
  estado.pesando = producto;
  $("bascula").hidden = false;
  $("peso-nombre").textContent = producto.nombre;
  $("peso").value = "";
  calcularPeso();
  for (const boton of $("rapidos").children) {
    boton.classList.toggle("pesando", Number(boton.dataset.id) === producto.id);
  }
  $("peso").focus();
}

function calcularPeso() {
  const linea = { producto: estado.pesando, cantidad: $("peso").value, precio: null };
  const { centavos } = precioDe(linea, estado.ticket.concat(linea));
  $("peso-precio").textContent = pesos(centavos);
  $("peso-importe").textContent = pesos(Math.floor((centavos * (aMilesimas(linea.cantidad) || 0) + 500) / 1000));
}

function cerrarBascula() {
  estado.pesando = null;
  $("bascula").hidden = true;
  for (const boton of $("rapidos").children) boton.classList.remove("pesando");
}

$("peso").oninput = calcularPeso;
$("peso-cancelar").onclick = () => { cerrarBascula(); $("buscar").focus(); };
$("bascula").onsubmit = seguro(() => {
  if (!(aMilesimas($("peso").value) > 0)) throw new Error("Escribe el peso que marca la báscula.");
  estado.ticket.push({ producto: estado.pesando, cantidad: $("peso").value.trim().replace(",", "."), precio: null });
  cerrarBascula();
  dibujarTicket();
  $("buscar").focus();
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

// Botones - y +: de uno en uno por pieza y de cuarto en cuarto por kilo.
function conBotones(linea) {
  const esKg = linea.producto.unidad === "kg";
  const salto = esKg ? 250 : 1000;
  const paso = (signo, nombre, delta) => crear("button", {
    type: "button", textContent: signo, ariaLabel: nombre,
    onclick: () => {
      const nueva = Math.max(salto, (aMilesimas(linea.cantidad) || 0) + delta);
      linea.cantidad = esKg ? (nueva / 1000).toFixed(3) : String(Math.floor(nueva / 1000));
      linea.campoCantidad.value = linea.cantidad;
      actualizar();
    },
  });
  return crear("div", { className: "cantidad" },
    paso("\u2212", "Quitar " + (esKg ? "un cuarto" : "uno"), -salto), linea.campoCantidad,
    paso("+", "Agregar " + (esKg ? "un cuarto" : "uno"), salto));
}

// Mismo criterio que el servidor: el mayoreo cuenta todas las líneas del producto.
function precioDe(linea, ticket = estado.ticket) {
  if (linea.precio !== null) return { centavos: aCentavos(linea.precio), tipo: "especial" };
  const total = ticket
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
    const alBuscador = (e) => { if (e.key === "Enter") $("buscar").focus(); };
    linea.campoCantidad = crear("input", {
      value: linea.cantidad, inputMode: "decimal", autocomplete: "off", ariaLabel: esKg ? "Kilos" : "Cantidad",
      oninput: (e) => { linea.cantidad = e.target.value; actualizar(); },
      onkeydown: alBuscador,
    });
    linea.campoPrecio = crear("input", {
      inputMode: "decimal", autocomplete: "off", readOnly: !estado.usuario, ariaLabel: "Precio en esta venta",
      title: estado.usuario ? "Precio solo para esta venta" : "Para cambiar el precio entra con PIN",
      oninput: (e) => { linea.precio = e.target.value; actualizar(); },
      onkeydown: alBuscador,
      // Si se borra o queda igual, vuelve al precio normal.
      onblur: () => {
        if (linea.precio === null) return;
        const normal = precioDe({ ...linea, precio: null }).centavos;
        if (linea.precio.trim() === "" || aCentavos(linea.precio) === normal) linea.precio = null;
        actualizar();
      },
    });
    linea.marca = crear("span", { className: "marca" });
    linea.rotulo = crear("span");
    linea.textoImporte = crear("strong");
    linea.nota = crear("span", { className: "nota" });
    return crear("div", { className: "linea" },
      crear("div", { className: "linea-titulo" },
        crear("strong", { textContent: linea.producto.nombre }),
        linea.marca,
        crear("button", {
          type: "button", className: "quitar", ariaLabel: "Eliminar del ticket", title: "Eliminar del ticket",
          onclick: () => { estado.ticket.splice(estado.ticket.indexOf(linea), 1); dibujarTicket(); $("buscar").focus(); },
        }, iconoBasura())),
      crear("div", { className: "linea-datos" },
        crear("div", { className: "campo" }, esKg ? "Kilos" : "Cantidad", conBotones(linea)),
        crear("div", { className: "campo" }, esKg ? "Precio por kg" : "Precio c/u", linea.campoPrecio),
        crear("div", { className: "campo subtotal" }, linea.rotulo, linea.textoImporte)),
      linea.nota);
  });
  if (!filas.length) filas.push(crear("p", { className: "tenue", textContent: "Sin productos todavía." }));
  $("ticket").replaceChildren(...filas);
  actualizar();
}

function notaMayoreo(linea, tipo) {
  if (tipo === "mayoreo") return "Precio de mayoreo aplicado (normal $" + linea.producto.precio + ")";
  if (tipo === "especial") return "";
  const total = estado.ticket.filter((l) => l.producto.id === linea.producto.id)
    .reduce((suma, l) => suma + (aMilesimas(l.cantidad) || 0), 0);
  const siguiente = linea.producto.mayoreo.find((n) => total < aMilesimas(n.desde));
  const unidad = linea.producto.unidad === "kg" ? "kg" : "piezas";
  return siguiente ? `Mayoreo: desde ${siguiente.desde} ${unidad} a $${siguiente.precio}` : "";
}

// Recalcula sin redibujar, para no perder el cursor mientras se escribe.
function actualizar() {
  for (const linea of estado.ticket) {
    const { centavos, tipo } = precioDe(linea);
    if (linea.precio === null) linea.campoPrecio.value = (centavos / 100).toFixed(2);
    else if (document.activeElement !== linea.campoPrecio) linea.campoPrecio.value = linea.precio;
    linea.campoPrecio.className = "precio " + tipo;
    linea.campoCantidad.className = lineaValida(linea) ? "" : "falta";
    linea.textoImporte.textContent = pesos(importeDe(linea));
    linea.rotulo.textContent = tipo === "especial" ? "Normal: $" + linea.producto.precio : "Subtotal";
    linea.marca.hidden = tipo === "normal";
    linea.marca.className = "marca " + tipo;
    linea.marca.textContent = tipo === "mayoreo" ? "Mayoreo" : "Precio especial";
    linea.nota.className = "nota " + tipo;
    linea.nota.textContent = notaMayoreo(linea, tipo);
  }
  const total = totalTicket();
  const escrito = $("recibido").value.trim();
  const recibido = escrito ? aCentavos(escrito) : total;
  const diferencia = recibido - total;
  const cuantos = estado.ticket.length;
  $("total").textContent = $("total-tarjeta").textContent = pesos(total);
  $("cuantos").textContent = cuantos === 1 ? "1 producto" : cuantos + " productos";
  $("cambio-etiqueta").textContent = diferencia < 0 ? "Falta" : "Cambio";
  $("cambio").textContent = Number.isNaN(diferencia) ? "-" : pesos(Math.abs(diferencia));
  $("cambio").className = diferencia < 0 ? "negativo" : "";
  for (const boton of $("formas").children) boton.className = boton.dataset.metodo === estado.metodo ? "activo" : "";
  for (const metodo of ["efectivo", "tarjeta", "fiado"]) $("zona-" + metodo).hidden = estado.metodo !== metodo;

  const cliente = estado.clientes.find((c) => c.id === Number($("cliente").value));
  let fiadoListo = false;
  if (cliente) {
    const debe = Math.round(Number(cliente.saldo) * 100);
    const limite = aCentavos(cliente.limite);
    const pasa = debe + total > limite;
    $("debe-hoy").textContent = pesos(debe);
    $("debe-despues").textContent = pesos(debe + total);
    $("debe-despues").className = pasa ? "negativo" : "";
    $("sobre-limite").textContent = `Pasa su límite de ${pesos(limite)}. Solo el dueño puede autorizarlo.`;
    $("sobre-limite").hidden = !pasa;
    fiadoListo = !pasa || estado.usuario?.rol === "dueno";
  } else {
    $("debe-hoy").textContent = $("debe-despues").textContent = "-";
    $("sobre-limite").hidden = true;
  }

  const lineasListas = cuantos > 0 && estado.ticket.every(lineaValida);
  const pagoListo = { efectivo: recibido >= total, tarjeta: true, fiado: fiadoListo }[estado.metodo];
  $("cobrar").disabled = estado.enviando || !lineasListas || !pagoListo;
  $("cobrar").textContent = estado.metodo === "fiado" ? "Cargar a cuenta" : "Cobrar";
  $("poner-espera").disabled = estado.enviando || !lineasListas;
  dibujarAbiertos();
}

$("recibido").oninput = actualizar;
for (const boton of $("billetes").children) {
  boton.onclick = () => {
    // Sin data-billete es "Exacto": el total del momento.
    $("recibido").value = boton.dataset.billete || (totalTicket() / 100).toFixed(2);
    actualizar();
  };
}
for (const boton of $("formas").children) {
  boton.onclick = seguro(async () => {
    const metodo = boton.dataset.metodo;
    if (metodo === "fiado") {
      if (!estado.usuario) throw new Error("Para fiar entra con tu PIN.");
      await cargarClientes();
    }
    estado.metodo = metodo;
    actualizar();
  });
}
$("cliente").onchange = actualizar;

async function cargarClientes() {
  estado.clientes = await api("/api/clientes");
  const antes = $("cliente").value;
  $("cliente").replaceChildren(
    crear("option", { value: "", textContent: estado.clientes.length ? "Elige un cliente" : "Aún no hay clientes" }),
    ...estado.clientes.map((c) => crear("option", { value: c.id, textContent: c.nombre })));
  if (estado.clientes.some((c) => String(c.id) === antes)) $("cliente").value = antes;
}

// --- Ventas en espera ---

let enEspera = [];

function dibujarAbiertos() {
  $("abiertos").replaceChildren(
    crear("span", { textContent: "Ticket actual · " + pesos(totalTicket()) }),
    ...enEspera.map((t) => crear("button", {
      type: "button", textContent: `En espera: ${t.etiqueta} · $${t.total}`, onclick: seguro(() => retomar(t.id)),
    })));
}

async function cargarEspera() {
  enEspera = await api("/api/espera");
  dibujarAbiertos();
}

const lineasParaEnviar = () => estado.ticket.map((l) => ({
  producto_id: l.producto.id,
  cantidad: (aMilesimas(l.cantidad) / 1000).toFixed(3),
  ...(l.precio === null ? {} : { precio_especial: (aCentavos(l.precio) / 100).toFixed(2) }),
}));

// Bloquea los botones mientras se guarda, para no duplicar con doble clic.
async function ocupado(accion) {
  if (estado.enviando) return;
  estado.enviando = true;
  actualizar();
  try {
    await accion();
  } finally {
    estado.enviando = false;
    actualizar();
  }
}

async function guardarEnEspera() {
  await api("/api/espera", { metodo: "POST", datos: { lineas: lineasParaEnviar() } });
  vaciar();
}

$("poner-espera").onclick = seguro(() => ocupado(async () => {
  await guardarEnEspera();
  await cargarEspera();
}));

async function retomar(id) {
  await ocupado(async () => {
    // Si hay algo sin cobrar, se guarda primero: nada se pierde al cambiar de ticket.
    if (estado.ticket.length) {
      if (!estado.ticket.every(lineaValida)) throw new Error("Corrige el ticket actual antes de cambiar.");
      await guardarEnEspera();
    }
    try {
      const lineas = await api(`/api/espera/${id}/retomar`, { metodo: "POST" });
      const productos = await Promise.allSettled(lineas.map((l) => api("/api/productos/" + l.producto_id)));
      estado.ticket = lineas.flatMap((l, i) => productos[i].status !== "fulfilled" ? [] : [{
        producto: productos[i].value, cantidad: l.cantidad,
        precio: estado.usuario ? l.precio_especial : null,
      }]);
      if (estado.ticket.length < lineas.length) avisar("Algún producto del ticket ya no existe y se quitó.");
      $("resumen").hidden = true;
      dibujarTicket();
    } finally {
      await cargarEspera();
    }
  });
}

function vaciar() {
  estado.ticket = [];
  estado.metodo = "efectivo";
  $("recibido").value = "";
  $("cliente").value = "";
  cerrarBascula();
  dibujarTicket();
  $("buscar").focus();
}
$("cancelar").onclick = () => { $("resumen").hidden = true; vaciar(); };

$("cobrar").onclick = seguro(() => ocupado(async () => {
  const datos = { metodo: estado.metodo, lineas: lineasParaEnviar() };
  if (estado.metodo === "efectivo" && $("recibido").value.trim()) {
    datos.recibido = (aCentavos($("recibido").value) / 100).toFixed(2);
  }
  if (estado.metodo === "fiado") datos.cliente_id = Number($("cliente").value);
  const venta = await api("/api/ventas", { metodo: "POST", datos });
  vaciar();
  const pago = venta.metodo === "fiado" ? `\nCargado a ${venta.cliente}. Ahora debe $${venta.saldo_cliente}`
    : venta.metodo === "tarjeta" ? "\nPago con tarjeta" : `\nCambio: $${venta.cambio}`;
  $("resumen").textContent = `Venta ${venta.id} registrada\nTotal: $${venta.total}${pago}`;
  $("resumen").hidden = false;
  await cargarRapidos();
}));
