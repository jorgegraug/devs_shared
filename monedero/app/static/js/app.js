/* Utilidades comunes: peticiones con CSRF, service worker e instalación de la app. */
(function () {
  "use strict";
  var csrf = document.querySelector('meta[name="csrf-token"]');

  window.api = function (url, body) {
    var opts = { credentials: "same-origin", headers: { "Accept": "application/json" } };
    if (body !== undefined) {
      opts.method = "POST";
      opts.headers["Content-Type"] = "application/json";
      opts.headers["X-CSRFToken"] = csrf ? csrf.content : "";
      opts.body = JSON.stringify(body);
    }
    return fetch(url, opts).then(function (r) {
      return r.json().catch(function () { return { ok: false, message: "Respuesta inesperada del servidor (" + r.status + ")." }; })
        .then(function (data) {
          if (r.status === 401) { window.location.href = "/login"; }
          return data;
        });
    }, function () {
      return { ok: false, code: "red", message: "Sin conexión. Comprueba la red e inténtalo de nuevo." };
    });
  };

  window.vibrate = function (pattern) { try { if (navigator.vibrate) navigator.vibrate(pattern); } catch (e) {} };

  window.escapeHtml = function (s) {
    var d = document.createElement("div"); d.textContent = s == null ? "" : String(s); return d.innerHTML;
  };

  // Cerrar superposiciones con [data-close]
  document.addEventListener("click", function (e) {
    var btn = e.target.closest("[data-close]");
    if (btn) { btn.closest(".overlay").hidden = true; }
  });

  // Service worker (necesario para que Android ofrezca instalarla)
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () { navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(function () {}); });
  }

  // Instalación: Android/Chrome usa beforeinstallprompt; iOS necesita instrucciones (Compartir → Añadir a inicio)
  var deferred = null;
  var inApp = /MonederoApp\//.test(navigator.userAgent);  // dentro de la app Android (APK)
  var standalone = inApp || window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone === true;
  var isIOS = /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  var buttons = document.querySelectorAll("[data-install]");
  if (inApp) {
    document.querySelectorAll("[data-hide-in-app]").forEach(function (el) { el.hidden = true; });
    document.querySelectorAll("[data-show-in-app]").forEach(function (el) { el.hidden = false; });
    var cards = document.getElementById("install-cards");
    if (cards) cards.hidden = true;
  }

  function show() { if (!inApp) buttons.forEach(function (b) { b.hidden = false; }); }
  if (!standalone && isIOS) { show(); }
  window.addEventListener("beforeinstallprompt", function (e) { e.preventDefault(); deferred = e; show(); });
  window.addEventListener("appinstalled", function () { buttons.forEach(function (b) { b.hidden = true; }); });

  function iosHelp() {
    var o = document.getElementById("ios-install");
    if (!o) {
      o = document.createElement("div");
      o.className = "overlay"; o.id = "ios-install";
      o.innerHTML = "<div class=\"overlay-card\"><h2>Instalar en iPhone / iPad</h2>" +
        "<ol class=\"steps\"><li>Abre esta página en <strong>Safari</strong>.</li>" +
        "<li>Pulsa el botón <strong>Compartir</strong> (cuadrado con flecha hacia arriba).</li>" +
        "<li>Elige <strong>Añadir a pantalla de inicio</strong>.</li>" +
        "<li>Abre el Monedero desde el icono nuevo.</li></ol>" +
        "<button class=\"btn btn-primary btn-block\" data-close type=\"button\">Entendido</button></div>";
      document.body.appendChild(o);
    }
    o.hidden = false;
  }

  buttons.forEach(function (b) {
    b.addEventListener("click", function (e) {
      e.preventDefault();
      if (deferred) {
        deferred.prompt();
        deferred.userChoice.finally(function () { deferred = null; });
      } else if (isIOS) {
        iosHelp();
      }
    });
  });
})();
