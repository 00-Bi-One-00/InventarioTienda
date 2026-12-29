"use strict";

// Primera cuenta y administración de usuarios. Usa las funciones de app.js.
let cuentaEditada = null;

$("form-inicial").onsubmit = seguro(async () => {
  const nombre = $("inicial-nombre").value.trim();
  const pin = $("inicial-pin").value;
  if (!nombre) throw new Error("Escribe tu nombre.");
  if (!/^\d{4}$/.test(pin)) throw new Error("El PIN son 4 números.");
  if (pin !== $("inicial-pin2").value) throw new Error("Los dos PIN no coinciden.");
  if (estado.enviando) return;
  estado.enviando = true;
  try {
    const { codigo } = await api("/api/configurar", { metodo: "POST",
      datos: { nombre, pin, ejemplos: $("inicial-ejemplos").checked, tienda: $("inicial-tienda").value } });
    await ponerNombreTienda();
    const [dueno] = await api("/api/usuarios");
    guardarSesion(await api("/api/sesion", { metodo: "POST", datos: { usuario_id: dueno.id, pin } }));
    $("form-inicial").reset();
    mostrarCodigo(codigo, entrarAVender);
  } finally {
    estado.enviando = false;
  }
});

function editarCuenta(cuenta) {
  cuentaEditada = cuenta;
  $("form-cuenta").reset();
  $("cuenta-titulo").textContent = cuenta ? "Cambiar a " + cuenta.nombre : "Nuevo usuario";
  $("cuenta-nombre").value = cuenta ? cuenta.nombre : "";
  $("cuenta-rol").value = cuenta ? cuenta.rol : "vendedor";
  $("cuenta-pin").placeholder = cuenta ? "Déjalo vacío para no cambiarlo" : "";
  $("cuenta-cancelar").hidden = !cuenta;
}

function pintarCuentas(lista) {
  $("lista-cuentas").replaceChildren(...lista.map((c) => {
    const alta = crear("button", { type: "button", textContent: c.activo ? "Dar de baja" : "Reactivar" });
    alta.onclick = seguro(async () => {
      // La baja pide dos toques, para que no pase por accidente.
      if (c.activo && alta.textContent === "Dar de baja") {
        alta.textContent = "Toca otra vez";
        setTimeout(() => { alta.textContent = "Dar de baja"; }, 4000);
        return;
      }
      pintarCuentas(await api("/api/admin/usuarios/" + c.id,
        { metodo: "PUT", datos: { nombre: c.nombre, rol: c.rol, activo: !c.activo } }));
      editarCuenta(null);
    });
    return crear("li", {},
      crear("div", {}, crear("strong", { textContent: c.nombre }),
        crear("span", { className: "tenue", textContent: roles[c.rol] + (c.activo ? "" : " (de baja)") })),
      crear("span", { className: "fila-botones" },
        crear("button", { type: "button", textContent: "Cambiar", onclick: () => { editarCuenta(c); $("cuenta-nombre").focus(); } }),
        alta));
  }));
}

async function cargarCuentasDeUsuario() {
  editarCuenta(null);
  pintarCuentas(await api("/api/admin/usuarios"));
}

$("cuenta-cancelar").onclick = () => editarCuenta(null);

$("form-cuenta").onsubmit = seguro(async () => {
  const nombre = $("cuenta-nombre").value.trim();
  const pin = $("cuenta-pin").value;
  if (!nombre) throw new Error("Escribe el nombre.");
  if (pin && !/^\d{4}$/.test(pin)) throw new Error("El PIN son 4 números.");
  if (!pin && !cuentaEditada) throw new Error("Escribe un PIN de 4 números.");
  const datos = { nombre, rol: $("cuenta-rol").value, pin: pin || null,
    activo: cuentaEditada ? cuentaEditada.activo : true };
  pintarCuentas(await api("/api/admin/usuarios" + (cuentaEditada ? "/" + cuentaEditada.id : ""),
    { metodo: cuentaEditada ? "PUT" : "POST", datos }));
  editarCuenta(null);
  avisar("Usuario guardado.", true);
});
