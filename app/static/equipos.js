"use strict";

// Otras cajas en la red local. Usa las funciones de app.js.
let equipo = { local: true, vinculado: true };

// Devuelve false si esta computadora todavía tiene que vincularse.
async function revisarEquipo() {
  equipo = await api("/api/equipo");
  if (equipo.vinculado) return true;
  cerrarSesion();
  mostrar("vista-vincular");
  $("vincular-codigo").focus();
  return false;
}

$("form-vincular").onsubmit = seguro(async () => {
  const codigo = $("vincular-codigo").value.trim();
  if (!/^\d{6}$/.test(codigo)) throw new Error("El código son 6 números.");
  await api("/api/vincular", { metodo: "POST", datos: { codigo, nombre: $("vincular-nombre").value } });
  location.reload();
});

function pintarEquipos(r) {
  $("red-estado").textContent = (r.activa ? "Encendido." : "Apagado: solo se usa en esta computadora.")
    + (r.reiniciar ? " Cierra la ventana del programa y ábrelo otra vez para aplicar el cambio." : "");
  $("red-cambiar").textContent = r.activa ? "Apagar acceso por red" : "Activar acceso por red";
  $("red-cambiar").onclick = seguro(async () => {
    pintarEquipos(await api("/api/red", { metodo: "PUT", datos: { activa: !r.activa } }));
  });
  $("red-vincular").hidden = !r.activa;
  const puerto = location.port ? ":" + location.port : "";
  $("red-direccion").textContent = r.direcciones.length
    ? "En la otra caja abre: " + r.direcciones.map((d) => `http://${d}${puerto}`).join("  o  ")
    : "Esta computadora no está conectada a ninguna red.";
  $("red-equipos").replaceChildren(...r.equipos.map((e) => {
    const boton = crear("button", { type: "button", textContent: "Quitar" });
    boton.onclick = seguro(async () => {
      if (boton.textContent === "Quitar") {
        boton.textContent = "Toca otra vez";
        setTimeout(() => { boton.textContent = "Quitar"; }, 4000);
        return;
      }
      pintarEquipos(await api("/api/equipos/" + e.id, { metodo: "DELETE" }));
    });
    return crear("li", {}, crear("div", {}, crear("strong", { textContent: e.nombre }),
      crear("span", { className: "tenue", textContent: "Vinculada el " + e.creado_en.slice(0, 10).split("-").reverse().join("/") })), boton);
  }));
  if (!r.equipos.length) $("red-equipos").append(crear("li", { className: "tenue", textContent: "Ninguna todavía." }));
}

async function cargarEquipos() {
  $("red-codigo-texto").textContent = "";
  pintarEquipos(await api("/api/equipos"));
}

$("red-codigo").onclick = seguro(async () => {
  $("red-codigo-texto").textContent = (await api("/api/equipos/codigo", { metodo: "POST" })).codigo;
});
