/* Venta: el vendedor marca el importe, lee el QR del cliente y se descuenta del monedero. */
(function () {
  "use strict";
  var scanner = new Scanner();
  var coin = document.body.dataset.coin;
  var cart = {};          // product_id -> cantidad
  var freeInput = document.getElementById("free-amount");
  var conceptInput = document.getElementById("concept");
  var totalEl = document.getElementById("total");
  var chargeBtn = document.getElementById("btn-charge");
  var result = document.getElementById("result");
  var products = document.querySelectorAll(".product");
  var busy = false;

  function total() {
    var t = 0;
    products.forEach(function (p) { t += (cart[p.dataset.id] || 0) * parseInt(p.dataset.price, 10); });
    var free = parseInt(freeInput.value, 10);
    if (free > 0) t += free;
    return t;
  }

  function render() {
    products.forEach(function (p) {
      var n = cart[p.dataset.id] || 0;
      p.querySelector(".qty-n").textContent = n;
      p.classList.toggle("selected", n > 0);
    });
    var t = total();
    totalEl.textContent = t;
    chargeBtn.disabled = t <= 0;
    chargeBtn.textContent = t > 0 ? "Cobrar " + t + " " + coin + " · leer QR" : "Cobrar · leer QR";
  }

  function change(id, delta) {
    cart[id] = Math.max(0, (cart[id] || 0) + delta);
    if (!cart[id]) delete cart[id];
    render();
  }

  products.forEach(function (p) {
    p.querySelector(".product-add").addEventListener("click", function () { change(p.dataset.id, 1); });
    p.querySelectorAll(".qty-btn").forEach(function (b) {
      b.addEventListener("click", function () { change(p.dataset.id, parseInt(b.dataset.delta, 10)); });
    });
  });
  freeInput.addEventListener("input", render);

  function reset() { cart = {}; freeInput.value = ""; conceptInput.value = ""; render(); }
  document.getElementById("btn-clear").addEventListener("click", reset);

  function payload(token) {
    var items = Object.keys(cart).map(function (id) { return { product_id: parseInt(id, 10), quantity: cart[id] }; });
    return { token: token, items: items, free_amount: parseInt(freeInput.value, 10) || 0, concept: conceptInput.value };
  }

  function showResult(ok, title, text) {
    document.getElementById("result-card").className = "overlay-card " + (ok ? "ok" : "ko");
    document.getElementById("result-icon").textContent = ok ? "✓" : "✕";
    document.getElementById("result-title").textContent = title;
    document.getElementById("result-text").textContent = text;
    document.getElementById("btn-again").textContent = ok ? "Cobrar otra vez el mismo importe" : "Volver a leer QR";
    result.hidden = false;
    vibrate(ok ? [80, 40, 80] : [300]);
  }

  function scan() {
    var t = total();
    if (t <= 0 || busy) return;
    result.hidden = true;
    scanner.start({
      title: "Cobrar " + t + " " + coin,
      foot: "Total a descontar: " + t + " " + coin,
      onResult: function (text) {
        busy = true;
        api("/api/venta", payload(text)).then(function (d) {
          busy = false;
          if (d.ok) {
            showResult(true, "Venta realizada", d.buyer + ": −" + d.total + " " + coin + ". Le quedan " + d.balance + ".");
          } else if (d.code === "sin_saldo") {
            showResult(false, "El usuario no puede comprar",
              d.buyer + " no tiene " + coin + " suficientes en el monedero (tiene " + d.balance + " y la compra es de " + d.total + ").");
          } else {
            showResult(false, "No se ha cobrado", d.message || "Error desconocido.");
          }
        });
      }
    });
  }

  chargeBtn.addEventListener("click", scan);
  document.getElementById("btn-again").addEventListener("click", scan);
  document.getElementById("btn-new").addEventListener("click", function () { window.location.reload(); });
  render();
})();
