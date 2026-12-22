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
  /* «Analisi quote» dalle pagine dello stesso P/N: si torna con gli stessi filtri (li salva analisi_quote.js, solo in
     questa scheda del browser). Un collegamento che porta già a un programma o a un report resta com'è. */
  document.querySelectorAll('a[data-vista="analisi"]').forEach(function (a) {
    var u = new URL(a.href, location.href), chiavi = Array.from(u.searchParams.keys());
    if (chiavi.length !== 1 || chiavi[0] !== "pn") return;
    try { var q = sessionStorage.getItem("aq:" + u.searchParams.get("pn")); if (q) a.href = u.pathname + "?" + q; } catch (e) { /* senza memoria: si apre senza filtri */ }
  });
})();
