"use strict";

// Notas y pendientes. Usa las funciones de app.js.
async function mostrarNotas() {
  if (!estado.usuario) throw new Error("Para ver las notas entra con tu PIN.");
  pintarNotas(await api("/api/notas"));
  mostrar("vista-notas");
}

function pintarNotas(n) {
  const fila = (nota, rotulo, hecha, detalle) => crear("li", {},
    crear("div", {}, crear("span", { textContent: nota.texto }),
      crear("span", { className: "tenue", textContent: detalle })),
    crear("button", {
      type: "button", textContent: rotulo,
      onclick: seguro(async () => {
        pintarNotas(await api("/api/notas/" + nota.id, { metodo: "PUT", datos: { hecha } }));
      }),
    }));
  $("notas-pendientes").replaceChildren(...n.pendientes.map((nota) => fila(nota, "Hecho", true,
    `${nota.por}, ${nota.fecha.slice(8, 10)}/${nota.fecha.slice(5, 7)}`)));
  if (!n.pendientes.length) $("notas-pendientes").append(crear("li", { className: "tenue", textContent: "No hay notas pendientes." }));
  $("notas-hechas").replaceChildren(...n.hechas.map((nota) => fila(nota, "Regresar", false, "")));
  $("notas-hechas-caja").hidden = !n.hechas.length;
}

$("form-nota").onsubmit = seguro(async () => {
  const texto = $("nota-texto").value.trim();
  if (!texto) throw new Error("Escribe la nota.");
  if (estado.enviando) return;
  estado.enviando = true;
  try {
    pintarNotas(await api("/api/notas", { metodo: "POST", datos: { texto } }));
    $("nota-texto").value = "";
  } finally {
    estado.enviando = false;
  }
});
