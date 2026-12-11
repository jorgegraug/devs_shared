/* Recarga: identificar al cliente (QR o búsqueda), indicar monedas y cobro, y confirmar. */
(function () {
  "use strict";
  var root = document.getElementById("topup-app");
  var price = parseFloat(root.dataset.coinPrice) || 0;
  var scanner = new Scanner();
  var stepWho = document.getElementById("step-who");
  var stepAmount = document.getElementById("step-amount");
  var coins = document.getElementById("coins");
  var money = document.getElementById("money");
  var method = document.getElementById("method");
  var confirmBtn = document.getElementById("btn-confirm");
  var target = null;      // {id, name, balance, token?}
  var moneyTouched = false, busy = false;

  function fmt(n) { return n.toFixed(2).replace(".", ","); }

  function choose(user, token) {
    target = { id: user.id, name: user.name, balance: user.balance, token: token || null };
    document.getElementById("who-name").textContent = user.name;
    document.getElementById("who-balance").textContent = user.balance;
    stepWho.hidden = true; stepAmount.hidden = false;
    coins.value = ""; money.value = ""; moneyTouched = false; update();
    coins.focus();
  }

  function update() {
    var n = parseInt(coins.value, 10) || 0;
    if (!moneyTouched) money.value = n > 0 && price > 0 && method.value !== "invitacion" ? fmt(n * price) : "";
    confirmBtn.disabled = n <= 0 || busy;
    confirmBtn.textContent = n > 0 ? "Confirmar recarga de " + n : "Confirmar recarga";
  }
  coins.addEventListener("input", update);
  money.addEventListener("input", function () { moneyTouched = money.value !== ""; });
  method.addEventListener("change", function () {
    if (method.value === "invitacion") { money.value = "0,00"; moneyTouched = true; }
    else if (money.value === "0,00") { moneyTouched = false; update(); }
  });
  document.querySelectorAll("[data-coins]").forEach(function (b) {
    b.addEventListener("click", function () {
      coins.value = (parseInt(coins.value, 10) || 0) + parseInt(b.dataset.coins, 10); update();
    });
  });

  document.getElementById("btn-change").addEventListener("click", function () {
    target = null; stepAmount.hidden = true; stepWho.hidden = false;
  });

  function showResult(ok, title, text) {
    document.getElementById("result-card").className = "overlay-card " + (ok ? "ok" : "ko");
    document.getElementById("result-icon").textContent = ok ? "✓" : "✕";
    document.getElementById("result-title").textContent = title;
    document.getElementById("result-text").textContent = text;
    document.getElementById("btn-new").hidden = !ok;
    document.getElementById("result").hidden = false;
    vibrate(ok ? [80, 40, 80] : [300]);
  }

  document.getElementById("btn-scan").addEventListener("click", function () {
    scanner.start({
      title: "Lee el QR del cliente",
      onResult: function (text) {
        api("/api/identificar", { token: text }).then(function (d) {
          if (d.ok) choose(d.user, text);
          else showResult(false, "Código no válido", d.message);
        });
      }
    });
  });

  // Búsqueda manual (clientes sin el móvil a mano)
  var search = document.getElementById("search");
  var list = document.getElementById("search-results");
  var timerId = null;
  search.addEventListener("input", function () {
    clearTimeout(timerId);
    timerId = setTimeout(function () {
      var q = search.value.trim();
      if (q.length < 2) { list.innerHTML = ""; return; }
      api("/api/usuarios?q=" + encodeURIComponent(q)).then(function (d) {
        list.innerHTML = "";
        (d.users || []).forEach(function (u) {
          var li = document.createElement("li");
          var b = document.createElement("button");
          b.type = "button";
          b.innerHTML = "<strong></strong><span class=\"muted small\"></span>";
          b.querySelector("strong").textContent = u.name;
          b.querySelector("span").textContent = "@" + u.username + " · saldo " + u.balance;
          b.addEventListener("click", function () { choose(u, null); });
          li.appendChild(b); list.appendChild(li);
        });
        if (!d.users || !d.users.length) list.innerHTML = "<li class=\"muted small\">Sin resultados</li>";
      });
    }, 250);
  });

  confirmBtn.addEventListener("click", function () {
    if (!target || busy) return;
    busy = true; update();
    var body = { coins: parseInt(coins.value, 10), money: money.value.replace(",", "."), payment_method: method.value };
    if (target.token) body.token = target.token; else body.user_id = target.id;
    api("/api/recarga", body).then(function (d) {
      busy = false; update();
      if (d.ok) showResult(true, "Recarga hecha", d.user + ": +" + d.coins + ". Nuevo saldo: " + d.balance + ".");
      else showResult(false, "No se ha recargado", d.message);
    });
  });

  document.getElementById("btn-new").addEventListener("click", function () { window.location.reload(); });
})();
