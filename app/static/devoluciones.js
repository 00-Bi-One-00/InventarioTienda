"use strict";

// Devoluciones y cancelaciones. Usa las funciones de app.js.
const devol = { ticket: null, marcas: [], confirmando: false };
const hora = (fecha) => `${fecha.slice(8, 10)}/${fecha.slice(5, 7)} ${fecha.slice(11, 16)}`;
const METODOS = { efectivo: "efectivo", tarjeta: "tarjeta", fiado: "fiado" };

async function mostrarDevoluciones() {
  if (!estado.usuario) throw new Error("Para hacer una devolución entra con tu PIN.");
  devol.ticket = null;
  $("form-ticket").reset();
  $("lista-tickets").replaceChildren();
  $("exito-devolucion").hidden = true;
  dibujarTicketDevolucion();
  mostrar("vista-devoluciones");
  $("numero-ticket").focus();
}

async function abrirTicket(id) {
  const ticket = await api("/api/tickets/" + id);
  devol.ticket = ticket;
  devol.marcas = ticket.lineas.map((l) => ({
    puesta: false, destino: "anaquel",
    // Por pieza se propone una; a granel, todo lo que queda.
    cantidad: l.unidad === "kg" || Number(l.disponible) < 1 ? l.disponible : "1",
  }));
  $("lista-tickets").replaceChildren();
  dibujarTicketDevolucion();
}

// Lo que se devolvería por una línea; el servidor hace el mismo cálculo.
function reembolso(l, marca) {
  const vendida = Math.round(Number(l.cantidad) * 1000);
  const regresan = Math.round(Number(l.devuelta) * 1000) + aMilesimas(marca.cantidad);
  return Math.floor((Math.round(Number(l.importe) * 100) * regresan + Math.floor(vendida / 2)) / vendida)
    - Math.round(Number(l.devuelto) * 100);
}

function marcaValida(l, marca) {
  const milesimas = aMilesimas(marca.cantidad);
  return milesimas > 0 && milesimas <= Math.round(Number(l.disponible) * 1000)
    && !(l.unidad === "pieza" && milesimas % 1000);
}

function dibujarTicketDevolucion() {
  const t = devol.ticket;
  devol.confirmando = false;
  $("datos-ticket").hidden = $("lado-ticket").hidden = !t;
  $("zona-motivo").hidden = !t || t.estado !== "pagada";
  if (!t) return $("lineas-ticket").replaceChildren();
  $("ticket-quien").textContent = `Ticket ${t.id} · ${hora(t.fecha)} · cobró ${t.cajero}`;
  $("ticket-pago").textContent = (t.estado === "cancelada" ? "CANCELADO · " : "")
    + (t.metodo === "fiado" ? `A cuenta de ${t.cliente}` : `Pagado con ${METODOS[t.metodo]}`) + ` · total $${t.total}`;

  $("lineas-ticket").replaceChildren(...t.lineas.map((l, i) => {
    const marca = devol.marcas[i];
    const kg = l.unidad === "kg" ? " kg" : "";
    const bloqueada = t.estado !== "pagada" || Number(l.disponible) === 0;
    const boton = (texto, clase, alTocar, extra = {}) => crear("button", {
      type: "button", textContent: texto, className: clase, disabled: bloqueada, onclick: alTocar, ...extra });
    const elegir = (cambios) => { Object.assign(marca, cambios); dibujarTicketDevolucion(); };
    const cuanto = crear("input", {
      value: marca.cantidad, inputMode: "decimal", autocomplete: "off", disabled: bloqueada,
      ariaLabel: "Cantidad que regresa de " + l.nombre,
      oninput: (e) => { marca.cantidad = e.target.value; marca.puesta = true; marcarBoton(); resumirDevolucion(); },
    });
    const casilla = boton(marca.puesta ? "✓" : "", "marca-linea" + (marca.puesta ? " puesta" : ""),
      () => elegir({ puesta: !marca.puesta }), { ariaLabel: "Devolver " + l.nombre, ariaPressed: String(marca.puesta) });
    const marcarBoton = () => { casilla.textContent = "✓"; casilla.className = "marca-linea puesta"; };
    marca.importe = crear("strong");
    return crear("div", { className: "devuelve" }, casilla,
      crear("div", { className: "que" }, crear("strong", { textContent: l.nombre }),
        crear("span", { className: "tenue", textContent: `Se vendieron ${l.cantidad}${kg} a $${l.precio}`
          + (Number(l.devuelta) ? `. Ya regresaron ${l.devuelta}${kg}` : "") })),
      crear("div", { className: "campo" }, "Regresa", cuanto),
      crear("div", { className: "campo" }, "El producto", crear("div", { className: "fila" },
        boton("Vuelve al anaquel", marca.destino === "anaquel" ? "anaquel" : "", () => elegir({ destino: "anaquel", puesta: true })),
        boton("Merma", marca.destino === "merma" ? "merma" : "", () => elegir({ destino: "merma", puesta: true })))),
      marca.importe);
  }));

  const esDuenoAhora = estado.usuario?.rol === "dueno";
  $("form-cancelar").reset();
  $("zona-pin-cancelar").hidden = !t.se_puede_cancelar || esDuenoAhora;
  $("boton-cancelar-ticket").disabled = !t.se_puede_cancelar;
  $("boton-cancelar-ticket").textContent = "Cancelar ticket";
  $("cancelar-explica").textContent = t.se_puede_cancelar
    ? "Para cuando la venta se registró por error. Regresa todo al inventario y anula el ticket."
    : "Solo se puede cancelar un ticket del turno abierto y sin devoluciones. Usa la devolución.";
  resumirDevolucion();
}

const marcadas = () => devol.ticket.lineas.map((l, i) => [l, devol.marcas[i]]).filter(([, m]) => m.puesta);

function resumirDevolucion() {
  const t = devol.ticket;
  let total = 0;
  for (const marca of devol.marcas) marca.importe.textContent = "";
  for (const [l, marca] of marcadas()) {
    const importe = marcaValida(l, marca) ? reembolso(l, marca) : 0;
    total += importe;
    marca.importe.textContent = marcaValida(l, marca) ? pesos(importe) : "Revisa";
  }
  const lista = marcadas();
  $("marcados").textContent = lista.length;
  $("al-anaquel").textContent = lista.filter(([, m]) => m.destino === "anaquel").length;
  $("a-merma").textContent = lista.filter(([, m]) => m.destino === "merma").length;
  $("a-devolver").textContent = pesos(total);
  $("como-devolver").textContent = {
    efectivo: "Se entrega en efectivo y se resta del corte de caja.",
    tarjeta: "Se devuelve desde la terminal. No sale dinero de la caja.",
    fiado: "Se descuenta de la cuenta del cliente. No sale dinero de la caja.",
  }[t.metodo];
  $("registrar-devolucion").disabled = estado.enviando || t.estado !== "pagada"
    || !lista.length || !lista.every(([l, m]) => marcaValida(l, m));
}

function exito(texto) {
  $("exito-devolucion").textContent = texto;
  $("exito-devolucion").hidden = false;
}

const queHacer = (r) => ({
  efectivo: `Entrega $${r.total} en efectivo.`,
  tarjeta: `Devuelve $${r.total} desde la terminal.`,
  fiado: `Se descontaron $${r.total} de la cuenta de ${r.cliente}.`,
}[r.metodo]);

$("form-ticket").onsubmit = seguro(async () => {
  const id = $("numero-ticket").value.trim();
  if (!/^\d{1,9}$/.test(id)) throw new Error("Escribe el número del ticket.");
  $("exito-devolucion").hidden = true;
  await abrirTicket(id);
});

$("tickets-hoy").onclick = seguro(async () => {
  const tickets = await api("/api/tickets");
  $("lista-tickets").replaceChildren(...tickets.map((t) => crear("button", {
    type: "button", onclick: seguro(() => { $("exito-devolucion").hidden = true; return abrirTicket(t.id); }),
  },
    crear("span", { textContent: `Ticket ${t.id} · ${t.fecha.slice(11, 16)} · ${t.cajero}` }),
    crear("span", { className: "tenue", textContent: t.estado === "cancelada" ? "Cancelado" : METODOS[t.metodo] }),
    crear("strong", { textContent: "$" + t.total }))));
  if (!tickets.length) $("lista-tickets").append(crear("p", { className: "tenue", textContent: "Hoy no hay tickets." }));
});

$("registrar-devolucion").onclick = seguro(() => ocupadoEn(resumirDevolucion, async () => {
  const id = devol.ticket.id;
  const r = await api("/api/devoluciones", { metodo: "POST", datos: {
    venta_id: id, motivo: $("motivo").value,
    lineas: marcadas().map(([l, m]) => ({ venta_linea_id: l.venta_linea_id,
      cantidad: (aMilesimas(m.cantidad) / 1000).toFixed(3), destino: m.destino })),
  } });
  await abrirTicket(id);
  exito("Devolución registrada. " + queHacer(r));
}));

// Dos toques: un ticket cancelado no se recupera.
$("form-cancelar").onsubmit = seguro(async () => {
  if (!devol.confirmando) {
    devol.confirmando = true;
    $("boton-cancelar-ticket").textContent = "Confirmar: cancelar ticket " + devol.ticket.id;
    return;
  }
  const id = devol.ticket.id;
  const datos = $("pin-cancelar").value ? { pin_dueno: $("pin-cancelar").value } : {};
  $("pin-cancelar").value = "";
  await ocupadoEn(() => {}, async () => {
    const r = await api(`/api/tickets/${id}/cancelar`, { metodo: "POST", datos });
    await abrirTicket(id);
    exito("Ticket cancelado. " + queHacer(r));
  });
});
