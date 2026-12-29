"use strict";

// Corte de caja y entradas/salidas de efectivo. Usa las funciones de app.js.
const MOTIVOS = {
  salida: ["Pago a proveedor", "Gasto de la tienda", "Retiro del dueño", "Otro"],
  entrada: ["Cambio (morralla)", "Préstamo a la caja", "Otro"],
};
const caja = { corte: null, tipo: "salida", motivo: MOTIVOS.salida[0], confirmando: false };

const centavosDe = (texto) => Math.round(Number(texto) * 100);   // admite negativos
const conSigno = (centavos) => (centavos < 0 ? "\u2212" : "") + pesos(Math.abs(centavos));
const diaMes = (fecha) => fecha.slice(8, 10) + "/" + fecha.slice(5, 7);
const cuantos = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`;
const celda = (texto, clase = "") => crear("td", { textContent: texto, className: clase });

// --- Corte ---

// Lo que se confirma o escribe que hay en la caja; NaN mientras no se haga.
const contado = () => aCentavos($("contado").value);

function compararCaja() {
  // Cualquier cambio en la cantidad pide confirmar de nuevo el cierre.
  caja.confirmando = false;
  $("cerrar-turno").textContent = "Cerrar turno";
  const hay = contado();
  const falta = Number.isNaN(hay) || !caja.corte;
  $("diferencia").hidden = $("cerrar-turno").disabled = falta;
  if (falta) return;
  const diferencia = hay - centavosDe(caja.corte.debe_haber);
  $("diferencia").className = diferencia === 0 ? "cuadra" : diferencia > 0 ? "sobra" : "falta-dinero";
  $("dif-titulo").textContent = diferencia === 0 ? "La caja cuadra" : diferencia > 0 ? "Sobra dinero" : "Falta dinero";
  $("dif-pista").textContent = diferencia === 0 ? "Coincide con lo calculado."
    : "Revisa la cantidad. Si es correcta, escribe una nota para el dueño.";
  $("dif-monto").textContent = (diferencia > 0 ? "+" : "") + conSigno(diferencia);
}

$("contado").oninput = compararCaja;
$("si-cuadra").onclick = () => {
  $("contado").value = caja.corte.debe_haber;
  compararCaja();
};

async function mostrarCorte() {
  if (!estado.usuario) throw new Error("Para ver la caja entra con tu PIN.");
  const c = await api("/api/corte");
  caja.corte = c;
  $("turno").textContent = `Turno abierto por ${c.abrio} el ${diaMes(c.abierto_en)} a las ${c.abierto_en.slice(11, 16)}`;
  const filas = [
    ["Fondo inicial", c.fondo_inicial, 1],
    [`+ Ventas en efectivo (${cuantos(c.metodos.efectivo.tickets, "ticket", "tickets")})`, c.ventas_efectivo, 1],
    [`+ Abonos de fiado en efectivo (${c.numero_abonos})`, c.abonos_efectivo, 1],
    ["+ Entradas de efectivo", c.entradas, 1],
    ["\u2212 Salidas de efectivo", c.salidas, -1],
    ["\u2212 Devoluciones en efectivo", c.devoluciones_efectivo, -1],
  ];
  $("conceptos").replaceChildren(...filas.map(([concepto, monto, signo]) => crear("tr", {},
    crear("th", { scope: "row", textContent: concepto }),
    celda(conSigno(signo * centavosDe(monto)), "importe" + (signo < 0 ? " negativo" : "")))));
  const debe = centavosDe(c.debe_haber);
  $("debe-haber").textContent = $("calculado").textContent = conSigno(debe);
  $("si-cuadra").textContent = "Sí, hay " + pesos(debe);
  // Si salió más de lo que había, no se puede confirmar una cantidad negativa.
  $("si-cuadra").hidden = debe < 0;
  $("contado").value = "";
  const resumen = (titulo, total, pie) => crear("div", { className: "tarjeta" },
    crear("span", { className: "tenue", textContent: titulo }),
    crear("strong", { textContent: "$" + total }), crear("span", { className: "tenue", textContent: pie }));
  $("resumenes").replaceChildren(
    resumen("Tarjeta (no entra a la caja)", c.metodos.tarjeta.total, cuantos(c.metodos.tarjeta.tickets, "venta", "ventas") + " · revisar contra la terminal"),
    resumen("Fiado (no entra a la caja)", c.metodos.fiado.total, cuantos(c.metodos.fiado.tickets, "venta", "ventas") + " a cuenta de clientes"),
    resumen("Total vendido en el turno", c.total_vendido, cuantos(c.tickets, "ticket", "tickets")));
  $("cajeros").replaceChildren(...c.cajeros.map((v) => crear("tr", {},
    crear("th", { scope: "row", textContent: v.nombre }), celda(v.tickets),
    celda("$" + v.efectivo), celda("$" + v.tarjeta), celda("$" + v.fiado))));
  $("cerrado").hidden = $("cortes").hidden = true;
  $("corte-actual").hidden = false;
  mostrar("vista-corte");
  compararCaja();
}

// Dos toques: un turno cerrado no se puede volver a abrir.
$("cerrar-turno").onclick = seguro(async () => {
  if (!caja.confirmando) {
    caja.confirmando = true;
    $("cerrar-turno").textContent = `Confirmar cierre con ${pesos(contado())} en la caja`;
    return;
  }
  if (estado.enviando) return;
  estado.enviando = true;
  try {
    const r = await api("/api/caja/cerrar", { metodo: "POST", datos: {
      turno_id: caja.corte.turno_id, contado: (contado() / 100).toFixed(2), nota: $("nota-corte").value } });
    const diferencia = centavosDe(r.diferencia);
    $("cerrado").replaceChildren(
      crear("strong", { textContent: "Turno cerrado" }),
      crear("span", { textContent: `Debía haber $${r.esperado}, había $${r.contado}. `
        + (diferencia ? `${diferencia > 0 ? "Sobraron" : "Faltaron"} ${pesos(Math.abs(diferencia))}.` : "La caja cuadró.") }),
      crear("button", { type: "button", className: "principal", textContent: "Abrir un turno nuevo", onclick: seguro(entrarAVender) }));
    $("cerrado").hidden = false;
    $("corte-actual").hidden = true;
    $("nota-corte").value = "";
  } finally {
    estado.enviando = false;
  }
});

$("ver-cortes").onclick = seguro(async () => {
  if (!$("cortes").hidden) { $("cortes").hidden = true; return; }
  const cortes = await api("/api/cortes");
  $("lista-cortes").replaceChildren(...cortes.map((c) => crear("tr", {},
    crear("th", { scope: "row", textContent: `${diaMes(c.cerrado_en)} ${c.cerrado_en.slice(11, 16)}`, title: c.nota || "" }),
    celda(c.abrio + (c.nota ? ` · ${c.nota}` : "")), celda("$" + c.esperado), celda("$" + c.contado),
    celda(conSigno(centavosDe(c.diferencia)), centavosDe(c.diferencia) < 0 ? "negativo" : ""))));
  if (!cortes.length) $("lista-cortes").append(crear("tr", {}, crear("td", { colSpan: 5, textContent: "Aún no hay cortes cerrados." })));
  $("cortes").hidden = false;
});

// --- Entradas y salidas ---

function dibujarFormulario() {
  for (const boton of $("tipos").children) boton.className = boton.dataset.tipo === caja.tipo ? caja.tipo : "";
  $("motivos").replaceChildren(...MOTIVOS[caja.tipo].map((motivo) => crear("button", {
    type: "button", textContent: motivo, className: motivo === caja.motivo ? "activo" : "",
    onclick: () => { caja.motivo = motivo; dibujarFormulario(); },
  })));
  $("zona-pin").hidden = !(caja.motivo === "Retiro del dueño" && estado.usuario?.rol !== "dueno");
  const monto = aCentavos($("monto").value);
  $("registrar").className = "grande " + caja.tipo;
  $("registrar").textContent = `Registrar ${caja.tipo} de ${pesos(monto > 0 ? monto : 0)}`;
}

for (const boton of $("tipos").children) {
  boton.onclick = () => {
    caja.tipo = boton.dataset.tipo;
    caja.motivo = MOTIVOS[caja.tipo][0];
    dibujarFormulario();
  };
}
$("monto").oninput = dibujarFormulario;

function mostrarMovimientos(datos) {
  $("suma-entradas").textContent = "$" + datos.entradas;
  $("suma-salidas").textContent = "$" + datos.salidas;
  $("lista-efectivo").replaceChildren(...datos.movimientos.map((m) => crear("tr", {},
    crear("th", { scope: "row", textContent: m.fecha.slice(11, 16) }), celda(m.concepto), celda(m.quien),
    celda((m.tipo === "salida" ? "\u2212$" : "+$") + m.monto, "importe " + (m.tipo === "salida" ? "negativo" : "positivo")))));
}

async function mostrarEfectivo() {
  if (!estado.usuario) throw new Error("Para mover efectivo entra con tu PIN.");
  mostrarMovimientos(await api("/api/efectivo"));
  $("form-efectivo").reset();
  dibujarFormulario();
  mostrar("vista-efectivo");
}

$("form-efectivo").onsubmit = seguro(async () => {
  const monto = aCentavos($("monto").value);
  if (!(monto > 0)) throw new Error("Escribe la cantidad.");
  if (estado.enviando) return;
  estado.enviando = true;
  try {
    const datos = { tipo: caja.tipo, motivo: caja.motivo, monto: (monto / 100).toFixed(2), nota: $("nota").value };
    if (!$("zona-pin").hidden && $("pin-dueno").value) datos.pin_dueno = $("pin-dueno").value;
    mostrarMovimientos(await api("/api/efectivo", { metodo: "POST", datos }));
    $("form-efectivo").reset();
    dibujarFormulario();
  } finally {
    $("pin-dueno").value = "";
    estado.enviando = false;
  }
});

// --- Menú e inicio ---

const SECCIONES = {
  ventas: entrarAVender, entradas: mostrarEntradas, inventario: mostrarInventario, precios: mostrarPrecios,
  fiado: mostrarFiado, corte: mostrarCorte, efectivo: mostrarEfectivo, devoluciones: mostrarDevoluciones, dashboard: mostrarDashboard, ajustes: mostrarAjustes, notas: mostrarNotas,
};
for (const boton of document.querySelectorAll("[data-ir]")) {
  boton.onclick = seguro(() => SECCIONES[boton.dataset.ir]());
}

seguro(async () => {
  if (!await revisarEquipo()) return;
  await ponerNombreTienda();
  const guardado = sessionStorage.getItem("usuario");
  if (guardado) {
    estado.usuario = JSON.parse(guardado);
    return entrarAVender();
  }
  await mostrarAcceso();
})();
