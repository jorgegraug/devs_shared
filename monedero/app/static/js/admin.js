/* Panel: marcar usuarios, campos de paquete personalizado y confirmación de asignaciones. */
(function () {
  "use strict";

  // Paquete guardado / personalizado y modo de caducidad
  document.querySelectorAll(".package-select").forEach(function (sel) {
    var scope = sel.closest("form");
    var custom = scope.querySelector(".bulk-custom");
    var mode = scope.querySelector(".expiry-mode");
    function sync() {
      var isCustom = sel.value === "custom";
      custom.hidden = !isCustom;
      custom.querySelectorAll("input[name=name], input[name=tokens]").forEach(function (i) { i.required = isCustom; });
      var m = mode.value;
      scope.querySelector("input[name=expiry_days]").hidden = !isCustom || m !== "days";
      scope.querySelector("input[name=expiry_date]").hidden = !isCustom || m !== "date";
    }
    sel.addEventListener("change", sync);
    mode.addEventListener("change", sync);
    sync();
  });

  // Marcar todos y contador
  var form = document.getElementById("assign-form");
  if (!form) return;
  var all = document.getElementById("check-all");
  var boxes = form.querySelectorAll("input[name=user_ids]");
  var scope = form.querySelector("select[name=scope]");
  function count() {
    var n = form.querySelectorAll("input[name=user_ids]:checked").length;
    scope.options[0].textContent = "a los marcados (" + n + ")";
    return n;
  }
  if (all) all.addEventListener("change", function () { boxes.forEach(function (b) { b.checked = all.checked; }); count(); });
  boxes.forEach(function (b) { b.addEventListener("change", count); });
  count();

  form.addEventListener("submit", function (e) {
    var n = scope.value === "filtro" ? scope.options[1].textContent.replace(/\D+/g, "") : count();
    if (scope.value !== "filtro" && !n) { e.preventDefault(); alert("Marca al menos un usuario."); return; }
    var sel = form.querySelector(".package-select");
    var name = sel.value === "custom" ? (form.querySelector("input[name=name]").value || "personalizado")
      : sel.options[sel.selectedIndex].textContent;
    if (!confirm("¿Asignar «" + name + "» a " + n + " usuario(s)?")) e.preventDefault();
  });
})();
