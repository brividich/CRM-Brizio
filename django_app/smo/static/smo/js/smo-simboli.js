/* SMO: barra «Simboli» (Ø ± ° ⊥ ∥ ⌖ …). Il clic inserisce il simbolo nel campo di testo dove si stava scrivendo,
   al punto del cursore; il focus torna sul campo. */
(function () {
  "use strict";
  var barra = document.querySelector("[data-smo-simboli]");
  if (!barra) return;
  var form = barra.closest("form") || document;
  var ultimo = null;
  form.addEventListener("focusin", function (e) {
    var t = e.target;
    if ((t.tagName === "TEXTAREA" || (t.tagName === "INPUT" && (t.type === "text" || t.type === "search"))) && !t.readOnly) ultimo = t;
  });
  barra.addEventListener("mousedown", function (e) { if (e.target.closest("[data-simbolo]")) e.preventDefault(); });
  barra.addEventListener("click", function (e) {
    var b = e.target.closest("[data-simbolo]");
    if (!b || !ultimo) return;
    var s = b.dataset.simbolo, i = ultimo.selectionStart, f = ultimo.selectionEnd;
    if (i == null) { ultimo.value += s; } else {
      ultimo.value = ultimo.value.slice(0, i) + s + ultimo.value.slice(f);
      ultimo.selectionStart = ultimo.selectionEnd = i + s.length;
    }
    ultimo.dispatchEvent(new Event("input", { bubbles: true }));
    ultimo.focus();
  });
})();
