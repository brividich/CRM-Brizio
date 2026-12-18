/* Pagina «Rispondi dalla mail»: i messaggi rapidi riempiono il testo, l'invio resta alla persona. */
(function () {
  'use strict';
  document.querySelectorAll('[data-rapidi]').forEach(function (box) {
    var campo = document.getElementById(box.getAttribute('data-rapidi'));
    if (!campo) return;
    box.hidden = false;
    box.addEventListener('click', function (e) {
      var b = e.target.closest('button');
      if (!b) return;
      campo.value = (campo.value.trim() ? campo.value.trim() + '\n' : '') + b.textContent;
      campo.focus();
    });
  });
})();
