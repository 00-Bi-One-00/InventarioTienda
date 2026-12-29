"use strict";

// Nombre de la tienda, código de recuperación e importación desde Excel.
async function ponerNombreTienda() {
  const tienda = await api("/api/tienda");
  for (const nodo of document.querySelectorAll(".nombre-tienda")) nodo.textContent = tienda.nombre;
  document.title = tienda.nombre;
  // "Olvidé mi PIN" solo aparece si hay un código guardado.
  $("olvide-pin").hidden = !tienda.con_codigo || !equipo.local;
  return tienda;
}

// --- Código de recuperación ---
let alTerminarCodigo = null;

function mostrarCodigo(codigo, despues) {
  alTerminarCodigo = despues;
  $("codigo-texto").textContent = codigo;
  mostrar("vista-codigo");
}
$("codigo-listo").onclick = seguro(async () => {
  $("codigo-texto").textContent = "";
  await alTerminarCodigo();
});

$("olvide-pin").onclick = seguro(async () => {
  const duenos = (await api("/api/usuarios")).filter((u) => u.rol === "dueno");
  $("recuperar-usuario").replaceChildren(...duenos.map((u) => new Option(u.nombre, u.id)));
  $("form-recuperar").reset();
  mostrar("vista-recuperar");
});
$("recuperar-volver").onclick = seguro(() => mostrarAcceso());

$("form-recuperar").onsubmit = seguro(async () => {
  if (!/^\d{4}$/.test($("recuperar-pin").value)) throw new Error("El PIN son 4 números.");
  if (!$("recuperar-codigo").value.trim()) throw new Error("Escribe el código.");
  const { codigo } = await api("/api/recuperar", { metodo: "POST", datos: {
    codigo: $("recuperar-codigo").value, usuario_id: Number($("recuperar-usuario").value),
    pin: $("recuperar-pin").value,
  } });
  $("form-recuperar").reset();
  mostrarCodigo(codigo, mostrarAcceso);
});

// --- Ajustes: tienda ---
async function cargarTienda() {
  const tienda = await ponerNombreTienda();
  $("tienda-nombre").value = tienda.nombre;
  $("codigo-pin").value = "";
  $("codigo-estado").textContent = tienda.con_codigo
    ? "Ya hay un código. Si lo perdiste, genera otro; el anterior deja de servir."
    : "Todavía no hay código. Genera uno y anótalo.";
}

$("form-tienda").onsubmit = seguro(async () => {
  await api("/api/tienda", { metodo: "PUT", datos: { nombre: $("tienda-nombre").value } });
  await cargarTienda();
  avisar("Nombre guardado.", true);
});

$("form-codigo").onsubmit = seguro(async () => {
  const { codigo } = await api("/api/tienda/codigo", { metodo: "POST", datos: { pin_dueno: $("codigo-pin").value } });
  mostrarCodigo(codigo, mostrarAjustes);
});

// --- Importar desde Excel ---
let archivoElegido = null;

async function mandarExcel(ruta) {
  let respuesta;
  try {
    respuesta = await fetch(ruta, { method: "POST", body: archivoElegido, headers: {
      "Content-Type": "application/octet-stream", Authorization: "Bearer " + estado.usuario.token } });
  } catch {
    throw new Error("No se pudo leer el archivo. Vuelve a elegirlo.");
  }
  const cuerpo = await respuesta.json().catch(() => null);
  if (respuesta.ok) return cuerpo;
  throw new Error(typeof cuerpo?.detail === "string" ? cuerpo.detail : "No se pudo importar.");
}

$("inventario-importar").onclick = () => {
  archivoElegido = null;
  $("importar-archivo").value = "";
  $("importar-resultado").hidden = true;
  mostrar("vista-importar");
};

$("importar-archivo").onchange = seguro(async () => {
  $("importar-resultado").hidden = true;
  archivoElegido = $("importar-archivo").files[0];
  if (!archivoElegido) return;
  const r = await mandarExcel("/api/importar/revisar");
  const n = r.nuevos.length;
  $("importar-resumen").textContent = `Productos nuevos: ${n}. Ya existían: ${r.existentes.length}. Con error: ${r.errores.length}.`
    + (r.errores.length ? " Corrige el archivo y elígelo otra vez." : "");
  $("importar-errores").replaceChildren(...r.errores.slice(0, 50).map((e) =>
    crear("li", { textContent: `Renglón ${e.fila}: ${e.mensaje}` })));
  $("importar-ok").disabled = !n || r.errores.length > 0;
  $("importar-ok").textContent = n === 1 ? "Importar 1 producto" : `Importar ${n} productos`;
  $("importar-resultado").hidden = false;
});

$("importar-ok").onclick = seguro(async () => {
  $("importar-ok").disabled = true;
  const r = await mandarExcel("/api/importar");
  await mostrarInventario();
  avisar(`Se agregaron ${r.importados} productos.`, true);
});
