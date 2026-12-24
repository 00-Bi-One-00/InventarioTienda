"use strict";

// Entradas de mercancía, inventario, precios y registro de producto. Usa las funciones de app.js.
const esDueno = () => estado.usuario?.rol === "dueno";
const unidadCorta = (p) => (p.unidad === "kg" ? " kg" : "");

function exigirPin() {
  if (!estado.usuario) throw new Error("Para entrar a esta sección usa tu PIN.");
}

// Coincide por nombre (sin acentos), código corto o código de barras.
const sinAcentos = (texto) => texto.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
const coincide = (p, buscado) => sinAcentos(p.nombre).includes(sinAcentos(buscado))
  || p.codigo_corto === buscado || p.codigo_barras === buscado;

// --- Entradas ---

const CLAVE_BORRADOR = "borrador-entrada";
let entrada = { proveedor: "", lineas: [] };

// El borrador se guarda en este equipo, para no perder la captura si se cierra la página.
function guardarBorrador() {
  entrada.proveedor = $("proveedor").value;
  localStorage.setItem(CLAVE_BORRADOR, JSON.stringify(entrada));
}

function leerBorrador() {
  try {
    const guardado = JSON.parse(localStorage.getItem(CLAVE_BORRADOR));
    if (guardado?.lineas) entrada = guardado;
  } catch { /* un borrador dañado se ignora */ }
}

async function mostrarEntradas() {
  exigirPin();
  leerBorrador();
  const productos = await api("/api/inventario");
  // Las existencias y precios del borrador pueden haber cambiado desde que se capturó.
  entrada.lineas = (await Promise.all(entrada.lineas.map(async (l) => {
    if (!productos.some((p) => p.id === l.producto.id)) return null;
    l.producto = await api(`/api/productos/${l.producto.id}/ficha`);
    if (!esDueno()) l.precio = l.producto.precio;
    return l;
  }))).filter(Boolean);
  $("proveedor").value = entrada.proveedor;
  $("entrada-resultados").replaceChildren();
  $("entrada-aviso").hidden = true;
  $("por-surtir").replaceChildren(...productos.filter((p) => p.estado !== "Suficiente").slice(0, 12).map((p) =>
    crear("li", {}, crear("span", { textContent: p.nombre }),
      crear("strong", { className: p.estado === "Agotado" ? "negativo" : "antes",
        textContent: p.estado === "Agotado" ? "Agotado" : `Quedan ${p.existencia}${unidadCorta(p)}` }))));
  mostrar("vista-entradas");
  dibujarEntrada();
  $("entrada-buscar").focus();
}

// Cantidad total de una línea, en milésimas: presentaciones por su contenido, más sueltas.
function totalLinea(l) {
  const presentacion = l.producto.presentaciones[l.presentacion];
  const veces = l.cuantas.trim() ? aMilesimas(l.cuantas) : 0;
  if (!presentacion) return veces;
  const sueltas = l.sueltas.trim() ? aMilesimas(l.sueltas) : 0;
  return Math.round(veces * aMilesimas(presentacion.cantidad) / 1000) + sueltas;
}

function costoSugerido(producto, i) {
  const presentacion = producto.presentaciones[i];
  if (!presentacion) return producto.costo;
  return (aCentavos(presentacion.costo) / (aMilesimas(presentacion.cantidad) / 1000) / 100).toFixed(2);
}

async function agregarEntrada(id) {
  const producto = await api(`/api/productos/${id}/ficha`);
  $("entrada-resultados").replaceChildren();
  $("entrada-aviso").hidden = true;
  if (!entrada.lineas.some((l) => l.producto.id === id)) {
    entrada.lineas.push({ producto, presentacion: -1, cuantas: "", sueltas: "",
      costo: producto.costo, precio: producto.precio });
  }
  guardarBorrador();
  dibujarEntrada();
  $("entrada-lineas").querySelectorAll("tr")[entrada.lineas.findIndex((l) => l.producto.id === id)]
    ?.querySelector("input")?.focus();
}

function dibujarEntrada() {
  const filas = entrada.lineas.map((l) => {
    const p = l.producto;
    const campo = (clave, rotulo, extra = {}) => crear("input", {
      value: l[clave], inputMode: "decimal", autocomplete: "off", ariaLabel: `${rotulo} de ${p.nombre}`,
      oninput: (e) => { l[clave] = e.target.value; guardarBorrador(); calcularEntrada(); },
      onkeydown: (e) => { if (e.key === "Enter") $("entrada-buscar").focus(); },
      ...extra,
    });
    const elegir = crear("select", {
      ariaLabel: "Cómo llegó " + p.nombre,
      onchange: (e) => {
        l.presentacion = Number(e.target.value);
        l.costo = costoSugerido(p, l.presentacion);
        guardarBorrador();
        dibujarEntrada();
      },
    }, crear("option", { value: -1, textContent: p.unidad === "kg" ? "Kilos" : "Piezas" }),
      ...p.presentaciones.map((x, i) => crear("option", { value: i, textContent: `${x.nombre} (${x.cantidad})` })));
    elegir.value = l.presentacion;
    const llego = crear("div", { className: "llego" }, campo("cuantas", "Cantidad"));
    if (p.presentaciones.length) llego.prepend(elegir);
    if (p.presentaciones[l.presentacion]) llego.append("+ sueltas", campo("sueltas", "Sueltas"));
    l.celdaTotal = crear("strong");
    l.celdaExistencia = crear("strong", { className: "positivo" });
    return crear("tr", {},
      crear("th", { scope: "row", textContent: p.nombre }),
      crear("td", {}, llego),
      crear("td", {}, l.celdaTotal),
      crear("td", {}, campo("costo", "Costo")),
      crear("td", {}, campo("precio", "Precio", { readOnly: !esDueno() })),
      crear("td", {}, p.existencia + " → ", l.celdaExistencia),
      crear("td", {}, crear("button", {
        type: "button", className: "quitar", ariaLabel: "Quitar " + p.nombre,
        onclick: () => { entrada.lineas.splice(entrada.lineas.indexOf(l), 1); guardarBorrador(); dibujarEntrada(); },
      }, iconoBasura())));
  });
  if (!filas.length) filas.push(crear("tr", {}, crear("td", { colSpan: 7, className: "tenue", textContent: "Todavía no hay productos en esta entrada." })));
  $("entrada-lineas").replaceChildren(...filas);
  calcularEntrada();
}

const lineaEntradaValida = (l) => totalLinea(l) > 0 && aCentavos(l.costo) >= 0 && aCentavos(l.precio) >= 0
  && !(l.producto.unidad === "pieza" && totalLinea(l) % 1000);

function calcularEntrada() {
  let costo = 0;
  for (const l of entrada.lineas) {
    const total = totalLinea(l) || 0;
    l.celdaTotal.textContent = total / 1000 + unidadCorta(l.producto);
    l.celdaExistencia.textContent = (aMilesimasConSigno(l.producto.existencia) + total) / 1000 + unidadCorta(l.producto);
    costo += Math.floor(((aCentavos(l.costo) || 0) * total + 500) / 1000);
  }
  const n = entrada.lineas.length;
  $("entrada-cuantos").textContent = n === 1 ? "1 producto" : n + " productos";
  $("entrada-total").textContent = pesos(costo);
  $("entrada-guardar").disabled = estado.enviando || !n || !entrada.lineas.every(lineaEntradaValida);
}

const aMilesimasConSigno = (texto) => Math.round(Number(texto) * 1000);   // admite negativos

$("form-entrada-buscar").onsubmit = seguro(async () => {
  const texto = $("entrada-buscar").value.trim();
  if (!texto) return;
  $("entrada-buscar").value = "";
  const encontrados = await api("/api/productos?q=" + encodeURIComponent(texto));
  if (encontrados.length === 1) return agregarEntrada(encontrados[0].id);
  const opciones = encontrados.map((p) => crear("button", { type: "button", onclick: seguro(() => agregarEntrada(p.id)) },
    crear("span", { textContent: p.nombre }), crear("span", { className: "tenue", textContent: "Hay " + p.existencia })));
  if (!encontrados.length) {
    // Un código escaneado que no existe pasa directo al registro.
    const esCodigo = /^\d{6,}$/.test(texto);
    opciones.push(crear("button", { type: "button", textContent: `No se encontró "${texto}". Registrarlo como producto nuevo`,
      onclick: seguro(() => mostrarProducto(null, esCodigo ? { codigo_barras: texto } : { nombre: texto })) }));
  }
  $("entrada-resultados").replaceChildren(...opciones);
});

$("proveedor").oninput = guardarBorrador;
$("producto-nuevo").onclick = seguro(() => mostrarProducto(null));
$("entrada-borrador").onclick = () => {
  guardarBorrador();
  $("entrada-aviso").textContent = "Borrador guardado en este equipo. Puedes seguir después.";
  $("entrada-aviso").hidden = false;
};

$("entrada-guardar").onclick = seguro(() => ocupadoEn(calcularEntrada, async () => {
  const datos = {
    proveedor: $("proveedor").value,
    lineas: entrada.lineas.map((l) => ({
      producto_id: l.producto.id,
      cantidad: (totalLinea(l) / 1000).toFixed(3),
      costo: (aCentavos(l.costo) / 100).toFixed(2),
      ...(esDueno() && aCentavos(l.precio) !== aCentavos(l.producto.precio)
        ? { precio: (aCentavos(l.precio) / 100).toFixed(2) } : {}),
    })),
  };
  const r = await api("/api/entradas", { metodo: "POST", datos });
  entrada = { proveedor: "", lineas: [] };
  localStorage.removeItem(CLAVE_BORRADOR);
  await mostrarEntradas();
  $("entrada-aviso").textContent = `Entrada guardada. Se sumaron ${r.productos} producto(s) al inventario. Costo de la compra: $${r.costo_total}.`;
  $("entrada-aviso").hidden = false;
}));

// Como ocupado() de Ventas, pero para otras pantallas: evita guardar dos veces.
async function ocupadoEn(refrescar, accion) {
  if (estado.enviando) return;
  estado.enviando = true;
  refrescar();
  try {
    await accion();
  } finally {
    estado.enviando = false;
    refrescar();
  }
}

// --- Inventario ---

let existencias = [];
let categoriaElegida = "";
let ajustando = null;

async function mostrarInventario() {
  exigirPin();
  existencias = await api("/api/inventario");
  const cuantos = (e) => existencias.filter((p) => p.estado === e).length;
  $("cifras").replaceChildren(...[["Productos registrados", existencias.length, ""], ["Agotados", cuantos("Agotado"), "negativo"],
    ["Críticos", cuantos("Crítico"), "antes"], ["Bajos", cuantos("Bajo"), ""]].map(([titulo, valor, clase]) =>
    crear("div", { className: "tarjeta" }, crear("span", { textContent: titulo }), crear("strong", { textContent: valor, className: clase }))));
  const categorias = [...new Set(existencias.map((p) => p.categoria))].sort((a, b) => a.localeCompare(b, "es"));
  if (!categorias.includes(categoriaElegida)) categoriaElegida = "";
  $("categorias").replaceChildren(...["", ...categorias].map((c) => crear("button", {
    type: "button", textContent: c || "Todos", className: c === categoriaElegida ? "activo" : "",
    onclick: (e) => {
      categoriaElegida = c;
      for (const boton of $("categorias").children) boton.className = boton === e.target ? "activo" : "";
      filtrarInventario();
    },
  })));
  $("form-ajuste").hidden = true;
  mostrar("vista-inventario");
  filtrarInventario();
}

function filtrarInventario() {
  const texto = $("filtro").value.trim();
  const visibles = existencias.filter((p) => (!categoriaElegida || p.categoria === categoriaElegida)
    && (!texto || coincide(p, texto)));
  $("filas-inventario").replaceChildren(...visibles.map((p) => crear("tr", {},
    crear("th", { scope: "row", textContent: p.nombre }),
    crear("td", { className: "tenue", textContent: p.categoria }),
    crear("td", {}, crear("strong", { textContent: p.existencia + unidadCorta(p) })),
    crear("td", { textContent: p.minimo + unidadCorta(p) }),
    crear("td", {}, crear("span", { className: "estado " + p.estado, textContent: p.estado })),
    crear("td", { textContent: p.vendidos + unidadCorta(p) }),
    crear("td", { textContent: "$" + p.precio + (p.unidad === "kg" ? " / kg" : "") }),
    crear("td", {},
      crear("button", { type: "button", textContent: "Ajustar", onclick: () => abrirAjuste(p) }),
      crear("button", { type: "button", textContent: "Editar", onclick: seguro(() => mostrarProducto(p.id)) })))));
  $("pie-inventario").textContent = `Mostrando ${visibles.length} de ${existencias.length}. `
    + "Agotado = 0. Crítico = la mitad del mínimo o menos. Bajo = por debajo del mínimo.";
}

$("filtro").oninput = filtrarInventario;

function rotularAjuste() {
  $("ajuste-rotulo").textContent = $("ajuste-tipo").value === "merma" ? "¿Cuánto se perdió?" : "¿Cuánto hay en realidad?";
}
$("ajuste-tipo").onchange = rotularAjuste;

function abrirAjuste(p) {
  ajustando = p;
  $("form-ajuste").reset();
  $("ajuste-nombre").textContent = `Ajustar ${p.nombre} (hay ${p.existencia}${unidadCorta(p)})`;
  rotularAjuste();
  $("form-ajuste").hidden = false;
  $("ajuste-cantidad").focus();
}
$("ajuste-cancelar").onclick = () => { $("form-ajuste").hidden = true; };

$("form-ajuste").onsubmit = seguro(async () => {
  const valor = aMilesimas($("ajuste-cantidad").value);
  if (Number.isNaN(valor)) throw new Error("Escribe la cantidad.");
  await ocupadoEn(() => {}, async () => {
    await api("/api/inventario/ajuste", { metodo: "POST", datos: {
      producto_id: ajustando.id, tipo: $("ajuste-tipo").value, cantidad: (valor / 1000).toFixed(3) } });
    await mostrarInventario();
  });
});

// --- Precios ---

let catalogo = [];
const pendientes = new Map();   // producto_id -> texto del precio nuevo
let delHistorial = null;

const precioNuevo = (p) => (pendientes.has(p.id) ? pendientes.get(p.id) : p.precio);
const cambio = (p) => pendientes.has(p.id) && aCentavos(pendientes.get(p.id)) !== aCentavos(p.precio);

async function mostrarPrecios() {
  exigirPin();
  catalogo = await api("/api/inventario");
  for (const id of pendientes.keys()) if (!catalogo.some((p) => p.id === id)) pendientes.delete(id);
  mostrar("vista-precios");
  dibujarPrecios();
  const inicial = catalogo.find((p) => p.id === delHistorial) || catalogo.find((p) => p.precio_cambiante);
  if (inicial) await verHistorial(inicial);
}

async function verHistorial(p) {
  delHistorial = p.id;
  const filas = await api(`/api/productos/${p.id}/precios`);
  if (delHistorial !== p.id) return;
  $("historial-titulo").textContent = "Historial: " + p.nombre;
  $("historial").replaceChildren(...filas.map((h) => crear("tr", {},
    crear("th", { scope: "row", textContent: h.fecha.slice(8, 10) + "/" + h.fecha.slice(5, 7) + "/" + h.fecha.slice(0, 4) }),
    crear("td", { textContent: "$" + h.precio }), crear("td", { textContent: h.quien || "" }))));
  if (!filas.length) $("historial").append(crear("tr", {}, crear("td", { colSpan: 3, className: "tenue", textContent: "Aún no ha cambiado de precio." })));
}

// Campo de precio con su aviso de "sin guardar"; se actualiza sin redibujar.
function campoDePrecio(p, caja) {
  const nota = crear("span", { className: "antes" });
  const campo = crear("input", {
    value: precioNuevo(p), inputMode: "decimal", autocomplete: "off", readOnly: !esDueno(),
    ariaLabel: "Precio de " + p.nombre,
    onfocus: seguro(() => verHistorial(p)),
    oninput: () => poner(campo.value),
  });
  const marcar = () => {
    caja.classList.toggle("cambiado", cambio(p));
    nota.textContent = cambio(p) ? "Sin guardar. Antes $" + p.precio : "";
  };
  function poner(texto) {
    pendientes.set(p.id, texto);
    if (aCentavos(texto) === aCentavos(p.precio)) pendientes.delete(p.id);
    marcar();
    estadoPrecios();
  }
  marcar();
  return { campo, nota, poner, dinero: crear("div", { className: "dinero" }, crear("span", { textContent: "$" }), campo) };
}

function filtrarPrecios() {
  const texto = $("buscaprecio").value.trim();
  const encontrados = texto ? catalogo.filter((p) => coincide(p, texto)).slice(0, 20) : [];
  $("precios-nota").textContent = texto ? `${encontrados.length} resultado(s). Escribe el precio nuevo y guarda.`
    : `Escribe para buscar entre los ${catalogo.length} productos.`;
  $("precios-resultados").replaceChildren(...encontrados.map((p) => {
    const renglon = crear("div", { className: "renglon" });
    const precio = campoDePrecio(p, renglon);
    renglon.append(crear("div", {}, crear("strong", { textContent: p.nombre }),
      crear("span", { className: "tenue", textContent: [p.categoria, p.codigo_barras || p.codigo_corto].filter(Boolean).join(" · ") })),
      precio.nota, precio.dinero);
    return renglon;
  }));
}

function dibujarPrecios() {
  $("cambiantes").replaceChildren(...catalogo.filter((p) => p.precio_cambiante).map((p) => {
    const tarjeta = crear("div", { className: "tarjeta" });
    const precio = campoDePrecio(p, tarjeta);
    const mover = (pesosMas) => {
      const actual = aCentavos(precio.campo.value) || 0;
      precio.campo.value = (Math.max(0, actual + pesosMas * 100) / 100).toFixed(2);
      precio.poner(precio.campo.value);
    };
    const boton = (signo, nombre, delta) => crear("button", {
      type: "button", textContent: signo, ariaLabel: nombre, disabled: !esDueno(), onclick: () => mover(delta),
    });
    tarjeta.append(crear("div", { className: "par" }, crear("strong", { textContent: p.nombre }),
      crear("strong", { className: "positivo", textContent: p.codigo_corto || "" })), precio.nota,
      crear("div", { className: "mas-menos" }, boton("\u2212", "Bajar un peso", -1), precio.dinero, boton("+", "Subir un peso", 1)),
      crear("span", { className: "tenue centro", textContent: p.unidad === "kg" ? "por kg" : "por pieza" }));
    return tarjeta;
  }));
  filtrarPrecios();
  estadoPrecios();
}

function estadoPrecios() {
  const cambios = catalogo.filter(cambio);
  const n = cambios.length;
  const validos = [...pendientes.values()].every((t) => !Number.isNaN(aCentavos(t)));
  $("sin-guardar").hidden = !n;
  $("sin-guardar-texto").textContent = `Tienes ${n} precio(s) sin guardar. Ventas sigue cobrando el precio anterior.`;
  $("precios-estado").textContent = n ? `${n} cambio(s) sin guardar` : "Todo guardado";
  $("precios-estado").className = n ? "antes" : "exito";
  $("guardar-precios").textContent = n ? `Guardar ${n} cambio(s)` : "Sin cambios por guardar";
  for (const boton of document.querySelectorAll(".guardar-precios")) {
    boton.disabled = estado.enviando || !n || !validos || !esDueno();
  }
}

$("buscaprecio").oninput = filtrarPrecios;
$("deshacer-precios").onclick = () => { pendientes.clear(); dibujarPrecios(); };
for (const boton of document.querySelectorAll(".guardar-precios")) {
  boton.onclick = seguro(async () => { await ocupadoEn(estadoPrecios, async () => {
    const cambios = catalogo.filter(cambio).map((p) => ({
      producto_id: p.id, precio: (aCentavos(pendientes.get(p.id)) / 100).toFixed(2) }));
    await api("/api/precios", { metodo: "POST", datos: { cambios } });
    pendientes.clear();
    await mostrarPrecios();
  });
    // Va después: al terminar de guardar se vuelve a dibujar el estado.
    if (!pendientes.size) $("precios-estado").textContent = "Guardado. Ventas ya cobra el precio nuevo.";
  });
}

// --- Registro de producto ---

let editando = null;   // id, o null si es nuevo
let volverA = mostrarInventario;

function renglonPresentacion(x = { nombre: "", cantidad: "", costo: "" }) {
  const fila = crear("div", { className: "nivel" });
  fila.append(
    crear("input", { className: "ancho-nombre", value: x.nombre, placeholder: "Ej. Caja grande", ariaLabel: "Nombre de la presentación" }),
    "trae", crear("input", { value: x.cantidad, inputMode: "decimal", ariaLabel: "Cuánto trae" }),
    "y cuesta $", crear("input", { value: x.costo, inputMode: "decimal", ariaLabel: "Costo de la presentación" }),
    crear("button", { type: "button", className: "quitar", ariaLabel: "Quitar presentación", onclick: () => fila.remove() }, iconoBasura()));
  return fila;
}

function renglonNivel(n = { desde: "", precio: "" }) {
  const fila = crear("div", { className: "nivel" });
  fila.append("Desde", crear("input", { value: n.desde, inputMode: "decimal", ariaLabel: "Desde qué cantidad" }),
    "cobrar $", crear("input", { value: n.precio, inputMode: "decimal", ariaLabel: "Precio de mayoreo" }), "c/u",
    crear("button", { type: "button", className: "quitar", ariaLabel: "Quitar nivel", onclick: () => fila.remove() }, iconoBasura()));
  return fila;
}

$("mas-presentacion").onclick = () => $("p-presentaciones").append(renglonPresentacion());
$("mas-nivel").onclick = () => $("p-mayoreo").append(renglonNivel());

let confirmandoBaja = false;

async function mostrarProducto(id, inicial = {}) {
  exigirPin();
  volverA = $("vista-entradas").hidden ? mostrarInventario : mostrarEntradas;
  const [categorias, p] = await Promise.all([api("/api/categorias"),
    id ? api(`/api/productos/${id}/ficha`) : { unidad: "pieza", presentaciones: [], mayoreo: [], ...inicial }]);
  editando = id;
  $("form-producto").reset();
  $("lista-categorias").replaceChildren(...categorias.map((c) => crear("option", { value: c })));
  for (const [campo, clave] of [["nombre", "nombre"], ["barras", "codigo_barras"], ["corto", "codigo_corto"],
    ["categoria", "categoria"], ["unidad", "unidad"], ["precio", "precio"], ["costo", "costo"], ["minimo", "minimo"]]) {
    $("p-" + campo).value = p[clave] ?? "";
  }
  $("p-cambiante").checked = Boolean(p.precio_cambiante);
  $("p-presentaciones").replaceChildren(...p.presentaciones.map(renglonPresentacion));
  $("p-mayoreo").replaceChildren(...p.mayoreo.map(renglonNivel));
  $("producto-titulo").textContent = id ? "Editar producto" : "Registro de producto";
  const bloqueado = Boolean(id) && !esDueno();
  $("solo-dueno").hidden = !bloqueado;
  for (const control of $("form-producto").querySelectorAll("input, select, button")) control.disabled = bloqueado;
  $("producto-baja").hidden = !id || bloqueado;
  confirmandoBaja = false;
  $("producto-baja").textContent = "Dar de baja";
  mostrar("vista-producto");
  $("p-nombre").focus();
}

$("producto-volver").onclick = seguro(() => volverA());

function decimal(texto, decimales, nombre, vacio) {
  if (!texto.trim() && vacio !== undefined) return vacio;
  const valor = numero(texto);
  if (Number.isNaN(valor)) throw new Error("Revisa " + nombre + ".");
  return valor.toFixed(decimales);
}

// El lector de códigos manda Enter: no debe guardar el producto a medias.
$("form-producto").onkeydown = (e) => { if (e.key === "Enter" && e.target.tagName === "INPUT") e.preventDefault(); };

$("form-producto").onsubmit = seguro(async () => {
  const valores = (fila) => [...fila.querySelectorAll("input")].map((c) => c.value);
  const datos = {
    nombre: $("p-nombre").value,
    categoria: $("p-categoria").value,
    unidad: $("p-unidad").value,
    codigo_barras: $("p-barras").value,
    codigo_corto: $("p-corto").value,
    precio: decimal($("p-precio").value, 2, "el precio de venta"),
    costo: decimal($("p-costo").value, 2, "el costo", "0"),
    minimo: decimal($("p-minimo").value, 3, "el mínimo", "0"),
    precio_cambiante: $("p-cambiante").checked,
    presentaciones: [...$("p-presentaciones").children].map(valores).map(([nombre, cant, costo]) => ({
      nombre, cantidad: decimal(cant, 3, "cuánto trae la presentación"), costo: decimal(costo, 2, "el costo de la presentación") })),
    mayoreo: [...$("p-mayoreo").children].map(valores).map(([desde, precio]) => ({
      desde: decimal(desde, 3, "la cantidad de mayoreo"), precio: decimal(precio, 2, "el precio de mayoreo") })),
  };
  if (!datos.nombre.trim() || !datos.categoria.trim()) throw new Error("Escribe el nombre y la categoría.");
  await ocupadoEn(() => {}, async () => {
    const guardado = await api(editando ? "/api/productos/" + editando : "/api/productos",
      { metodo: editando ? "PUT" : "POST", datos });
    const nuevo = !editando;
    await volverA();
    // Un producto nuevo registrado desde Entradas se agrega a la captura.
    if (nuevo && volverA === mostrarEntradas) await agregarEntrada(guardado.id);
  });
});

// Dos toques, igual que al cerrar la caja.
$("producto-baja").onclick = seguro(async () => {
  if (!confirmandoBaja) {
    confirmandoBaja = true;
    $("producto-baja").textContent = "Confirmar: dar de baja";
    return;
  }
  await api("/api/productos/" + editando, { metodo: "DELETE" });
  await volverA();
});
