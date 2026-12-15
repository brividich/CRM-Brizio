/*
 * Campi file delle pagine Anomalie fuori dalla Gestione (React): trascina e incolla.
 *
 * Progressive enhancement: ogni input[type=file][data-trascina] viene avvolto in
 * un riquadro che accetta i file trascinati e quelli incollati con Ctrl+V
 * (screenshot, foto copiate, file copiati da Esplora risorse). Il riquadro
 * riscrive input.files e lancia «change», quindi i form e gli script della
 * pagina non cambiano: il caricamento resta quello di prima.
 *
 * Ctrl+V fuori dai campi di testo, se nella pagina c'e' un solo riquadro, va li'.
 * Senza DataTransfer (browser molto vecchi) resta il normale «Scegli file».
 */
(function () {
  'use strict';

  var puoRicostruire = (function () {
    try { return typeof DataTransfer !== 'undefined' && !!new DataTransfer().items; } catch (e) { return false; }
  })();
  if (!puoRicostruire) return;

  var zone = [];

  function stile() {
    if (document.getElementById('cft-stile')) return;
    var s = document.createElement('style');
    s.id = 'cft-stile';
    s.textContent =
      '.cft{border:1.5px dashed var(--border,#cbd5e1);border-radius:10px;padding:8px 10px;display:flex;flex-direction:column;align-items:stretch;gap:6px;outline:none;transition:border-color .15s,background .15s;}' +
      '.cft:focus,.cft:focus-within{border-color:rgba(249,115,22,.55);}' +
      '.cft.is-over{border-color:var(--accent,#f97316);background:rgba(249,115,22,.07);}' +
      '.cft input[type=file]{height:auto!important;min-height:0!important;padding:2px 0!important;margin:0!important;border:0!important;background:transparent!important;box-shadow:none!important;width:100%;max-width:100%;}' +
      '.cft__hint{font-size:12.5px;line-height:1.4;color:var(--text-light,#64748b);margin:0;}' +
      '.cft__lista{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin:0;}' +
      '.cft__lista:empty,.cft__msg:empty{display:none;}' +
      '.cft__file{display:inline-flex;align-items:center;gap:4px;height:auto;min-height:0;padding:2px 2px 2px 10px;border-radius:999px;background:var(--bg,#eef3f8);border:1px solid var(--border,#cbd5e1);font-size:12.5px;line-height:1.5;max-width:100%;}' +
      '.cft__file span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:260px;}' +
      '.cft__x{border:0!important;background:transparent!important;box-shadow:none!important;cursor:pointer;font-size:15px;line-height:1;height:auto!important;min-height:0!important;width:auto!important;padding:0 6px!important;margin:0!important;color:inherit;}' +
      '.cft__msg{font-size:12.5px;color:#b45309;}';
    document.head.appendChild(s);
  }

  function due(x) { return (x < 10 ? '0' : '') + x; }

  // Gli screenshot arrivano tutti come «image.png»: nome con data e ora, senza doppioni.
  function nomeAppunti(f, i) {
    if (f.name && !/^image\.\w+$/i.test(f.name)) return f;
    var d = new Date();
    var ext = ((f.type || '').split('/')[1] || 'png').replace('jpeg', 'jpg');
    var nome = 'appunti-' + d.getFullYear() + due(d.getMonth() + 1) + due(d.getDate()) + '-' +
      due(d.getHours()) + due(d.getMinutes()) + due(d.getSeconds()) + '-' + (i + 1) + '.' + ext;
    try { return new File([f], nome, { type: f.type || 'image/png' }); } catch (e) { return f; }
  }

  function accettato(input, f) {
    var accept = (input.getAttribute('accept') || '').trim();
    if (!accept) return true;
    var nome = (f.name || '').toLowerCase();
    var tipo = (f.type || '').toLowerCase();
    return accept.split(',').some(function (a) {
      a = a.trim().toLowerCase();
      if (!a) return false;
      if (a.charAt(0) === '.') return nome.slice(-a.length) === a;
      if (a.slice(-2) === '/*') return tipo.indexOf(a.slice(0, -1)) === 0;
      return tipo === a;
    });
  }

  function init(input) {
    if (input.__cftPronto) return;
    input.__cftPronto = true;
    stile();

    var zona = document.createElement('div');
    zona.className = 'cft';
    zona.tabIndex = 0;
    var genitore = input.parentNode;
    // In una riga flex (es. «file + sezione + Carica») il riquadro prende lo spazio del campo.
    var cs = window.getComputedStyle(genitore);
    if (/flex/.test(cs.display) && !/column/.test(cs.flexDirection)) { zona.style.flex = '1 1 260px'; zona.style.minWidth = '200px'; }
    genitore.insertBefore(zona, input);
    zona.appendChild(input);
    var hint = document.createElement('div');
    hint.className = 'cft__hint';
    hint.textContent = 'Trascina qui ' + (input.multiple ? 'i file' : 'il file') + ', oppure clicca nel riquadro e premi Ctrl+V.';
    var lista = document.createElement('div');
    lista.className = 'cft__lista';
    var msg = document.createElement('div');
    msg.className = 'cft__msg';
    msg.setAttribute('role', 'status');
    zona.appendChild(hint);
    zona.appendChild(lista);
    zona.appendChild(msg);

    function scrivi(files) {
      var dt = new DataTransfer();
      files.forEach(function (f) { dt.items.add(f); });
      input.files = dt.files;
      input.dispatchEvent(new Event('change', { bubbles: true }));
    }

    function aggiungi(nuovi) {
      if (input.disabled) return;
      var ok = nuovi.filter(function (f) { return accettato(input, f); });
      var scartati = nuovi.length - ok.length;
      msg.textContent = scartati
        ? (scartati === 1 ? '1 file non accettato' : scartati + ' file non accettati') + ' (tipi ammessi: ' + input.getAttribute('accept') + ').'
        : '';
      if (!ok.length) return;
      var attuali = input.multiple ? Array.prototype.slice.call(input.files || []) : [];
      if (!input.multiple) ok = ok.slice(0, 1);
      ok.forEach(function (f) {
        if (!attuali.some(function (x) { return x.name === f.name && x.size === f.size; })) attuali.push(f);
      });
      scrivi(attuali);
    }

    function mostra() {
      lista.textContent = '';
      if (!input.multiple) return;
      Array.prototype.forEach.call(input.files || [], function (f, i) {
        var chip = document.createElement('span');
        chip.className = 'cft__file';
        var t = document.createElement('span');
        t.textContent = f.name;
        t.title = f.name;
        var x = document.createElement('button');
        x.type = 'button';
        x.className = 'cft__x';
        x.textContent = '×';
        x.setAttribute('aria-label', 'Togli ' + f.name);
        x.addEventListener('click', function () {
          scrivi(Array.prototype.filter.call(input.files || [], function (_, j) { return j !== i; }));
        });
        chip.appendChild(t);
        chip.appendChild(x);
        lista.appendChild(chip);
      });
    }

    input.addEventListener('change', mostra);
    zona.addEventListener('dragover', function (e) {
      if (input.disabled) return;
      e.preventDefault();
      zona.classList.add('is-over');
    });
    zona.addEventListener('dragleave', function (e) {
      if (!zona.contains(e.relatedTarget)) zona.classList.remove('is-over');
    });
    zona.addEventListener('drop', function (e) {
      e.preventDefault();
      zona.classList.remove('is-over');
      aggiungi(Array.prototype.slice.call((e.dataTransfer && e.dataTransfer.files) || []));
    });
    zona.addEventListener('paste', function (e) {
      var files = daAppunti(e);
      if (!files.length) return;
      e.preventDefault();
      aggiungi(files);
    });
    zone.push({ zona: zona, aggiungi: aggiungi, input: input });
    mostra();
  }

  function daAppunti(e) {
    var items = Array.prototype.slice.call((e.clipboardData && e.clipboardData.items) || []);
    return items.filter(function (it) { return it.kind === 'file'; })
      .map(function (it) { return it.getAsFile(); })
      .filter(Boolean)
      .map(nomeAppunti);
  }

  // Ctrl+V fuori dai riquadri e dai campi di testo: se il riquadro e' uno solo, va li'.
  document.addEventListener('paste', function (e) {
    if (e.defaultPrevented) return;
    var t = e.target;
    if (t && (/^(TEXTAREA|INPUT|SELECT)$/.test(t.tagName) || t.isContentEditable)) return;
    var visibili = zone.filter(function (z) { return z.zona.offsetParent !== null && !z.input.disabled; });
    if (visibili.length !== 1) return;
    var files = daAppunti(e);
    if (!files.length) return;
    e.preventDefault();
    visibili[0].aggiungi(files);
  });

  function avvia() {
    Array.prototype.forEach.call(document.querySelectorAll('input[type=file][data-trascina]'), init);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', avvia);
  else avvia();
})();
