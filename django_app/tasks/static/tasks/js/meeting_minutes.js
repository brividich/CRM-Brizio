/* Esito incontro: punti trattati, note per punto, problemi, azioni, decisioni.
   Estratto dal template tasks/project_meeting_minutes.html. */
var KO_MEETING_MINUTES_CFG = (document.currentScript && document.currentScript.dataset) || {};
(function () {
  'use strict';

  let projectTasks = [];
  try {
    const el = document.getElementById('project-tasks-data');
    if (el) projectTasks = JSON.parse(el.textContent) || [];
  } catch (e) { projectTasks = []; }

  function esc(str) {
    return String(str || '')
      .replace(/&/g, '&amp;').replace(/</g, '&lt;')
      .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }

  function csrfToken() {
    const el = document.querySelector('#minutes-form [name=csrfmiddlewaretoken]');
    return el ? el.value : '';
  }

  /* Spunta dei punti agenda: stesso endpoint del dettaglio incontro. */
  const toggleBase = KO_MEETING_MINUTES_CFG.toggleBase;
  window.bindAgendaToggle = function (btn) {
    btn.addEventListener('click', function () {
      const itemId = btn.getAttribute('data-agenda-toggle');
      btn.disabled = true;
      fetch(toggleBase.replace('ITEM', encodeURIComponent(itemId)), {
        method: 'POST',
        headers: { 'X-CSRFToken': csrfToken(), 'X-Requested-With': 'XMLHttpRequest' },
      })
        .then(r => r.json())
        .then(function (data) {
          if (!data || !data.ok) return;
          btn.textContent = data.done ? 'Trattato' : 'Da trattare';
          btn.classList.toggle('primary', !!data.done);
          btn.classList.toggle('ghost', !data.done);
        })
        .catch(function () {})
        .finally(function () { btn.disabled = false; });
    });
  };
  document.querySelectorAll('[data-agenda-toggle]').forEach(window.bindAgendaToggle);

  /* Nota del punto: salvata alla perdita del focus, stesso endpoint della conduzione. */
  const updateUrl = KO_MEETING_MINUTES_CFG.updateUrl;
  window.bindAgendaNota = function (area) {
    let saved = area.value;
    area.addEventListener('blur', function () {
      if (area.value === saved) return;
      const body = new URLSearchParams();
      body.set('item_id', area.getAttribute('data-agenda-nota'));
      body.set('nota', area.value);
      fetch(updateUrl, {
        method: 'POST',
        headers: { 'X-CSRFToken': csrfToken(), 'X-Requested-With': 'XMLHttpRequest' },
        body: body,
      })
        .then(r => r.json())
        .then(function (data) { if (data && data.ok) saved = area.value; })
        .catch(function () {});
    });
  };
  document.querySelectorAll('[data-agenda-nota]').forEach(window.bindAgendaNota);

  /* Mini-form attivita' kickoff: il pannello e' l'include condiviso con la
     scheda incontro, qui serve solo il gancio che lo apre. */
  const openTaskModalBtn = document.getElementById('open-task-modal-btn');
  if (openTaskModalBtn) {
    openTaskModalBtn.addEventListener('click', function () {
      if (typeof window.openCreateTaskModal === 'function') { window.openCreateTaskModal('', null); }
    });
  }

  /* Nuovi problemi: righe ripetibili */
  function userOptionsHtml() {
    return '<option value="">Responsabile</option>' + document.getElementById('ko-minutes-responsabili').innerHTML;
  }

  /* Punto dell'ordine del giorno da cui viene la voce: la lega al punto anche nella minuta. */
  function puntoSelectHtml(name) {
    const tpl = document.getElementById('ko-minutes-punti');
    if (!tpl || tpl.content.querySelectorAll('option').length < 2) return '';
    return `<select class="input mf-punto-select" name="${name}" aria-label="Punto dell'ordine del giorno" style="width:100%;box-sizing:border-box">${tpl.innerHTML}</select>`;
  }

  /* Nuove decisioni */
  function impactOptionsHtml() {
    return document.getElementById('ko-minutes-impatti').innerHTML;
  }

  function addDecisionRow() {
    const list = document.getElementById('new-decisions-list');
    if (!list) return;
    const row = document.createElement('div');
    row.className = 'mf-new-issue-row';
    row.innerHTML = `
      <div>
        <input class="input" type="text" name="new_decision_testo" maxlength="400" placeholder="Decisione presa" style="width:100%;box-sizing:border-box">
        <textarea class="input" name="new_decision_dettaglio" rows="2" placeholder="Motivazione / contesto" style="width:100%;box-sizing:border-box;margin-top:6px"></textarea>
        ${puntoSelectHtml('new_decision_punto')}
      </div>
      <div>
        <select class="input" name="new_decision_decisa_da" style="width:100%;box-sizing:border-box">${userOptionsHtml().replace('Responsabile', 'Decisa da')}</select>
        <select class="input" name="new_decision_impatto" style="width:100%;box-sizing:border-box;margin-top:6px">${impactOptionsHtml()}</select>
      </div>
      <span></span>
      <button type="button" class="mf-new-issue-remove" title="Rimuovi decisione">
        <svg fill="none" viewBox="0 0 24 24" stroke-width="2"><path stroke-linecap="round" stroke-linejoin="round" d="M6 18 18 6M6 6l12 12"/></svg>
      </button>
    `;
    row.querySelector('.mf-new-issue-remove')?.addEventListener('click', () => row.remove());
    list.appendChild(row);
    row.querySelector('input[name="new_decision_testo"]')?.focus();
  }
  document.getElementById('add-decision-btn')?.addEventListener('click', addDecisionRow);

  document.querySelectorAll('[data-issue-card]').forEach(function (card) {
    const checkbox = card.querySelector('.mf-issue-check');
    if (!checkbox) return;
    const syncCard = () => card.classList.toggle('resolved', checkbox.checked);
    checkbox.addEventListener('change', syncCard);
    syncCard();
  });

  /* Presenze: spunta/togli tutti */
  function setPresenze(checked) {
    document.querySelectorAll('#presenze-grid input[type=checkbox]').forEach(function (cb) {
      cb.checked = checked;
    });
  }
  document.getElementById('presenze-all')?.addEventListener('click', function () { setPresenze(true); });
  document.getElementById('presenze-none')?.addEventListener('click', function () { setPresenze(false); });

  /* Collassabile note legacy */
  const problemsToggle = document.getElementById('toggle-problems-note');
  const problemsBody = document.getElementById('problems-note');
  if (problemsToggle && problemsBody) {
    problemsToggle.addEventListener('click', function () {
      problemsBody.classList.toggle('open');
      problemsToggle.classList.toggle('open');
    });
  }

  const stepsToggle = document.getElementById('toggle-steps-note');
  const stepsBody = document.getElementById('steps-note');
  if (stepsToggle && stepsBody) {
    stepsToggle.addEventListener('click', function () {
      stepsBody.classList.toggle('open');
      stepsToggle.classList.toggle('open');
    });
    const field = document.querySelector('[name="next_steps"]');
    if (field && field.value.trim()) {
      stepsBody.classList.add('open');
      stepsToggle.classList.add('open');
    }
  }
})();
