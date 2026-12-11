/* Lector de QR con la cámara trasera. Usa BarcodeDetector si existe (Android) y jsQR en el resto (iOS). */
(function () {
  "use strict";

  function Scanner() {
    this.root = document.getElementById("scanner");
    this.video = document.getElementById("scanner-video");
    this.hint = document.getElementById("scanner-hint");
    this.canvas = document.createElement("canvas");
    this.ctx = this.canvas.getContext("2d", { willReadFrequently: true });
    this.stream = null;
    this.running = false;
    this.detector = null;
    var self = this;
    document.getElementById("scanner-cancel").addEventListener("click", function () {
      self.stop();
      if (self.onCancel) self.onCancel();
    });
  }

  Scanner.prototype.start = function (opts) {
    var self = this;
    this.onResult = opts.onResult;
    this.onCancel = opts.onCancel;
    document.getElementById("scanner-title").textContent = opts.title || "Escanea el QR del cliente";
    document.getElementById("scanner-foot").textContent = opts.foot || "";
    this.hint.textContent = "Apunta la cámara al código del cliente";
    this.root.hidden = false;
    document.body.classList.add("scanning");

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      this.hint.textContent = window.isSecureContext
        ? "Este navegador no permite usar la cámara."
        : "La cámara solo funciona con conexión segura (https).";
      return;
    }
    if ("BarcodeDetector" in window && !this.detector) {
      try { this.detector = new window.BarcodeDetector({ formats: ["qr_code"] }); } catch (e) { this.detector = null; }
    }
    navigator.mediaDevices.getUserMedia({
      video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 }, height: { ideal: 720 } }, audio: false
    }).then(function (stream) {
      self.stream = stream;
      self.video.srcObject = stream;
      self.video.setAttribute("playsinline", "");
      return self.video.play();
    }).then(function () {
      self.running = true; self.loop();
    }).catch(function (err) {
      self.hint.textContent = err && err.name === "NotAllowedError"
        ? "Permiso de cámara denegado. Actívalo en los ajustes del navegador."
        : "No se pudo abrir la cámara.";
    });
  };

  Scanner.prototype.loop = function () {
    var self = this;
    if (!this.running) return;
    var v = this.video;
    if (v.readyState >= 2 && v.videoWidth) {
      if (this.detector) {
        this.detector.detect(v).then(function (codes) {
          if (codes && codes.length) self.found(codes[0].rawValue);
          else self.next();
        }).catch(function () { self.detector = null; self.next(); });
        return;
      }
      // jsQR: reducimos el fotograma para que vaya fluido en móviles modestos
      var scale = Math.min(1, 720 / Math.max(v.videoWidth, v.videoHeight));
      var w = Math.round(v.videoWidth * scale), h = Math.round(v.videoHeight * scale);
      this.canvas.width = w; this.canvas.height = h;
      this.ctx.drawImage(v, 0, 0, w, h);
      var img = this.ctx.getImageData(0, 0, w, h);
      var code = window.jsQR(img.data, w, h, { inversionAttempts: "dontInvert" });
      if (code && code.data) { this.found(code.data); return; }
    }
    this.next();
  };

  Scanner.prototype.next = function () {
    var self = this;
    if (this.running) requestAnimationFrame(function () { self.loop(); });
  };

  Scanner.prototype.found = function (text) {
    if (!this.running) return;
    vibrate(60);
    this.stop();
    if (this.onResult) this.onResult(text);
  };

  Scanner.prototype.stop = function () {
    this.running = false;
    if (this.stream) { this.stream.getTracks().forEach(function (t) { t.stop(); }); }
    this.stream = null;
    this.video.srcObject = null;
    this.root.hidden = true;
    document.body.classList.remove("scanning");
  };

  window.Scanner = Scanner;
})();
