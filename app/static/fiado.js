"use strict";

// Pantalla de cuentas de fiado. Usa las funciones de app.js.
const cuentas = { elegido: null, metodo: "efectivo" };

async function mostrarFiado() {
  if (!estado.usuario) throw new Error("Para ver las cuentas de fiado entra con tu PIN.");
  await cargarCuentas();
  mostrar("vista-fiado");
}

async function cargarCuentas() {
  const clientes = await api("/api/clientes");
  if (!clientes.some((c) => c.id === cuentas.elegido)) cuentas.elegido = clientes[0]?.id ?? null;
  $("por-cobrar").textContent = pesos(clientes.reduce((suma, c) => suma + Math.round(Number(c.saldo) * 100), 0));
  $("clientes").replaceChildren(...clientes.map((c) => {
    const debe = Math.round(Number(c.saldo) * 100);
    const limite = aCentavos(c.limite);
    const uso = limite ? Math.min(100, Math.round(100 * debe / limite)) : (debe ? 100 : 0);
    const cerca = uso >= 85;
    const barra = crear("span", { className: cerca ? "cerca" : "" });
    barra.style.width = uso + "%";
    return crear("button", {
      type: "button", className: c.id === cuentas.elegido ? "elegido" : "",
      onclick: seguro(async () => { cuentas.elegido = c.id; $("abono").value = ""; await cargarCuentas(); }),
    },
      crear("span", { className: "par" }, crear("strong", { textContent: c.nombre }),
        crear("strong", { textContent: pesos(debe), className: cerca ? "negativo" : "" })),
      crear("span", { className: "barra" }, barra),
      crear("span", { className: "tenue", textContent: debe ? `Usa ${uso}% de su límite de $${c.limite}` : "Al corriente" }));
  }));
  if (!clientes.length) $("clientes").append(crear("p", { className: "tenue", textContent: "Aún no hay clientes." }));
  $("detalle").hidden = cuentas.elegido === null;
  if (cuentas.elegido !== null) mostrarCuenta(await api("/api/clientes/" + cuentas.elegido));
}

function mostrarCuenta(cuenta) {
  $("sel-nombre").textContent = cuenta.nombre;
  const alta = cuenta.alta;
  $("sel-alta").textContent = alta
    ? `Dado de alta por ${alta.por} el ${alta.fecha.slice(8, 10)}/${alta.fecha.slice(5, 7)}/${alta.fecha.slice(0, 4)}`
    : "Sin registro de quién lo dio de alta";
  $("sel-debe").textContent = "$" + cuenta.saldo;
  $("sel-limite").textContent = "Límite $" + cuenta.limite;
  $("movimientos").replaceChildren(...cuenta.movimientos.map((m) => {
    const abono = m.monto.startsWith("-");
    return crear("tr", {},
      crear("th", { scope: "row", textContent: m.fecha.slice(8, 10) + "/" + m.fecha.slice(5, 7) }),
      crear("td", { textContent: m.concepto }),
      crear("td", { textContent: (abono ? "\u2212$" : "+$") + m.monto.replace("-", "") }),
      crear("td", { textContent: "$" + m.saldo }));
  }));
  for (const boton of $("formas-abono").children) {
    boton.className = boton.dataset.metodo === cuentas.metodo ? "activo" : "";
  }
}

for (const boton of $("formas-abono").children) {
  boton.onclick = () => {
    cuentas.metodo = boton.dataset.metodo;
    for (const otro of $("formas-abono").children) otro.className = otro === boton ? "activo" : "";
  };
}

$("form-abono").onsubmit = seguro(async () => {
  const monto = aCentavos($("abono").value);
  if (!(monto > 0)) throw new Error("Escribe cuánto abona.");
  if (estado.enviando) return;
  estado.enviando = true;
  try {
    await api(`/api/clientes/${cuentas.elegido}/abonos`,
      { metodo: "POST", datos: { monto: (monto / 100).toFixed(2), metodo: cuentas.metodo } });
    $("abono").value = "";
    await cargarCuentas();
  } finally {
    estado.enviando = false;
  }
});

$("nuevo-cliente").onclick = () => {
  $("form-cliente").hidden = !$("form-cliente").hidden;
  $("cliente-nombre").focus();
};

$("form-cliente").onsubmit = seguro(async () => {
  const limite = aCentavos($("cliente-limite").value);
  if (!$("cliente-nombre").value.trim()) throw new Error("Escribe el nombre del cliente.");
  if (Number.isNaN(limite)) throw new Error("Escribe el límite, por ejemplo 800.");
  const nuevo = await api("/api/clientes",
    { metodo: "POST", datos: { nombre: $("cliente-nombre").value, limite: (limite / 100).toFixed(2) } });
  cuentas.elegido = nuevo.id;
  $("form-cliente").reset();
  $("form-cliente").hidden = true;
  await cargarCuentas();
});

for (const boton of document.querySelectorAll("[data-ir]")) {
  boton.onclick = seguro(async () => {
    if (boton.dataset.ir === "fiado") await mostrarFiado();
    else await entrarAVender();
  });
}

// --- Inicio ---

seguro(async () => {
  const guardado = sessionStorage.getItem("usuario");
  if (guardado) {
    estado.usuario = JSON.parse(guardado);
    return entrarAVender();
  }
  await mostrarAcceso();
})();
