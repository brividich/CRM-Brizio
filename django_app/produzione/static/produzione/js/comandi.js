/* Menu a tendina delle testate (<details class="prod-menu">): uno aperto alla volta, si chiude con Esc, con un clic
   fuori o dopo aver scelto una voce. */
(function () {
  "use strict";
  var menu = Array.prototype.slice.call(document.querySelectorAll("details.prod-menu"));
  function chiudi(tranne) { menu.forEach(function (m) { if (m !== tranne) m.open = false; }); }
  function suo(e) { return e.target.closest ? e.target.closest("details.prod-menu") : null; }
  /* fuori: alla pressione, perché il grafico di Analisi quote si ridisegna prima del clic */
  document.addEventListener("pointerdown", function (e) { chiudi(suo(e)); }, true);
  document.addEventListener("click", function (e) { if (suo(e) && e.target.closest(".prod-menu-corpo")) chiudi(null); });
  document.addEventListener("keydown", function (e) {
    var m = e.key === "Escape" && menu.filter(function (x) { return x.open; })[0];
    if (m) { m.open = false; m.querySelector("summary").focus(); }
  });
})();
