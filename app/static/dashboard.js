"use strict";

// Resumen de la semana. Usa las funciones de app.js.
const fechaCorta = (iso) => new Date(iso + "T12:00:00")
  .toLocaleDateString("es-MX", { weekday: "long", day: "numeric", month: "long" });
const conComas = (texto) => "$" + Number(texto).toLocaleString("es-MX", { minimumFractionDigits: 2 });

async function mostrarDashboard() {
  if (estado.usuario?.rol !== "dueno") throw new Error("Solo el dueño puede ver el dashboard.");
  const r = await api("/api/resumen");
  $("periodo").textContent = `Del ${fechaCorta(r.desde)} al ${fechaCorta(r.hasta)}`;

  const cifra = (titulo, valor, pie) => crear("div", { className: "tarjeta" },
    crear("span", { textContent: titulo }), crear("strong", { textContent: valor }),
    crear("span", { className: "tenue", textContent: pie }));
  const n = r.compras.length;
  $("indicadores").replaceChildren(
    cifra("Ventas de la semana", conComas(r.total),
      r.cambio === null ? "Sin ventas la semana anterior para comparar" : `${r.cambio > 0 ? "+" : ""}${r.cambio}% vs. semana anterior`),
    cifra("Tickets", r.tickets, `Promedio ${conComas(r.promedio)} por ticket`),
    cifra("Para comprar el sábado", n === 1 ? "1 producto" : n + " productos",
      r.urgentes === 1 ? "1 urgente" : r.urgentes + " urgentes"),
    cifra("Costo estimado de la compra", conComas(r.costo_estimado), "Según el último costo registrado"));

  $("filas-compras").replaceChildren(...r.compras.map((p) => {
    const kg = p.unidad === "kg" ? " kg" : "";
    return crear("tr", {},
      crear("th", { scope: "row", textContent: p.nombre }),
      crear("td", {}, crear("strong", { textContent: p.quedan + kg })),
      crear("td", { textContent: p.minimo + kg }),
      crear("td", { textContent: p.vendidos + kg }),
      crear("td", {}, crear("strong", { textContent: p.comprar })),
      crear("td", {}, crear("span", { className: "estado " + p.urgencia, textContent: p.urgencia })));
  }));
  if (!n) $("filas-compras").append(crear("tr", {}, crear("td", { colSpan: 6, textContent: "No hace falta comprar nada." })));

  const mayor = Number(r.mas_vendidos[0]?.cantidad || 1);
  $("mas-vendidos").replaceChildren(...r.mas_vendidos.map((p) => {
    const barra = crear("span");
    barra.style.width = Math.round(100 * Number(p.cantidad) / mayor) + "%";
    return crear("div", {},
      crear("span", { className: "par" },
        crear("span", { textContent: p.nombre + (p.unidad === "kg" ? " (kg)" : "") }),
        crear("strong", { textContent: p.cantidad })),
      crear("div", { className: "barra" }, barra));
  }));
  if (!r.mas_vendidos.length) $("mas-vendidos").append(crear("p", { className: "tenue", textContent: "Aún no hay ventas esta semana." }));

  $("mensaje-lista").textContent = r.mensaje;
  $("notas-resumen").replaceChildren(...r.notas.map((texto) => crear("li", { textContent: texto })));
  $("notas-resumen-caja").hidden = !r.notas.length;
  mostrar("vista-dashboard");
}

$("imprimir-lista").onclick = () => window.print();
