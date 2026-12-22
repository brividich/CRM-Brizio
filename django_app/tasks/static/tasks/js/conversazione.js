/* Conversazione di commessa: invio senza ricaricare, «@» con l'elenco delle persone. */
(function () {
  'use strict';
  function avvia(box) {
    if (box.dataset.kvPronto) return;
    box.dataset.kvPronto = '1';
    const voci = box.querySelector('[data-kv-voci]'), form = box.querySelector('[data-kv-form]');
    const giu = () => { voci.scrollTop = voci.scrollHeight; };
    giu();
    /* Aperta = letta: il server segna fin dove, il pallino sparisce al prossimo giro. */
    if (box.querySelector('[data-kv-nuovi]')) fetch(box.dataset.leggi, { credentials: 'same-origin' }).catch(() => {});
    if (!form) return;
    const area = form.querySelector('textarea'), menu = form.querySelector('[data-kv-menu]'), err = form.querySelector('[data-kv-err]');
    const dati = box.querySelector('#kv-citabili'), persone = dati ? JSON.parse(dati.textContent) : [];
    let attivo = 0;

    function parola() {
      const prima = area.value.slice(0, area.selectionStart), i = prima.lastIndexOf('@');
      if (i < 0 || (i > 0 && !/\s/.test(prima[i - 1]))) return null;
      const q = prima.slice(i + 1);
      return q.length > 40 || q.includes('\n') ? null : { i, q: q.toLowerCase() };
    }
    function chiudi() { menu.hidden = true; menu.replaceChildren(); }
    function scegli(p) {
      const w = parola();
      if (!w) return;
      const dopo = area.value.slice(area.selectionStart);
      area.value = area.value.slice(0, w.i) + '@' + p.nome + ' ' + dopo;
      const pos = w.i + p.nome.length + 2;
      area.focus(); area.setSelectionRange(pos, pos); chiudi();
    }
    function mostra() {
      const w = parola(), trovate = w ? persone.filter(p => p.nome.toLowerCase().includes(w.q)).slice(0, 6) : [];
      if (!trovate.length) { chiudi(); return; }
      attivo = 0;
      menu.replaceChildren(...trovate.map((p, n) => {
        const li = document.createElement('li');
        li.textContent = p.nome; li.setAttribute('role', 'option'); li.setAttribute('aria-selected', n === 0 ? 'true' : 'false');
        li.addEventListener('mousedown', ev => { ev.preventDefault(); scegli(p); });
        li._p = p;
        return li;
      }));
      menu.hidden = false;
    }
    area.addEventListener('input', mostra);
    area.addEventListener('blur', chiudi);
    area.addEventListener('keydown', ev => {
      if (!menu.hidden) {
        const righe = [...menu.children];
        if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
          ev.preventDefault();
          attivo = (attivo + (ev.key === 'ArrowDown' ? 1 : righe.length - 1)) % righe.length;
          righe.forEach((r, n) => r.setAttribute('aria-selected', n === attivo ? 'true' : 'false'));
          return;
        }
        if (ev.key === 'Enter' || ev.key === 'Tab') { ev.preventDefault(); scegli(righe[attivo]._p); return; }
        if (ev.key === 'Escape') { ev.stopPropagation(); chiudi(); return; }
      }
      if (ev.key === 'Enter' && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); form.requestSubmit(); }
    });
    form.addEventListener('submit', ev => {
      ev.preventDefault();
      const btn = form.querySelector('button[type=submit]');
      if (!area.value.trim() || btn.disabled) return;
      btn.disabled = true; err.hidden = true;
      fetch(form.action, { method: 'POST', body: new FormData(form), credentials: 'same-origin', headers: { 'X-Requested-With': 'XMLHttpRequest' } })
        .then(r => (r.ok ? r.text() : r.json().then(j => Promise.reject(new Error(j.message || 'Messaggio non inviato.')))))
        .then(html => { voci.innerHTML = html; area.value = ''; const n = box.querySelector('[data-kv-nuovi]'); if (n) n.remove(); giu(); })
        .catch(e => { err.textContent = e.message || 'Messaggio non inviato.'; err.hidden = false; })
        .finally(() => { btn.disabled = false; });
    });
  }
  document.querySelectorAll('[data-kv]').forEach(avvia);
})();
