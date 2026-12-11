/* Monedero del usuario: QR de pago que se renueva solo, QR para recibir y aviso al recibir un movimiento. */
(function () {
  "use strict";
  var card = document.getElementById("qr-card");
  if (!card) return;
  var coin = document.body.dataset.coin;
  var box = document.getElementById("qr-box");
  var timer = document.getElementById("qr-timer");
  var balanceEl = document.getElementById("balance");
  var pocketsEl = document.getElementById("pockets");
  var ttl = parseInt(card.dataset.ttl, 10) || 120;
  var margin = Math.min(30, Math.floor(ttl / 3));  // se renueva con margen para que nunca llegue caducado
  var expiresAt = 0, lastId = null, loading = false, mode = "pay", receiveLoaded = false;

  function loadQR() {
    if (loading || mode !== "pay") return;
    loading = true;
    api("/api/qr").then(function (d) {
      loading = false;
      if (!d.ok) {
        box.innerHTML = "<p class=\"error-text\">" + escapeHtml(d.message || "No se pudo generar el código") + "</p>";
        expiresAt = 0; timer.textContent = "";
        return;
      }
      box.innerHTML = d.svg;
      balanceEl.textContent = d.balance;
      expiresAt = Date.now() + (d.ttl || ttl) * 1000;
      tick();
    });
  }

  function loadReceive() {
    if (receiveLoaded) return;
    api("/api/qr-recibir").then(function (d) {
      if (d.ok) { document.getElementById("receive-box").innerHTML = d.svg; receiveLoaded = true; }
    });
  }

  function tick() {
    if (!expiresAt || mode !== "pay") return;
    var left = Math.round((expiresAt - Date.now()) / 1000) - margin;
    if (left <= 0) {
      if (document.visibilityState === "visible") loadQR();
      return;
    }
    timer.textContent = "Se renueva en " + left + " s";
  }

  function renderPockets(list) {
    if (!pocketsEl || !list) return;
    var show = list.length > 1 || (list.length === 1 && list[0].expires);
    pocketsEl.hidden = !show;
    pocketsEl.innerHTML = "";
    list.forEach(function (p) {
      var li = document.createElement("li");
      li.innerHTML = "<span></span><strong></strong>";
      li.firstChild.textContent = p.name;
      if (p.expires) {
        var em = document.createElement("em"); em.textContent = " caduca " + p.expires; li.firstChild.appendChild(em);
      }
      li.lastChild.textContent = p.balance;
      pocketsEl.appendChild(li);
    });
  }

  var MESSAGES = {
    venta: ["Pago realizado", "Se han descontado "],
    recarga: ["Monedero recargado", "Se han añadido "],
    asignacion: ["Has recibido un paquete", "Se han añadido "],
    traspaso_recibido: ["Has recibido un traspaso", "Te han enviado "],
    traspaso_enviado: ["Traspaso enviado", "Has enviado "],
    caducidad: ["Tokens caducados", "Han caducado "]
  };

  function poll() {
    if (document.visibilityState !== "visible") return;
    api("/api/estado").then(function (d) {
      if (!d.ok) return;
      balanceEl.textContent = d.balance;
      renderPockets(d.pockets);
      if (!d.last) { lastId = 0; return; }
      if (lastId !== null && d.last.id !== lastId) {
        var t = d.last;
        var m = MESSAGES[t.kind] || [t.amount < 0 ? "Movimiento" : "Monedero actualizado", t.amount < 0 ? "Se han descontado " : "Se han añadido "];
        document.getElementById("paid-title").textContent = m[0];
        document.getElementById("paid-text").textContent = m[1] + Math.abs(t.amount) + " " + coin +
          (t.counterpart ? (t.amount < 0 ? " a " : " de ") + t.counterpart : "") + ". Saldo: " + t.balance_after + ".";
        document.getElementById("paid").hidden = false;
        vibrate([80, 40, 80]);
        loadQR();
      }
      lastId = d.last.id;
    });
  }

  // Selector Pagar / Recibir
  document.querySelectorAll(".qr-mode [data-mode]").forEach(function (b) {
    b.addEventListener("click", function () {
      mode = b.dataset.mode;
      document.querySelectorAll(".qr-mode [data-mode]").forEach(function (x) {
        x.classList.toggle("on", x === b); x.setAttribute("aria-selected", x === b ? "true" : "false");
      });
      document.getElementById("mode-pay").hidden = mode !== "pay";
      document.getElementById("mode-receive").hidden = mode !== "receive";
      if (mode === "pay") loadQR(); else loadReceive();
    });
  });

  // Mantener la pantalla encendida mientras se enseña el QR (si el navegador lo permite)
  function keepAwake() {
    if ("wakeLock" in navigator && document.visibilityState === "visible") {
      navigator.wakeLock.request("screen").catch(function () {});
    }
  }

  document.getElementById("qr-refresh").addEventListener("click", loadQR);
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible") { loadQR(); poll(); keepAwake(); }
  });
  loadQR(); poll(); keepAwake();
  setInterval(tick, 1000);
  setInterval(poll, 3000);
})();
