"use strict";

// Ajustes: respaldo y aviso por Telegram. Usa las funciones de app.js.
function pintarTelegram(t) {
  $("telegram-estado").textContent = !t.bot ? "Telegram todavía no está configurado."
    : !t.chat ? `Bot @${t.bot} guardado. Falta elegir quién recibe la lista.`
      : `Bot @${t.bot} conectado con "${t.chat}". `
        + (t.ultimo ? "Último envío: " + new Date(t.ultimo).toLocaleString("es-MX", { dateStyle: "long", timeStyle: "short" }) : "Aún no se ha enviado ninguna lista.");
  $("telegram-comando").textContent = t.bot ? "/start@" + t.bot : "/start";
  $("telegram-buscar").disabled = !t.bot;
  $("telegram-enviar").disabled = !t.chat;
  $("telegram-quitar").hidden = !t.bot;
}

async function mostrarAjustes() {
  if (estado.usuario?.rol !== "dueno") throw new Error("Solo el dueño puede entrar a Ajustes.");
  pintarTelegram(await api("/api/telegram"));
  $("telegram-chats").replaceChildren();
  $("telegram-clave").value = "";
  $("restaurar").hidden = true;
  await cargarCuentasDeUsuario();
  await cargarTienda();
  if (equipo.local) await cargarEquipos();
  // En otra caja no se administran respaldos ni equipos.
  for (const id of ["panel-respaldo", "panel-equipos"]) {
    document.querySelector(`[data-panel="${id}"]`).hidden = !equipo.local;
  }
  if (equipo.local) pintarRespaldo(await api("/api/respaldo"));
  else document.querySelector('[data-panel="panel-telegram"]').click();
  mostrar("vista-ajustes");
}

$("form-clave").onsubmit = seguro(async () => {
  pintarTelegram(await api("/api/telegram/clave", { metodo: "PUT", datos: { clave: $("telegram-clave").value } }));
  $("telegram-clave").value = "";
  $("telegram-chats").replaceChildren();
  avisar("Clave guardada. Sigue el paso 2.", true);
});

$("telegram-buscar").onclick = seguro(async () => {
  const chats = await api("/api/telegram/chats");
  if (!chats.length) throw new Error("No aparece ningún chat. Escríbele al bot y vuelve a buscar.");
  $("telegram-chats").replaceChildren(...chats.map((c) => crear("button", {
    type: "button", textContent: "Enviar a " + c.nombre,
    onclick: seguro(async () => {
      pintarTelegram(await api("/api/telegram/chat", { metodo: "PUT", datos: { chat_id: c.id } }));
      $("telegram-chats").replaceChildren();
      avisar("Listo. Revisa el mensaje en Telegram.", true);
    }),
  })));
});

// Sirve para el botón de Ajustes y para el del Dashboard.
for (const id of ["telegram-enviar", "enviar-lista"]) {
  $(id).onclick = seguro(async () => {
    $(id).disabled = true;
    try {
      const t = await api("/api/telegram/enviar", { metodo: "POST" });
      if (id === "telegram-enviar") pintarTelegram(t);
      avisar("Lista enviada por Telegram.", true);
    } finally {
      $(id).disabled = false;
    }
  });
}

$("telegram-quitar").onclick = seguro(async () => {
  // Dos toques, para que no se borre por accidente.
  const boton = $("telegram-quitar");
  if (boton.textContent === "Quitar Telegram") {
    boton.textContent = "Toca otra vez para quitar";
    setTimeout(() => { boton.textContent = "Quitar Telegram"; }, 4000);
    return;
  }
  await api("/api/telegram", { metodo: "DELETE" });
  await mostrarAjustes();
});

for (const boton of document.querySelectorAll("[data-panel]")) {
  boton.onclick = () => {
    for (const otro of document.querySelectorAll("[data-panel]")) {
      otro.classList.toggle("activo", otro === boton);
      $(otro.dataset.panel).hidden = otro !== boton;
    }
  };
}

// --- Respaldo ---
const fechaHora = (iso) => new Date(iso).toLocaleString("es-MX", { dateStyle: "medium", timeStyle: "short" });
let porRestaurar = "";

function pintarRespaldo(r) {
  const fallas = Object.entries(r.resultado).filter(([, estadoCopia]) => estadoCopia !== "Correcto");
  $("respaldo-estado").textContent = !r.ultimo ? "Todavía no hay respaldos."
    : `Último respaldo: ${fechaHora(r.ultimo)}` + fallas.map(([donde, que]) => ` ${donde}: ${que.toLowerCase()}.`).join("");
  $("respaldo-estado").classList.toggle("mal", fallas.length > 0);
  // Si la hora o los días guardados no están en la lista, se agregan.
  for (const [id, valor] of [["respaldo-hora", r.hora], ["respaldo-dias", r.dias]]) {
    if (![...$(id).options].some((o) => o.value === String(valor))) $(id).append(new Option(valor, valor));
    $(id).value = valor;
  }
  $("respaldo-usb").value = r.usb;
  $("respaldo-nube").value = r.nube;
  $("respaldo-copias").replaceChildren(...r.copias.slice(0, 15).map((c) => crear("tr", {},
    crear("td", { textContent: fechaHora(c.fecha) }),
    crear("td", { textContent: c.donde.join(", ") }),
    crear("td", { textContent: Math.ceil(c.bytes / 1024) + " KB" }),
    crear("td", {}, crear("button", {
      type: "button", textContent: "Restaurar",
      onclick: () => {
        porRestaurar = c.nombre;
        $("restaurar-aviso").textContent = `Todo regresa a como estaba el ${fechaHora(c.fecha)} Lo capturado después deja de verse (antes se guarda una copia de lo actual).`;
        $("restaurar-pin").value = "";
        $("restaurar").hidden = false;
        $("restaurar-pin").focus();
      },
    })))));
}

$("respaldar").onclick = seguro(async () => {
  const r = await api("/api/respaldo", { metodo: "POST" });
  pintarRespaldo(r);
  const bien = Object.values(r.resultado).every((v) => v === "Correcto");
  avisar(bien ? "Respaldo guardado." : "Revisa el respaldo: una copia no se pudo guardar.", bien);
});

$("form-respaldo").onsubmit = seguro(async () => {
  pintarRespaldo(await api("/api/respaldo", { metodo: "PUT", datos: {
    hora: Number($("respaldo-hora").value), dias: Number($("respaldo-dias").value),
    usb: $("respaldo-usb").value, nube: $("respaldo-nube").value,
  } }));
  avisar("Cambios guardados.", true);
});

$("restaurar-cancelar").onclick = () => { $("restaurar").hidden = true; };
$("restaurar-ok").onclick = seguro(async () => {
  pintarRespaldo(await api("/api/respaldo/restaurar", {
    metodo: "POST", datos: { nombre: porRestaurar, pin_dueno: $("restaurar-pin").value },
  }));
  $("restaurar").hidden = true;
  avisar("Respaldo restaurado.", true);
});
