/* Traspaso: identificar a quien recibe (QR o usuario), indicar cantidad y contenedor, y confirmar. */
(function () {
  "use strict";
  var coin = document.body.dataset.coin;
  var scanner = new Scanner();
  var stepWho = document.getElementById("step-who");
  var stepAmount = document.getElementById("step-amount");
  var amount = document.getElementById("amount");
  var pocket = document.getElementById("pocket");
  var sendBtn = document.getElementById("btn-send");
  var target = null, busy = false, done = false;

  function available() {
    if (!pocket) return 0;
    if (pocket.tagName === "SELECT") return parseInt(pocket.selectedOptions[0].dataset.balance, 10) || 0;
    return Infinity;  // un solo contenedor: el servidor valida
  }

  function update() {
    var n = parseInt(amount.value, 10) || 0;
    sendBtn.disabled = busy || n <= 0 || n > available() || !pocket;
    sendBtn.textContent = n > 0 && target ? "Enviar " + n + " " + coin + " a " + target.name : "Enviar";
  }
  amount.addEventListener("input", update);
  if (pocket && pocket.tagName === "SELECT") pocket.addEventListener("change", update);

  function showResult(ok, title, text) {
    document.getElementById("result-card").className = "overlay-card " + (ok ? "ok" : "ko");
    document.getElementById("result-icon").textContent = ok ? "✓" : "✕";
    document.getElementById("result-title").textContent = title;
    document.getElementById("result-text").textContent = text;
    document.getElementById("result").hidden = false;
    vibrate(ok ? [80, 40, 80] : [300]);
  }

  function choose(user) {
    target = user;
    document.getElementById("who-name").textContent = user.name;
    document.getElementById("who-user").textContent = "@" + user.username;
    stepWho.hidden = true; stepAmount.hidden = false;
    amount.value = ""; update(); amount.focus();
  }

  function identify(body) {
    api("/api/destinatario", body).then(function (d) {
      if (d.ok) choose(d.user);
      else showResult(false, "No encontrado", d.message);
    });
  }

  document.getElementById("btn-scan").addEventListener("click", function () {
    scanner.start({ title: "Lee el QR de quien recibe", onResult: function (text) { identify({ token: text }); } });
  });
  document.getElementById("by-username").addEventListener("submit", function (e) {
    e.preventDefault();
    identify({ username: document.getElementById("username").value });
  });
  document.getElementById("btn-change").addEventListener("click", function () {
    target = null; stepAmount.hidden = true; stepWho.hidden = false;
  });

  sendBtn.addEventListener("click", function () {
    if (!target || busy) return;
    var n = parseInt(amount.value, 10);
    if (!window.confirm("¿Enviar " + n + " " + coin + " a " + target.name + "?")) return;
    busy = true; update();
    api("/api/traspaso", {
      recipient_id: target.id, amount: n, pocket_id: pocket ? parseInt(pocket.value, 10) : null,
      concept: document.getElementById("concept").value
    }).then(function (d) {
      busy = false; update();
      if (d.ok) { done = true; showResult(true, "Enviado", d.amount + " " + coin + " a " + d.recipient + ". Te quedan " + d.balance + "."); }
      else showResult(false, "No se ha enviado", d.message);
    });
  });

  document.getElementById("btn-done").addEventListener("click", function () {
    if (done) window.location.href = "/"; else document.getElementById("result").hidden = true;
  });
})();
