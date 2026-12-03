/* Interazioni comuni del SOC. Niente framework: attributi data-* nel markup.

   Selezione multipla e pannello di anteprima (form[data-bulk], [data-preview]) stanno nel codice comune
                        core/js/hub-bulk-pannello.js, caricato da core/base.html per tutto il portale.
   Barra di stato live  [data-live-url] si ricarica ogni [data-live-every] secondi (pagina visibile).
   Sezioni vive         [data-autorefresh="120"] con id: rilette dalla pagina stessa ogni N secondi.
   Suggerimenti         [data-tip-id]: il pulsante [data-tip-close] li nasconde per sempre (localStorage).
   Testo inserito con textContent o HTML generato dal server stesso: mai HTML da input dell'utente. */
(function () {
  "use strict";
  // Caricato anche da pagine fuori dal SOC (pannello CVE negli Asset): una volta sola.
  if (window.__socUi) return;
  window.__socUi = true;

  function store(key, value) {
    try {
      if (value === undefined) return window.localStorage.getItem(key);
      window.localStorage.setItem(key, value);
    } catch (e) { /* storage bloccato: si vive senza */ }
    return null;
  }

  /* ---------- Barra di stato live e sezioni vive ---------- */
  function poll(el, url, seconds, swap) {
    setInterval(function () {
      if (document.hidden) return;
      if (window.HubBulkPannello && window.HubBulkPannello.isOpen()) return;
      fetch(url, { headers: { "X-Requested-With": "XMLHttpRequest" }, credentials: "same-origin" })
        .then(function (r) { if (!r.ok) throw new Error(); return r.text(); })
        .then(function (html) { swap(el, html); })
        .catch(function () { el.classList.add("is-stale"); });
    }, Math.max(seconds, 30) * 1000);
  }

  function initLive() {
    document.querySelectorAll("[data-live-url]").forEach(function (el) {
      poll(el, el.getAttribute("data-live-url"), parseInt(el.getAttribute("data-live-every") || "60", 10), function (node, html) {
        node.innerHTML = html;
        node.classList.remove("is-stale");
      });
    });
    document.querySelectorAll("[data-autorefresh][id]").forEach(function (el) {
      // Mai mentre l'utente sta scrivendo o ha selezionato righe.
      poll(el, window.location.href, parseInt(el.getAttribute("data-autorefresh"), 10), function (node, html) {
        if (node.querySelector(".sec-bulk-item:checked") || node.contains(document.activeElement) && document.activeElement.matches("input, textarea, select")) return;
        var doc = new DOMParser().parseFromString(html, "text/html");
        var fresh = doc.getElementById(node.id);
        if (fresh) { node.innerHTML = fresh.innerHTML; if (window.HubBulkPannello) window.HubBulkPannello.initWithin(node); }
      });
    });
  }

  /* ---------- Suggerimenti chiudibili ---------- */
  function initTips() {
    document.querySelectorAll("[data-tip-id]").forEach(function (tip) {
      var key = "soc-tip-" + tip.getAttribute("data-tip-id");
      if (store(key) === "1") { tip.hidden = true; return; }
      var close = tip.querySelector("[data-tip-close]");
      if (close) close.addEventListener("click", function () { tip.hidden = true; store(key, "1"); });
    });
  }

  // Barra delle azioni in blocco: «Azioni ▾» apre il pannello a tendina; i numeri di «Applica anche a»
  // (alert uguali o simili ai selezionati) li conta il server a ogni cambio di selezione.
  function initSelmenu() {
    document.querySelectorAll("[data-selmenu]").forEach(function (menu) {
      if (menu.__selmenu) return;
      menu.__selmenu = true;
      var form = menu.closest("form");
      var apri = menu.querySelector("[data-selmenu-apri]");
      var pannello = menu.querySelector(".soc-selmenu-pannello");
      var url = menu.getAttribute("data-estendi-url");
      var timer = null, ultima = "";
      function aperto() { return !pannello.hidden; }
      function mostra(si) {
        pannello.hidden = !si;
        apri.setAttribute("aria-expanded", si ? "true" : "false");
        if (si) { conta(); var f = pannello.querySelector("select, input:not([type=hidden])"); if (f) f.focus(); }
      }
      function selezionati() {
        return Array.prototype.filter.call(form.querySelectorAll(".sec-bulk-item[data-kind=alert]"), function (b) { return b.checked; })
          .map(function (b) { return b.value; });
      }
      function scrivi(chiave, testo) {
        var el = menu.querySelector('[data-estendi-n="' + chiave + '"]');
        if (el) el.textContent = testo;
      }
      function conta() {
        var ids = selezionati();
        scrivi("sel", "(" + ids.length + ")");
        var chiave = ids.join(",");
        if (!url || !ids.length || chiave === ultima) return;
        ultima = chiave;
        scrivi("uguali", "…"); scrivi("simili", "…");
        var q = ids.map(function (id) { return "alert_ids=" + encodeURIComponent(id); }).join("&");
        fetch(url + "?" + q, { credentials: "same-origin", headers: { "X-Requested-With": "XMLHttpRequest" } })
          .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
          .then(function (d) {
            if (chiave !== ultima) return;
            scrivi("uguali", d.uguali ? "(+" + d.uguali + ")" : "(nessuno)");
            scrivi("simili", d.simili ? "(+" + d.simili + ")" : "(nessuno)");
            var max = menu.querySelector("[data-estendi-max]");
            if (max) max.value = d.max_pk || "";
            menu.querySelectorAll("input[name=includi]").forEach(function (r) {
              if (r.value === "uguali") r.disabled = !d.uguali;
              if (r.value === "simili") r.disabled = !d.simili;
              if (r.disabled && r.checked) menu.querySelector("input[name=includi][value='']").checked = true;
            });
          })
          .catch(function () { ultima = ""; scrivi("uguali", "(non contati)"); scrivi("simili", "(non contati)"); });
      }
      apri.addEventListener("click", function () { mostra(!aperto()); });
      menu.querySelector("[data-selmenu-chiudi]").addEventListener("click", function () { mostra(false); apri.focus(); });
      document.addEventListener("keydown", function (e) { if (e.key === "Escape" && aperto()) { mostra(false); apri.focus(); } });
      document.addEventListener("click", function (e) { if (aperto() && !menu.contains(e.target)) mostra(false); });
      form.addEventListener("change", function (e) {
        if (!e.target.classList.contains("sec-bulk-item") && !e.target.matches("[data-bulk-all]")) return;
        clearTimeout(timer);
        timer = setTimeout(function () { if (aperto()) conta(); else { ultima = ""; } }, 250);
      });
      var clear = form.querySelector("[data-bulk-clear]");
      if (clear) clear.addEventListener("click", function () { mostra(false); ultima = ""; });
    });
  }

  function init() {
    initLive();
    initTips();
    initSelmenu();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
