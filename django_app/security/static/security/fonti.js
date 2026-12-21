/* Fonti dei dati: apre la fonte indicata nell'indirizzo e ricarica il contenuto mentre un giro è in corso. */
(function () {
  var root = document.getElementById("fn-root");
  if (!root) { return; }
  function apri() {
    var id = decodeURIComponent(location.hash.slice(1));
    var el = id && document.getElementById(id);
    if (el && el.tagName === "DETAILS") { el.open = true; el.scrollIntoView({block: "start"}); }
  }
  function modificato() {
    return Array.prototype.some.call(root.querySelectorAll(".fn-interruttori input"), function (i) { return i.checked !== i.defaultChecked; });
  }
  function giro() {
    if (!root.querySelector("[data-running='1']")) { return; }
    setTimeout(function () {
      if (modificato()) { giro(); return; }
      fetch(root.getAttribute("data-url"), {credentials: "same-origin", headers: {"X-Requested-With": "fetch"}})
        .then(function (r) { return r.ok && !r.redirected ? r.text() : null; })
        .then(function (html) {
          if (html === null) { return; }
          if (modificato()) { giro(); return; }
          var aperti = Array.prototype.map.call(root.querySelectorAll("details[open][data-id]"), function (d) { return d.getAttribute("data-id"); });
          root.innerHTML = html;
          aperti.forEach(function (id) { var d = root.querySelector("details[data-id='" + id + "']"); if (d) { d.open = true; } });
          giro();
        })
        .catch(function () { setTimeout(giro, 10000); });
    }, 4000);
  }
  window.addEventListener("hashchange", apri);
  apri();
  giro();
})();
