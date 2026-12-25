"use strict";

// Ajustes: conectar el aviso por Telegram. Usa las funciones de app.js.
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
