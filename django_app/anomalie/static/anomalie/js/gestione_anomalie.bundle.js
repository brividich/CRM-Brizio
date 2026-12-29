/* eslint-disable */
/* SORGENTE del bundle UI Gestione Anomalie.
   Estratto dallo <script type="text/babel"> inline e transpilato offline
   con @babel/preset-react in ../gestione_anomalie.bundle.js (committato).
   Per rigenerare: vedi tools/build_anomalie_ui.ps1. NON modificare il bundle a mano. */
const {
  useState,
  useEffect,
  useMemo,
  useRef
} = React;

/* Percorso del portale (core/components/percorso.html con variante="testata"): la barra sta
   nella pagina fuori da React; qui la si sposta dentro la testata e la si rimette a posto
   quando il componente sparisce. Finché il percorso non c'è resta il link «indietro». */
function PercorsoHub() {
  const ref = useRef(null);
  useEffect(() => {
    const nav = document.querySelector("[data-hub-percorso]");
    const casa = document.querySelector("[data-hub-percorso-casa]");
    if (!nav || !ref.current) return undefined;
    ref.current.appendChild(nav);
    return () => {
      if (casa) casa.appendChild(nav);
    };
  }, []);
  return /*#__PURE__*/React.createElement("span", {
    className: "hub-percorso-slot",
    ref: ref
  });
}
// Codice dell'anomalia («AN-00123»), stesso di mail e link (anomalie/codice.py).
const codiceAnomalia = id => {
  const n = parseInt(String(id || "").split(":").pop(), 10);
  return n > 0 ? `AN-${String(n).padStart(5, "0")}` : "";
};
const IS_ADMIN = window.IS_ADMIN;
const ADMIN_URL = window.ADMIN_URL || "";
const CONFIG_LISTS = window.ANOMALIE_CONFIG_LISTS || {};
const CURRENT_USER_NAME = String(window.CURRENT_USER_NAME || "").trim();
const CURRENT_USER_EMAIL = String(window.CURRENT_USER_EMAIL || "").trim();
const CURRENT_USER_NAME_NORMS = Array.isArray(window.CURRENT_USER_NAME_NORMS) ? window.CURRENT_USER_NAME_NORMS : [];
const API = window.ANOMALIE_API || {
  ordini: "/api/anomalie/ordini",
  anomalie: "/api/anomalie/anomalie",
  salva: "/api/anomalie/salva",
  allegati_list: "/api/anomalie/allegati",
  allegati_upload: "/api/anomalie/allegati/upload",
  allegati_delete: "/api/anomalie/allegati/delete",
  allegati_ripristina: "/api/anomalie/allegati/ripristina",
  allegati_file: "/api/anomalie/allegati/file",
  segnalato: "/api/anomalie/segnalato",
  elimina: "/api/anomalie/elimina",
  sposta: "/api/anomalie/sposta",
  seriali_op: "/api/anomalie/seriali-op"
};
API.qualita_salva = API.qualita_salva || "/api/anomalie/qualita/salva";
API.registro = API.registro || "/api/anomalie/registro";
API.conversazione = API.conversazione || "/api/anomalie/conversazione";
API.qualita_richiedi_info = API.qualita_richiedi_info || "/api/anomalie/qualita/richiedi-info";
API.qualita_rispondi_info = API.qualita_rispondi_info || "/api/anomalie/qualita/rispondi-info";
API.incaricato = API.incaricato || "/api/anomalie/incaricato";
API.incaricato_persone = API.incaricato_persone || "/api/anomalie/incaricato/persone";
API.risposta = API.risposta || "/api/anomalie/risposta";
API.risposta_attesa = API.risposta_attesa || "/api/anomalie/risposta/attesa";
API.compito = API.compito || "/api/anomalie/compito";
API.compito_fatto = API.compito_fatto || "/api/anomalie/compito/fatto";
API.qualita_risposta_vista = API.qualita_risposta_vista || "/api/anomalie/qualita/risposta-vista";
API.incaricato_op = API.incaricato_op || "/api/anomalie/incaricato/op";
const EDIT_NAME_WHITELIST = Array.isArray(CONFIG_LISTS.autorizzati_modifica) ? CONFIG_LISTS.autorizzati_modifica : [];
const ACCESS_CONTEXT = window.ANOMALIE_ACCESS || {};
// Decisione qualità (Configurazione): chi decide, scelte di «Avanzamento qualità»
// (più «nessuno stato») e se il capocommessa può chiudere da solo.
const CAN_QUALITA = !!ACCESS_CONTEXT.can_qualita;
const AVANZAMENTO_CHIARIMENTI = "In attesa chiarimenti";
const AVANZAMENTI_QUALITA = Array.isArray(ACCESS_CONTEXT.avanzamenti_qualita) && ACCESS_CONTEXT.avanzamenti_qualita.length ? ACCESS_CONTEXT.avanzamenti_qualita : ["In attesa", AVANZAMENTO_CHIARIMENTI];
const CC_PUO_CHIUDERE = ACCESS_CONTEXT.cc_puo_chiudere !== false;
const CAN_REGISTRO = !!ACCESS_CONTEXT.can_registro;
const ROLE_ACCESS = ACCESS_CONTEXT.role_access || {};
const ACCESS_ORDER = {
  NONE: 0,
  READ_ALL: 1,
  EDIT_ASSIGNED: 2,
  EDIT_ALL: 3
};
const BASE_AVANZAMENTO_OPTIONS = Array.isArray(CONFIG_LISTS.avanzamenti) && CONFIG_LISTS.avanzamenti.length ? CONFIG_LISTS.avanzamenti : ["Accetto lo stato", "In attesa", "Finito trattato"];
const DEFAULT_AVANZAMENTO = BASE_AVANZAMENTO_OPTIONS[0] || "Accetto lo stato";
const normalizeChoice = value => String(value || "").trim();
const dedupeChoices = values => {
  const out = [];
  const seen = new Set();
  values.forEach(value => {
    const clean = normalizeChoice(value);
    if (!clean) return;
    const key = clean.toLowerCase();
    if (seen.has(key)) return;
    seen.add(key);
    out.push(clean);
  });
  return out;
};

// Chiave di una persona che non dipende da ordine, maiuscole e accenti: «Mario Rossi»,
// «ROSSI MARIO» e «Rossi  Màrio» coincidono (come core.naming.chiave_persona lato server).
const normalizeIdentity = value => String(value || "").normalize("NFKD").replace(/[̀-ͯ]/g, "").replace(/[’‘´`]/g, "'").trim().toLowerCase().split(/\s+/).filter(Boolean).sort().join(" ");
const splitPeopleTokens = rawValue => String(rawValue || "").split(/[,\n;|]+/).map(part => String(part || "").trim().replace(/^["'\[\]()]+|["'\[\]()]+$/g, "")).filter(Boolean);
const USER_NAME_NORM = normalizeIdentity(CURRENT_USER_NAME);
const USER_NAME_NORMS = new Set([USER_NAME_NORM, ...CURRENT_USER_NAME_NORMS.map(normalizeIdentity)].filter(Boolean));
const EDIT_NAME_WHITELIST_SET = new Set(EDIT_NAME_WHITELIST.map(name => normalizeIdentity(name)));
const accessAtLeast = (level, minimum) => (ACCESS_ORDER[String(level || "NONE")] || 0) >= (ACCESS_ORDER[String(minimum || "NONE")] || 0);
const peopleMatchCurrentUser = rawPeople => {
  const tokens = splitPeopleTokens(rawPeople);
  if (!tokens.length || !USER_NAME_NORMS.size) return false;
  return tokens.some(token => USER_NAME_NORMS.has(normalizeIdentity(token)));
};
const QUERY_PARAMS = new URLSearchParams(window.location.search || "");
const INITIAL_FILTER = normalizeChoice(QUERY_PARAMS.get("filter")).toLowerCase();
// Di default solo gli OP con anomalie aperte: le chiuse restano sotto «Tutti».
const ACTIVE_FILTER = ["tutti", "aperte", "in_carico"].includes(INITIAL_FILTER) ? INITIAL_FILTER : "aperte";
// ?op=<titolo OP>: arrivo da un promemoria in dashboard o da una mail -> preseleziona l'OP.
const INITIAL_OP = normalizeChoice(QUERY_PARAMS.get("op")).toLowerCase();
const canUserEditOp = (opCapocommessa, opCar) => {
  if (IS_ADMIN) return true;
  if (ACCESS_CONTEXT.can_edit_all) return true;
  if ([...USER_NAME_NORMS].some(n => EDIT_NAME_WHITELIST_SET.has(n))) return true;
  const roleChecks = [["CC", opCapocommessa], ["CAR", opCar]];
  const globalLevel = String(ACCESS_CONTEXT.global_level || "NONE");
  if (accessAtLeast(globalLevel, "EDIT_ASSIGNED") && roleChecks.some(([, rawPeople]) => peopleMatchCurrentUser(rawPeople))) {
    return true;
  }
  for (const [roleCode, rawPeople] of roleChecks) {
    const roleLevel = String(ROLE_ACCESS[roleCode] || "NONE");
    if (!accessAtLeast(roleLevel, "EDIT_ASSIGNED")) continue;
    if (peopleMatchCurrentUser(rawPeople)) return true;
  }
  return false;
};

// «Segnalato al cliente/terzista» porta l'anomalia in attesa della risposta
// (resta aperta; quando arriva la risposta si sceglie lo stato definitivo).
const AVANZAMENTO_RISPOSTA_CLIENTE = "In attesa risposta cliente";
const AVANZAMENTO_RISPOSTA_TERZISTA = "In attesa risposta terzista";
const AVANZAMENTO_RISPOSTA = {
  cliente: AVANZAMENTO_RISPOSTA_CLIENTE,
  terzista: AVANZAMENTO_RISPOSTA_TERZISTA
};
const STATI_RISPOSTA = [AVANZAMENTO_RISPOSTA_CLIENTE.toLowerCase(), AVANZAMENTO_RISPOSTA_TERZISTA.toLowerCase()];
const DESTINATARI = [{
  chi: "cliente",
  segnalato: "Segnalato al cliente",
  risposta: "Risposta del cliente",
  tipo: "RISPOSTA_CLIENTE",
  a: "il cliente"
}, {
  chi: "terzista",
  segnalato: "Segnalato al terzista",
  risposta: "Risposta del terzista",
  tipo: "RISP_TERZISTA",
  a: "il terzista"
}];

// Risposta del referente RDC: rimanda l'anomalia al capocommessa con le spunte aperte.
const AVANZAMENTO_INFO_RICHIESTE = "In attesa di ulteriori informazioni";
// Varianti di Configurazione ricondotte allo stato che intendono, come il server
// (segnalato_service.stato_canonico): «Avanzamento + In attesa di risposta cliente»
// è l'attesa della risposta del cliente.
const statoCanonico = v => {
  const av = String(v || "").split(/\s+/).filter(Boolean).join(" ").toLowerCase();
  if (av.includes("attesa") && av.includes("risposta")) {
    if (av.includes("terzista")) return AVANZAMENTO_RISPOSTA_TERZISTA.toLowerCase();
    if (av.includes("cliente")) return AVANZAMENTO_RISPOSTA_CLIENTE.toLowerCase();
  }
  return av;
};
// Stati che chiudono da soli (views.stato_di_chiusura).
const statoDiChiusura = v => {
  const av = statoCanonico(v);
  return av === "accetto lo stato" || av === "apertura ore/ripi" || av.startsWith("accettato con riserva");
};

// Regola PowerApps: la prima scelta cambia in base a "Aprire RDC?". Con RDC o
// cliente spuntati c'è anche «In attesa di ulteriori informazioni»; con il
// terzista «In attesa risposta terzista».
const buildAvanzamentoOptions = (isAprireRdc, conRdcOCliente = false, conTerzista = false) => {
  const dynamicFirst = isAprireRdc ? "Apertura ORE/RIPI" : "Azione di recupero";
  const dynamicAlt = isAprireRdc ? "Azione di recupero" : "Apertura ORE/RIPI";
  const sanitizedBase = BASE_AVANZAMENTO_OPTIONS.filter(opt => normalizeChoice(opt).toLowerCase() !== dynamicAlt.toLowerCase());
  return dedupeChoices([dynamicFirst, ...sanitizedBase, AVANZAMENTO_RISPOSTA_CLIENTE, ...(conTerzista ? [AVANZAMENTO_RISPOSTA_TERZISTA] : []), ...(conRdcOCliente ? [AVANZAMENTO_INFO_RICHIESTE] : [])]);
};

// Chiusura automatica, stessa regola del server (views.chiusura_automatica):
// chiarimenti aperti e «ulteriori informazioni» la tengono aperta; «Segnalare…»
// chiede «Segnalato…»; segnalato e risposta non ancora registrata: resta aperta
// (anche con il numero RDC), la chiude «Registra risposta» o «Chiudi» a mano;
// con la risposta registrata tornano le regole di sempre: con RDC serve il numero,
// altrimenti uno stato di chiusura, se il capocommessa può chiudere.
const shouldAutoClose = (isAprireRdc, avanzamentoValue, numeroRdc = "", segnalare = false, segnalatoFatto = false, terzista = false, segnalatoTerzista = false, chiarimenti = false, risposte = null) => {
  const avanz = statoCanonico(avanzamentoValue);
  const haRisposta = chi => (risposte || []).some(r => r.chi === chi);
  if (chiarimenti || avanz === AVANZAMENTO_INFO_RICHIESTE.toLowerCase()) return false;
  if (segnalare && !segnalatoFatto) return false;
  if (terzista && !segnalatoTerzista) return false;
  if (segnalare && !haRisposta("cliente") || terzista && !haRisposta("terzista")) return false;
  if (STATI_RISPOSTA.includes(avanz)) return false;
  if (isAprireRdc) return Boolean(String(numeroRdc || "").trim());
  return CC_PUO_CHIUDERE && statoDiChiusura(avanz);
};
const compitoAperto = a => (a.compiti || []).some(c => c.aperto);
const richiestaAperta = (a, ruolo) => (a.richieste_info || []).some(r => r.aperta && (!ruolo || (r.destinatari || []).includes(ruolo)));
const ruoloSegnalato = (a, chi) => a && a[`segnalato_${chi}`] && a[`segnalato_${chi}`].ruolo || "cc";

// «Poi passa a»: a chi va l'anomalia dopo la decisione (anomalie/passa_a.py).
// Si precompila dall'avanzamento; "" = la tabella «Chi ha in carico» di Configurazione.
const PASSA_A_RUOLI = [["ruolo:cc", "Capocommessa (resta a me)"], ["ruolo:car_op", "CAR dell'OP"], ["ruolo:controllore", "Controllore (chi l'ha inserita)"], ["ruolo:qualita", "Qualità"]];
const propostaPassaA = avanzamentoValue => {
  const av = normalizeChoice(avanzamentoValue).toLowerCase();
  if (av === "azione di recupero") return "ruolo:car_op";
  return "";
};
// Richieste uguali (stesso testo, autore e minuto) si mostrano una volta, con tutti i destinatari.
const raggruppaRichieste = lista => {
  const out = [];
  (lista || []).forEach(r => {
    const g = out.find(x => x.messaggio === r.messaggio && x.da === r.da && x.il === r.il && x.aperta === r.aperta && (x.risposta || "") === (r.risposta || ""));
    if (g) {
      g.destinatari = [...new Set([...g.destinatari, ...(r.destinatari || [])])];
      g.ids.push(r.id);
    } else out.push({
      ...r,
      destinatari: [...(r.destinatari || [])],
      ids: [r.id]
    });
  });
  return out;
};
const NOMI_DESTINATARI = {
  cc: "capocommessa",
  controllore: "controllore",
  qualita: "qualità"
};
// Esiti della risposta del cliente / terzista (quality_models.AnomaliaCompito.Esito).
const ESITI_RISPOSTA = [["accetta", "Accetta così com'è"], ["rilavora", "Chiede una rilavorazione"], ["scarto", "Non accetta: scarto"], ["info", "Chiede altre informazioni"], ["altro", "Altro"]];
const NOTA_STATO_MSG = "Hai scritto una nota: scegli anche lo stato di avanzamento, l'anomalia non può restare «In attesa».";
const RISPOSTA_STATO_MSG = "Hai scritto la risposta: scegli lo stato definitivo (oppure spunta «Chiudi l'anomalia»).";

// --- CSRF helper ---
const getCsrfToken = () => (document.cookie.split(';').find(c => c.trim().startsWith('csrftoken=')) || '').split('=')[1] || '';
const readJsonOrThrow = async (response, contextLabel) => {
  const ct = String(response.headers.get("content-type") || "").toLowerCase();
  if (!ct.includes("application/json")) {
    const text = await response.text();
    const looksHtml = /<!doctype html/i.test(text || "");
    const extra = looksHtml ? " (probabile redirect login/404)" : "";
    throw new Error(`${contextLabel}: risposta non JSON (HTTP ${response.status})${extra}`);
  }
  try {
    return await response.json();
  } catch (e) {
    throw new Error(`${contextLabel}: JSON non valido`);
  }
};
const formatBytes = value => {
  const bytes = Number(value || 0);
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  let idx = 0;
  let n = bytes;
  while (n >= 1024 && idx < units.length - 1) {
    n /= 1024;
    idx += 1;
  }
  return `${n.toFixed(n >= 10 || idx === 0 ? 0 : 1)} ${units[idx]}`;
};
const fileExt = name => {
  const idx = String(name || "").lastIndexOf(".");
  return idx >= 0 ? String(name).slice(idx).toLowerCase() : "";
};

//â"€â"€â"€ Utility: colore per avanzamento â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€
const snColor = avanz => {
  if (avanz === "Accetto lo stato") return "#10b981";
  if (avanz === "In attesa") return "#f59e0b";
  if (avanz === "Finito trattato") return "#6366f1";
  if (avanz === AVANZAMENTO_RISPOSTA_CLIENTE) return "#0ea5e9";
  if (avanz === AVANZAMENTO_RISPOSTA_TERZISTA) return "#0891b2";
  if (avanz === AVANZAMENTO_INFO_RICHIESTE) return "#f97316";
  return "#94a3b8";
};

// â"€â"€â"€ Componenti UI riutilizzabili â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€
const StatusBadge = ({
  text,
  variant
}) => {
  const colors = {
    benestare: {
      bg: "#dcfce7",
      text: "#166534",
      border: "#86efac"
    },
    aperto: {
      bg: "#dbeafe",
      text: "#1e40af",
      border: "#93c5fd"
    },
    attesa: {
      bg: "#fef3c7",
      text: "#92400e",
      border: "#fcd34d"
    },
    accettato: {
      bg: "#d1fae5",
      text: "#065f46",
      border: "#6ee7b7"
    },
    chiuso: {
      bg: "#f3f4f6",
      text: "#374151",
      border: "#d1d5db"
    }
  };
  const c = colors[variant] || colors.aperto;
  return /*#__PURE__*/React.createElement("span", {
    className: "text-xs font-semibold",
    style: {
      display: "inline-block",
      padding: "2px 10px",
      borderRadius: "99px",
      fontWeight: 600,
      letterSpacing: "0.03em",
      background: c.bg,
      color: c.text,
      border: `1px solid ${c.border}`,
      textTransform: "uppercase",
      whiteSpace: "nowrap"
    }
  }, text);
};
const IconBtn = ({
  children,
  onClick,
  title,
  accent,
  disabled
}) => /*#__PURE__*/React.createElement("button", {
  className: "text-sm font-medium",
  onClick: onClick,
  title: title,
  disabled: disabled,
  style: {
    background: accent ? "var(--accent)" : "transparent",
    border: accent ? "none" : "1px solid var(--border)",
    borderRadius: 8,
    padding: accent ? "6px 14px" : "6px 8px",
    cursor: disabled ? "not-allowed" : "pointer",
    display: "inline-flex",
    alignItems: "center",
    gap: 6,
    color: accent ? "#fff" : "var(--text-mid)",
    fontWeight: 500,
    transition: "all 0.15s ease",
    opacity: disabled ? 0.6 : 1
  }
}, children);
const FieldLabel = ({
  children,
  required
}) => /*#__PURE__*/React.createElement("label", {
  className: "text-xs font-semibold",
  style: {
    display: "block",
    fontWeight: 600,
    color: "var(--text-light)",
    textTransform: "uppercase",
    letterSpacing: "0.06em",
    marginBottom: 6
  }
}, children, required && /*#__PURE__*/React.createElement("span", {
  style: {
    color: "#ef4444",
    marginLeft: 2
  }
}, "*"));

// ─── Percorso dell'anomalia: eventi veri con le date (api/anomalie/esiti) ───
// Segnalata → Decisa → (cliente) → (azione effettuata) → Chiusa; i passi che non
// riguardano l'anomalia non compaiono. Il primo passo senza data è quello in corso.
// ─── SMO nate dall'anomalia («+ Crea SMO», smo/anomalie_link.py) ───
const SMO_REDIGE = ACCESS_CONTEXT.smo_redige === true;
const API_SMO = "/smo/api/da-anomalia/";
const SMO_TIPOLOGIE = [["attrezzatura", "Attrezzatura / utensili"], ["programma", "Programma"], ["ciclo", "Ciclo – n° fasi"]];
const etichettaSmo = s => `${s.numero} · ${s.conforme ? "chiusa" : String(s.stato_label || "").toLowerCase()}`;
const SmoCollegate = ({
  lista,
  anomaliaChiusa
}) => {
  if (!Array.isArray(lista) || !lista.length) return null;
  const quando = iso => iso ? new Date(iso).toLocaleString("it-IT", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit"
  }) : "";
  return lista.map(s => /*#__PURE__*/React.createElement("div", {
    key: s.id,
    className: "ga-att ga-att--dec"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-att__head"
  }, /*#__PURE__*/React.createElement("span", {
    className: "ga-card__sub"
  }, s.numero, " \xB7 ", s.conforme ? "Chiusa · conforme" : s.stato_label, s.programma ? ` · Programma ${s.programma}` : (s.tipologie || []).length ? ` · ${s.tipologie.join(", ")}` : ""), /*#__PURE__*/React.createElement("span", {
    className: "ga-hint"
  }, /*#__PURE__*/React.createElement("a", {
    className: "ga-link",
    href: s.url
  }, "Apri la SMO"), " \xB7 ", /*#__PURE__*/React.createElement("a", {
    className: "ga-link",
    href: `${s.url}pdf/`,
    target: "_blank",
    rel: "noopener"
  }, "PDF MOD.003"))), /*#__PURE__*/React.createElement("ol", {
    className: "ga-percorso",
    "aria-label": `Percorso della ${s.numero}`
  }, (s.passi || []).map((p, i) => /*#__PURE__*/React.createElement("li", {
    key: p.chiave,
    className: `ga-percorso__passo is-${p.stato}`
  }, /*#__PURE__*/React.createElement("span", {
    className: "ga-percorso__dot"
  }, p.stato === "fatto" ? Ico.check : i + 1), /*#__PURE__*/React.createElement("span", {
    className: "ga-percorso__label"
  }, p.label), p.dettaglio ? /*#__PURE__*/React.createElement("span", {
    className: "ga-percorso__det"
  }, p.dettaglio) : null, /*#__PURE__*/React.createElement("span", {
    className: "ga-percorso__data"
  }, p.data ? quando(p.data) : p.stato === "attuale" ? "in corso" : "")))), /*#__PURE__*/React.createElement("div", {
    className: "ga-hint"
  }, (s.anomalie || []).length > 1 ? `Vale per ${s.anomalie.join(", ")}. ` : "", s.stato === "BOZZA" ? /*#__PURE__*/React.createElement(React.Fragment, null, "In bozza: ", /*#__PURE__*/React.createElement("a", {
    className: "ga-link",
    href: `${s.url}#azione`
  }, "firmala con il tuo timbro"), " per mandarla all'esecutore.") : `${s.esecutore ? `Esecutore ${s.esecutore}` : "Esecutore: chi è libero"}${s.scadenza ? `, entro il ${s.scadenza}` : ""}${s.scaduta ? " (scaduta)" : ""}.`), s.conforme && !anomaliaChiusa && /*#__PURE__*/React.createElement("div", {
    className: "ga-chiusura ga-chiusura--ok",
    role: "status"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-chiusura__t"
  }, "\u2713 SMO chiusa conforme dal CQU: puoi chiudere l'anomalia"), /*#__PURE__*/React.createElement("div", {
    className: "ga-chiusura__d"
  }, "L'azione effettuata \xE8 gi\xE0 registrata negli esiti. Scegli \xABChiudi l'anomalia\xBB in \xABPoi passa a\xBB e salva."))));
};
const PercorsoAnomalia = ({
  passi
}) => {
  if (!Array.isArray(passi) || !passi.length) return null;
  const quando = iso => iso ? new Date(iso).toLocaleString("it-IT", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit"
  }) : "";
  return /*#__PURE__*/React.createElement("ol", {
    className: "ga-percorso",
    "aria-label": "Percorso dell'anomalia"
  }, passi.map((p, i) => /*#__PURE__*/React.createElement("li", {
    key: p.chiave,
    className: `ga-percorso__passo is-${p.stato}`
  }, /*#__PURE__*/React.createElement("span", {
    className: "ga-percorso__dot"
  }, p.stato === "fatto" ? Ico.check : i + 1), /*#__PURE__*/React.createElement("span", {
    className: "ga-percorso__label"
  }, p.label), p.dettaglio ? /*#__PURE__*/React.createElement("span", {
    className: "ga-percorso__det"
  }, p.dettaglio) : null, /*#__PURE__*/React.createElement("span", {
    className: "ga-percorso__data"
  }, p.data ? quando(p.data) : p.stato === "attuale" ? "in corso" : ""))));
};

// â"€â"€â"€ Pannello timeline azioni OP (#2) â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€â"€
// Consuma /api/anomalie/timeline (aggregata per OP). Lazy: carica al cambio OP.
// ─── Tempi ed esiti dell'anomalia: risposta del cliente, azione effettuata ───
// Tempi in giorni lavorativi (anomalie/tempi_service.py); gli allegati degli esiti
// finiscono nella cartella dell'anomalia, insieme agli altri.
const MESSAGGI_RAPIDI = Array.isArray(CONFIG_LISTS.messaggi_rapidi) ? CONFIG_LISTS.messaggi_rapidi : [];
const AZIONI_EFFETTUATE = Array.isArray(CONFIG_LISTS.azioni_effettuate) && CONFIG_LISTS.azioni_effettuate.length ? CONFIG_LISTS.azioni_effettuate : ["Rilavorato", "Riparato", "Scartato", "Reso al fornitore", "Accettato in deroga"];
const ESITI_ACCEPT = ".jpg,.jpeg,.png,.gif,.bmp,.webp,.pdf,.doc,.docx,.xls,.xlsx,.xlsm,.csv,.msg,.eml,.txt";
const chiedeRiverifica = azione => /rilavor|ripar/i.test(String(azione || ""));
const FileEsito = ({
  files,
  setFiles,
  disabled
}) => {
  const ref = useRef(null);
  const [over, setOver] = useState(false);
  const aggiungi = lista => setFiles(prev => {
    const next = [...prev];
    lista.forEach(f => {
      if (!next.some(x => x.name === f.name && x.size === f.size)) next.push(f);
    });
    return next;
  });
  return /*#__PURE__*/React.createElement("div", {
    className: `ga-att ga-att--esito${over ? " is-over" : ""}`,
    tabIndex: disabled ? -1 : 0,
    onDragOver: e => {
      if (disabled) return;
      e.preventDefault();
      setOver(true);
    },
    onDragLeave: () => setOver(false),
    onDrop: e => {
      e.preventDefault();
      setOver(false);
      if (!disabled) aggiungi(Array.from(e.dataTransfer.files || []));
    },
    onPaste: e => {
      const fs = fileDaAppunti(e);
      if (fs.length && !disabled) {
        e.preventDefault();
        aggiungi(fs);
      }
    }
  }, /*#__PURE__*/React.createElement("input", {
    ref: ref,
    type: "file",
    multiple: true,
    hidden: true,
    accept: ESITI_ACCEPT,
    onChange: e => {
      const f = Array.from(e.target.files || []);
      e.target.value = "";
      aggiungi(f);
    }
  }), /*#__PURE__*/React.createElement("div", {
    className: "ga-att__head"
  }, /*#__PURE__*/React.createElement("span", {
    className: "ga-card__sub"
  }, Ico.clip, " Allegati ", files.length ? `(${files.length})` : ""), /*#__PURE__*/React.createElement("span", {
    className: "ga-hint"
  }, "Mail (.msg, .eml), foto, PDF: trascina, ", /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-link",
    disabled: disabled,
    onClick: () => ref.current && ref.current.click()
  }, "sfoglia"), " o clicca e premi Ctrl+V")), files.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "ga-esito__files"
  }, files.map((f, i) => /*#__PURE__*/React.createElement("span", {
    key: f.name + i,
    className: "ga-esito__file"
  }, f.name, " ", /*#__PURE__*/React.createElement("span", {
    className: "ga-hint"
  }, formatBytes(f.size)), /*#__PURE__*/React.createElement("button", {
    type: "button",
    "aria-label": `Togli ${f.name}`,
    onClick: () => setFiles(prev => prev.filter((_, j) => j !== i))
  }, "\xD7")))));
};

// Titolo di una sezione del dettaglio: un clic la chiude o la riapre.
const TitoloSezione = ({
  chiusa,
  onToggle,
  children
}) => /*#__PURE__*/React.createElement("button", {
  type: "button",
  className: "ga-card__title ga-sez-tg",
  "aria-expanded": !chiusa,
  onClick: onToggle,
  title: chiusa ? "Apri la sezione" : "Chiudi la sezione"
}, /*#__PURE__*/React.createElement("span", {
  className: `ga-sez-tg__ico${chiusa ? "" : " is-aperta"}`,
  "aria-hidden": "true"
}, "\u203A"), children);
const EsitiAnomalia = ({
  localId,
  avanzamento,
  chiusa,
  segnalare,
  versione,
  onSaved,
  onInfo,
  flash,
  sezChiusa,
  onToggleSez
}) => {
  const [data, setData] = useState(null);
  const [saving, setSaving] = useState(false);
  const [azioneAperta, setAzioneAperta] = useState(false);
  const [azione, setAzione] = useState("");
  const [notaAzione, setNotaAzione] = useState("");
  const [filesAzione, setFilesAzione] = useState([]);
  const [riverificato, setRiverificato] = useState(false);
  const [chiudi, setChiudi] = useState(true);
  const carica = () => {
    if (!localId || !API.esiti) {
      setData(null);
      if (onInfo) onInfo(null);
      return;
    }
    fetch(`${API.esiti}?local_id=${encodeURIComponent(localId)}`, {
      credentials: "same-origin"
    }).then(r => r.ok ? r.json() : null).then(d => {
      setData(d && d.success ? d : null);
      if (onInfo) onInfo(d && d.success ? d : null);
    }).catch(() => setData(null));
  };
  useEffect(() => {
    setAzione("");
    setNotaAzione("");
    setFilesAzione([]);
    setRiverificato(false);
    setChiudi(true);
    setAzioneAperta(false);
    carica();
  }, [localId, avanzamento, chiusa, segnalare, versione]);
  if (!data) return null;
  const urlFile = fileId => `${API.allegati_file}?local_id=${encodeURIComponent(localId)}&file_id=${encodeURIComponent(fileId)}`;
  const soglia = k => (data.soglie || {})[k];
  const oltre = t => t.in_corso && soglia(t.chiave) && t.giorni > soglia(t.chiave);
  const puoi = data.can_registrare && !data.chiusa;
  const mostraAzione = puoi && (data.recupero || azioneAperta);
  const serveRiverifica = chiudi && chiedeRiverifica(azione) && !riverificato;
  const invia = async tipo => {
    const form = new FormData();
    form.append("local_id", String(localId));
    form.append("tipo", tipo);
    form.append("azione", azione);
    form.append("testo", notaAzione);
    form.append("riverificato", riverificato ? "1" : "");
    form.append("chiudi", chiudi ? "1" : "");
    filesAzione.forEach(f => form.append("files", f));
    setSaving(true);
    try {
      const r = await fetch(API.esito, {
        method: "POST",
        headers: {
          "X-CSRFToken": getCsrfToken()
        },
        body: form,
        credentials: "same-origin"
      });
      const d = await readJsonOrThrow(r, "Registrazione esito");
      if (!r.ok || !d.success) throw new Error(d.error || `HTTP ${r.status}`);
      const avvisi = (d.errors || []).length ? ` · file non salvati: ${d.errors.join("; ")}` : "";
      flash({
        ok: !avvisi,
        text: (d.chiusa ? "Azione effettuata registrata · anomalia chiusa" : "Azione effettuata registrata") + avvisi
      }, avvisi ? 8000 : 4500);
      if (onSaved) onSaved({
        chiusa: !!d.chiusa
      });
      carica();
      setAzione("");
      setNotaAzione("");
      setFilesAzione([]);
      setRiverificato(false);
      setAzioneAperta(false);
    } catch (e) {
      flash({
        ok: false,
        text: "Errore: " + e.message
      }, 7000);
    }
    setSaving(false);
  };
  return /*#__PURE__*/React.createElement("div", {
    "data-sez": "esiti",
    className: `ga-card ga-card--esiti${sezChiusa ? " is-chiusa" : ""}`
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-card__head"
  }, /*#__PURE__*/React.createElement(TitoloSezione, {
    chiusa: sezChiusa,
    onToggle: onToggleSez
  }, "Tempi ed esiti"), /*#__PURE__*/React.createElement("span", {
    className: "ga-hint"
  }, data.unita || "ore lavorate, giorni lavorativi")), data.tempi && data.tempi.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "ga-tempi"
  }, data.tempi.map(t => /*#__PURE__*/React.createElement("span", {
    key: t.chiave,
    className: `ga-tempo${t.in_corso ? " is-corso" : ""}${oltre(t) ? " is-oltre" : ""}`,
    title: oltre(t) ? `Oltre l'obiettivo di ${soglia(t.chiave)} giorni lavorativi` : ""
  }, /*#__PURE__*/React.createElement("span", {
    className: "ga-tempo__l"
  }, t.label), /*#__PURE__*/React.createElement("b", null, t.testo), t.in_corso ? /*#__PURE__*/React.createElement("span", {
    className: "ga-tempo__c"
  }, "in corso") : null))), data.esiti && data.esiti.length > 0 && /*#__PURE__*/React.createElement("ol", {
    className: "ga-esiti"
  }, data.esiti.map(e => /*#__PURE__*/React.createElement("li", {
    key: e.id,
    className: "ga-esito"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-esito__head"
  }, /*#__PURE__*/React.createElement("b", null, e.tipo === "AZIONE" ? `Azione effettuata: ${e.azione}` : e.tipo === "RISP_TERZISTA" ? "Risposta del terzista" : "Risposta del cliente"), e.riverificato && /*#__PURE__*/React.createElement("span", {
    className: "ga-pill ga-pill--chiuso"
  }, "Riverificato conforme"), e.chiusa && /*#__PURE__*/React.createElement("span", {
    className: "ga-pill ga-pill--muted"
  }, "Ha chiuso l'anomalia"), /*#__PURE__*/React.createElement("span", {
    className: "ga-hint ga-esito__chi"
  }, e.utente, " \xB7 ", e.data ? new Date(e.data).toLocaleString("it-IT", {
    day: "2-digit",
    month: "2-digit",
    year: "2-digit",
    hour: "2-digit",
    minute: "2-digit"
  }) : "")), e.testo && /*#__PURE__*/React.createElement("div", {
    className: "ga-esito__testo"
  }, e.testo), e.allegati.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "ga-esito__files"
  }, e.allegati.map(f => /*#__PURE__*/React.createElement("a", {
    key: f.file_id,
    className: "ga-esito__file",
    href: urlFile(f.file_id),
    target: "_blank",
    rel: "noopener"
  }, Ico.clip, " ", f.name)))))), puoi && !mostraAzione && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-link ga-esito-apri",
    onClick: () => setAzioneAperta(true)
  }, "+ Registra un'azione effettuata"), mostraAzione && /*#__PURE__*/React.createElement("div", {
    className: "ga-esito-form"
  }, data.serve_azione && /*#__PURE__*/React.createElement("div", {
    className: "ga-note ga-note--info"
  }, "Decisione \xABAzione di recupero\xBB: l'anomalia si chiude registrando qui l'azione effettuata."), /*#__PURE__*/React.createElement("div", {
    className: "ga-grid2"
  }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement(FieldLabel, {
    required: true
  }, "Azione effettuata"), /*#__PURE__*/React.createElement("select", {
    className: "ga-input",
    value: azione,
    onChange: e => setAzione(e.target.value),
    disabled: saving
  }, /*#__PURE__*/React.createElement("option", {
    value: ""
  }, "Scegli\u2026"), AZIONI_EFFETTUATE.map(a => /*#__PURE__*/React.createElement("option", {
    key: a
  }, a)))), /*#__PURE__*/React.createElement("div", {
    className: "ga-esito-form__flags"
  }, /*#__PURE__*/React.createElement(FlagToggle, {
    label: "Pezzo riverificato conforme",
    checked: riverificato,
    disabled: saving,
    onChange: () => setRiverificato(!riverificato)
  }), /*#__PURE__*/React.createElement(FlagToggle, {
    label: "Chiudi l'anomalia",
    checked: chiudi,
    disabled: saving,
    onChange: () => setChiudi(!chiudi)
  }))), /*#__PURE__*/React.createElement("textarea", {
    className: "ga-input",
    rows: 2,
    value: notaAzione,
    onChange: e => setNotaAzione(e.target.value),
    disabled: saving,
    placeholder: "Note: cosa \xE8 stato fatto, da chi, riferimenti\u2026"
  }), /*#__PURE__*/React.createElement(FileEsito, {
    files: filesAzione,
    setFiles: setFilesAzione,
    disabled: saving
  }), serveRiverifica && /*#__PURE__*/React.createElement("div", {
    className: "ga-note ga-note--warn"
  }, "Dopo una rilavorazione o riparazione, per chiudere spunta \xABPezzo riverificato conforme\xBB."), /*#__PURE__*/React.createElement("div", {
    className: "ga-esito-form__acts"
  }, !data.recupero && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--ghost",
    disabled: saving,
    onClick: () => setAzioneAperta(false)
  }, "Annulla"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--outline",
    disabled: saving || !azione || serveRiverifica,
    onClick: () => invia("AZIONE")
  }, saving ? "Salvataggio…" : chiudi ? "Registra e chiudi" : "Registra azione"))));
};

// ── Registro attività (supervisore): ogni azione registrata, in frasi ──
const AZIONI_REGISTRO = [["", "Tutte"], ["inserimento", "Inserimento"], ["clona", "Clona"], ["modifica", "Modifica / decisione"], ["chiusura", "Chiusura / riapertura"], ["segnalazioni", "Segnalazioni e risposte"], ["informazioni", "Richieste di informazioni"], ["spostamenti", "«Taglia»"], ["azioni", "Azioni effettuate"], ["incaricati", "Cambi di incaricato"], ["allegati", "Allegati"], ["eliminazioni", "Eliminazioni"], ["passi", "Passi aggiunti a mano"]];
const STRISCIA_REGISTRO = {
  crea: "info",
  aggiorna: "acc",
  qualita: "qa",
  chiudi: "ok",
  riapri: "warn",
  corretta: "acc",
  segnalato: "info",
  richiesta_info: "warn",
  risposta_info: "ok",
  spostata: "warn",
  aggiorna_avanzamento: "acc",
  approva: "acc",
  incaricato: "qa",
  allegato: "info",
  allegato_tolto: "warn",
  allegato_ripristinato: "info",
  elimina: "warn",
  passo: "acc"
};
const postStoria = async (url, body) => {
  const r = await fetch(url, {
    method: "POST",
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCsrfToken()
    },
    body: JSON.stringify(body)
  });
  const d = await readJsonOrThrow(r, "Storia");
  if (!r.ok || !d.success) throw new Error(d.error || `HTTP ${r.status}`);
  return d;
};
const giornoLabel = iso => {
  const d = new Date(iso);
  const oggi = new Date();
  const ieri = new Date(Date.now() - 864e5);
  const stesso = (a, b) => a.toDateString() === b.toDateString();
  const testo = d.toLocaleDateString("it-IT", {
    weekday: "long",
    day: "numeric",
    month: "long"
  });
  return stesso(d, oggi) ? `Oggi · ${testo}` : stesso(d, ieri) ? `Ieri · ${testo}` : testo;
};
const RegistroAttivita = ({
  filtroIniziale,
  onApri,
  onChiudi,
  onCambiaIncaricato
}) => {
  const [f, setF] = useState({
    op: "",
    codice: "",
    persona: "",
    azione: "",
    fonte: "",
    giorni: "7",
    ...(filtroIniziale || {})
  });
  const [per, setPer] = useState(filtroIniziale && filtroIniziale.codice ? "anomalia" : "giorno");
  const [dati, setDati] = useState(null);
  const [errore, setErrore] = useState("");
  const [ricarica, setRicarica] = useState(0);
  const [notaSu, setNotaSu] = useState(null); // { id, testo, busy, err }
  const salvaNota = async () => {
    if (!notaSu || !notaSu.testo.trim() || notaSu.busy) return;
    setNotaSu({
      ...notaSu,
      busy: true,
      err: ""
    });
    try {
      await postStoria(`${API.registro}/${notaSu.id}/nota`, {
        testo: notaSu.testo.trim()
      });
      setNotaSu(null);
      setRicarica(n => n + 1);
    } catch (e) {
      setNotaSu(m => m ? {
        ...m,
        busy: false,
        err: e.message
      } : m);
    }
  };
  useEffect(() => {
    const qs = new URLSearchParams(Object.entries(f).filter(([, v]) => v));
    setErrore("");
    fetch(`${API.registro}?${qs.toString()}`, {
      credentials: "same-origin"
    }).then(r => readJsonOrThrow(r, "Registro attività")).then(d => {
      if (!d.success) throw new Error(d.error || "errore");
      setDati(d);
    }).catch(e => setErrore(e.message));
  }, [f.op, f.codice, f.persona, f.azione, f.fonte, f.giorni, ricarica]);
  const eventi = dati && dati.eventi || [];
  const gruppi = [];
  eventi.forEach(e => {
    const k = per === "anomalia" ? e.codice || `OP ${e.op_id}` : e.giorno;
    let g = gruppi.find(x => x.k === k);
    if (!g) {
      g = {
        k,
        titolo: per === "anomalia" ? `${e.codice || "OP"} · OP ${e.op_id}${e.seriale ? ` · S/N ${e.seriale}` : ""}` : giornoLabel(e.quando),
        ev: []
      };
      gruppi.push(g);
    }
    g.ev.push(e);
  });
  const campo = (k, v) => setF(p => ({
    ...p,
    [k]: v
  }));
  return /*#__PURE__*/React.createElement("div", {
    className: "ga-reg"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-reg__filtri"
  }, /*#__PURE__*/React.createElement("label", null, "OP", /*#__PURE__*/React.createElement("select", {
    className: "ga-input",
    value: f.op,
    onChange: e => campo("op", e.target.value)
  }, /*#__PURE__*/React.createElement("option", {
    value: ""
  }, "Tutti"), (dati && dati.op || []).concat(f.op && !(dati && dati.op || []).includes(f.op) ? [f.op] : []).map(o => /*#__PURE__*/React.createElement("option", {
    key: o
  }, o)))), /*#__PURE__*/React.createElement("label", null, "Codice", /*#__PURE__*/React.createElement("input", {
    className: "ga-input",
    value: f.codice,
    placeholder: "AN-\u2026",
    onChange: e => campo("codice", e.target.value)
  })), /*#__PURE__*/React.createElement("label", null, "Persona", /*#__PURE__*/React.createElement("select", {
    className: "ga-input",
    value: f.persona,
    onChange: e => campo("persona", e.target.value)
  }, /*#__PURE__*/React.createElement("option", {
    value: ""
  }, "Tutte"), (dati && dati.persone || []).map(o => /*#__PURE__*/React.createElement("option", {
    key: o
  }, o)))), /*#__PURE__*/React.createElement("label", null, "Azione", /*#__PURE__*/React.createElement("select", {
    className: "ga-input",
    value: f.azione,
    onChange: e => campo("azione", e.target.value)
  }, AZIONI_REGISTRO.map(([v, l]) => /*#__PURE__*/React.createElement("option", {
    key: v,
    value: v
  }, l)))), /*#__PURE__*/React.createElement("label", null, "Da dove", /*#__PURE__*/React.createElement("select", {
    className: "ga-input",
    value: f.fonte,
    onChange: e => campo("fonte", e.target.value)
  }, /*#__PURE__*/React.createElement("option", {
    value: ""
  }, "Tutto"), /*#__PURE__*/React.createElement("option", {
    value: "portal"
  }, "Portale"), /*#__PURE__*/React.createElement("option", {
    value: "mail_action"
  }, "Link della mail"), /*#__PURE__*/React.createElement("option", {
    value: "system"
  }, "Sistema"))), /*#__PURE__*/React.createElement("label", null, "Periodo", /*#__PURE__*/React.createElement("select", {
    className: "ga-input",
    value: f.giorni,
    onChange: e => campo("giorni", e.target.value)
  }, /*#__PURE__*/React.createElement("option", {
    value: "7"
  }, "Ultimi 7 giorni"), /*#__PURE__*/React.createElement("option", {
    value: "30"
  }, "Ultimo mese"), /*#__PURE__*/React.createElement("option", {
    value: "90"
  }, "Ultimi 3 mesi"), /*#__PURE__*/React.createElement("option", {
    value: "365"
  }, "Ultimo anno"))), /*#__PURE__*/React.createElement("div", {
    className: "ga-seg-ctl",
    role: "group",
    "aria-label": "Raggruppa il registro"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: per === "giorno" ? "is-on" : "",
    onClick: () => setPer("giorno")
  }, "Per giorno"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: per === "anomalia" ? "is-on" : "",
    onClick: () => setPer("anomalia")
  }, "Per anomalia"))), (() => {
    const primo = eventi.find(e => e.anomalia_id);
    if (!f.codice || !primo) return null;
    return /*#__PURE__*/React.createElement("div", {
      className: "ga-reg__azioni"
    }, /*#__PURE__*/React.createElement("b", null, primo.codice), /*#__PURE__*/React.createElement("span", {
      className: "ga-hint"
    }, "I passi fatti si scrivono nella Conversazione dell'anomalia, con \xABPasso fatto\xBB."), /*#__PURE__*/React.createElement("div", {
      className: "ga-reg__azioni-btn"
    }, onCambiaIncaricato && /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-btn ga-btn--outline ga-btn--xs",
      onClick: () => onCambiaIncaricato(primo)
    }, "Cambia incaricato")));
  })(), errore ? /*#__PURE__*/React.createElement("div", {
    className: "ga-note ga-note--warn"
  }, errore) : !dati ? /*#__PURE__*/React.createElement("div", {
    className: "ga-empty"
  }, "Caricamento\u2026") : !eventi.length ? /*#__PURE__*/React.createElement("div", {
    className: "ga-empty"
  }, "Nessuna attivit\xE0 con questi filtri.") : gruppi.map(g => /*#__PURE__*/React.createElement("section", {
    key: g.k,
    className: "ga-reg__grp"
  }, /*#__PURE__*/React.createElement("h3", {
    className: "ga-reg__giorno"
  }, g.titolo), g.ev.map(e => /*#__PURE__*/React.createElement("div", {
    key: e.id,
    className: `ga-reg__ev ga-reg__ev--${STRISCIA_REGISTRO[e.azione] || "muted"}`
  }, /*#__PURE__*/React.createElement("span", {
    className: "ga-reg__ora"
  }, per === "anomalia" ? `${new Date(e.quando).toLocaleDateString("it-IT", {
    day: "2-digit",
    month: "2-digit"
  })} ${e.ora}` : e.ora), /*#__PURE__*/React.createElement("div", {
    className: "ga-reg__c"
  }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("b", null, e.chi), " ", e.verbo, " ", e.codice && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-link ga-reg__cod",
    title: "Apri l'anomalia in Gestione anomalie",
    onClick: () => onApri(e)
  }, e.codice), e.op_id && /*#__PURE__*/React.createElement("span", {
    className: "ga-hint"
  }, " \xB7 OP ", e.op_id, e.seriale ? ` · S/N ${e.seriale}` : "")), e.modifiche.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "ga-reg__diff"
  }, e.modifiche.map(([c, prima, dopo], i) => /*#__PURE__*/React.createElement("span", {
    key: i
  }, c, ": ", prima ? /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("s", null, prima), " \u2192 ") : null, dopo || /*#__PURE__*/React.createElement("em", null, "vuoto")))), e.note && !e.modifiche.length && /*#__PURE__*/React.createElement("div", {
    className: "ga-reg__nota"
  }, e.note), (e.note_margine || []).map(n => /*#__PURE__*/React.createElement("div", {
    key: n.id,
    className: "ga-reg__margine"
  }, /*#__PURE__*/React.createElement("b", null, n.chi), " ", /*#__PURE__*/React.createElement("span", {
    className: "ga-hint"
  }, n.il), /*#__PURE__*/React.createElement("div", null, n.testo))), notaSu && notaSu.id === e.id ? /*#__PURE__*/React.createElement("div", {
    className: "ga-reg__notaform"
  }, /*#__PURE__*/React.createElement("textarea", {
    className: "ga-input",
    rows: 2,
    autoFocus: true,
    value: notaSu.testo,
    placeholder: "Nota o correzione: l'evento resta com'\xE8",
    onChange: ev => setNotaSu({
      ...notaSu,
      testo: ev.target.value
    })
  }), /*#__PURE__*/React.createElement("div", {
    className: "ga-reg__azioni-btn"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--ghost-dark ga-btn--xs",
    onClick: () => setNotaSu(null)
  }, "Annulla"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--accent ga-btn--xs",
    disabled: notaSu.busy || !notaSu.testo.trim(),
    onClick: salvaNota
  }, "Salva nota")), notaSu.err && /*#__PURE__*/React.createElement("div", {
    className: "ga-note ga-note--warn"
  }, notaSu.err)) : null, /*#__PURE__*/React.createElement("div", {
    className: "ga-hint"
  }, e.fonte, (!notaSu || notaSu.id !== e.id) && /*#__PURE__*/React.createElement(React.Fragment, null, " \xB7 ", /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-link",
    onClick: () => setNotaSu({
      id: e.id,
      testo: "",
      busy: false,
      err: ""
    })
  }, "Aggiungi nota")))))))));
};
const TimelineOp = ({
  opId,
  opItemId
}) => {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(false);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    if (!opId && !opItemId) {
      setItems([]);
      return;
    }
    if (!API.timeline) return;
    setLoading(true);
    const qs = new URLSearchParams();
    if (opId) qs.set("op_id", opId);
    if (opItemId) qs.set("op_item_id", opItemId);
    fetch(`${API.timeline}?${qs.toString()}`, {
      credentials: "same-origin"
    }).then(r => r.json()).then(d => {
      setItems(Array.isArray(d.items) ? d.items : []);
      setLoading(false);
    }).catch(() => {
      setItems([]);
      setLoading(false);
    });
  }, [open, opId, opItemId]);
  const sourceColor = s => s === "mail_action" ? "#6366f1" : s === "system" ? "#64748b" : "#0ea5e9";
  return /*#__PURE__*/React.createElement("div", {
    style: {
      marginTop: 20,
      border: "1px solid var(--border)",
      borderRadius: 10,
      overflow: "hidden"
    }
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    onClick: () => setOpen(v => !v),
    style: {
      display: "flex",
      alignItems: "center",
      gap: 8,
      width: "100%",
      padding: "10px 14px",
      background: "var(--bg)",
      border: "none",
      cursor: "pointer",
      color: "var(--text-mid)"
    }
  }, /*#__PURE__*/React.createElement("svg", {
    width: "14",
    height: "14",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2.5",
    viewBox: "0 0 24 24",
    style: {
      transform: open ? "none" : "rotate(-90deg)",
      transition: "transform .15s"
    }
  }, /*#__PURE__*/React.createElement("path", {
    d: "M6 9l6 6 6-6"
  })), /*#__PURE__*/React.createElement("span", {
    className: "text-sm font-semibold",
    style: {
      fontWeight: 600
    }
  }, "Cronologia azioni", items.length ? ` (${items.length})` : "")), open && /*#__PURE__*/React.createElement("div", {
    style: {
      padding: "8px 14px 12px",
      maxHeight: 320,
      overflowY: "auto"
    }
  }, loading ? /*#__PURE__*/React.createElement("div", {
    className: "text-sm",
    style: {
      padding: 12,
      textAlign: "center",
      color: "#94a3b8"
    }
  }, "Caricamento\u2026") : items.length === 0 ? /*#__PURE__*/React.createElement("div", {
    className: "text-sm",
    style: {
      padding: 12,
      textAlign: "center",
      color: "#94a3b8"
    }
  }, "Nessuna azione registrata per questo OP.") : items.map(it => /*#__PURE__*/React.createElement("div", {
    key: it.id,
    style: {
      display: "flex",
      gap: 10,
      padding: "8px 0",
      borderBottom: "1px solid var(--border)"
    }
  }, /*#__PURE__*/React.createElement("div", {
    style: {
      width: 8,
      height: 8,
      borderRadius: "50%",
      marginTop: 6,
      flexShrink: 0,
      background: sourceColor(it.source)
    }
  }), /*#__PURE__*/React.createElement("div", {
    style: {
      flex: 1,
      minWidth: 0
    }
  }, /*#__PURE__*/React.createElement("div", {
    style: {
      display: "flex",
      alignItems: "baseline",
      gap: 8,
      flexWrap: "wrap"
    }
  }, /*#__PURE__*/React.createElement("span", {
    className: "text-sm font-semibold",
    style: {
      fontWeight: 600,
      color: "var(--text)"
    }
  }, it.action_label), it.previous_status && it.new_status && it.previous_status !== it.new_status && /*#__PURE__*/React.createElement("span", {
    className: "text-2xs",
    style: {
      color: "var(--text-mid)"
    }
  }, it.previous_status, " \u2192 ", it.new_status), /*#__PURE__*/React.createElement("span", {
    className: "text-2xs",
    style: {
      marginLeft: "auto",
      color: "#94a3b8"
    }
  }, it.created_at)), /*#__PURE__*/React.createElement("div", {
    className: "text-2xs",
    style: {
      color: "#94a3b8",
      marginTop: 2
    }
  }, it.user, it.source_label ? ` · ${it.source_label}` : "", it.anomalia_id ? ` · ${codiceAnomalia(it.anomalia_id)}` : ""), it.note && /*#__PURE__*/React.createElement("div", {
    className: "text-2xs",
    style: {
      color: "var(--text-mid)",
      marginTop: 2
    }
  }, it.note))))));
};

// --- Scheda qualita' della singola anomalia (classificazione, proposta AI) ---
// Consuma /api/anomalie/qualita (GET crea la scheda al primo accesso) e
// /api/anomalie/qualita/copilota (proposta AI, non salva nulla).
const GRAVITA_COLORS = {
  MINORE: {
    bg: "var(--success-bg)",
    fg: "var(--success)"
  },
  MAGGIORE: {
    bg: "var(--warning-bg)",
    fg: "var(--warning)"
  },
  CRITICA: {
    bg: "var(--danger-bg)",
    fg: "var(--danger)"
  }
};
const qInputStyle = enabled => ({
  width: "100%",
  padding: "8px 12px",
  border: "1px solid var(--border)",
  borderRadius: 8,
  color: "var(--text)",
  background: enabled ? "var(--surface)" : "var(--bg)",
  outline: "none",
  cursor: enabled ? "auto" : "not-allowed",
  opacity: enabled ? 1 : 0.8
});
const SCHEDA_FIELDS = ["origine", "tipo_difetto", "gravita", "reparto", "quantita_nc", "quantita_scartata", "disposizione"];
const SchedaQualita = ({
  localId,
  canEdit,
  reloadKey,
  isMobile
}) => {
  const [scheda, setScheda] = useState(null);
  const [scelte, setScelte] = useState(null);
  const [draft, setDraft] = useState({});
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState(null);
  const [ai, setAi] = useState(null);
  const [aiLoading, setAiLoading] = useState(false);
  const [serverCanEdit, setServerCanEdit] = useState(false);
  const toDraft = s => {
    const d = {};
    SCHEDA_FIELDS.forEach(k => {
      d[k] = s && s[k] != null ? String(s[k]) : "";
    });
    return d;
  };
  useEffect(() => {
    setAi(null);
    setMsg(null);
    if (!localId || !API.qualita) {
      setScheda(null);
      return;
    }
    let alive = true;
    setLoading(true);
    fetch(`${API.qualita}?local_id=${encodeURIComponent(localId)}`, {
      credentials: "same-origin"
    }).then(r => readJsonOrThrow(r, "Scheda qualità")).then(d => {
      if (!alive) return;
      if (!d.success) throw new Error(d.error || "Scheda non disponibile");
      setScheda(d.scheda);
      setScelte(d.scelte);
      setDraft(toDraft(d.scheda));
      setServerCanEdit(!!d.can_edit);
    }).catch(e => {
      if (alive) {
        setScheda(null);
        setMsg({
          ok: false,
          text: e.message
        });
      }
    }).finally(() => {
      if (alive) setLoading(false);
    });
    return () => {
      alive = false;
    };
  }, [localId, reloadKey]);

  // Tipi difetto raggruppati per famiglia (optgroup). Hook PRIMA di ogni return.
  const famiglie = useMemo(() => {
    const out = [];
    (scelte && scelte.tipi_difetto || []).forEach(t => {
      const fam = t.famiglia || "Altro";
      let g = out.find(x => x.fam === fam);
      if (!g) {
        g = {
          fam,
          items: []
        };
        out.push(g);
      }
      g.items.push(t);
    });
    return out;
  }, [scelte]);
  if (!localId) {
    return /*#__PURE__*/React.createElement("div", {
      className: "text-sm",
      style: {
        marginTop: 20,
        padding: "12px 14px",
        border: "1px dashed var(--border)",
        borderRadius: 10,
        color: "var(--text-light)"
      }
    }, "Scheda qualit\xE0: disponibile dopo il primo salvataggio della segnalazione.");
  }
  const editable = canEdit && serverCanEdit && !!scheda;
  const dirty = scheda && SCHEDA_FIELDS.some(k => (draft[k] || "") !== (scheda[k] != null ? String(scheda[k]) : ""));
  const set = k => e => setDraft(prev => ({
    ...prev,
    [k]: e.target.value
  }));
  const flash = m => {
    setMsg(m);
    setTimeout(() => setMsg(null), 4000);
  };
  const save = async () => {
    setSaving(true);
    try {
      const body = {
        local_id: localId
      };
      SCHEDA_FIELDS.forEach(k => {
        body[k] = draft[k] === "" ? null : draft[k];
      });
      const r = await fetch(API.qualita, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken()
        },
        body: JSON.stringify(body)
      });
      const d = await readJsonOrThrow(r, "Salvataggio scheda qualità");
      if (!d.success) throw new Error(d.error || "Salvataggio non riuscito");
      setScheda(d.scheda);
      setDraft(toDraft(d.scheda));
      flash({
        ok: true,
        text: "Scheda salvata"
      });
    } catch (e) {
      flash({
        ok: false,
        text: e.message
      });
    }
    setSaving(false);
  };
  const askAi = async () => {
    setAiLoading(true);
    setAi(null);
    try {
      const r = await fetch(API.qualita_copilota, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken()
        },
        body: JSON.stringify({
          local_id: localId
        })
      });
      const d = await readJsonOrThrow(r, "Proposta AI");
      if (!r.ok || !d.success) throw new Error(d.error || "Proposta non disponibile");
      setAi(d.proposta);
    } catch (e) {
      flash({
        ok: false,
        text: e.message
      });
    }
    setAiLoading(false);
  };
  const applyAi = () => {
    if (!ai) return;
    setDraft(prev => ({
      ...prev,
      tipo_difetto: ai.tipo_difetto != null ? String(ai.tipo_difetto) : prev.tipo_difetto,
      gravita: ai.gravita || prev.gravita
    }));
  };
  const label = (list, value) => {
    const hit = (list || []).find(o => String(o.value) === String(value));
    return hit ? hit.label : "";
  };
  const grav = GRAVITA_COLORS[draft.gravita] || null;
  return /*#__PURE__*/React.createElement("div", {
    style: {
      marginTop: 20,
      border: "1px solid var(--border)",
      borderRadius: 12,
      background: "var(--surface)",
      overflow: "hidden"
    }
  }, /*#__PURE__*/React.createElement("div", {
    style: {
      display: "flex",
      alignItems: "center",
      gap: 10,
      flexWrap: "wrap",
      padding: "12px 16px",
      background: "var(--bg)",
      borderBottom: "1px solid var(--border)"
    }
  }, /*#__PURE__*/React.createElement("span", {
    className: "text-sm font-semibold",
    style: {
      fontWeight: 700,
      color: "var(--text)"
    }
  }, "Scheda qualit\xE0"), grav && /*#__PURE__*/React.createElement("span", {
    className: "text-2xs font-semibold",
    style: {
      padding: "2px 8px",
      borderRadius: 99,
      background: grav.bg,
      color: grav.fg,
      fontWeight: 700,
      textTransform: "uppercase"
    }
  }, label(scelte && scelte.gravita, draft.gravita))), /*#__PURE__*/React.createElement("div", {
    style: {
      padding: "14px 16px"
    }
  }, loading ? /*#__PURE__*/React.createElement("div", {
    className: "text-sm",
    style: {
      color: "var(--text-light)"
    }
  }, "Caricamento scheda\u2026") : !scheda ? /*#__PURE__*/React.createElement("div", {
    className: "text-sm",
    style: {
      color: "var(--danger)"
    }
  }, msg && msg.text || "Scheda non disponibile.") : /*#__PURE__*/React.createElement(React.Fragment, null, scheda.part_number && /*#__PURE__*/React.createElement("div", {
    className: "text-xs",
    style: {
      color: "var(--text-light)",
      marginBottom: 10
    }
  }, "P/N registrato: ", /*#__PURE__*/React.createElement("span", {
    style: {
      fontFamily: "ui-monospace,monospace",
      color: "var(--text-mid)"
    }
  }, scheda.part_number)), /*#__PURE__*/React.createElement("div", {
    style: {
      display: "grid",
      gridTemplateColumns: isMobile ? "1fr" : "repeat(3, minmax(0,1fr))",
      gap: 12
    }
  }, /*#__PURE__*/React.createElement("div", {
    style: {
      gridColumn: isMobile ? "auto" : "span 2"
    }
  }, /*#__PURE__*/React.createElement(FieldLabel, null, "Tipo difetto"), /*#__PURE__*/React.createElement("select", {
    value: draft.tipo_difetto || "",
    onChange: set("tipo_difetto"),
    disabled: !editable,
    style: qInputStyle(editable)
  }, /*#__PURE__*/React.createElement("option", {
    value: ""
  }, "\u2014 da classificare \u2014"), famiglie.map(g => /*#__PURE__*/React.createElement("optgroup", {
    key: g.fam,
    label: g.fam
  }, g.items.map(t => /*#__PURE__*/React.createElement("option", {
    key: t.value,
    value: String(t.value)
  }, t.label)))), draft.tipo_difetto && !(scelte && scelte.tipi_difetto || []).some(t => String(t.value) === draft.tipo_difetto) && /*#__PURE__*/React.createElement("option", {
    value: draft.tipo_difetto
  }, scheda.tipo_difetto_label || "Tipo disattivato"))), /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement(FieldLabel, null, "Gravit\xE0"), /*#__PURE__*/React.createElement("select", {
    value: draft.gravita || "",
    onChange: set("gravita"),
    disabled: !editable,
    style: qInputStyle(editable)
  }, /*#__PURE__*/React.createElement("option", {
    value: ""
  }, "\u2014 da valutare \u2014"), (scelte && scelte.gravita || []).map(o => /*#__PURE__*/React.createElement("option", {
    key: o.value,
    value: o.value
  }, o.label)))), /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement(FieldLabel, null, "Origine"), /*#__PURE__*/React.createElement("select", {
    value: draft.origine || "",
    onChange: set("origine"),
    disabled: !editable,
    style: qInputStyle(editable)
  }, /*#__PURE__*/React.createElement("option", {
    value: ""
  }, "\u2014"), (scelte && scelte.origini || []).map(o => /*#__PURE__*/React.createElement("option", {
    key: o.value,
    value: o.value
  }, o.label)))), /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement(FieldLabel, null, "Reparto"), /*#__PURE__*/React.createElement("select", {
    value: draft.reparto || "",
    onChange: set("reparto"),
    disabled: !editable,
    style: qInputStyle(editable)
  }, /*#__PURE__*/React.createElement("option", {
    value: ""
  }, "\u2014"), (scelte && scelte.reparti || []).map(o => /*#__PURE__*/React.createElement("option", {
    key: o.value,
    value: String(o.value)
  }, o.label)))), /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement(FieldLabel, null, "Decisione sul materiale"), /*#__PURE__*/React.createElement("select", {
    value: draft.disposizione || "",
    onChange: set("disposizione"),
    disabled: !editable,
    style: qInputStyle(editable)
  }, (scelte && scelte.disposizioni || []).map(o => /*#__PURE__*/React.createElement("option", {
    key: o.value,
    value: o.value
  }, o.label))), scheda.disposizione_auto && !dirty && /*#__PURE__*/React.createElement("div", {
    className: "text-2xs",
    style: {
      color: "var(--text-light)",
      marginTop: 4
    }
  }, "Dedotta da RDC/avanzamento: cambiala se serve.")), /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement(FieldLabel, null, "Q.t\xE0 non conforme"), /*#__PURE__*/React.createElement("input", {
    type: "number",
    min: "0",
    value: draft.quantita_nc || "",
    onChange: set("quantita_nc"),
    disabled: !editable,
    style: qInputStyle(editable)
  })), /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement(FieldLabel, null, "Q.t\xE0 scartata"), /*#__PURE__*/React.createElement("input", {
    type: "number",
    min: "0",
    value: draft.quantita_scartata || "",
    onChange: set("quantita_scartata"),
    disabled: !editable,
    style: qInputStyle(editable)
  }))), ai && /*#__PURE__*/React.createElement("div", {
    style: {
      marginTop: 14,
      padding: "12px 14px",
      borderRadius: 10,
      border: "1px solid var(--border)",
      background: "var(--bg)"
    }
  }, /*#__PURE__*/React.createElement("div", {
    style: {
      display: "flex",
      alignItems: "center",
      gap: 8,
      flexWrap: "wrap",
      marginBottom: 6
    }
  }, /*#__PURE__*/React.createElement("span", {
    className: "text-xs font-semibold",
    style: {
      fontWeight: 700,
      color: "var(--text)",
      textTransform: "uppercase",
      letterSpacing: "0.05em"
    }
  }, "Proposta ", ai.fonte === "simili" ? "dai casi simili" : "AI"), !ai.ai_disponibile && /*#__PURE__*/React.createElement("span", {
    className: "text-2xs",
    style: {
      color: "var(--text-light)"
    }
  }, "AI non raggiungibile"), /*#__PURE__*/React.createElement("span", {
    style: {
      marginLeft: "auto"
    }
  }), editable && (ai.tipo_difetto != null || ai.gravita) && /*#__PURE__*/React.createElement(IconBtn, {
    onClick: applyAi,
    title: "Copia tipo difetto e gravit\xE0 nel form (poi salva)"
  }, "Applica al form")), /*#__PURE__*/React.createElement("div", {
    className: "text-sm",
    style: {
      color: "var(--text-mid)",
      display: "grid",
      gap: 4
    }
  }, /*#__PURE__*/React.createElement("div", null, "Tipo difetto: ", /*#__PURE__*/React.createElement("strong", {
    style: {
      color: "var(--text)"
    }
  }, label(scelte && scelte.tipi_difetto, ai.tipo_difetto) || "—"), " · ", "Gravit\xE0: ", /*#__PURE__*/React.createElement("strong", {
    style: {
      color: "var(--text)"
    }
  }, label(scelte && scelte.gravita, ai.gravita) || "—")), ai.causa_probabile && /*#__PURE__*/React.createElement("div", null, "Causa probabile (da verificare): ", ai.causa_probabile), ai.motivazione && /*#__PURE__*/React.createElement("div", {
    style: {
      color: "var(--text-light)"
    }
  }, ai.motivazione)), Array.isArray(ai.simili) && ai.simili.length > 0 && /*#__PURE__*/React.createElement("div", {
    style: {
      marginTop: 8
    }
  }, /*#__PURE__*/React.createElement("div", {
    className: "text-2xs font-semibold",
    style: {
      color: "var(--text-light)",
      textTransform: "uppercase",
      letterSpacing: "0.05em",
      marginBottom: 4
    }
  }, "Casi simili"), ai.simili.map(c => /*#__PURE__*/React.createElement("div", {
    key: c.anomalia_id,
    className: "text-xs",
    style: {
      color: "var(--text-mid)",
      padding: "3px 0",
      borderTop: "1px solid var(--border)"
    }
  }, /*#__PURE__*/React.createElement("span", {
    style: {
      fontFamily: "ui-monospace,monospace",
      color: "var(--text)"
    }
  }, `#${c.anomalia_id}`), " · ", c.tipo_difetto_label, c.part_number ? ` · P/N ${c.part_number}` : "", " \u2014 ", c.descrizione)))), /*#__PURE__*/React.createElement("div", {
    style: {
      display: "flex",
      alignItems: "center",
      gap: 8,
      marginTop: 14,
      flexWrap: "wrap"
    }
  }, msg && /*#__PURE__*/React.createElement("span", {
    className: "text-sm font-semibold",
    style: {
      color: msg.ok ? "var(--success)" : "var(--danger)",
      fontWeight: 600
    }
  }, msg.text), !msg && aiLoading && /*#__PURE__*/React.createElement("span", {
    className: "text-sm",
    style: {
      color: "var(--text-light)"
    }
  }, "L'AI sta analizzando la segnalazione: pu\xF2 servire anche un minuto."), /*#__PURE__*/React.createElement("span", {
    style: {
      marginLeft: "auto"
    }
  }), editable && API.qualita_copilota && /*#__PURE__*/React.createElement(IconBtn, {
    onClick: askAi,
    disabled: aiLoading,
    title: "Proposta di tipo difetto, gravit\xE0 e causa probabile (non salva nulla)"
  }, aiLoading ? "Analisi…" : "Proponi con AI"), editable && /*#__PURE__*/React.createElement(IconBtn, {
    onClick: save,
    disabled: saving || !dirty,
    accent: true,
    title: "Salva la scheda qualit\xE0"
  }, saving ? "Salvataggio…" : "Salva scheda")))));
};
const Toggle = ({
  label,
  checked,
  onChange,
  disabled = false
}) => /*#__PURE__*/React.createElement("div", {
  style: {
    display: "flex",
    alignItems: "center",
    gap: 10
  }
}, /*#__PURE__*/React.createElement("div", {
  onClick: disabled ? undefined : onChange,
  style: {
    width: 40,
    height: 22,
    borderRadius: 11,
    cursor: disabled ? "not-allowed" : "pointer",
    background: checked ? "var(--accent)" : "var(--border)",
    transition: "background 0.2s",
    position: "relative",
    flexShrink: 0,
    opacity: disabled ? 0.7 : 1
  }
}, /*#__PURE__*/React.createElement("div", {
  style: {
    width: 18,
    height: 18,
    borderRadius: "50%",
    background: "#fff",
    position: "absolute",
    top: 2,
    left: checked ? 20 : 2,
    transition: "left 0.2s",
    boxShadow: "0 1px 3px rgba(0,0,0,0.15)"
  }
})), /*#__PURE__*/React.createElement("span", {
  className: "text-base font-medium",
  style: {
    color: "var(--text-mid)",
    fontWeight: 500
  }
}, label));

// ─── Componente principale ───────────────────────────────────────────────
// Tre colonne: Ordini di produzione → anomalie dell'OP (raggruppate per blocco
// di seriali) → dettaglio con «Segnalazione» (cosa ha trovato il reparto) e
// «Decisione del capocommessa» (stato, RDC, cliente, note). Le selezioni sono
// per id, così ricerche e filtri non cambiano l'anomalia aperta né perdono le
// modifiche; le modifiche non salvate chiedono conferma prima di cambiare.
const opKey = o => String((o && (o.item_id ?? o.id)) ?? "");
const isDaDecidere = a => !a.chiudere && !a.aprire_rdc && !a.segnalare && !String(a.note || "").trim() && ["", "in attesa"].includes(String(a.avanzamento || "").trim().toLowerCase());
const statoAnomalia = a => {
  if (!a || !a.item_id) return {
    text: "—",
    variant: "chiuso"
  };
  if (a.chiudere) return {
    text: "Chiusa",
    variant: "chiuso"
  };
  if (isDaDecidere(a)) return {
    text: "Da decidere",
    variant: "attesa"
  };
  return {
    text: a.avanzamento || "In lavorazione",
    variant: "aperto"
  };
};
// Preferenze della pagina nel browser (raggruppamento, gruppi chiusi): se lo
// storage non c'è (finestra privata) la pagina funziona con i valori di serie.
const PREF_RAGGRUPPA = "ga_raggruppa_anomalie";
const PREF_VISTA_OP = "ga_vista_ordini";
// Viste delle due colonne: «elenco» e «sn»/«stato» sono quelle di sempre.
const VISTE_ORDINI = [["elenco", "Elenco"], ["coda", "Coda di lavoro"], ["persona", "Per capocommessa"], ["controllore", "Per controllore"], ["tabella", "Tabella"]];
const VISTE_ANOMALIE = [["sn", "Per S/N"], ["stato", "Per stato"], ["kanban", "Percorso"], ["ruolo", "Per ruolo"], ["tabella", "Tabella"], ["pezzi", "Pezzi"]];
const VISTE_LARGHE = ["kanban", "tabella", "pezzi"];
const PREF_GRUPPI_CHIUSI = "ga_gruppi_chiusi";
const PREF_SEZIONI_CHIUSE = "ga_sezioni_chiuse";
const PREF_COLONNE_CHIUSE = "ga_colonne_chiuse";
const PREF_CHAT_VISTA = "ga_chat_vista";
const LARGH_CHAT = 1600; // sotto, la conversazione aperta si sovrappone al dettaglio
const leggiPref = (k, def) => {
  try {
    const v = window.localStorage.getItem(k);
    return v === null ? def : JSON.parse(v);
  } catch (_) {
    return def;
  }
};
const scriviPref = (k, v) => {
  try {
    window.localStorage.setItem(k, JSON.stringify(v));
  } catch (_) {/* niente storage */}
};
// Gruppi dell'elenco anomalie. «sn»: un gruppo per blocco di seriali (o S/N
// senza blocco), le chiuse in fondo. «stato»: «Da decidere», poi un gruppo per
// avanzamento delle aperte, le chiuse in fondo. Le chiuse partono chiuse.
// Fasi di controllo dell'OP, dalla più recente: ognuna col suo controllore, la sua data e il
// suo caporeparto (quello dell'OP se non ne ha uno suo). «Senza fase» (segnalazioni fatte
// fuori da un controllo) in fondo. Vuoto se nessuna anomalia ha una fase.
const chiaveFase = f => String(f || "").trim().replace(/\s+/g, " ").toLowerCase();
const fasiDellOp = (list, carOp) => {
  const per = new Map();
  list.forEach(a => {
    const k = chiaveFase(a.fase);
    if (!per.has(k)) per.set(k, {
      k,
      nome: String(a.fase || "").trim(),
      data: "",
      controllori: [],
      car: [],
      items: []
    });
    const f = per.get(k);
    f.items.push(a);
    if (a.controllo_data && a.controllo_data > f.data) f.data = a.controllo_data;
    [[f.controllori, a.controllo_operatore], [f.car, a.fase_car || (carOp && carOp !== "—" ? carOp : "")]].forEach(([l, v]) => {
      if (v && !l.includes(v)) l.push(v);
    });
  });
  const fasi = [...per.values()].filter(f => f.k).sort((x, y) => y.data > x.data ? 1 : y.data < x.data ? -1 : 0);
  if (!fasi.length) return [];
  // «Nuova»: l'ultima di più fasi, finché ha anomalie da decidere.
  fasi[0].nuova = fasi.length > 1 && fasi[0].items.some(isDaDecidere);
  return per.has("") ? [...fasi, per.get("")] : fasi;
};
const raggruppaAnomalie = (list, modo, fasi) => {
  if (modo !== "stato" && fasi && fasi.length) {
    return fasi.flatMap(f => raggruppaAnomalie(list.filter(a => chiaveFase(a.fase) === f.k), modo).map(g => ({
      ...g,
      key: g.key === "sn:chiuse" ? `sn:chiuse:${f.k}` : g.key,
      faseK: f.k
    })));
  }
  const gruppi = [];
  const perKey = new Map();
  const add = (key, def, a) => {
    let g = perKey.get(key);
    if (!g) {
      g = {
        key,
        items: [],
        ...def
      };
      perKey.set(key, g);
      gruppi.push(g);
    }
    g.items.push(a);
  };
  const aperte = list.filter(a => !a.chiudere);
  const chiuse = list.filter(a => a.chiudere);
  if (modo === "stato") {
    const daDec = aperte.filter(isDaDecidere);
    if (daDec.length) daDec.forEach(a => add("stato:da_decidere", {
      label: "Da decidere",
      tone: "attesa"
    }, a));
    aperte.filter(a => !isDaDecidere(a)).forEach(a => {
      const av = String(a.avanzamento || "").trim() || "In lavorazione";
      add(`stato:${av.toLowerCase()}`, {
        label: av,
        tone: "aperto"
      }, a);
    });
    chiuse.forEach(a => add("stato:chiuse", {
      label: "Chiuse",
      tone: "chiuso",
      chiusoDiSerie: true
    }, a));
  } else {
    aperte.forEach(a => {
      const etichetta = a.blocco_label || a.sn || "Senza S/N";
      add(`sn:${a.blocco_id ? `b${a.blocco_id}` : `s${etichetta}`}`, {
        label: etichetta,
        tone: "blocco",
        blocco: a.blocco_id ? a : null
      }, a);
    });
    chiuse.forEach(a => add("sn:chiuse", {
      label: "Chiuse",
      tone: "chiuso",
      chiusoDiSerie: true
    }, a));
  }
  return gruppi;
};
const fmtData = iso => {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleDateString("it-IT", {
    day: "2-digit",
    month: "2-digit",
    year: "2-digit"
  });
};
const ALLEGATI_ACCEPT = ".jpg,.jpeg,.png,.gif,.bmp,.webp,.pdf,.doc,.docx,.xls,.xlsx,.xlsm,.csv,.msg,.eml";
// File presi dagli appunti (Ctrl+V): screenshot, foto o file copiati da Esplora risorse.
const fileDaAppunti = e => nomeAppunti(Array.from(e.clipboardData && e.clipboardData.items || []).filter(it => it.kind === "file").map(it => it.getAsFile()).filter(Boolean));
const nomeAppunti = files => files.map((f, i) => {
  if (f.name && !/^image\.\w+$/i.test(f.name)) return f;
  const d = new Date();
  const p = n => String(n).padStart(2, "0");
  const ext = fileExt(f.name) || ".png";
  try {
    return new File([f], `appunti-${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}-${i + 1}${ext}`, {
      type: f.type || "image/png"
    });
  } catch (_) {
    return f;
  }
});
const Ico = {
  chat: /*#__PURE__*/React.createElement("svg", {
    width: "16",
    height: "16",
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2",
    strokeLinecap: "round",
    strokeLinejoin: "round",
    "aria-hidden": "true"
  }, /*#__PURE__*/React.createElement("path", {
    d: "M21 12a8 8 0 0 1-8 8H4l2.3-2.6A8 8 0 1 1 21 12z"
  })),
  back: /*#__PURE__*/React.createElement("svg", {
    width: "16",
    height: "16",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2.2",
    viewBox: "0 0 24 24"
  }, /*#__PURE__*/React.createElement("path", {
    d: "M15 18l-6-6 6-6"
  })),
  plus: /*#__PURE__*/React.createElement("svg", {
    width: "14",
    height: "14",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2.4",
    viewBox: "0 0 24 24"
  }, /*#__PURE__*/React.createElement("path", {
    d: "M12 5v14m-7-7h14"
  })),
  search: /*#__PURE__*/React.createElement("svg", {
    width: "15",
    height: "15",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2",
    viewBox: "0 0 24 24"
  }, /*#__PURE__*/React.createElement("circle", {
    cx: "11",
    cy: "11",
    r: "8"
  }), /*#__PURE__*/React.createElement("path", {
    d: "m21 21-4.35-4.35"
  })),
  more: /*#__PURE__*/React.createElement("svg", {
    width: "16",
    height: "16",
    fill: "currentColor",
    viewBox: "0 0 24 24"
  }, /*#__PURE__*/React.createElement("circle", {
    cx: "5",
    cy: "12",
    r: "2"
  }), /*#__PURE__*/React.createElement("circle", {
    cx: "12",
    cy: "12",
    r: "2"
  }), /*#__PURE__*/React.createElement("circle", {
    cx: "19",
    cy: "12",
    r: "2"
  })),
  prev: /*#__PURE__*/React.createElement("svg", {
    width: "16",
    height: "16",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2.4",
    viewBox: "0 0 24 24"
  }, /*#__PURE__*/React.createElement("path", {
    d: "M15 18l-6-6 6-6"
  })),
  next: /*#__PURE__*/React.createElement("svg", {
    width: "16",
    height: "16",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2.4",
    viewBox: "0 0 24 24"
  }, /*#__PURE__*/React.createElement("path", {
    d: "M9 18l6-6-6-6"
  })),
  user: /*#__PURE__*/React.createElement("svg", {
    width: "12",
    height: "12",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2",
    viewBox: "0 0 24 24"
  }, /*#__PURE__*/React.createElement("path", {
    d: "M20 21v-2a4 4 0 00-4-4H8a4 4 0 00-4 4v2"
  }), /*#__PURE__*/React.createElement("circle", {
    cx: "12",
    cy: "7",
    r: "4"
  })),
  clip: /*#__PURE__*/React.createElement("svg", {
    width: "12",
    height: "12",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2",
    viewBox: "0 0 24 24"
  }, /*#__PURE__*/React.createElement("path", {
    d: "M21.44 11.05l-9.19 9.19a6 6 0 01-8.49-8.49l9.19-9.19a4 4 0 015.66 5.66l-9.2 9.19a2 2 0 01-2.83-2.83l8.49-8.48"
  })),
  upload: /*#__PURE__*/React.createElement("svg", {
    width: "18",
    height: "18",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2",
    viewBox: "0 0 24 24"
  }, /*#__PURE__*/React.createElement("path", {
    d: "M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4"
  }), /*#__PURE__*/React.createElement("polyline", {
    points: "17 8 12 3 7 8"
  }), /*#__PURE__*/React.createElement("line", {
    x1: "12",
    y1: "3",
    x2: "12",
    y2: "15"
  })),
  check: /*#__PURE__*/React.createElement("svg", {
    width: "14",
    height: "14",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2.6",
    viewBox: "0 0 24 24"
  }, /*#__PURE__*/React.createElement("path", {
    d: "M5 13l4 4L19 7"
  })),
  list: /*#__PURE__*/React.createElement("svg", {
    width: "20",
    height: "20",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2",
    viewBox: "0 0 24 24"
  }, /*#__PURE__*/React.createElement("path", {
    d: "M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2"
  }), /*#__PURE__*/React.createElement("rect", {
    x: "9",
    y: "3",
    width: "6",
    height: "4",
    rx: "1"
  })),
  rows: /*#__PURE__*/React.createElement("svg", {
    width: "20",
    height: "20",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2",
    viewBox: "0 0 24 24"
  }, /*#__PURE__*/React.createElement("path", {
    d: "M4 6h16M4 10h16M4 14h16M4 18h16"
  })),
  copy: /*#__PURE__*/React.createElement("svg", {
    width: "14",
    height: "14",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2",
    viewBox: "0 0 24 24"
  }, /*#__PURE__*/React.createElement("rect", {
    x: "9",
    y: "9",
    width: "13",
    height: "13",
    rx: "2"
  }), /*#__PURE__*/React.createElement("path", {
    d: "M5 15H4a2 2 0 01-2-2V4a2 2 0 012-2h9a2 2 0 012 2v1"
  })),
  edit: /*#__PURE__*/React.createElement("svg", {
    width: "20",
    height: "20",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2",
    viewBox: "0 0 24 24"
  }, /*#__PURE__*/React.createElement("path", {
    d: "M11 4H4a2 2 0 00-2 2v14a2 2 0 002 2h14a2 2 0 002-2v-7"
  }), /*#__PURE__*/React.createElement("path", {
    d: "M18.5 2.5a2.121 2.121 0 013 3L12 15l-4 1 1-4 9.5-9.5z"
  }))
};
const Chip = ({
  active,
  onClick,
  children,
  count,
  tone
}) => /*#__PURE__*/React.createElement("button", {
  type: "button",
  className: `ga-chip${active ? " is-on" : ""}${tone ? ` ga-chip--${tone}` : ""}`,
  onClick: onClick
}, children, count !== undefined && /*#__PURE__*/React.createElement("span", {
  className: "ga-chip__n"
}, count));
const FlagToggle = ({
  label,
  hint,
  checked,
  onChange,
  disabled
}) => /*#__PURE__*/React.createElement("label", {
  className: `ga-flag${checked ? " is-on" : ""}${disabled ? " is-disabled" : ""}`,
  title: hint || ""
}, /*#__PURE__*/React.createElement("input", {
  type: "checkbox",
  checked: !!checked,
  disabled: disabled,
  onChange: onChange
}), /*#__PURE__*/React.createElement("span", {
  className: "ga-flag__box"
}, checked ? Ico.check : null), /*#__PURE__*/React.createElement("span", null, label));

// Chip dei seriali: un range «LCN00060-LCN00065» diventa «LCN00060 → LCN00065».
const RANGE_SN_RE = /^([A-Za-z]*\d+)-([A-Za-z]*\d+)$/;
const SnChip = ({
  voce,
  muted
}) => {
  const m = RANGE_SN_RE.exec(String(voce || "").trim());
  return /*#__PURE__*/React.createElement("span", {
    className: `ga-snchip${muted ? " is-muted" : ""}${m ? " is-range" : ""}`,
    title: muted ? "Nello stesso controllo, ma non interessato da questa anomalia" : ""
  }, m ? /*#__PURE__*/React.createElement(React.Fragment, null, m[1], /*#__PURE__*/React.createElement("span", {
    className: "ga-snchip__arrow"
  }, "\u2192"), m[2]) : voce);
};
const PezziInteressati = ({
  sn,
  compact
}) => {
  const coinvolti = Array.isArray(sn.seriali_coinvolti) && sn.seriali_coinvolti.length ? sn.seriali_coinvolti : [sn.blocco_label || sn.sn].filter(Boolean);
  const esclusi = Array.isArray(sn.seriali_esclusi) ? sn.seriali_esclusi : [];
  const pezzi = sn.pezzi_coinvolti || coinvolti.length;
  if (!coinvolti.length) return null;
  return /*#__PURE__*/React.createElement("div", {
    className: `ga-sn${compact ? " ga-sn--compact" : ""}`
  }, !compact && /*#__PURE__*/React.createElement("span", {
    className: "ga-sn__label"
  }, "Pezzi interessati ", /*#__PURE__*/React.createElement("b", {
    className: "ga-sn__count"
  }, pezzi, " pezz", pezzi === 1 ? "o" : "i"), esclusi.length > 0 && /*#__PURE__*/React.createElement("span", {
    className: "ga-sn__of"
  }, "su ", sn.pezzi_blocco, " del controllo")), /*#__PURE__*/React.createElement("div", {
    className: "ga-sn__chips"
  }, coinvolti.map(v => /*#__PURE__*/React.createElement(SnChip, {
    key: `c-${v}`,
    voce: v
  })), !compact && esclusi.map(v => /*#__PURE__*/React.createElement(SnChip, {
    key: `e-${v}`,
    voce: v,
    muted: true
  }))));
};

// ── Conversazione: thread dell'anomalia, elenco dei thread e chat unica dell'OP ──
const iniziali = nome => String(nome || "?").trim().split(/\s+/).slice(0, 2).map(p => p[0] || "").join("").toUpperCase();
const CV_COLORI = ["#0369a1", "#b45309", "#15803d", "#7c3aed", "#be185d", "#0f766e", "#a16207", "#4338ca"];
const cvQuando = iso => {
  const d = new Date(iso);
  const anno = d.getFullYear() === new Date().getFullYear() ? {} : {
    year: "2-digit"
  };
  return d.toLocaleString("it-IT", {
    day: "2-digit",
    month: "2-digit",
    ...anno,
    hour: "2-digit",
    minute: "2-digit"
  }).replace(",", "");
};
// «@Nome Cognome» in evidenza nel testo del messaggio.
const conMenzioni = (testo, nomi) => {
  if (!testo || !(nomi || []).length) return testo;
  const re = new RegExp(`(@(?:${nomi.map(n => n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")}))`, "gi");
  return testo.split(re).map((p, i) => i % 2 ? /*#__PURE__*/React.createElement("b", {
    key: i,
    className: "cv-men"
  }, p) : p);
};
const CvCita = ({
  c,
  anomaliaId,
  onVai,
  onTogli
}) => /*#__PURE__*/React.createElement("div", {
  className: `cv-quota${c.tipo === "quota" ? "" : " is-sez"}`
}, /*#__PURE__*/React.createElement("span", null, c.tipo === "quota" ? c.testo : `A proposito di «${c.testo}»`), onTogli ? /*#__PURE__*/React.createElement("button", {
  type: "button",
  className: "cv-quota__x",
  "aria-label": "Togli la citazione",
  onClick: onTogli
}, "\xD7") : c.url ? /*#__PURE__*/React.createElement("button", {
  type: "button",
  className: "ga-link",
  "data-quota-pannello": c.url,
  "data-titolo": "Analisi della quota"
}, "Analisi") : /*#__PURE__*/React.createElement("button", {
  type: "button",
  className: "ga-link",
  onClick: () => onVai({
    anomalia_id: anomaliaId,
    sez: c.sez
  })
}, "Vai"));
const CvVoce = ({
  v,
  onVai,
  urlFile,
  primaNuova,
  nomiDest,
  affidato,
  onAffida,
  onFatto,
  onMessaggio
}) => {
  let corpo;
  if (v.tipo === "evento") {
    corpo = /*#__PURE__*/React.createElement("div", {
      className: "cv-sys"
    }, /*#__PURE__*/React.createElement("div", null, v.sez ? /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-link",
      title: "Vai al punto del dettaglio",
      onClick: () => onVai(v)
    }, v.testo) : v.testo, v.chi ? /*#__PURE__*/React.createElement(React.Fragment, null, " \xB7 ", /*#__PURE__*/React.createElement("b", null, v.chi)) : null, " \xB7 ", cvQuando(v.quando), v.nota && /*#__PURE__*/React.createElement("span", {
      className: "cv-sys__nota"
    }, v.nota)));
  } else if (v.tipo === "compito" || v.tipo === "compito_fatto") {
    const fatto = v.tipo === "compito_fatto";
    corpo = /*#__PURE__*/React.createElement("div", {
      className: `cv-comp${fatto ? " is-fatto" : ""}`
    }, /*#__PURE__*/React.createElement("div", {
      className: "cv-comp__t"
    }, /*#__PURE__*/React.createElement("b", null, fatto ? `✓ Compito fatto da ${v.chi}` : `Compito per ${v.a}`), /*#__PURE__*/React.createElement("span", {
      className: v.in_ritardo ? "ga-ritardo" : ""
    }, fatto ? cvQuando(v.quando) : v.scadenza ? `entro il ${v.scadenza}` : "")), /*#__PURE__*/React.createElement("div", {
      className: "cv-comp__c"
    }, v.testo), /*#__PURE__*/React.createElement("div", {
      className: "cv-comp__p"
    }, fatto ? v.torna_a ? `Torna in carico a ${v.torna_a}` : "" : `Affidato da ${v.chi} · ${cvQuando(v.quando)}`, v.messaggio_id && /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-link",
      onClick: () => onMessaggio(v.messaggio_id)
    }, "Vai al messaggio"), !fatto && v.aperto && v.per_me && onFatto && /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-btn ga-btn--accent ga-btn--xs cv-destra",
      onClick: () => onFatto(v)
    }, "Segna fatto\u2026")));
  } else {
    const domanda = v.tipo === "domanda";
    corpo = /*#__PURE__*/React.createElement("div", {
      "data-voce": v.chiave,
      className: `cv-ev${v.mio ? " is-mio" : ""}${v.interno ? " is-int" : ""}${domanda ? ` is-dom${v.aperta ? "" : " is-ok"}` : ""}`
    }, !v.mio && /*#__PURE__*/React.createElement("span", {
      className: "cv-av",
      "aria-hidden": "true"
    }, iniziali(v.chi)), /*#__PURE__*/React.createElement("div", {
      className: "cv-ev__c"
    }, /*#__PURE__*/React.createElement("div", {
      className: "cv-meta"
    }, v.mio ? "Tu" : /*#__PURE__*/React.createElement("b", null, v.chi), !v.mio && v.ruolo ? ` · ${v.ruolo}` : "", v.interno && /*#__PURE__*/React.createElement(React.Fragment, null, " \xB7 ", /*#__PURE__*/React.createElement("span", {
      className: "cv-meta__int"
    }, "nota interna qualit\xE0")), " \xB7 ", cvQuando(v.quando), affidato ? " · compito affidato" : onAffida && !v.interno && !domanda && v.testo ? /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-link cv-az",
      onClick: () => onAffida(v)
    }, "Affida come compito") : null), /*#__PURE__*/React.createElement("div", {
      className: "cv-bub"
    }, domanda && /*#__PURE__*/React.createElement("div", {
      className: "cv-dom"
    }, v.aperta ? `? Domanda ${v.a.map(r => `${r === "qualita" ? "alla" : "al"} ${nomiDest[r] || r}`).join(" e ")}` : "✓ Risposta ricevuta", v.aperta && v.scadenza && /*#__PURE__*/React.createElement("span", {
      className: v.in_ritardo ? "ga-ritardo" : ""
    }, "entro il ", v.scadenza)), v.tipo === "risposta" && /*#__PURE__*/React.createElement("span", {
      className: "cv-cit"
    }, v.domanda), v.cita && /*#__PURE__*/React.createElement(CvCita, {
      c: v.cita,
      anomaliaId: v.anomalia_id,
      onVai: onVai
    }), conMenzioni(v.testo, v.menzioni), (v.file || []).length > 0 && /*#__PURE__*/React.createElement("div", {
      className: "cv-files"
    }, v.file.map(f => /*#__PURE__*/React.createElement("a", {
      key: f.file_id,
      href: urlFile(v.anomalia_id, f.file_id),
      target: "_blank",
      rel: "noopener"
    }, Ico.clip, /*#__PURE__*/React.createElement("span", null, f.name)))))));
  }
  return /*#__PURE__*/React.createElement(React.Fragment, null, primaNuova && /*#__PURE__*/React.createElement("div", {
    className: "cv-nuovi"
  }, "Nuovi"), corpo);
};
const Conversazione = ({
  dati,
  errore,
  opId,
  anomaliaId,
  livello,
  setLivello,
  vista,
  setVista,
  onApri,
  onVai,
  onChiudi,
  onInviato,
  onLetto,
  puoRispondere,
  ruoliRichiesta,
  puoAffidare,
  persone,
  caricaPersone,
  onDomanda,
  onRisposta,
  onPasso,
  onAffida,
  onFatto,
  richiesta,
  onRichiestaLetta,
  nomiDest,
  citabili,
  caricaCitabili,
  azioni
}) => {
  const [testo, setTesto] = useState("");
  const [modo, setModo] = useState("msg"); // msg | risposta | domanda | passo | int
  const [chiediA, setChiediA] = useState([]);
  const [entro, setEntro] = useState("");
  const [cita, setCita] = useState(null); // { k: "quota:0" | "sezione:cc", tipo, testo }
  const [menzioni, setMenzioni] = useState([]);
  const [cerca, setCerca] = useState(null); // «@» in scrittura: { da, q, i }
  const [affida, setAffida] = useState(null); // { v, cosa, persona, scadenza, busy, err }
  const interno = modo === "int";
  const testoRef = useRef(null);
  const caretRef = useRef(null); // cursore da rimettere dopo aver inserito un nome
  // Subito dopo il disegno: con un ritardo la prima lettera battuta finirebbe in fondo.
  React.useLayoutEffect(() => {
    const c = testoRef.current,
      dove = caretRef.current;
    if (c && dove !== null) {
      caretRef.current = null;
      c.focus();
      c.setSelectionRange(dove, dove);
    }
  }, [testo]);
  const [files, setFiles] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [soloNuove, setSoloNuove] = useState(false);
  const [dove, setDove] = useState(""); // chat unica: thread in cui si scrive
  const [nuove, setNuove] = useState({}); // «Nuovi» resta visibile finché non si cambia thread
  const corpoRef = useRef(null);
  const fileRef = useRef(null);
  const threads = dati && dati.threads || [];
  const voci = dati && dati.voci || [];
  const chiave = id => id ? String(id) : "op";
  const perId = {};
  threads.forEach((t, i) => {
    perId[chiave(t.anomalia_id)] = {
      ...t,
      colore: t.anomalia_id ? CV_COLORI[(i - 1) % CV_COLORI.length] : "#64748b"
    };
  });
  // Livelli: «an» thread dell'anomalia aperta, «gen» thread generale dell'OP, «op» tutto l'OP.
  const liv = livello === "an" && !anomaliaId ? "op" : livello;
  const threadAttivo = liv === "an" ? String(anomaliaId) : liv === "gen" ? "op" : "";
  const destinazione = threadAttivo || (vista === "elenco" ? "op" : dove && perId[dove] ? dove : anomaliaId && perId[String(anomaliaId)] ? String(anomaliaId) : "op");
  const suAnomalia = destinazione !== "op";
  const mostrate = liv === "op" ? soloNuove ? voci.filter(v => v.nuovo || nuove[v.chiave]) : voci : voci.filter(v => chiave(v.anomalia_id) === threadAttivo);
  const elenco = liv === "op" && vista === "elenco";
  const ultima = mostrate.length ? mostrate[mostrate.length - 1].chiave : "";

  // Chi riceverà il messaggio e chi conviene citare: lo decide il server, qui si mostra prima dell'invio.
  const [avvisi, setAvvisi] = useState(null); // { k, mail: [nomi], suggeriti: [{ id, nome, ruolo }] }
  const destChiusa = suAnomalia && !!(perId[destinazione] || {}).chiusa;
  useEffect(() => {
    if (!opId || !dati || modo !== "msg") return undefined;
    let vivo = true;
    fetch(`${API.conversazione}/destinatari?${suAnomalia ? `anomalia_id=${encodeURIComponent(destinazione)}` : `op_id=${encodeURIComponent(opId)}`}`, {
      credentials: "same-origin"
    }).then(r => readJsonOrThrow(r, "Destinatari")).then(d => {
      if (vivo) setAvvisi(d.success ? {
        k: `${opId}|${destinazione}`,
        mail: d.mail || [],
        suggeriti: d.suggeriti || []
      } : null);
    }).catch(() => {
      if (vivo) setAvvisi(null);
    });
    return () => {
      vivo = false;
    };
  }, [opId, destinazione, destChiusa, modo === "msg", !dati, voci.length]);
  const avvisiQui = avvisi && avvisi.k === `${opId}|${destinazione}` ? avvisi : null;

  // Azione aperta al posto del riquadro per scrivere: solo sull'anomalia aperta e finché si può fare.
  const voceAzioni = liv === "an" ? azioni || [] : [];
  const azione = voceAzioni.find(a => a.k === modo && a.render) || null;
  useEffect(() => {
    if (modo.startsWith("az_") && !azione) setModo("msg");
  }, [modo, !azione]);
  // Con quale ruolo si chiede, e a chi si può chiedere.
  const come = (ruoliRichiesta || [])[0] || "";
  const destinatari = ["cc", "controllore", "qualita"].filter(x => x !== come);
  const iniziale = liv === "an" && puoRispondere ? "risposta" : "msg";
  // Cambia il thread in cui si scrive: la bozza non deve finire sull'anomalia sbagliata.
  useEffect(() => {
    setTesto("");
    setFiles([]);
    setModo(m => m.startsWith("az_") ? m : iniziale);
    setErr("");
    setCita(null);
    setMenzioni([]);
    setCerca(null);
    setAffida(null);
    setEntro("");
  }, [opId, threadAttivo]);
  useEffect(() => {
    if (!testo.trim()) setModo(m => m === "msg" || m === "risposta" ? iniziale : m);
  }, [iniziale]);
  // «Rispondi», «Chiedi informazioni…» e «Parlane» dal dettaglio preparano il riquadro in fondo.
  useEffect(() => {
    if (!richiesta) return;
    setAffida(null);
    setErr("");
    if (richiesta.modo) setModo(richiesta.modo);
    if (richiesta.modo === "domanda") setChiediA([richiesta.a || (come === "cc" ? "qualita" : "cc")].filter(x => x !== come));
    if (richiesta.cita) {
      setCita(richiesta.cita);
      setModo(m => m === "int" ? m : "msg");
    }
    onRichiestaLetta();
    setTimeout(() => testoRef.current && testoRef.current.focus(), 60);
  }, [richiesta]);
  useEffect(() => {
    setDove("");
    setSoloNuove(false);
    caricaPersone();
    caricaCitabili();
  }, [opId]);
  useEffect(() => {
    setNuove({});
  }, [opId, threadAttivo, vista]);
  useEffect(() => {
    const c = corpoRef.current;
    if (c && !elenco) c.scrollTop = c.scrollHeight;
  }, [ultima, liv, vista, anomaliaId, soloNuove]);
  // Quello che si vede è letto: un thread alla volta, o tutti nella chat unica.
  useEffect(() => {
    if (elenco || document.hidden) return;
    const daLeggere = mostrate.filter(v => v.nuovo);
    if (!daLeggere.length) return;
    setNuove(p => {
      const n = {
        ...p
      };
      daLeggere.forEach(v => {
        n[v.chiave] = true;
      });
      return n;
    });
    const max = {};
    daLeggere.forEach(v => {
      const k = chiave(v.anomalia_id);
      max[k] = Math.max(max[k] || 0, v.id);
    });
    onLetto(max);
  }, [dati, liv, vista, anomaliaId, soloNuove]);
  const aggiungi = nuovi => {
    if (nuovi.length) setFiles(p => [...p, ...nuovi]);
  };
  const puoAllegare = suAnomalia && !interno && modo !== "passo" && !modo.startsWith("az_");
  // ── «@»: persone da avvisare ──
  const suggerite = () => {
    if (!cerca || modo !== "msg") return [];
    const q = cerca.q.trim().toLowerCase();
    const tutte = citabili || [];
    if (tutte.some(p => cerca.q.toLowerCase().startsWith(p.nome.toLowerCase()))) return [];
    return tutte.filter(p => q.split(/\s+/).every(x => p.nome.toLowerCase().includes(x))).slice(0, 6);
  };
  const proposte = suggerite();
  const cercato = cerca && modo === "msg" ? cerca.q.trim() : "";
  const nessunoCitabile = citabili !== null && cercato.length > 1 && cercato.split(/\s+/).length <= 2 && !proposte.length && !(citabili || []).some(p => cerca.q.toLowerCase().startsWith(p.nome.toLowerCase()));
  const scrivi = e => {
    const t = e.target.value;
    setTesto(t);
    const m = /(?:^|\s)@([^@\n]{0,40})$/.exec(t.slice(0, e.target.selectionStart));
    setCerca(m ? {
      da: e.target.selectionStart - m[1].length - 1,
      q: m[1],
      i: 0
    } : null);
  };
  const scegliPersona = p => {
    const fine = cerca.da + 1 + cerca.q.length;
    const t = `${testo.slice(0, cerca.da)}@${p.nome} ${testo.slice(fine)}`;
    caretRef.current = cerca.da + p.nome.length + 2;
    setTesto(t);
    setCerca(null);
    setMenzioni(x => x.some(y => y.id === p.id) ? x : [...x, p]);
  };
  const nelTesto = p => testo.toLowerCase().includes(`@${p.nome}`.toLowerCase());
  const suggeriti = modo === "msg" && avvisiQui ? avvisiQui.suggeriti.filter(p => !nelTesto(p)) : [];
  const citaSuggerito = p => {
    const t = `${testo}${testo && !/\s$/.test(testo) ? " " : ""}@${p.nome} `;
    caretRef.current = t.length;
    setTesto(t);
    setCerca(null);
    setMenzioni(x => x.some(y => y.id === p.id) ? x : [...x, {
      id: p.id,
      nome: p.nome
    }]);
  };
  const riceve = avvisiQui ? [...new Set([...menzioni.filter(nelTesto).map(p => p.nome), ...avvisiQui.mail])] : [];
  const chiRiceve = !avvisiQui ? "" : riceve.length ? `Mail a ${riceve.join(", ")}` : "Così non avvisa nessuno: cita con «@» chi deve leggerlo";
  const tastoTesto = e => {
    if (proposte.length) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        setCerca({
          ...cerca,
          i: (cerca.i + (e.key === "ArrowDown" ? 1 : proposte.length - 1)) % proposte.length
        });
        return;
      }
      if (e.key === "Enter" && !e.ctrlKey && !e.metaKey || e.key === "Tab") {
        e.preventDefault();
        scegliPersona(proposte[cerca.i] || proposte[0]);
        return;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        setCerca(null);
        return;
      }
    }
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      invia();
    }
  };
  const tipi = [...(liv === "an" && puoRispondere ? [["risposta", "Risposta"]] : []), ["msg", "Messaggio"], ...(liv === "an" && come ? [["domanda", "Domanda"]] : []), ...(liv === "an" && dati && dati.puo_passo ? [["passo", "Passo fatto"]] : []), ...(dati && dati.note_interne ? [["int", "Nota interna"]] : [])];
  const salvaAffida = async () => {
    if (affida.busy) return;
    if (!affida.persona || !affida.cosa.trim()) {
      setAffida({
        ...affida,
        err: "Indica a chi lo affidi e cosa deve fare."
      });
      return;
    }
    setAffida({
      ...affida,
      busy: true,
      err: ""
    });
    try {
      await onAffida({
        cosa: affida.cosa.trim(),
        persona_id: affida.persona,
        scadenza: affida.scadenza
      }, affida.v.tipo === "msg" ? affida.v.id : null);
      setAffida(null);
    } catch (e) {
      setAffida(a => a ? {
        ...a,
        busy: false,
        err: e.message
      } : a);
    }
  };
  const vaiMessaggio = id => {
    const el = corpoRef.current && corpoRef.current.querySelector(`[data-voce="m${id}"]`);
    if (!el) return;
    el.scrollIntoView({
      block: "center",
      behavior: "smooth"
    });
    el.classList.add("cv-lampo");
    setTimeout(() => el.classList.remove("cv-lampo"), 2200);
  };
  const invia = async () => {
    if (busy || !testo.trim() && (modo !== "msg" || !files.length)) return;
    if (modo === "domanda" && !chiediA.length) {
      setErr("Scegli a chi chiedere.");
      return;
    }
    setBusy(true);
    setErr("");
    try {
      if (modo === "risposta" || modo === "domanda" || modo === "passo") {
        if (modo === "risposta") await onRisposta(testo.trim(), files);else if (modo === "domanda") await onDomanda({
          come,
          destinatari: chiediA,
          messaggio: testo.trim(),
          scadenza: entro,
          files
        });else await onPasso(testo.trim());
        setTesto("");
        setFiles([]);
        setEntro("");
        setModo("msg");
        setBusy(false);
        return;
      }
      const form = new FormData();
      if (suAnomalia) form.append("anomalia_id", destinazione);else form.append("op_id", opId);
      form.append("testo", testo.trim());
      if (interno) form.append("interno", "1");else if (menzioni.length) form.append("menzioni", JSON.stringify(menzioni.map(p => p.id)));
      if (cita && suAnomalia) form.append("cita", cita.k);
      if (puoAllegare) files.forEach(f => form.append("files", f));
      const r = await fetch(`${API.conversazione}/messaggio`, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "X-CSRFToken": getCsrfToken()
        },
        body: form
      });
      const d = await readJsonOrThrow(r, "Messaggio");
      if (!r.ok || !d.success) throw new Error(d.error || `HTTP ${r.status}`);
      setTesto("");
      setFiles([]);
      setCita(null);
      setMenzioni([]);
      setCerca(null);
      const fuori = d.avvisi && d.avvisi.non_vedono || [];
      setErr([(d.errors || []).length ? "Messaggio inviato, file non salvati: " + d.errors.join("; ") : "", fuori.length ? `Messaggio inviato. Non vedono questo OP e non sono stati avvisati: ${fuori.join(", ")}.` : "", ((d.avvisi || {}).solo_mail || []).length ? `Messaggio inviato. Le notifiche del portale sono spente dall'amministratore: a ${d.avvisi.solo_mail.join(", ")} arriva solo la mail, fra una decina di minuti.` : "", (d.avvisi || {}).nessuno ? "Messaggio inviato, ma nessuno è stato avvisato: cita con «@» chi deve leggerlo." : "", ((d.avvisi || {}).senza_avviso || []).length ? `Messaggio inviato, ma senza avviso a ${d.avvisi.senza_avviso.join(", ")}: notifiche spente e nessun indirizzo mail.` : ""].filter(Boolean).join(" "));
      onInviato(d.voce);
    } catch (e) {
      setErr(e.message);
    }
    setBusy(false);
  };
  const intestazione = t => /*#__PURE__*/React.createElement("div", {
    className: "cv-an",
    style: {
      "--c": t.colore
    }
  }, /*#__PURE__*/React.createElement("i", null), t.anomalia_id ? t.codice : "Generale OP", /*#__PURE__*/React.createElement("small", null, t.anomalia_id ? [t.seriale && `S/N ${t.seriale}`, t.descrizione, t.chiusa && "chiusa"].filter(Boolean).join(" · ") : ""), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-link",
    onClick: () => t.anomalia_id ? onApri(t.anomalia_id) : setLivello("gen")
  }, "Apri"));
  const urlFile = (a, f) => `${API.allegati_file}?local_id=${encodeURIComponent(a)}&file_id=${encodeURIComponent(f)}`;
  const flusso = () => {
    let prec = null;
    let giaNuove = false;
    const affidati = new Set(voci.filter(v => v.tipo === "compito" && v.messaggio_id).map(v => v.messaggio_id));
    return mostrate.map(v => {
      const k = chiave(v.anomalia_id);
      const testa = liv === "op" && k !== prec && perId[k] ? intestazione(perId[k]) : null;
      prec = k;
      const nuova = !giaNuove && !!(v.nuovo || nuove[v.chiave]);
      if (nuova) giaNuove = true;
      return /*#__PURE__*/React.createElement(React.Fragment, {
        key: v.chiave
      }, testa, /*#__PURE__*/React.createElement(CvVoce, {
        v: v,
        primaNuova: nuova,
        nomiDest: nomiDest,
        onVai: onVai,
        urlFile: urlFile,
        onMessaggio: vaiMessaggio,
        affidato: v.tipo === "msg" && affidati.has(v.id),
        onFatto: liv === "an" ? onFatto : null,
        onAffida: liv === "an" && puoAffidare ? x => setAffida({
          v: x,
          cosa: x.testo,
          persona: "",
          scadenza: "",
          busy: false,
          err: ""
        }) : null
      }));
    });
  };
  const rigaThread = t => {
    const sue = voci.filter(v => chiave(v.anomalia_id) === chiave(t.anomalia_id));
    const u = sue.filter(v => v.tipo !== "evento").pop();
    const aperta = sue.some(v => v.tipo === "domanda" && v.aperta);
    const daFare = sue.some(v => v.tipo === "compito" && v.aperto);
    const ult = u || sue[sue.length - 1];
    return /*#__PURE__*/React.createElement("button", {
      type: "button",
      key: chiave(t.anomalia_id),
      className: "cv-th",
      onClick: () => t.anomalia_id ? onApri(t.anomalia_id) : setLivello("gen")
    }, /*#__PURE__*/React.createElement("span", {
      className: "cv-th__r"
    }, /*#__PURE__*/React.createElement("b", null, t.anomalia_id ? t.codice : opId), t.seriale && /*#__PURE__*/React.createElement("small", null, "S/N ", t.seriale), t.non_letti > 0 && /*#__PURE__*/React.createElement("span", {
      className: "cv-n"
    }, t.non_letti), aperta && /*#__PURE__*/React.createElement("span", {
      className: "cv-aperta"
    }, "Domanda aperta"), daFare && /*#__PURE__*/React.createElement("span", {
      className: "cv-aperta"
    }, "Compito aperto"), ult && /*#__PURE__*/React.createElement("time", null, cvQuando(ult.quando))), /*#__PURE__*/React.createElement("span", {
      className: "cv-th__m"
    }, u ? /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("b", null, u.mio ? "Tu" : u.chi, ":"), " ", u.testo || (u.file || []).map(f => f.name).join(", ")) : "Nessun messaggio"), t.anomalia_id && /*#__PURE__*/React.createElement("small", null, t.descrizione || "(nessuna descrizione)", t.chiusa ? " · chiusa" : ""));
  };
  const totale = dati ? dati.non_letti : 0;
  return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("div", {
    className: "cv-h"
  }, /*#__PURE__*/React.createElement("div", {
    className: "cv-h__r"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-col__title"
  }, "Conversazione"), onChiudi && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-iconbtn ga-iconbtn--light",
    onClick: onChiudi,
    title: "Chiudi la conversazione",
    "aria-label": "Chiudi la conversazione"
  }, "\u203A")), /*#__PURE__*/React.createElement("div", {
    className: "cv-liv",
    role: "group",
    "aria-label": "Cosa mostra la conversazione"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    "aria-pressed": liv === "an",
    className: liv === "an" ? "is-on" : "",
    disabled: !anomaliaId,
    onClick: () => setLivello("an")
  }, anomaliaId ? codiceAnomalia(anomaliaId) : "Anomalia"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    "aria-pressed": liv !== "an",
    className: liv !== "an" ? "is-on" : "",
    onClick: () => setLivello("op")
  }, "Tutto l'OP", totale > 0 && /*#__PURE__*/React.createElement("span", {
    className: "cv-n"
  }, totale))), liv === "op" && /*#__PURE__*/React.createElement("div", {
    className: "ga-chips"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: `ga-chip${vista === "elenco" ? " is-on" : ""}`,
    "aria-pressed": vista === "elenco",
    onClick: () => setVista("elenco")
  }, "Elenco"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: `ga-chip${vista === "chat" ? " is-on" : ""}`,
    "aria-pressed": vista === "chat",
    onClick: () => setVista("chat")
  }, "Chat unica"), vista === "chat" && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: `ga-chip cv-destra${soloNuove ? " is-on" : ""}`,
    "aria-pressed": soloNuove,
    onClick: () => setSoloNuove(x => !x)
  }, "Solo nuovi")), liv === "gen" && /*#__PURE__*/React.createElement("div", {
    className: "cv-gen"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-link",
    onClick: () => setLivello("op")
  }, "\u2039 Tutto l'OP"), /*#__PURE__*/React.createElement("b", null, "Generale ", opId)), dati && dati.troncato && !elenco && /*#__PURE__*/React.createElement("div", {
    className: "ga-hint"
  }, "Mostrati gli ultimi ", dati.max_eventi, " eventi dell'OP; i messaggi ci sono tutti. Il resto \xE8 nella Storia.")), /*#__PURE__*/React.createElement("div", {
    className: `cv-b${elenco ? " cv-b--elenco" : ""}`,
    ref: corpoRef
  }, errore && !dati ? /*#__PURE__*/React.createElement("div", {
    className: "ga-empty"
  }, errore) : !dati ? /*#__PURE__*/React.createElement("div", {
    className: "ga-empty"
  }, "Caricamento\u2026") : elenco ? /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("div", {
    className: "cv-sez"
  }, "Generale"), threads.filter(t => !t.anomalia_id).map(rigaThread), /*#__PURE__*/React.createElement("div", {
    className: "cv-sez"
  }, "Anomalie dell'OP"), threads.filter(t => t.anomalia_id).map(rigaThread)) : mostrate.length ? /*#__PURE__*/React.createElement("div", {
    className: "cv-tl"
  }, flusso()) : /*#__PURE__*/React.createElement("div", {
    className: "ga-empty"
  }, soloNuove ? "Nessun messaggio nuovo." : "Nessun messaggio: scrivi il primo.")), affida ? /*#__PURE__*/React.createElement("div", {
    className: "cv-f cv-f--affida"
  }, /*#__PURE__*/React.createElement("b", null, "Affida come compito"), /*#__PURE__*/React.createElement("label", {
    className: "ga-field"
  }, /*#__PURE__*/React.createElement(FieldLabel, null, "Cosa deve fare"), /*#__PURE__*/React.createElement("textarea", {
    className: "ga-input",
    rows: 3,
    maxLength: 4000,
    autoFocus: true,
    value: affida.cosa,
    onChange: e => setAffida({
      ...affida,
      cosa: e.target.value
    })
  })), /*#__PURE__*/React.createElement("div", {
    className: "cv-due"
  }, /*#__PURE__*/React.createElement("label", {
    className: "ga-field"
  }, /*#__PURE__*/React.createElement(FieldLabel, null, "A chi"), /*#__PURE__*/React.createElement("select", {
    className: "ga-input",
    value: affida.persona,
    onChange: e => setAffida({
      ...affida,
      persona: e.target.value
    })
  }, /*#__PURE__*/React.createElement("option", {
    value: ""
  }, persone === null ? "Caricamento…" : "— scegli —"), (persone || []).map(p => /*#__PURE__*/React.createElement("option", {
    key: p.id,
    value: String(p.id)
  }, p.nome)))), /*#__PURE__*/React.createElement("label", {
    className: "ga-field"
  }, /*#__PURE__*/React.createElement(FieldLabel, null, "Entro il"), /*#__PURE__*/React.createElement("input", {
    type: "date",
    className: "ga-input",
    value: affida.scadenza,
    onChange: e => setAffida({
      ...affida,
      scadenza: e.target.value
    })
  }))), affida.err && /*#__PURE__*/React.createElement("div", {
    className: "ga-note ga-note--warn",
    role: "alert"
  }, affida.err), /*#__PURE__*/React.createElement("div", {
    className: "cv-acts"
  }, /*#__PURE__*/React.createElement("span", {
    className: "ga-hint cv-acts__t"
  }, "L'anomalia passa in carico a chi scegli, con notifica e mail."), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--ghost-dark ga-btn--xs",
    disabled: affida.busy,
    onClick: () => setAffida(null)
  }, "Annulla"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--accent ga-btn--xs",
    disabled: affida.busy,
    onClick: salvaAffida
  }, affida.busy ? "Salvataggio…" : "Affida"))) : /*#__PURE__*/React.createElement("div", {
    className: `cv-f${interno ? " is-int" : ""}`,
    onDragOver: e => {
      if (puoAllegare) e.preventDefault();
    },
    onDrop: e => {
      if (!puoAllegare) return;
      e.preventDefault();
      aggiungi(Array.from(e.dataTransfer.files || []));
    }
  }, liv === "op" && vista === "chat" && /*#__PURE__*/React.createElement("label", {
    className: "cv-dove"
  }, "Scrivi in", /*#__PURE__*/React.createElement("select", {
    className: "ga-input",
    value: destinazione,
    onChange: e => {
      setDove(e.target.value);
      setFiles([]);
      setCita(null);
    }
  }, threads.map(t => /*#__PURE__*/React.createElement("option", {
    key: chiave(t.anomalia_id),
    value: chiave(t.anomalia_id)
  }, t.anomalia_id ? `${t.codice}${t.descrizione ? ` · ${t.descrizione.slice(0, 50)}` : ""}` : "Generale OP")))), tipi.length > 1 && /*#__PURE__*/React.createElement("div", {
    className: "ga-chips",
    role: "group",
    "aria-label": "Cosa scrivi"
  }, tipi.map(([k, l]) => /*#__PURE__*/React.createElement("button", {
    key: k,
    type: "button",
    className: `ga-chip${modo === k ? " is-on" : ""}`,
    "aria-pressed": modo === k,
    onClick: () => {
      setModo(k);
      setErr("");
      if (k === "int" || k === "passo") setFiles([]);
      if (k === "domanda" && !chiediA.some(x => x !== come)) setChiediA([come === "cc" ? "qualita" : "cc"]);
    }
  }, l))), voceAzioni.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "ga-chips cv-azioni",
    role: "group",
    "aria-label": "Azioni sull'anomalia"
  }, /*#__PURE__*/React.createElement("span", {
    className: "cv-azioni__t"
  }, "Azioni"), voceAzioni.map(a => /*#__PURE__*/React.createElement("button", {
    key: a.k,
    type: "button",
    className: `ga-chip${modo === a.k ? " is-on" : ""}`,
    "aria-pressed": a.render ? modo === a.k : undefined,
    onClick: () => {
      setErr("");
      if (a.subito) a.subito();else setModo(modo === a.k ? "msg" : a.k);
    }
  }, a.label))), azione && /*#__PURE__*/React.createElement("div", {
    className: "cv-azione"
  }, azione.render()), modo === "domanda" && /*#__PURE__*/React.createElement("div", {
    className: "cv-dom-f"
  }, /*#__PURE__*/React.createElement("span", null, "A"), destinatari.map(x => /*#__PURE__*/React.createElement("button", {
    key: x,
    type: "button",
    className: `ga-chip${chiediA.includes(x) ? " is-on" : ""}`,
    "aria-pressed": chiediA.includes(x),
    onClick: () => setChiediA(p => p.includes(x) ? p.filter(y => y !== x) : [...p, x])
  }, nomiDest[x])), /*#__PURE__*/React.createElement("label", null, "entro il ", /*#__PURE__*/React.createElement("input", {
    type: "date",
    className: "ga-input ga-input--data",
    value: entro,
    title: "Passata la data parte un sollecito al giorno; senza data, dopo 3 giorni",
    onChange: e => setEntro(e.target.value)
  }))), cita && suAnomalia && (modo === "msg" || interno) && /*#__PURE__*/React.createElement(CvCita, {
    c: cita,
    onTogli: () => setCita(null)
  }), modo === "msg" && !testo && MESSAGGI_RAPIDI.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "cv-rapidi",
    role: "group",
    "aria-label": "Messaggi rapidi"
  }, MESSAGGI_RAPIDI.map(t => /*#__PURE__*/React.createElement("button", {
    key: t,
    type: "button",
    disabled: busy || !dati,
    title: "Scrive il testo: poi premi Invia",
    onClick: () => {
      caretRef.current = t.length;
      setTesto(t);
    }
  }, t))), modo === "msg" && destChiusa && /*#__PURE__*/React.createElement("div", {
    className: "ga-hint"
  }, "Anomalia chiusa: il messaggio non la rimette in lavorazione. ", voceAzioni.some(a => a.k === "az_riapri") ? "Se c'è ancora da fare, premi «Riapri anomalia»." : "Se c'è ancora da fare, chiedi al capocommessa di riaprirla."), suggeriti.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "cv-rapidi",
    role: "group",
    "aria-label": "Persone da citare"
  }, suggeriti.map(p => /*#__PURE__*/React.createElement("button", {
    key: p.id,
    type: "button",
    disabled: busy,
    title: "Lo cita nel messaggio: riceve subito la notifica",
    onClick: () => citaSuggerito(p)
  }, "@", p.nome, " \xB7 ", p.ruolo))), !azione && /*#__PURE__*/React.createElement("div", {
    className: "cv-scrivi"
  }, nessunoCitabile && /*#__PURE__*/React.createElement("div", {
    className: "cv-persone cv-persone--vuoto"
  }, "Nessuno con questo nome \xE8 abilitato a Gestione anomalie."), proposte.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "cv-persone",
    role: "listbox",
    "aria-label": "Persone da avvisare"
  }, proposte.map((p, i) => /*#__PURE__*/React.createElement("button", {
    key: p.id,
    type: "button",
    role: "option",
    "aria-selected": i === cerca.i,
    className: i === cerca.i ? "is-on" : "",
    onMouseDown: e => {
      e.preventDefault();
      scegliPersona(p);
    }
  }, p.nome))), /*#__PURE__*/React.createElement("textarea", {
    ref: testoRef,
    className: "ga-input",
    rows: 3,
    maxLength: modo === "passo" ? 2000 : 4000,
    value: testo,
    disabled: busy || !dati,
    "aria-label": "Messaggio",
    placeholder: interno ? "Nota che legge solo la qualità…" : modo === "risposta" ? "Rispondi alla domanda…" : modo === "domanda" ? "Cosa ti serve sapere?" : modo === "passo" ? "Cosa è stato fatto (es. telefonato al cliente)…" : `${suAnomalia ? `Scrivi su ${codiceAnomalia(destinazione)}` : "Messaggio generale sull'OP"}… @ per avvisare una persona`,
    onChange: scrivi,
    onBlur: () => setCerca(null),
    onKeyDown: tastoTesto,
    onPaste: e => {
      const f = fileDaAppunti(e);
      if (f.length && puoAllegare) {
        e.preventDefault();
        aggiungi(f);
      }
    }
  })), files.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "cv-scelti"
  }, files.map((f, i) => /*#__PURE__*/React.createElement("span", {
    key: i
  }, f.name, /*#__PURE__*/React.createElement("button", {
    type: "button",
    "aria-label": `Togli ${f.name}`,
    onClick: () => setFiles(p => p.filter((_, j) => j !== i))
  }, "\xD7")))), err && /*#__PURE__*/React.createElement("div", {
    className: "ga-note ga-note--warn",
    role: "alert"
  }, err), !azione && /*#__PURE__*/React.createElement("div", {
    className: "cv-acts"
  }, /*#__PURE__*/React.createElement("input", {
    ref: fileRef,
    type: "file",
    multiple: true,
    hidden: true,
    accept: ALLEGATI_ACCEPT,
    onChange: e => {
      aggiungi(Array.from(e.target.files || []));
      e.target.value = "";
    }
  }), puoAllegare && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--ghost-dark ga-btn--xs",
    onClick: () => fileRef.current && fileRef.current.click()
  }, "Allega"), /*#__PURE__*/React.createElement("span", {
    className: "ga-hint cv-acts__t"
  }, interno ? "La vede solo la qualità, senza avvisi" : modo === "domanda" ? "Parte una mail: l'anomalia passa a chi deve rispondere" : modo === "risposta" ? "L'anomalia torna a chi ha chiesto" : modo === "msg" ? chiRiceve : ""), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--accent ga-btn--xs cv-destra",
    title: "Ctrl+Invio",
    disabled: busy || !dati || !testo.trim() && (modo !== "msg" || !files.length),
    onClick: invia
  }, busy ? "Invio…" : interno ? "Salva nota" : modo === "risposta" ? "Invia risposta" : modo === "domanda" ? "Invia domanda" : modo === "passo" ? "Registra" : "Invia"))));
};
function GestioneAnomalie() {
  // ── Dati ──
  const fileInputQRef = useRef(null);
  const [ordini, setOrdini] = useState([]);
  const [anomalie, setAnomalie] = useState([]);
  const [loadingOrdini, setLoadingOrdini] = useState(true);
  const [loadingAnom, setLoadingAnom] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveMsg, setSaveMsg] = useState(null); // { ok, text }
  const [currentItemId, setCurrentItemId] = useState(null);
  const [currentLocalId, setCurrentLocalId] = useState(null);
  const [attachments, setAttachments] = useState([]);
  // Allegati tolti: restano nel cestino dell'anomalia e si possono ripristinare.
  const [removedAttachments, setRemovedAttachments] = useState([]);
  const [showRemoved, setShowRemoved] = useState(false);
  const [loadingAttachments, setLoadingAttachments] = useState(false);
  const [uploadingAttachments, setUploadingAttachments] = useState(false);
  const fileInputRef = useRef(null);
  const fileInputDecRef = useRef(null);

  // ── Selezione, ricerca, filtri ──
  const [selectedOpKey, setSelectedOpKey] = useState("");
  const [selectedSnId, setSelectedSnId] = useState("");
  const [searchOp, setSearchOp] = useState("");
  const [searchSn, setSearchSn] = useState("");
  // «Per controllore»: aprendo un OP dal gruppo di una persona si vedono solo le sue anomalie ({opKey, id, nome}).
  const [soloDi, setSoloDi] = useState(null);
  const [pageFilter, setPageFilter] = useState(ACTIVE_FILTER);
  const [snFilter, setSnFilter] = useState("tutte"); // "tutte" | "da_decidere"
  // Raggruppamento delle anomalie («sn» per blocco di seriali, «stato») e gruppi
  // chiusi: restano nel browser finché la persona non li cambia, per tutti gli OP.
  const [raggruppa, setRaggruppaState] = useState(() => {
    const v = leggiPref(PREF_RAGGRUPPA, "sn");
    return VISTE_ANOMALIE.some(([k]) => k === v) ? v : "sn";
  });
  // Vista della colonna ordini e pagina mostrata (gestione o registro attività).
  const [vistaOp, setVistaOpState] = useState(() => {
    const v = leggiPref(PREF_VISTA_OP, "elenco");
    return VISTE_ORDINI.some(([k]) => k === v) ? v : "elenco";
  });
  const setVistaOp = v => {
    setVistaOpState(v);
    scriviPref(PREF_VISTA_OP, v);
  };
  const [ordineTab, setOrdineTab] = useState({
    k: "ferma",
    desc: true
  });
  const [pagina, setPagina] = useState(null); // null | { filtro }
  const daAprireRef = useRef(null); // anomalia da aprire dopo il caricamento dell'OP (dal registro)
  const incDaStoriaRef = useRef(null); // «Cambia incaricato» chiesto dalla Storia: si apre sull'anomalia
  const [gruppiChiusi, setGruppiChiusi] = useState(() => {
    const v = leggiPref(PREF_GRUPPI_CHIUSI, null);
    return v && typeof v === "object" && !Array.isArray(v) ? v : {};
  });
  const setRaggruppa = v => {
    setRaggruppaState(v);
    scriviPref(PREF_RAGGRUPPA, v);
  };
  // Colonne Ordini e Anomalie richiudibili (solo schermo largo): il dettaglio si allarga.
  const [colChiuse, setColChiuse] = useState(() => {
    const v = leggiPref(PREF_COLONNE_CHIUSE, {});
    // La conversazione parte aperta dove ci sta accanto al dettaglio, chiusa sui portatili.
    return {
      op: !!(v && v.op),
      sn: !!(v && v.sn),
      chat: v && "chat" in v ? !!v.chat : window.innerWidth < LARGH_CHAT
    };
  });
  const toggleColonna = k => setColChiuse(prev => {
    const next = {
      ...prev,
      [k]: !prev[k]
    };
    scriviPref(PREF_COLONNE_CHIUSE, next);
    return next;
  });
  const gruppoChiuso = g => g.key in gruppiChiusi ? Boolean(gruppiChiusi[g.key]) : Boolean(g.chiusoDiSerie);
  const toggleGruppo = g => setGruppiChiusi(prev => {
    const next = {
      ...prev,
      [g.key]: !gruppoChiuso(g)
    };
    scriviPref(PREF_GRUPPI_CHIUSI, next);
    return next;
  });
  // Clonazione dell'OP: anomalie scelte da copiare su un nuovo OP ({ opKey, ids }).
  const [clona, setClona] = useState(null);
  const [pendingNav, setPendingNav] = useState(null); // azione rinviata per modifiche non salvate
  const [menuOpen, setMenuOpen] = useState(false);
  const [editDesc, setEditDesc] = useState(false);
  const [lightbox, setLightbox] = useState(null); // file_id immagine ingrandita
  const [fotoAttesa, setFotoAttesa] = useState(null); // { dir, localId, idx, origine }: lightbox in viaggio verso un'altra anomalia
  const [allegatiDi, setAllegatiDi] = useState(null); // local_id degli allegati caricati
  const [dropOver, setDropOver] = useState(false);
  const [dropOverDec, setDropOverDec] = useState(false);
  const [dropOverQ, setDropOverQ] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(null);

  // ── Mobile / tablet ──
  // Sotto i 1024 px (telefono e tablet in verticale) tre colonne lasciano il dettaglio troppo stretto: vista a schede.
  const LARGH_SCHEDE = 1024,
    LARGH_TABLET = 1280;
  const [isMobile, setIsMobile] = useState(window.innerWidth < LARGH_SCHEDE);
  const [isTablet, setIsTablet] = useState(window.innerWidth >= LARGH_SCHEDE && window.innerWidth < LARGH_TABLET);
  const [mobilePanel, setMobilePanel] = useState("ordini"); // "ordini" | "serie" | "dettaglio" | "chat"
  const [chatSopra, setChatSopra] = useState(window.innerWidth < LARGH_CHAT);
  useEffect(() => {
    const onResize = () => {
      setIsMobile(window.innerWidth < LARGH_SCHEDE);
      setIsTablet(window.innerWidth >= LARGH_SCHEDE && window.innerWidth < LARGH_TABLET);
      setChatSopra(window.innerWidth < LARGH_CHAT);
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  // ── Campi della decisione ──
  const [desc, setDesc] = useState("");
  const [descrizioneAnswers, setDescrizioneAnswers] = useState({});
  const [note, setNote] = useState("");
  const [pezziPrec, setPezziPrec] = useState(false);
  const [aprireRdc, setAprireRdc] = useState(false);
  const [segnalare, setSegnalare] = useState(false);
  const [terzista, setTerzista] = useState(false);
  const [segnalaCar, setSegnalaCar] = useState(false);
  const [carScelti, setCarScelti] = useState([]);
  const [dovePezzi, setDovePezzi] = useState("");
  const [avanzamento, setAvanzamento] = useState(DEFAULT_AVANZAMENTO);
  const [rdcNum, setRdcNum] = useState("");
  // «Segnalato al cliente/terzista» e risposta: si salvano con la decisione.
  const [segnalati, setSegnalati] = useState({
    cliente: false,
    terzista: false
  });
  const [risposte, setRisposte] = useState({
    cliente: "",
    terzista: ""
  });
  // «Chiudi l'anomalia»: chiude al salvataggio anche se mancano i passi.
  const [chiudiManuale, setChiudiManuale] = useState(false);
  const [passaA, setPassaA] = useState("");
  const [passaToccato, setPassaToccato] = useState(false);
  const [personePassa, setPersonePassa] = useState(null);
  const [versioneEsiti, setVersioneEsiti] = useState(0);
  // «In carico a me»: di serie solo le anomalie che toccano a chi guarda.
  const [mostraTutte, setMostraTutte] = useState(false);
  // Sezioni del dettaglio chiuse (controllore, capocommessa, qualità, esiti): restano
  // così per tutte le anomalie finché non le riapri.
  const [sezChiuse, setSezChiuse] = useState(() => {
    const v = leggiPref(PREF_SEZIONI_CHIUSE, []);
    return Array.isArray(v) ? v : [];
  });
  const sezChiusa = k => sezChiuse.includes(k);
  const toggleSez = k => setSezChiuse(prev => {
    const nuovo = prev.includes(k) ? prev.filter(x => x !== k) : [...prev, k];
    scriviPref(PREF_SEZIONI_CHIUSE, nuovo);
    return nuovo;
  });
  // Decisione qualità e richieste di informazioni.
  const [qNum, setQNum] = useState("");
  const [qAv, setQAv] = useState("");
  const [qNote, setQNote] = useState("");
  const [qSeg, setQSeg] = useState({
    cliente: false,
    terzista: false
  });
  const [qRisp, setQRisp] = useState({
    cliente: "",
    terzista: ""
  });
  const [qBusy, setQBusy] = useState(false);
  // Decisione qualità su più anomalie: a quali (stesso S/N, tutto l'OP, scelte) e cosa (tutto o solo il numero RDC).
  const [qAmbito, setQAmbito] = useState("solo");
  const [qScelte, setQScelte] = useState([]);
  const [qIncludi, setQIncludi] = useState(false);
  const [qCosa, setQCosa] = useState("tutto");
  const [qRiep, setQRiep] = useState(null); // null | { chiudi }
  const [citabili, setCitabili] = useState(null); // «@»: solo chi è abilitato a Gestione anomalie
  const [incModal, setIncModal] = useState(null); // null | { ruolo, persona, nota, persone, busy, err }
  // «Cambia capocommessa»: di serie tutto l'OP, oppure solo le anomalie scelte.
  const [capoModal, setCapoModal] = useState(null); // null | { ambito, scelte, persona, nota, persone, busy, err }
  // «Registra risposta» del cliente/terzista: null | { chi, testo, esito, come: "chiudi"|"compito", cosa, persona, scadenza, busy, err }
  const [rispModal, setRispModal] = useState(null);
  // Compito: null | { tipo: "fatto"|"nuovo", id, cosa, nota, persona, scadenza, busy, err }
  const [compModal, setCompModal] = useState(null);
  const [personeCompito, setPersoneCompito] = useState(null);
  // «Applica la stessa decisione anche a…»: perimetro (solo questa, stesso blocco,
  // tutte le aperte dell'OP, scelte a mano), già decise escluse di serie, riepilogo
  // in un popup prima di salvare.
  const [ambito, setAmbito] = useState("solo");
  const [scelteMano, setScelteMano] = useState([]);
  const [includiDecise, setIncludiDecise] = useState(false);
  const [riepilogo, setRiepilogo] = useState(null); // null | { prossima: bool }
  // «Elimina» / «Taglia» dell'anomalia aperta: { tipo, op, sn, seriali, busy, err }.
  const [azAnom, setAzAnom] = useState(null);
  // «Correggi» un'anomalia chiusa senza riaprirla (testo: controllore, note: capocommessa).
  const [correggi, setCorreggi] = useState(null);
  // «Modifica OP»: popup del controllore che ha creato l'OP dal portale.
  const [modOp, setModOp] = useState(null); // null | { titolo, dati, iniz, motivo, busy, err }
  // Decisioni salvate su questo OP e non ancora partite nel riepilogo (parte dopo
  // la pausa configurata; «Invia ora» lo anticipa).
  const [coda, setCoda] = useState(null); // null | { n, partenza }
  const [adesso, setAdesso] = useState(Date.now());
  const [inviando, setInviando] = useState(false);
  const caricaCoda = () => {
    if (!op.id || op.id === "—" || !API.decisioni_coda || !canEditCurrentOp) {
      setCoda(null);
      return;
    }
    fetch(`${API.decisioni_coda}?op_id=${encodeURIComponent(op.id)}`, {
      credentials: "same-origin"
    }).then(r => r.ok ? r.json() : null).then(d => setCoda(d && d.success && d.coda ? d.coda : null)).catch(() => {});
  };
  const inviaOra = async () => {
    setInviando(true);
    try {
      const r = await fetch(API.decisioni_coda, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken()
        },
        body: JSON.stringify({
          op_id: op.id
        })
      });
      const d = await readJsonOrThrow(r, "Invio riepilogo");
      if (!r.ok || !d.success) throw new Error(d.error || `HTTP ${r.status}`);
      setCoda(null);
      flash({
        ok: true,
        text: d.inviate ? `Riepilogo inviato: ${d.inviate} decision${d.inviate === 1 ? "e" : "i"}` : "Nessuna decisione da inviare"
      });
    } catch (e) {
      flash({
        ok: false,
        text: "Errore: " + e.message
      }, 7000);
      caricaCoda();
    }
    setInviando(false);
  };
  const resetAmbito = () => {
    setAmbito("solo");
    setScelteMano([]);
    setIncludiDecise(false);
  };
  const avanzamentoOptions = useMemo(() => buildAvanzamentoOptions(aprireRdc, aprireRdc || segnalare, terzista), [aprireRdc, segnalare, terzista]);
  // Tempi ed esiti dell'anomalia aperta: «serve_azione» blocca la chiusura senza azione effettuata.
  const [esitiInfo, setEsitiInfo] = useState(null);
  const [smoModal, setSmoModal] = useState(null);
  // Una risposta scritta nelle note non può lasciare l'anomalia «In attesa», tranne
  // quando aspetta una segnalazione (RDC, cliente, terzista) e non si chiude a mano.
  const notaSenzaStato = !!note.trim() && (chiudiManuale || !(aprireRdc || segnalare || terzista)) && ["", "in attesa"].includes(normalizeChoice(avanzamento).toLowerCase());
  // La risposta del destinatario chiede lo stato definitivo (o «Chiudi l'anomalia»).
  const rispostaSenzaStato = !chiudiManuale && DESTINATARI.some(d => (risposte[d.chi] || "").trim()) && STATI_RISPOSTA.includes(statoCanonico(avanzamento));

  // Lo stato «di partenza» quando si toglie una spunta che l'aveva cambiato.
  const statoDiPartenza = () => {
    const base = baseline.avanzamento; // dichiarato più sotto: letto solo al clic
    return base && !STATI_RISPOSTA.includes(base.toLowerCase()) ? base : "In attesa";
  };
  // «Segnalare al cliente» spunta anche «Aprire RDC» (si può togliere); lo stato
  // cambia solo con «Segnalato al cliente».
  const toggleSegnalare = () => {
    const on = !segnalare;
    setSegnalare(on);
    if (on) setAprireRdc(true);else if (avanzamento === AVANZAMENTO_RISPOSTA_CLIENTE) setAvanzamento(statoDiPartenza());
  };
  const toggleTerzista = () => {
    const on = !terzista;
    setTerzista(on);
    if (!on && avanzamento === AVANZAMENTO_RISPOSTA_TERZISTA) setAvanzamento(statoDiPartenza());
  };
  // «Segnalato…»: il capocommessa ha già avvisato lui. Senza RDC l'anomalia si
  // chiude; per aspettare la risposta si sceglie «In attesa risposta …».
  const toggleSegnalato = chi => setSegnalati(prev => ({
    ...prev,
    [chi]: !prev[chi]
  }));
  const flash = (msg, ms = 4500) => {
    setSaveMsg(msg);
    if (ms) setTimeout(() => setSaveMsg(cur => cur === msg ? null : cur), ms);
  };
  const clearForm = () => {
    setDesc("");
    setNote("");
    setDescrizioneAnswers({});
    setPezziPrec(false);
    setAprireRdc(false);
    setSegnalare(false);
    setTerzista(false);
    setDovePezzi("");
    setSegnalaCar(false);
    setCarScelti([]);
    setAvanzamento(DEFAULT_AVANZAMENTO);
    setRdcNum("");
    setSegnalati({
      cliente: false,
      terzista: false
    });
    setRisposte({
      cliente: "",
      terzista: ""
    });
    setChiudiManuale(false);
    setPassaA("");
    setPassaToccato(false);
    setCurrentItemId(null);
    setCurrentLocalId(null);
    setAttachments([]);
    resetAmbito();
    setEditDesc(false);
  };
  useEffect(() => {
    const current = normalizeChoice(avanzamento).toLowerCase();
    const exists = avanzamentoOptions.some(opt => normalizeChoice(opt).toLowerCase() === current);
    if (!exists) setAvanzamento(avanzamentoOptions[0] || DEFAULT_AVANZAMENTO);
  }, [avanzamento, avanzamentoOptions]);

  // ── Ordini ──
  const loadOrdini = () => {
    setLoadingOrdini(true);
    fetch(API.ordini, {
      credentials: "same-origin"
    }).then(r => readJsonOrThrow(r, "Caricamento ordini")).then(data => {
      setOrdini(Array.isArray(data) ? data : []);
      setLoadingOrdini(false);
    }).catch(e => {
      console.error("Errore caricamento ordini:", e);
      setLoadingOrdini(false);
    });
  };
  useEffect(() => {
    loadOrdini();
  }, []);
  useEffect(() => {
    const nextUrl = new URL(window.location.href);
    if (pageFilter && pageFilter !== "aperte") nextUrl.searchParams.set("filter", pageFilter);else nextUrl.searchParams.delete("filter");
    window.history.replaceState({}, "", nextUrl.toString());
  }, [pageFilter]);
  const apertiDi = o => Number(o?.anomalie_aperte_count ?? o?.anomalie_count ?? 0);
  const daDecidereDi = o => Number(o?.anomalie_da_decidere_count ?? 0);
  const orderMatches = (o, filtro) => {
    if (filtro === "aperte") return apertiDi(o) > 0;
    // «In carico a me» = sono capocommessa o CAR dell'OP, oppure referente RDC e
    // l'OP ha anomalie aperte RDC / da segnalare al cliente (lo dice il server);
    // poter modificare l'OP non basta.
    if (filtro === "in_carico") return apertiDi(o) > 0 && (o?.in_carico !== undefined ? Boolean(o.in_carico) : peopleMatchCurrentUser(o?.capo) || peopleMatchCurrentUser(o?.car));
    return true;
  };
  // Chi ha inserito le anomalie dell'OP: con «Con aperte» e «In carico a me» solo chi ne ha di aperte.
  const controlloriDi = (o, filtro) => (Array.isArray(o?.controllori) ? o.controllori : []).filter(c => (filtro === "tutti" ? c.totale : c.aperte) > 0);
  // Nome in qualunque ordine: «Rossi Mario» trova «MARIO ROSSI».
  const nomeCorrisponde = (nome, q) => {
    const n = String(nome || "").toLowerCase();
    return q.split(/\s+/).filter(Boolean).every(p => n.includes(p));
  };
  const cercaOrdini = filtro => {
    const q = searchOp.trim().toLowerCase();
    return ordini.filter(o => orderMatches(o, filtro) && (!q || [o.id, o.pn].some(v => String(v || "").toLowerCase().includes(q)) || [o.capo, o.car, ...controlloriDi(o, filtro).map(c => c.nome)].some(v => nomeCorrisponde(v, q))));
  };
  const contatoriFiltro = useMemo(() => ({
    tutti: cercaOrdini("tutti").length,
    aperte: cercaOrdini("aperte").length,
    in_carico: cercaOrdini("in_carico").length
  }), [ordini, searchOp]);
  const filteredOrdini = useMemo(() => {
    const list = cercaOrdini(pageFilter);
    // Nei filtri operativi prima gli OP con decisioni in sospeso.
    if (pageFilter !== "tutti") return [...list].sort((a, b) => daDecidereDi(b) - daDecidereDi(a));
    return list;
  }, [ordini, searchOp, pageFilter]);

  // L'OP resta selezionato anche se una ricerca lo nasconde dall'elenco.
  const op = useMemo(() => ordini.find(o => opKey(o) === selectedOpKey) || filteredOrdini[0] || {}, [ordini, filteredOrdini, selectedOpKey]);
  // Con il sistema dei ruoli il server dice OP per OP se si può modificare.
  const canEditCurrentOp = useMemo(() => op.can_edit !== undefined ? Boolean(op.can_edit) : canUserEditOp(op.capo, op.car), [op.can_edit, op.capo, op.car]);
  useEffect(() => {
    caricaCoda();
  }, [op.id, canEditCurrentOp]);
  useEffect(() => {
    const t = setInterval(() => setAdesso(Date.now()), 20000);
    return () => clearInterval(t);
  }, []);
  // Passata l'ora prevista, si ricontrolla: il riepilogo sarà partito (o in partenza).
  useEffect(() => {
    if (coda && new Date(coda.partenza).getTime() + 70000 < adesso) caricaCoda();
  }, [adesso]);
  const nuovaAnomaliaUrl = op.id && op.id !== "—" ? `/gestione-anomalie/nuova-segnalazione?op_id=${encodeURIComponent(op.id)}` : "/gestione-anomalie/nuova-segnalazione";
  // «Segnala a CAR»: si sceglie fra il CAR dell'OP e i capi reparto di Configurazione.
  const carDellOp = splitPeopleTokens(op.car === "—" ? "" : op.car);
  const carOpzioni = useMemo(() => {
    const visti = new Set();
    const out = [];
    [...carDellOp, ...(Array.isArray(CONFIG_LISTS.capi_reparto) ? CONFIG_LISTS.capi_reparto : []), ...carScelti].forEach(n => {
      const nome = String(n || "").trim();
      if (nome && !visti.has(normalizeIdentity(nome))) {
        visti.add(normalizeIdentity(nome));
        out.push(nome);
      }
    });
    return out;
  }, [op.car, carScelti]);
  // Nessun CAR scelto di serie: il CAR dell'OP riceve già il riepilogo delle modifiche,
  // la mail «Segnala a CAR» va solo a chi scegli tu.
  const toggleSegnalaCar = () => setSegnalaCar(!segnalaCar);
  const stessaPersona = (a, b) => normalizeIdentity(a) === normalizeIdentity(b);
  const isCarDellOp = nome => carDellOp.some(n => stessaPersona(n, nome));
  const toggleCarScelto = nome => setCarScelti(prev => prev.some(n => stessaPersona(n, nome)) ? prev.filter(n => !stessaPersona(n, nome)) : [...prev, nome]);

  // Preselezione da ?op= (promemoria in dashboard, mail).
  const initialOpApplied = useRef(false);
  useEffect(() => {
    if (initialOpApplied.current || !ordini.length) return;
    initialOpApplied.current = true;
    const found = INITIAL_OP ? ordini.find(o => String(o.id || "").trim().toLowerCase() === INITIAL_OP) : null;
    const target = found || filteredOrdini[0];
    if (target) setSelectedOpKey(opKey(target));
    if (found && isMobile) setMobilePanel("serie");
  }, [ordini]);

  // ── Anomalie dell'OP ──
  const soloDiQui = soloDi && soloDi.opKey === opKey(op) ? soloDi : null;
  const anomalieDiChi = soloDiQui ? anomalie.filter(a => a.autore_id === soloDiQui.id) : anomalie;
  const filteredSeriali = useMemo(() => {
    const q = searchSn.trim().toLowerCase();
    return anomalie.filter(a => {
      if (soloDiQui && a.autore_id !== soloDiQui.id) return false;
      if (pageFilter === "in_carico" && !mostraTutte && !a.in_carico_a_me) return false;
      // «Per stato» ha già il gruppo «Da decidere»: il filtro vale solo «Per S/N».
      if (raggruppa === "sn" && snFilter === "da_decidere" && !isDaDecidere(a)) return false;
      if (!q) return true;
      // Codice «AN-00123», «an123», «#123» o «123»: cerca per numero dell'anomalia.
      const m = /^(?:an-?|#)\s*0*(\d+)$/i.exec(q);
      if (m && String(a.local_id) === m[1]) return true;
      return [a.sn, a.blocco_label, a.testo, a.desc, a.fase, a.avanzamento, a.inserita_da, a.controllo_operatore, a.local_id && codiceAnomalia(a.local_id).toLowerCase()].some(v => String(v || "").toLowerCase().includes(q));
    });
  }, [anomalie, searchSn, snFilter, raggruppa, pageFilter, mostraTutte, soloDiQui]);
  const nInCarico = useMemo(() => anomalie.filter(a => a.in_carico_a_me).length, [anomalie]);
  const fasiOp = useMemo(() => fasiDellOp(anomalie, op.car), [anomalie, op.car]);
  const gruppiAnomalie = useMemo(() => raggruppaAnomalie(filteredSeriali, raggruppa, fasiOp), [filteredSeriali, raggruppa, fasiOp]);
  // Ordine di «precedente/successiva»: quello dei gruppi a video.
  const ordineVisibile = useMemo(() => gruppiAnomalie.flatMap(g => g.items), [gruppiAnomalie]);
  const nDaDecidere = useMemo(() => anomalie.filter(isDaDecidere).length, [anomalie]);
  const sn = useMemo(() => anomalie.find(a => a.item_id === selectedSnId) || {}, [anomalie, selectedSnId]);
  // Dopo «sn» (TDZ): la chiusura con «Segnalare…» dipende da «Segnalato…».
  const chiudereAuto = shouldAutoClose(aprireRdc, avanzamento, rdcNum, segnalare, segnalati.cliente, terzista, segnalati.terzista, richiestaAperta(sn), sn.risposte) && !compitoAperto(sn);
  const chiudere = chiudereAuto || chiudiManuale && CC_PUO_CHIUDERE;
  // La qualità aspetta una risposta dal capocommessa: le note possono valere come risposta.
  const puoRispondereCc = richiestaAperta(sn, "cc") && (sn.ruoli_risposta || []).includes("cc");
  const etichettaPassa = v => {
    if (!v) return "";
    if (v.startsWith("persona:")) {
      const id = v.slice(8);
      const p = (personePassa || []).find(x => String(x.id) === id);
      return p && p.nome || sn.passa_a === v && sn.passa_a_nome || "persona indicata";
    }
    if (v === "ruolo:car_op" && sn.fase_car) return `CAR della fase · ${sn.fase_car}`;
    if (v === "ruolo:car_op") return `CAR dell'OP${op.car ? ` · ${op.car}` : ""}`;
    if (v === "ruolo:cc") return `Capocommessa${op.capo ? ` · ${op.capo}` : ""}`;
    if (v === "ruolo:controllore") return `Controllore${sn.controllo_operatore ? ` · ${sn.controllo_operatore}` : ""}`;
    return (PASSA_A_RUOLI.find(([k]) => k === v) || [, ""])[1];
  };
  // «In attesa di ulteriori informazioni»: dalla qualità rimanda al capocommessa; scelta dal
  // capocommessa serve sapere a chi chiede, altrimenti resta a lui e nessuno lo sa.
  const infoAttesa = normalizeChoice(avanzamento) === AVANZAMENTO_INFO_RICHIESTE;
  const infoDaQualita = infoAttesa && CAN_QUALITA && !peopleMatchCurrentUser(op.capo);
  const infoSenzaChi = infoAttesa && !infoDaQualita && !chiudere && !passaA && !richiestaAperta(sn);
  const caricaPersonePassa = () => {
    if (personePassa !== null) return;
    setPersonePassa([]);
    fetch(API.incaricato_persone, {
      credentials: "same-origin"
    }).then(r => r.json().then(d => {
      if (!r.ok || d.success === false) throw new Error(d.error || `HTTP ${r.status}`);
      setPersonePassa(d.persone || []);
    })).catch(e => {
      setPersonePassa(null);
      flash({
        ok: false,
        text: "Elenco persone non caricato: " + e.message
      }, 6000);
    });
  };
  useEffect(() => {
    if (String(passaA).startsWith("persona:")) caricaPersonePassa();
  }, [passaA]);
  // «Chiudi l'anomalia» / «Segnala e chiudi» sono scelte di «Poi passa a».
  const scegliPassa = v => {
    setPassaToccato(true);
    if (v === "chiudi") {
      setChiudiManuale(true);
      setSegnalati(prev => ({
        cliente: prev.cliente || segnalare,
        terzista: prev.terzista || terzista
      }));
      setPassaA("chiudi");
      return;
    }
    if (passaA === "chiudi") setChiudiManuale(false);
    setPassaA(v);
  };
  // Decisione qualità: valori dell'anomalia aperta (dopo «sn», TDZ).
  useEffect(() => {
    setQNum(sn.numero_rdc || "");
    setQAv(sn.avanzamento_qualita || "");
    setQNote(sn.note_qualita || "");
    setQSeg({
      cliente: !!sn.segnalato_cliente,
      terzista: !!sn.segnalato_terzista
    });
    setQRisp({
      cliente: "",
      terzista: ""
    });
  }, [sn.item_id, sn.numero_rdc, sn.avanzamento_qualita, sn.note_qualita, sn.segnalato_cliente, sn.segnalato_terzista]);
  useEffect(() => {
    setQAmbito("solo");
    setQScelte([]);
    setQIncludi(false);
    setQCosa("tutto");
    setQRiep(null);
  }, [sn.item_id]);
  const puoQualita = !!sn.local_id && (CAN_QUALITA || !!sn.qualita_mia) && !sn.chiudere;
  const qCosaVale = sn.aprire_rdc ? qCosa : "tutto";
  const testoDi = v => String(v || "").trim();
  const qGia = x => qCosaVale === "rdc" ? !!testoDi(x.numero_rdc) && testoDi(x.numero_rdc) !== testoDi(qNum) : !!(testoDi(x.avanzamento_qualita) || testoDi(x.note_qualita) || testoDi(x.numero_rdc));
  const qPossibili = anomalie.filter(x => puoQualita && x.item_id !== sn.item_id && !x.chiudere && (CAN_QUALITA || x.qualita_mia) && (qCosaVale !== "rdc" || x.aprire_rdc));
  const qGiaFatte = qPossibili.filter(qGia).length;
  const qAltre = qPossibili.filter(x => qIncludi || !qGia(x));
  const pezziDi = x => (x.pezzi_sn && x.pezzi_sn.length ? x.pezzi_sn : [x.sn]).filter(Boolean).map(v => String(v).toLowerCase());
  const mieiPezzi = new Set(pezziDi(sn));
  const qStessoSn = qAltre.filter(x => pezziDi(x).some(v => mieiPezzi.has(v)));
  const qBersagli = qAmbito === "sn" ? qStessoSn : qAmbito === "op" ? qAltre : qAmbito === "mano" ? qAltre.filter(x => qScelte.includes(x.item_id)) : [];
  // Si chiude da sola al salvataggio della qualità? Per l'anomalia aperta e per le altre a cui si applica.
  const chiudeQualita = x => {
    if (x.chiudere || compitoAperto(x)) return false;
    const questa = x.item_id === sn.item_id;
    const seg = chi => questa ? qSeg[chi] : !!x[`segnalato_${chi}`] || qCosaVale === "tutto" && qSeg[chi];
    const risposta = questa && DESTINATARI.some(d => ruoloSegnalato(sn, d.chi) === "qualita" && !!sn[`segnalato_${d.chi}`] && normalizeChoice(sn.avanzamento).toLowerCase() === AVANZAMENTO_RISPOSTA[d.chi].toLowerCase() && qRisp[d.chi].trim());
    return shouldAutoClose(!!x.aprire_rdc, risposta ? "In attesa" : x.avanzamento, questa ? qNum : testoDi(qNum) || x.numero_rdc, !!x.segnalare, seg("cliente"), !!x.segnala_terzista, seg("terzista"), richiestaAperta(x), x.risposte) && !(x.serve_azione && !x.aprire_rdc);
  };
  const posizione = ordineVisibile.findIndex(a => a.item_id === sn.item_id);
  const isSelectedClosed = Boolean(sn.chiudere);
  const canEditSelected = canEditCurrentOp && !isSelectedClosed && !!sn.item_id;
  useEffect(() => {
    clearForm();
    setSelectedSnId("");
    if (!op || !op.item_id) {
      setAnomalie([]);
      return undefined;
    }
    // Una risposta arrivata dopo un cambio di OP va scartata: altrimenti l'elenco
    // mostrerebbe le anomalie di un altro OP sotto l'intestazione di questo, e un
    // salvataggio scriverebbe l'OP sbagliato sulla riga.
    let alive = true;
    setAnomalie([]);
    setLoadingAnom(true);
    fetch(`${API.anomalie}?op_item_id=${encodeURIComponent(op.item_id)}&op_id=${encodeURIComponent(op.id || "")}`, {
      credentials: "same-origin"
    }).then(r => readJsonOrThrow(r, "Caricamento anomalie")).then(data => {
      if (!alive) return;
      const list = Array.isArray(data) ? data : [];
      setAnomalie(list);
      // Si apre l'anomalia chiesta dal registro, altrimenti la prima che aspetta.
      const chiesta = daAprireRef.current && list.find(a => String(a.local_id) === String(daAprireRef.current));
      daAprireRef.current = null;
      const sue = soloDi && soloDi.opKey === opKey(op) ? list.filter(a => a.autore_id === soloDi.id) : list;
      const first = chiesta || sue.find(a => a.in_carico_a_me) || sue.find(isDaDecidere) || sue.find(a => !a.chiudere);
      setSelectedSnId(first ? first.item_id : "");
      setLoadingAnom(false);
    }).catch(e => {
      if (alive) {
        console.error("Errore caricamento anomalie:", e);
        setLoadingAnom(false);
      }
    });
    return () => {
      alive = false;
    };
  }, [op.item_id]);
  // Stesso OP già aperto, scelto sotto un controllore: si passa a una sua anomalia.
  useEffect(() => {
    if (!soloDiQui || !anomalie.length || sn.autore_id === soloDiQui.id) return;
    const sue = anomalie.filter(a => a.autore_id === soloDiQui.id);
    const first = sue.find(isDaDecidere) || sue.find(a => !a.chiudere) || sue[0];
    if (first) setSelectedSnId(first.item_id);
  }, [soloDi]);

  // Valori «di partenza» della decisione: servono a capire se ci sono modifiche.
  const baseline = useMemo(() => {
    const opts = buildAvanzamentoOptions(!!sn.aprire_rdc, !!sn.aprire_rdc || !!sn.segnalare, !!sn.segnala_terzista);
    const av = sn.avanzamento || DEFAULT_AVANZAMENTO;
    return {
      desc: sn.desc || "",
      note: sn.note || "",
      pezziPrec: !!sn.pezzi_prec,
      aprireRdc: !!sn.aprire_rdc,
      rdcNum: sn.numero_rdc || "",
      segnalare: !!sn.segnalare,
      terzista: !!sn.segnala_terzista,
      dovePezzi: sn.dove_pezzi || "",
      segnalaCar: !!sn.segnala_car,
      carScelti: Array.isArray(sn.car_segnalati) ? sn.car_segnalati : [],
      avanzamento: opts.some(o => o.toLowerCase() === av.toLowerCase()) ? av : opts[0] || DEFAULT_AVANZAMENTO,
      risposte: Object.fromEntries((sn.descrizioni || []).map(d => [String(d.id), d.risposta || ""])),
      segnalati: {
        cliente: !!sn.segnalato_cliente,
        terzista: !!sn.segnalato_terzista
      },
      passaA: sn.passa_a || ""
    };
  }, [sn.passa_a, sn.item_id, sn.desc, sn.note, sn.pezzi_prec, sn.aprire_rdc, sn.numero_rdc, sn.segnalare, sn.segnala_terzista, sn.dove_pezzi, sn.segnala_car, sn.car_segnalati, sn.avanzamento, sn.descrizioni, sn.segnalato_cliente, sn.segnalato_terzista]);
  // In attesa di risposta la nota già mandata resta congelata (anche dal server).
  const notaCongelata = STATI_RISPOSTA.includes(statoCanonico(baseline.avanzamento)) && !!baseline.note.trim();
  useEffect(() => {
    if (!sn.item_id) {
      clearForm();
      return;
    }
    setCurrentItemId(sn.item_id);
    setCurrentLocalId(sn.local_id || null);
    setDesc(baseline.desc);
    setDescrizioneAnswers(baseline.risposte);
    setNote(baseline.note);
    setPezziPrec(baseline.pezziPrec);
    setAprireRdc(baseline.aprireRdc);
    setRdcNum(baseline.rdcNum);
    setSegnalare(baseline.segnalare);
    setTerzista(baseline.terzista);
    setDovePezzi(baseline.dovePezzi);
    setSegnalaCar(baseline.segnalaCar);
    setCarScelti(baseline.carScelti);
    setAvanzamento(baseline.avanzamento);
    setSegnalati(baseline.segnalati);
    setRisposte({
      cliente: "",
      terzista: ""
    });
    setChiudiManuale(false);
    setPassaA(baseline.passaA);
    setPassaToccato(false);
    resetAmbito();
    setEditDesc(false);
  }, [sn.item_id]);
  // «Poi passa a» segue l'avanzamento finché non lo si sceglie a mano.
  useEffect(() => {
    if (!sn.item_id || passaToccato) return;
    const comeSalvato = normalizeChoice(avanzamento).toLowerCase() === normalizeChoice(baseline.avanzamento).toLowerCase();
    setPassaA(comeSalvato && baseline.passaA ? baseline.passaA : propostaPassaA(avanzamento));
  }, [avanzamento, sn.item_id, baseline.passaA]);
  const dirty = !!sn.item_id && canEditSelected && (desc !== baseline.desc || note !== baseline.note || pezziPrec !== baseline.pezziPrec || aprireRdc !== baseline.aprireRdc || segnalare !== baseline.segnalare || terzista !== baseline.terzista || segnalaCar !== baseline.segnalaCar || segnalaCar && carScelti.join("|") !== baseline.carScelti.join("|") || aprireRdc && rdcNum !== baseline.rdcNum || normalizeChoice(avanzamento).toLowerCase() !== normalizeChoice(baseline.avanzamento).toLowerCase() || Object.keys(descrizioneAnswers).some(k => (descrizioneAnswers[k] || "") !== (baseline.risposte[k] || "")) || segnalare && segnalati.cliente !== baseline.segnalati.cliente || terzista && segnalati.terzista !== baseline.segnalati.terzista || DESTINATARI.some(d => !!(risposte[d.chi] || "").trim()) || chiudiManuale || passaToccato && passaA !== "chiudi" && passaA !== baseline.passaA);

  // Cambio di anomalia/OP con modifiche non salvate: si chiede cosa fare.
  const guard = action => {
    if (dirty) {
      setPendingNav(() => action);
      return;
    }
    action();
  };
  const selectSn = a => guard(() => {
    setSelectedSnId(a.item_id);
    if (isMobile) setMobilePanel("dettaglio");
  });
  const selectOp = (o, contr) => guard(() => {
    setSoloDi(contr ? {
      opKey: opKey(o),
      id: contr.id,
      nome: contr.nome
    } : null);
    setSelectedOpKey(opKey(o));
    if (isMobile) setMobilePanel("serie");
  });
  const avviaClona = o => guard(() => {
    setSelectedOpKey(opKey(o));
    setClona({
      opKey: opKey(o),
      ids: []
    });
    if (isMobile) setMobilePanel("serie");
  });
  const clonaIds = clona && clona.opKey === opKey(op) ? clona.ids : null;
  const toggleClona = (ids, on) => setClona(prev => {
    if (!prev) return prev;
    const resto = prev.ids.filter(x => !ids.includes(x));
    return {
      ...prev,
      ids: on ? [...resto, ...ids] : resto
    };
  });
  const continuaClona = () => {
    if (!clonaIds || !clonaIds.length) return;
    // Stesso ordine dell'elenco, così i blocchi arrivano come li vedi qui.
    const ordinati = anomalie.map(a => a.local_id).filter(x => clonaIds.includes(x));
    window.location.href = `/gestione-anomalie/nuova-segnalazione?clona_da=${encodeURIComponent(op.id)}&anomalie=${ordinati.join(",")}`;
  };
  const vaiA = delta => {
    if (posizione < 0) return;
    const target = ordineVisibile[posizione + delta];
    if (target) selectSn(target);
  };

  // Altre anomalie aperte dello stesso blocco di seriali.
  // Altre anomalie aperte dell'OP; con «includi già decise» spento, solo quelle da decidere.
  const altreAperte = useMemo(() => anomalie.filter(x => x.item_id !== sn.item_id && !x.chiudere && (includiDecise || isDaDecidere(x))), [anomalie, sn && sn.item_id, includiDecise]);
  const stessoBlocco = useMemo(() => sn && sn.blocco_id ? altreAperte.filter(x => x.blocco_id === sn.blocco_id) : [], [altreAperte, sn && sn.blocco_id]);
  const giaDecise = useMemo(() => anomalie.filter(x => x.item_id !== sn.item_id && !x.chiudere && !isDaDecidere(x)).length, [anomalie, sn && sn.item_id]);
  const bersagli = useMemo(() => {
    if (ambito === "blocco") return stessoBlocco;
    if (ambito === "op") return altreAperte;
    if (ambito === "mano") return altreAperte.filter(x => scelteMano.includes(x.item_id));
    return [];
  }, [ambito, stessoBlocco, altreAperte, scelteMano]);
  // Su una «Azione di recupero» senza azione effettuata la chiusura non è ammessa:
  // la decisione si applica, l'anomalia resta aperta.
  // «Segnalato…» vale anche per loro: è la stessa decisione.
  const chiudeBersaglio = x => (chiudiManuale && CC_PUO_CHIUDERE || shouldAutoClose(aprireRdc, avanzamento, x.numero_rdc || "", segnalare, segnalati.cliente, terzista, segnalati.terzista, richiestaAperta(x), x.risposte) && !compitoAperto(x)) && !(x.serve_azione && !aprireRdc);
  const gruppiPerSn = lista => {
    const out = [];
    lista.forEach(x => {
      const chiave = x.blocco_id ? `b${x.blocco_id}` : `s${x.sn}`;
      let g = out.find(y => y.chiave === chiave);
      if (!g) {
        g = {
          chiave,
          titolo: x.blocco_label || x.sn || "—",
          righe: []
        };
        out.push(g);
      }
      g.righe.push(x);
    });
    return out;
  };

  // ── Allegati ──
  const attachmentsFor = useRef(null);
  const loadAttachments = async localId => {
    attachmentsFor.current = localId;
    setAllegatiDi(null);
    setAttachments([]);
    setRemovedAttachments([]);
    setShowRemoved(false);
    if (!localId) return;
    setLoadingAttachments(true);
    try {
      const r = await fetch(`${API.allegati_list}?local_id=${encodeURIComponent(localId)}`, {
        credentials: "same-origin"
      });
      const d = await readJsonOrThrow(r, "Allegati");
      if (attachmentsFor.current !== localId) return;
      if (!r.ok || !d.success) throw new Error(d.error || "Errore caricamento allegati");
      setAttachments(Array.isArray(d.attachments) ? d.attachments : []);
      setRemovedAttachments(Array.isArray(d.removed) ? d.removed : []);
    } catch (e) {
      setAttachments([]);
      flash({
        ok: false,
        text: "Errore allegati: " + e.message
      });
    }
    if (attachmentsFor.current === localId) setAllegatiDi(localId);
    setLoadingAttachments(false);
  };
  useEffect(() => {
    loadAttachments(currentLocalId);
  }, [currentLocalId]);
  const uploadFiles = async (files, ambito = "") => {
    if (!files.length) return;
    if (!(ambito === "qualita" ? CAN_QUALITA || sn.qualita_mia : canEditCurrentOp)) {
      flash({
        ok: false,
        text: "Permesso negato: non puoi caricare allegati qui"
      });
      return;
    }
    if (!currentLocalId) {
      flash({
        ok: false,
        text: "Seleziona un'anomalia salvata per caricare allegati."
      });
      return;
    }
    setUploadingAttachments(true);
    try {
      const form = new FormData();
      form.append("local_id", String(currentLocalId));
      files.forEach(f => form.append("files", f));
      if (ambito) form.append("ambito", ambito);
      const r = await fetch(API.allegati_upload, {
        method: "POST",
        headers: {
          "X-CSRFToken": getCsrfToken()
        },
        body: form,
        credentials: "same-origin"
      });
      const d = await readJsonOrThrow(r, "Upload allegati");
      if (Array.isArray(d.attachments)) setAttachments(d.attachments);
      if (Array.isArray(d.errors) && d.errors.length) flash({
        ok: false,
        text: "Upload parziale: " + d.errors.join(" | ")
      });else if (!r.ok) throw new Error(d.error || "Upload non riuscito");else flash({
        ok: true,
        text: `${files.length} allegat${files.length === 1 ? "o caricato" : "i caricati"}`
      });
    } catch (e) {
      flash({
        ok: false,
        text: "Errore upload allegati: " + e.message
      });
    }
    setUploadingAttachments(false);
  };

  // Allegati scelti in una finestra del flusso (risposta, compito, richiesta): si caricano
  // dopo il salvataggio, fra gli allegati dell'anomalia. Ritorna "" oppure il testo dell'errore.
  const caricaAllegatiPasso = async files => {
    if (!files || !files.length || !sn.local_id) return "";
    try {
      const form = new FormData();
      form.append("local_id", String(sn.local_id));
      files.forEach(f => form.append("files", f));
      const ambito = CAN_QUALITA || sn.qualita_mia ? "qualita" : canEditCurrentOp ? "decisione" : "";
      if (ambito) form.append("ambito", ambito);
      const r = await fetch(API.allegati_upload, {
        method: "POST",
        headers: {
          "X-CSRFToken": getCsrfToken()
        },
        body: form,
        credentials: "same-origin"
      });
      const d = await readJsonOrThrow(r, "Upload allegati");
      if (Array.isArray(d.attachments)) setAttachments(d.attachments);
      if (Array.isArray(d.errors) && d.errors.length) return d.errors.join(" | ");
      if (!r.ok) return d.error || "upload non riuscito";
      return "";
    } catch (e) {
      return e.message;
    }
  };
  const esitoAllegati = (files, errore) => !files || !files.length ? "" : errore ? ` · allegati non caricati: ${errore}` : ` · ${files.length} allegat${files.length === 1 ? "o" : "i"}`;
  // Campo «Allegati» delle finestre: elenco dei file scelti, con «togli».
  const campoAllegati = (files, onChange, etichetta = "Allegati") => /*#__PURE__*/React.createElement("div", {
    className: "ga-field ga-allega",
    tabIndex: 0,
    onDragOver: e => {
      e.preventDefault();
      e.stopPropagation();
      e.currentTarget.classList.add("is-over");
    },
    onDragLeave: e => {
      e.currentTarget.classList.remove("is-over");
    },
    onDrop: e => {
      e.preventDefault();
      e.stopPropagation();
      e.currentTarget.classList.remove("is-over");
      const nuovi = Array.from(e.dataTransfer.files || []);
      if (nuovi.length) onChange([...(files || []), ...nuovi]);
    },
    onPaste: e => {
      const nuovi = fileDaAppunti(e);
      if (nuovi.length) {
        e.preventDefault();
        onChange([...(files || []), ...nuovi]);
      }
    }
  }, /*#__PURE__*/React.createElement(FieldLabel, null, etichetta), /*#__PURE__*/React.createElement("label", {
    className: "ga-allega__scegli"
  }, /*#__PURE__*/React.createElement("input", {
    type: "file",
    multiple: true,
    hidden: true,
    accept: ALLEGATI_ACCEPT,
    onChange: e => {
      const nuovi = Array.from(e.target.files || []);
      e.target.value = "";
      onChange([...(files || []), ...nuovi]);
    }
  }), /*#__PURE__*/React.createElement("span", {
    className: "ga-btn ga-btn--ghost-dark ga-btn--xs"
  }, Ico.clip, " Scegli file\u2026"), /*#__PURE__*/React.createElement("span", {
    className: "ga-hint"
  }, "Trascina qui i file, oppure clicca qui e premi Ctrl+V: mail (.msg, .eml), foto, PDF, report. Finiscono fra gli allegati dell'anomalia")), (files || []).length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "ga-allega__lista"
  }, files.map((f, i) => /*#__PURE__*/React.createElement("span", {
    key: `${f.name}-${i}`,
    className: "ga-allega__file"
  }, f.name, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-allega__x",
    "aria-label": `Togli ${f.name}`,
    onClick: () => onChange(files.filter((_, j) => j !== i))
  }, "\xD7")))));
  const handleDeleteAttachment = async fileId => {
    setConfirmDelete(null);
    if (!currentLocalId || !fileId) return;
    try {
      const r = await fetch(API.allegati_delete, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken()
        },
        body: JSON.stringify({
          local_id: currentLocalId,
          file_id: fileId
        }),
        credentials: "same-origin"
      });
      const d = await readJsonOrThrow(r, "Elimina allegato");
      if (!r.ok || !d.success) throw new Error(d.error || "Eliminazione non riuscita");
      setAttachments(Array.isArray(d.attachments) ? d.attachments : []);
      setRemovedAttachments(Array.isArray(d.removed) ? d.removed : []);
      flash({
        ok: true,
        text: "Allegato tolto: lo ritrovi in «Allegati tolti» e puoi ripristinarlo"
      }, 6000);
    } catch (e) {
      flash({
        ok: false,
        text: "Errore eliminazione allegato: " + e.message
      });
    }
  };
  const handleRestoreAttachment = async fileId => {
    if (!currentLocalId || !fileId) return;
    try {
      const r = await fetch(API.allegati_ripristina, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken()
        },
        body: JSON.stringify({
          local_id: currentLocalId,
          file_id: fileId
        }),
        credentials: "same-origin"
      });
      const d = await readJsonOrThrow(r, "Ripristina allegato");
      if (!r.ok || !d.success) throw new Error(d.error || "Ripristino non riuscito");
      setAttachments(Array.isArray(d.attachments) ? d.attachments : []);
      setRemovedAttachments(Array.isArray(d.removed) ? d.removed : []);
      flash({
        ok: true,
        text: "Allegato ripristinato"
      });
    } catch (e) {
      flash({
        ok: false,
        text: "Errore ripristino allegato: " + e.message
      });
    }
  };
  const getAttachmentUrl = (fileId, forceDownload = false) => `${API.allegati_file}?local_id=${encodeURIComponent(currentLocalId)}&file_id=${encodeURIComponent(fileId)}${forceDownload ? "&download=1" : ""}`;
  const immagini = attachments.filter(f => f.is_image);
  // Gli allegati della decisione del capocommessa stanno nel suo riquadro.
  const attAnomalia = attachments.filter(f => !f.decisione && !f.qualita);
  const attDecisione = attachments.filter(f => f.decisione);
  const attQualita = attachments.filter(f => f.qualita);
  const renderAttGrid = list => /*#__PURE__*/React.createElement("div", {
    className: "ga-att__grid"
  }, list.map(file => /*#__PURE__*/React.createElement("div", {
    key: file.file_id,
    className: "ga-att__item",
    title: `${file.name} · ${formatBytes(file.size)}`
  }, file.is_image ? /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-att__thumb",
    onClick: () => setLightbox(file.file_id)
  }, /*#__PURE__*/React.createElement("img", {
    src: getAttachmentUrl(file.file_id),
    alt: file.name,
    loading: "lazy"
  })) : /*#__PURE__*/React.createElement("a", {
    className: "ga-att__thumb ga-att__thumb--file",
    href: getAttachmentUrl(file.file_id),
    target: "_blank",
    rel: "noopener"
  }, (fileExt(file.name).replace(".", "").toUpperCase() || "FILE").slice(0, 4)), /*#__PURE__*/React.createElement("div", {
    className: "ga-att__name"
  }, file.name), /*#__PURE__*/React.createElement("div", {
    className: "ga-att__acts"
  }, /*#__PURE__*/React.createElement("a", {
    href: getAttachmentUrl(file.file_id, true),
    title: "Scarica"
  }, "Scarica"), canEditCurrentOp && (confirmDelete === file.file_id ? /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "is-danger",
    onClick: () => handleDeleteAttachment(file.file_id)
  }, "Conferma") : /*#__PURE__*/React.createElement("button", {
    type: "button",
    onClick: () => setConfirmDelete(file.file_id)
  }, "Elimina"))))));
  const lightboxIdx = immagini.findIndex(f => f.file_id === lightbox);
  // Foto in sequenza: oltre l'ultima foto la lightbox passa all'anomalia
  // successiva dell'elenco a video (saltando quelle senza foto), oltre la
  // prima alla precedente. A fine elenco torna all'anomalia di partenza.
  const chiudiFoto = () => {
    setLightbox(null);
    setFotoAttesa(null);
  };
  const fotoAnomalia = (dir, da, origine) => {
    const target = ordineVisibile[da + dir];
    if (!target) {
      setFotoAttesa(null);
      setLightbox(null);
      if (origine && origine !== selectedSnId) setSelectedSnId(origine);
      flash({
        ok: true,
        text: dir > 0 ? "Nessun'altra anomalia con foto dopo questa." : "Nessun'altra anomalia con foto prima di questa."
      });
      return;
    }
    // Modifiche non salvate: si chiude la lightbox e decide il solito avviso.
    if (dirty) {
      chiudiFoto();
      selectSn(target);
      return;
    }
    if (!target.local_id) {
      fotoAnomalia(dir, da + dir, origine);
      return;
    }
    setFotoAttesa({
      dir,
      localId: target.local_id,
      idx: da + dir,
      origine
    });
    setSelectedSnId(target.item_id);
  };
  const fotoSpostata = dir => {
    const foto = immagini[lightboxIdx + dir];
    if (foto) setLightbox(foto.file_id);else if (posizione >= 0) fotoAnomalia(dir, posizione, sn.item_id);
  };
  useEffect(() => {
    if (!fotoAttesa || allegatiDi !== fotoAttesa.localId) return;
    const foto = attachments.filter(f => f.is_image);
    if (foto.length) {
      setLightbox((fotoAttesa.dir > 0 ? foto[0] : foto[foto.length - 1]).file_id);
      setFotoAttesa(null);
    } else fotoAnomalia(fotoAttesa.dir, fotoAttesa.idx, fotoAttesa.origine);
  }, [allegatiDi, fotoAttesa]);

  // ── Salvataggio ──
  const handleSave = async (confermato = false, prossima = false) => {
    if (!op.id || op.id === "—") {
      flash({
        ok: false,
        text: "Seleziona un ordine prima di salvare"
      });
      return false;
    }
    if (!canEditCurrentOp) {
      flash({
        ok: false,
        text: "Permesso negato: non puoi modificare questo OP"
      });
      return false;
    }
    if (isSelectedClosed) {
      flash({
        ok: false,
        text: "Anomalia chiusa: in sola lettura"
      });
      return false;
    }
    if (!currentItemId) {
      flash({
        ok: false,
        text: "Seleziona un'anomalia"
      });
      return false;
    }
    if (notaSenzaStato) {
      flash({
        ok: false,
        text: NOTA_STATO_MSG
      }, 7000);
      return false;
    }
    if (rispostaSenzaStato) {
      flash({
        ok: false,
        text: RISPOSTA_STATO_MSG
      }, 7000);
      return false;
    }
    if (infoSenzaChi) {
      flash({
        ok: false,
        text: "Scegli in «Poi passa a» a chi chiedere le informazioni."
      }, 7000);
      return false;
    }
    if (passaA === "persona:") {
      flash({
        ok: false,
        text: "«Poi passa a»: scegli la persona."
      }, 6000);
      return false;
    }
    if (ambito === "mano" && !bersagli.length) {
      flash({
        ok: false,
        text: "Scegli almeno un'altra anomalia, oppure «Solo questa»."
      }, 6000);
      return false;
    }
    if (bersagli.length && !confermato) {
      setRiepilogo({
        prossima
      });
      return false;
    }
    const passaInvio = passaA === "chiudi" ? "" : passaA;
    setSaving(true);
    let ok = false;
    try {
      const r = await fetch(API.salva, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken()
        },
        body: JSON.stringify({
          item_id: currentItemId,
          op_id: op.id,
          sn: sn.sn || "",
          desc,
          descrizioni_risposte: descrizioneAnswers,
          note,
          pezzi_prec: pezziPrec,
          aprire_rdc: aprireRdc,
          segnalare,
          segnala_terzista: terzista,
          segnala_car: segnalaCar,
          car_segnalati: segnalaCar ? carScelti : [],
          segnalato_cliente: segnalare && segnalati.cliente,
          segnalato_terzista: terzista && segnalati.terzista,
          risposta_cliente: segnalare ? risposte.cliente.trim() : "",
          risposta_terzista: terzista ? risposte.terzista.trim() : "",
          chiudi_manuale: chiudiManuale,
          chiudere,
          avanzamento,
          passa_a: passaInvio
        }),
        credentials: "same-origin"
      });
      const data = await readJsonOrThrow(r, "Salvataggio anomalia");
      if (!data.success) throw new Error(data.error || "risposta non valida");
      ok = true;
      const oraIt = new Date().toLocaleString("it-IT", {
        day: "2-digit",
        month: "2-digit",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit"
      }).replace(",", "");
      // «Segnalato»: resta quello già registrato (data e autore); uno nuovo vale da adesso.
      const segnalatoDi = (chi, richiesto, prima) => richiesto && segnalati[chi] ? prima || {
        il: oraIt,
        da: ""
      } : richiesto ? null : prima || null;
      const segnalatiSalvati = x => ({
        segnalato_cliente: segnalatoDi("cliente", segnalare, x.segnalato_cliente),
        segnalato_terzista: segnalatoDi("terzista", terzista, x.segnalato_terzista)
      });
      const aggiornato = {
        desc,
        note: notaCongelata ? baseline.note : note,
        pezzi_prec: pezziPrec,
        aprire_rdc: aprireRdc,
        segnalare,
        segnala_terzista: terzista,
        segnala_car: segnalaCar && carScelti.length > 0,
        car_segnalati: segnalaCar ? carScelti : [],
        chiudere,
        avanzamento,
        ...segnalatiSalvati(sn),
        passa_a: chiudere ? "" : passaInvio,
        passa_a_nome: chiudere ? "" : etichettaPassa(passaInvio),
        descrizioni: (sn.descrizioni || []).map(d => ({
          ...d,
          risposta: descrizioneAnswers[String(d.id)] || ""
        }))
      };
      setAnomalie(prev => prev.map(a => a.item_id === currentItemId ? {
        ...a,
        ...aggiornato
      } : a));
      setRisposte({
        cliente: "",
        terzista: ""
      });
      setChiudiManuale(false);
      setPassaToccato(false);
      setVersioneEsiti(v => v + 1);
      let testo = chiudere ? "Decisione salvata · anomalia chiusa" : "Decisione salvata";
      if (!chiudere && passaInvio) testo += ` · passa a ${etichettaPassa(passaInvio)}`;
      if (bersagli.length) {
        let n = 0;
        const errori = [];
        for (const f of bersagli) {
          const chiudeF = chiudeBersaglio(f);
          try {
            const rf = await fetch(API.salva, {
              method: "POST",
              headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": getCsrfToken()
              },
              body: JSON.stringify({
                item_id: f.item_id,
                op_id: op.id,
                sn: f.sn || "",
                desc: f.desc || "",
                note,
                pezzi_prec: !!f.pezzi_prec,
                aprire_rdc: aprireRdc,
                segnalare,
                segnala_terzista: terzista,
                chiudere: chiudeF,
                avanzamento,
                segnalato_cliente: segnalare && segnalati.cliente,
                segnalato_terzista: terzista && segnalati.terzista,
                chiudi_manuale: chiudiManuale,
                passa_a: passaInvio
              }),
              credentials: "same-origin"
            });
            const df = await readJsonOrThrow(rf, "Salvataggio anomalia");
            if (!df.success) throw new Error(df.error || "errore");
            n += 1;
            setAnomalie(prev => prev.map(a => a.item_id === f.item_id ? {
              ...a,
              note,
              aprire_rdc: aprireRdc,
              segnalare,
              segnala_terzista: terzista,
              chiudere: chiudeF,
              avanzamento,
              ...segnalatiSalvati(a)
            } : a));
          } catch (err) {
            errori.push(`${codiceAnomalia(f.local_id)}: ${err.message}`);
          }
        }
        resetAmbito();
        if (errori.length) {
          flash({
            ok: false,
            text: `Salvata; delle altre ${n} aggiornate e ${errori.length} no (${errori.join("; ")})`
          }, 8000);
          testo = "";
        } else {
          testo += ` · applicata anche ad altr${n === 1 ? "a" : "e"} ${n}`;
        }
      }
      if (testo) flash({
        ok: true,
        text: testo
      });
      loadOrdini();
      caricaCoda();
    } catch (e) {
      flash({
        ok: false,
        text: "Errore: " + e.message
      }, 7000);
    }
    setSaving(false);
    return ok;
  };

  // La prossima è la successiva in elenco ancora da decidere (o la successiva aperta).
  const trovaProssima = (escluse = []) => {
    const via = new Set([sn.item_id, ...escluse]);
    const dopo = ordineVisibile.slice(posizione + 1);
    return dopo.find(a => isDaDecidere(a) && !via.has(a.item_id)) || ordineVisibile.find(a => isDaDecidere(a) && !via.has(a.item_id)) || dopo.find(a => !a.chiudere && !via.has(a.item_id));
  };
  const salvaEProssima = async () => {
    const prossima = trovaProssima(bersagli.map(x => x.item_id));
    if (!(await handleSave(false, true))) return;
    vaiAllaProssima(prossima);
  };
  const vaiAllaProssima = prossima => {
    if (prossima) setSelectedSnId(prossima.item_id);else flash({
      ok: true,
      text: "Decisione salvata · nessun'altra anomalia da decidere su questo OP"
    });
  };
  const annullaModifiche = () => {
    setDesc(baseline.desc);
    setNote(baseline.note);
    setPezziPrec(baseline.pezziPrec);
    setAprireRdc(baseline.aprireRdc);
    setRdcNum(baseline.rdcNum);
    setSegnalare(baseline.segnalare);
    setTerzista(baseline.terzista);
    setDovePezzi(baseline.dovePezzi);
    setSegnalaCar(baseline.segnalaCar);
    setCarScelti(baseline.carScelti);
    setAvanzamento(baseline.avanzamento);
    setDescrizioneAnswers(baseline.risposte);
    setEditDesc(false);
    setSegnalati(baseline.segnalati);
    setRisposte({
      cliente: "",
      terzista: ""
    });
    setChiudiManuale(false);
  };

  // ── Decisione qualità ──
  const postJson = async (url, body, label) => {
    const r = await fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCsrfToken()
      },
      body: JSON.stringify(body)
    });
    const d = await readJsonOrThrow(r, label);
    if (!r.ok || !d.success) throw new Error(d.error || `HTTP ${r.status}`);
    return d;
  };
  const aggiornaSn = campi => setAnomalie(prev => prev.map(a => a.item_id === sn.item_id ? {
    ...a,
    ...campi
  } : a));
  // ── Conversazione dell'OP ──
  const [chat, setChat] = useState(null); // payload dell'OP aperto
  const [chatErrore, setChatErrore] = useState("");
  const [chatLivello, setChatLivello] = useState("an");
  const [chatRichiesta, setChatRichiesta] = useState(null); // { modo, a } | { cita }: cosa preparare nel riquadro
  const [chatVista, setChatVistaState] = useState(() => leggiPref(PREF_CHAT_VISTA, "elenco") === "chat" ? "chat" : "elenco");
  const setChatVista = v => {
    setChatVistaState(v);
    scriviPref(PREF_CHAT_VISTA, v);
  };
  const chatOp = op.id && op.id !== "—" ? op.id : "";
  const chatOpRef = useRef("");
  const caricaChat = () => {
    const quale = chatOp;
    if (!quale) return;
    fetch(`${API.conversazione}?op_id=${encodeURIComponent(quale)}`, {
      credentials: "same-origin"
    }).then(r => readJsonOrThrow(r, "Conversazione").then(d => {
      if (!r.ok || !d.success) throw new Error(d.error || `HTTP ${r.status}`);
      return d;
    }))
    // Risposta di un OP che nel frattempo non è più quello aperto: si butta.
    .then(d => {
      if (chatOpRef.current === quale) {
        setChat(d);
        setChatErrore("");
      }
    }).catch(e => {
      if (chatOpRef.current === quale) setChatErrore(e.message);
    });
  };
  useEffect(() => {
    chatOpRef.current = chatOp;
    setChat(null);
    setChatErrore("");
    if (!chatOp) return undefined;
    caricaChat();
    const t = setInterval(() => {
      if (!document.hidden) caricaChat();
    }, 60000);
    return () => clearInterval(t);
  }, [chatOp]);
  // Dopo un salvataggio, una domanda o una risposta la conversazione si aggiorna da sola.
  const chatFirma = anomalie.map(a => [a.local_id, a.modified || "", a.chiudere ? 1 : 0, (a.richieste_info || []).map(r => r.aperta ? 1 : 0).join(""), (a.compiti || []).map(c => c.aperto ? 1 : 0).join("")].join(":")).join("|");
  const chatFirmaRef = useRef("");
  useEffect(() => {
    const prima = chatFirmaRef.current;
    chatFirmaRef.current = chatFirma;
    if (prima && chatFirma && prima !== chatFirma) caricaChat();
  }, [chatFirma]);
  const chatLetto = max => {
    const k = id => id ? String(id) : "op";
    setChat(c => {
      if (!c) return c;
      const voci = c.voci.map(v => v.nuovo && v.id <= (max[k(v.anomalia_id)] || 0) ? {
        ...v,
        nuovo: false
      } : v);
      const conta = id => voci.filter(v => v.nuovo && k(v.anomalia_id) === k(id)).length;
      return {
        ...c,
        voci,
        threads: c.threads.map(x => ({
          ...x,
          non_letti: conta(x.anomalia_id)
        })),
        non_letti: voci.filter(v => v.nuovo).length
      };
    });
    postJson(`${API.conversazione}/letto`, {
      op_id: chatOp,
      letti: max
    }, "Letto").catch(() => {});
  };
  const chatInviato = voce => {
    setChat(c => c && voce ? {
      ...c,
      voci: [...c.voci, voce]
    } : c);
    caricaChat();
    if (voce && voce.file && voce.file.length && String(voce.anomalia_id) === String(sn.local_id)) loadAttachments(sn.local_id);
  };
  const nonLettiDi = id => {
    const x = chat && chat.threads.find(y => String(y.anomalia_id) === String(id));
    return x ? x.non_letti : 0;
  };
  const chatApriAnomalia = id => {
    const a = anomalie.find(x => String(x.local_id) === String(id));
    if (a && a.item_id !== sn.item_id) guard(() => {
      setSelectedSnId(a.item_id);
      setChatLivello("an");
    });else setChatLivello("an");
  };
  // Riga grigia → sezione del dettaglio: la apre, ci scorre sopra e la evidenzia.
  const chatVaiRef = useRef(null);
  const mostraSezione = sez => {
    if (sezChiusa(sez)) toggleSez(sez);
    setTimeout(() => {
      const el = document.querySelector(`.ga-det__body [data-sez="${sez}"]`);
      if (!el) return;
      el.scrollIntoView({
        block: "start",
        behavior: "smooth"
      });
      el.classList.add("cv-lampo");
      setTimeout(() => el.classList.remove("cv-lampo"), 2200);
    }, 120);
  };
  const chatVai = v => {
    if (isMobile) setMobilePanel("dettaglio");else if (chatSopra) toggleColonna("chat");
    if (String(v.anomalia_id) === String(sn.local_id)) {
      mostraSezione(v.sez);
      return;
    }
    const a = anomalie.find(x => String(x.local_id) === String(v.anomalia_id));
    if (a) guard(() => {
      chatVaiRef.current = v;
      setSelectedSnId(a.item_id);
    });
  };
  useEffect(() => {
    const v = chatVaiRef.current;
    if (v && String(v.anomalia_id) === String(sn.local_id)) {
      chatVaiRef.current = null;
      mostraSezione(v.sez);
    }
  }, [sn.local_id]);
  const oraBreve = () => new Date().toLocaleString("it-IT", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit"
  }).replace(",", "");
  // Le altre anomalie: un campo vuoto qui non cancella quello che hanno già.
  const corpoQualita = (x, chiudi) => {
    const num = testoDi(qNum);
    if (qCosaVale === "rdc") return {
      local_id: x.local_id,
      numero_rdc: num
    };
    return {
      local_id: x.local_id,
      chiudi,
      ...(qAv ? {
        avanzamento_qualita: qAv
      } : {}),
      ...(testoDi(qNote) ? {
        note_qualita: qNote
      } : {}),
      ...(x.aprire_rdc && num ? {
        numero_rdc: num
      } : {}),
      ...(x.segnalare && qSeg.cliente ? {
        segnalato_cliente: true
      } : {}),
      ...(x.segnala_terzista && qSeg.terzista ? {
        segnalato_terzista: true
      } : {})
    };
  };
  const salvaQualita = async (chiudi = false, confermato = false) => {
    if (!sn.local_id || qBusy) return;
    if (qAmbito !== "solo" && !qBersagli.length) {
      flash({
        ok: false,
        text: "Scegli almeno un'altra anomalia, oppure «Solo questa»."
      }, 6000);
      return;
    }
    if (qBersagli.length && qCosaVale === "rdc" && !testoDi(qNum)) {
      flash({
        ok: false,
        text: "Scrivi il numero RDC da applicare."
      }, 6000);
      return;
    }
    if (qBersagli.length && !confermato) {
      setQRiep({
        chiudi
      });
      return;
    }
    const altre = qBersagli;
    setQBusy(true);
    try {
      const body = {
        local_id: sn.local_id,
        avanzamento_qualita: qAv,
        note_qualita: qNote,
        chiudi
      };
      if (sn.aprire_rdc) body.numero_rdc = qNum;
      if (sn.segnalare) {
        body.segnalato_cliente = qSeg.cliente;
        body.risposta_cliente = qRisp.cliente.trim();
      }
      if (sn.segnala_terzista) {
        body.segnalato_terzista = qSeg.terzista;
        body.risposta_terzista = qRisp.terzista.trim();
      }
      const d = await postJson(API.qualita_salva, body, "Decisione qualità");
      const segnalatoNuovo = chi => qSeg[chi] ? sn[`segnalato_${chi}`] || {
        il: oraBreve(),
        da: CURRENT_USER_NAME,
        ruolo: "qualita"
      } : null;
      aggiornaSn({
        numero_rdc: d.numero_rdc || "",
        avanzamento_qualita: qAv,
        note_qualita: qNote,
        chiudere: !!d.chiusa,
        avanzamento: d.avanzamento || sn.avanzamento,
        qualita_da: CURRENT_USER_NAME,
        qualita_il: oraBreve(),
        ...(sn.segnalare ? {
          segnalato_cliente: segnalatoNuovo("cliente")
        } : {}),
        ...(sn.segnala_terzista ? {
          segnalato_terzista: segnalatoNuovo("terzista")
        } : {}),
        ...(d.chiusa ? {
          can_riaprire: true,
          in_carico_a_me: false
        } : {})
      });
      setQRisp({
        cliente: "",
        terzista: ""
      });
      setVersioneEsiti(v => v + 1);
      let fatte = 0;
      const errori = [];
      for (const x of altre) {
        const corpo = corpoQualita(x, chiudi);
        try {
          const dx = await postJson(API.qualita_salva, corpo, "Decisione qualità");
          fatte += 1;
          const ora = {
            il: oraBreve(),
            da: CURRENT_USER_NAME,
            ruolo: "qualita"
          };
          setAnomalie(prev => prev.map(a => a.item_id === x.item_id ? {
            ...a,
            numero_rdc: dx.numero_rdc || "",
            chiudere: !!dx.chiusa,
            avanzamento: dx.avanzamento || a.avanzamento,
            qualita_da: CURRENT_USER_NAME,
            qualita_il: ora.il,
            ...(corpo.avanzamento_qualita ? {
              avanzamento_qualita: corpo.avanzamento_qualita
            } : {}),
            ...(corpo.note_qualita ? {
              note_qualita: corpo.note_qualita
            } : {}),
            ...(corpo.segnalato_cliente ? {
              segnalato_cliente: a.segnalato_cliente || ora
            } : {}),
            ...(corpo.segnalato_terzista ? {
              segnalato_terzista: a.segnalato_terzista || ora
            } : {}),
            ...(dx.chiusa ? {
              can_riaprire: true,
              in_carico_a_me: false
            } : {})
          } : a));
        } catch (err) {
          errori.push(`${codiceAnomalia(x.local_id)}: ${err.message}`);
        }
      }
      if (altre.length) {
        setQAmbito("solo");
        setQScelte([]);
        setQIncludi(false);
      }
      if (errori.length) flash({
        ok: false,
        text: `Salvata; delle altre ${fatte} aggiornate e ${errori.length} no (${errori.join("; ")})`
      }, 9000);else flash({
        ok: true,
        text: (d.chiusa ? "Decisione qualità salvata · anomalia chiusa" : "Decisione qualità salvata") + (fatte ? ` · applicata anche ad altr${fatte === 1 ? "a" : "e"} ${fatte}` : "")
      });
      loadOrdini();
    } catch (e) {
      flash({
        ok: false,
        text: "Errore: " + e.message
      }, 7000);
    }
    setQBusy(false);
  };
  // Domanda, risposta e passo si scrivono nella conversazione (le chiamate restano quelle di sempre).
  const chatDomanda = async ({
    come,
    destinatari,
    messaggio,
    scadenza,
    files
  }) => {
    const d = await postJson(API.qualita_richiedi_info, {
      local_id: sn.local_id,
      destinatari,
      messaggio,
      come,
      scadenza: scadenza || ""
    }, "Richiesta informazioni");
    const errAll = await caricaAllegatiPasso(files);
    aggiornaSn({
      richieste_info: d.richieste || [],
      in_carico_a_me: false,
      ...(d.avanzamento_qualita ? {
        avanzamento_qualita: d.avanzamento_qualita
      } : {})
    });
    const inv = d.invio || {};
    flash({
      ok: !errAll,
      text: `Domanda inviata${inv.mail_in_coda ? ` · mail tra ${inv.minuti || 10} minuti, insieme alle altre domande dell'OP` : inv.inviate ? ` · ${inv.inviate} mail` : ""}${(inv.senza_email || []).length ? ` · senza email: ${inv.senza_email.join(", ")}` : ""}${esitoAllegati(files, errAll)}`
    }, errAll ? 9000 : 6000);
    loadOrdini();
  };
  const chatPasso = async testo => {
    await postJson(`${API.registro}/passo`, {
      local_id: sn.local_id,
      testo
    }, "Passo");
    caricaChat();
  };
  const caricaPersone = async ruolo => {
    try {
      const r = await fetch(`${API.incaricato_persone}?ruolo=${encodeURIComponent(ruolo)}`, {
        credentials: "same-origin"
      });
      const d = await r.json();
      if (!r.ok || d.success === false) throw new Error(d.error || `HTTP ${r.status}`);
      setIncModal(m => m ? {
        ...m,
        persone: d.persone || []
      } : m);
    } catch (e) {
      setIncModal(m => m ? {
        ...m,
        persone: [],
        err: "Elenco persone non caricato: " + e.message
      } : m);
    }
  };
  // Ruolo che ha l'anomalia adesso: «Cambia incaricato» la passa subito alla persona scelta.
  const ruoloAttuale = a => {
    const ruoli = a.ruoli_in_carico || [];
    return ["cc", "qualita", "controllore", "car_op", "car"].find(r => ruoli.includes(r)) || ruoli.filter(r => String(r).startsWith("p:")).sort()[0] || "";
  };
  const apriCambiaCapo = scelte => {
    setCapoModal({
      ambito: "op",
      scelte: (scelte || []).map(String),
      persona: "",
      nota: "",
      persone: null,
      busy: false,
      err: ""
    });
    fetch(`${API.incaricato_persone}?ruolo=cc`, {
      credentials: "same-origin"
    }).then(r => r.json().then(d => {
      if (!r.ok || d.success === false) throw new Error(d.error || `HTTP ${r.status}`);
      setCapoModal(m => m ? {
        ...m,
        persone: d.persone || []
      } : m);
    })).catch(e => setCapoModal(m => m ? {
      ...m,
      persone: [],
      err: "Elenco persone non caricato: " + e.message
    } : m));
  };
  const salvaCapo = async diSerie => {
    if (!capoModal || capoModal.busy) return;
    if (!diSerie && !capoModal.persona) {
      setCapoModal({
        ...capoModal,
        err: "Scegli la persona."
      });
      return;
    }
    if (capoModal.ambito === "anomalie" && !capoModal.scelte.length) {
      setCapoModal({
        ...capoModal,
        err: "Spunta almeno un'anomalia."
      });
      return;
    }
    setCapoModal({
      ...capoModal,
      busy: true,
      err: ""
    });
    try {
      const d = await postJson(API.incaricato_op, {
        op_id: op.id,
        ambito: capoModal.ambito,
        anomalie: capoModal.scelte,
        persona_id: diSerie ? "" : capoModal.persona,
        nota: capoModal.nota.trim()
      }, "Cambio capocommessa");
      setCapoModal(null);
      const mail = `${d.mail ? " · mail inviata" : ""}${d.senza_email ? " · nessuna email in anagrafica" : ""}`;
      flash({
        ok: true,
        text: d.ambito === "op" ? diSerie ? "L'OP torna al capocommessa di serie" : `Capocommessa cambiato su tutto l'OP${mail}` : `Capocommessa cambiato su ${d.n} anomali${d.n === 1 ? "a" : "e"}${mail}`
      }, 6000);
      loadOrdini();
      ricaricaAnomalie().catch(() => {});
    } catch (e) {
      setCapoModal(m => m ? {
        ...m,
        busy: false,
        err: e.message
      } : m);
    }
  };
  const apriCambiaIncaricato = () => {
    const r = ruoloAttuale(sn);
    if (!r) {
      flash({
        ok: false,
        text: "L'anomalia non è in carico a nessuno"
      });
      return;
    }
    if (r === "cc") {
      apriCambiaCapo([sn.local_id]);
      return;
    }
    setIncModal({
      ruolo: r,
      persona: "",
      nota: "",
      persone: null,
      busy: false,
      err: ""
    });
    caricaPersone(r);
  };
  useEffect(() => {
    if (!pagina && incDaStoriaRef.current && sn.local_id && String(sn.local_id) === String(incDaStoriaRef.current)) {
      incDaStoriaRef.current = null;
      if (sn.puo_cambiare_incaricato) apriCambiaIncaricato();else flash({
        ok: false,
        text: "L'incaricato lo cambiano capocommessa, CAR e amministratori"
      });
    }
  }, [sn.local_id, sn.puo_cambiare_incaricato, pagina]);
  const salvaIncaricato = async diSerie => {
    if (!incModal || incModal.busy) return;
    if (!diSerie && !incModal.persona) {
      setIncModal({
        ...incModal,
        err: "Scegli la persona."
      });
      return;
    }
    setIncModal({
      ...incModal,
      busy: true,
      err: ""
    });
    try {
      const d = await postJson(API.incaricato, {
        local_id: sn.local_id,
        ruolo: incModal.ruolo,
        persona_id: diSerie ? "" : incModal.persona,
        nota: incModal.nota.trim()
      }, "Cambio incaricato");
      aggiornaSn({
        incaricati: d.incaricati || {},
        ruoli_in_carico: d.ruoli_in_carico || [],
        in_carico_a_me: !!d.in_carico_a_me,
        puo_cambiare_incaricato: d.puo_cambiare_incaricato !== false
      });
      setIncModal(null);
      flash({
        ok: true,
        text: diSerie ? "Il ruolo torna a chi lo ha di serie" : `Incaricato cambiato${d.mail ? " · mail inviata" : ""}${d.mail_in_coda ? ` · mail tra ${d.mail_minuti} minuti, una sola con le altre affidate dell'OP` : ""}${d.senza_email ? " · nessuna email in anagrafica" : ""}`
      }, 6000);
      loadOrdini();
    } catch (e) {
      setIncModal(m => m ? {
        ...m,
        busy: false,
        err: e.message
      } : m);
    }
  };
  const chatRisposta = async (testo, files) => {
    const d = await postJson(API.qualita_rispondi_info, {
      local_id: sn.local_id,
      testo
    }, "Risposta alla richiesta");
    aggiornaSn({
      richieste_info: d.richieste || [],
      ruoli_risposta: [],
      in_carico_a_me: false,
      ...(sn.avanzamento_qualita === AVANZAMENTO_CHIARIMENTI && !(d.richieste || []).some(r => r.aperta) ? {
        avanzamento_qualita: "In attesa"
      } : {})
    });
    const errAll = await caricaAllegatiPasso(files);
    flash({
      ok: !errAll,
      text: "Risposta inviata · l'anomalia torna a chi ha chiesto" + esitoAllegati(files, errAll)
    }, errAll ? 9000 : 5000);
    loadOrdini();
  };
  // Dal dettaglio alla conversazione: la apre sull'anomalia e prepara il riquadro in fondo.
  const apriChat = richiesta => {
    if (isMobile) setMobilePanel("chat");else if (colChiuse.chat) toggleColonna("chat");
    setChatLivello("an");
    setChatRichiesta(richiesta ? {
      ...richiesta
    } : null);
  };
  const parlane = cita => /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-link ga-parlane",
    title: "Scrivine nella conversazione",
    onClick: () => apriChat({
      cita
    })
  }, "Parlane");
  const rispostaVista = async () => {
    try {
      const d = await postJson(API.qualita_risposta_vista, {
        local_id: sn.local_id
      }, "Risposta letta");
      aggiornaSn({
        richieste_info: d.richieste || []
      });
      loadOrdini();
    } catch (e) {
      flash({
        ok: false,
        text: "Errore: " + e.message
      }, 7000);
    }
  };
  // Domande e risposte stanno nella conversazione: qui resta la riga di quello che aspetta.
  const renderRichieste = () => {
    const mie = raggruppaRichieste(sn.richieste_info || []);
    const puoChiedere = !sn.chiudere && (sn.ruoli_richiesta || []).length > 0;
    const perMe = mie.find(r => r.aperta && (sn.ruoli_risposta || []).some(ruolo => r.destinatari.includes(ruolo) && ruolo !== r.mittente_ruolo));
    const aperta = perMe || mie.find(r => r.aperta);
    const daVedere = !perMe && mie.find(r => r.da_vedere && (sn.ruoli_richiesta || []).includes(r.mittente_ruolo));
    if (daVedere) {
      return /*#__PURE__*/React.createElement("div", {
        className: "ga-domanda is-mia"
      }, /*#__PURE__*/React.createElement("b", null, "Risposta di ", daVedere.risposta_da), /*#__PURE__*/React.createElement("span", {
        className: "ga-domanda__t"
      }, daVedere.risposta), /*#__PURE__*/React.createElement("button", {
        type: "button",
        className: "ga-link",
        onClick: () => apriChat(null)
      }, "Leggi"), /*#__PURE__*/React.createElement("button", {
        type: "button",
        className: "ga-btn ga-btn--accent ga-btn--xs",
        onClick: rispostaVista
      }, "Ho letto"));
    }
    if (aperta) {
      return /*#__PURE__*/React.createElement("div", {
        className: `ga-domanda${perMe ? " is-mia" : ""}`
      }, /*#__PURE__*/React.createElement("b", null, "Domanda aperta ", perMe ? "a te" : aperta.destinatari.map(d => `${d === "qualita" ? "alla" : "al"} ${NOMI_DESTINATARI[d] || d}`).join(" e ")), aperta.scadenza && /*#__PURE__*/React.createElement("span", {
        className: aperta.in_ritardo ? "ga-ritardo" : "ga-hint"
      }, "entro il ", aperta.scadenza, aperta.in_ritardo ? " · in ritardo" : ""), /*#__PURE__*/React.createElement("span", {
        className: "ga-domanda__t"
      }, aperta.messaggio), perMe ? /*#__PURE__*/React.createElement("button", {
        type: "button",
        className: "ga-btn ga-btn--accent ga-btn--xs",
        onClick: () => apriChat({
          modo: "risposta"
        })
      }, "Rispondi") : /*#__PURE__*/React.createElement("button", {
        type: "button",
        className: "ga-link",
        onClick: () => apriChat(null)
      }, "Vedi"));
    }
    return puoChiedere ? /*#__PURE__*/React.createElement("div", {
      className: "ga-chiedi"
    }, /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-link",
      onClick: () => apriChat({
        modo: "domanda"
      })
    }, "Chiedi informazioni\u2026")) : null;
  };

  // ── Giro della risposta di cliente / terzista: attesa, risposta, compiti ──
  const caricaPersoneCompito = async () => {
    if (personeCompito) return;
    try {
      const r = await fetch(`${API.incaricato_persone}?ruolo=tutti`, {
        credentials: "same-origin"
      });
      const d = await r.json();
      setPersoneCompito(d.persone || []);
    } catch (e) {
      setPersoneCompito([]);
    }
  };
  const caricaCitabili = () => {
    if (citabili) return;
    fetch(`${API.incaricato_persone}?ruolo=menzione`, {
      credentials: "same-origin"
    }).then(r => readJsonOrThrow(r, "Persone")).then(d => setCitabili(d.persone || [])).catch(() => setCitabili(null));
  };
  const apriRisposta = chi => {
    caricaPersoneCompito();
    setRispModal({
      chi,
      testo: "",
      esito: "",
      come: "",
      cosa: "",
      persona: "",
      scadenza: "",
      files: [],
      busy: false,
      err: ""
    });
  };
  const applicaGiro = (d, extra = {}) => aggiornaSn({
    compiti: d.compiti || [],
    risposte: d.risposte || [],
    attesa: d.attesa || {},
    ...extra
  });
  const registraRisposta = async () => {
    const m = rispModal;
    if (!m || m.busy) return;
    if (!m.testo.trim()) {
      setRispModal({
        ...m,
        err: "Scrivi la risposta ricevuta."
      });
      return;
    }
    if (!m.esito) {
      setRispModal({
        ...m,
        err: "Scegli l'esito della risposta."
      });
      return;
    }
    if (!m.come) {
      setRispModal({
        ...m,
        err: "Scegli come prosegue: chiudi oppure affida il passo successivo."
      });
      return;
    }
    if (m.come === "compito" && (!m.persona || !m.cosa.trim())) {
      setRispModal({
        ...m,
        err: "Indica a chi affidi il passo successivo e cosa deve fare."
      });
      return;
    }
    setRispModal({
      ...m,
      busy: true,
      err: ""
    });
    try {
      const body = {
        local_id: sn.local_id,
        chi: m.chi,
        testo: m.testo.trim(),
        esito: m.esito,
        chiudi: m.come === "chiudi"
      };
      if (m.come === "compito") body.compito = {
        cosa: m.cosa.trim(),
        persona_id: m.persona,
        scadenza: m.scadenza || ""
      };
      const d = await postJson(API.risposta, body, "Risposta registrata");
      const errAll = await caricaAllegatiPasso(m.files);
      applicaGiro(d, d.chiusa ? {
        chiudere: true,
        can_riaprire: true,
        in_carico_a_me: false
      } : {
        in_carico_a_me: false,
        ...(STATI_RISPOSTA.includes(statoCanonico(sn.avanzamento)) ? {
          avanzamento: "In attesa"
        } : {})
      });
      setRispModal(null);
      setVersioneEsiti(v => v + 1);
      const inv = d.invio || {};
      flash({
        ok: !errAll,
        text: (d.chiusa ? "Risposta registrata · anomalia chiusa" : `Risposta registrata · compito affidato${inv.mail ? " · mail inviata" : inv.email === "" ? " · nessuna email in anagrafica" : ""}`) + esitoAllegati(m.files, errAll)
      }, errAll ? 9000 : 6000);
      loadOrdini();
    } catch (e) {
      setRispModal(x => x ? {
        ...x,
        busy: false,
        err: e.message
      } : x);
    }
  };
  const chatAffida = async (compito, messaggioId) => {
    const d = await postJson(API.compito, {
      local_id: sn.local_id,
      compito,
      origine: "messaggio",
      messaggio_id: messaggioId || ""
    }, "Compito affidato");
    applicaGiro(d, {
      in_carico_a_me: false
    });
    const inv = d.invio || {};
    flash({
      ok: true,
      text: `Compito affidato${inv.mail ? " · mail inviata" : inv.email === "" ? " · nessuna email in anagrafica" : ""}`
    }, 6000);
    loadOrdini();
  };
  const salvaCompito = async () => {
    const m = compModal;
    if (!m || m.busy) return;
    if (m.tipo === "fatto" && !m.nota.trim()) {
      setCompModal({
        ...m,
        err: "Scrivi cosa è stato fatto."
      });
      return;
    }
    if (m.tipo === "nuovo" && (!m.persona || !m.cosa.trim())) {
      setCompModal({
        ...m,
        err: "Indica a chi affidi il passo e cosa deve fare."
      });
      return;
    }
    setCompModal({
      ...m,
      busy: true,
      err: ""
    });
    try {
      const d = m.tipo === "fatto" ? await postJson(API.compito_fatto, {
        id: m.id,
        nota: m.nota.trim()
      }, "Compito fatto") : await postJson(API.compito, {
        local_id: sn.local_id,
        compito: {
          cosa: m.cosa.trim(),
          persona_id: m.persona,
          scadenza: m.scadenza || ""
        }
      }, "Compito affidato");
      const errAll = m.tipo === "fatto" ? await caricaAllegatiPasso(m.files) : "";
      applicaGiro(d, {
        in_carico_a_me: false
      });
      setCompModal(null);
      flash({
        ok: !errAll,
        text: (m.tipo === "fatto" ? "Compito fatto · l'anomalia torna a chi l'ha affidato" : "Compito affidato") + esitoAllegati(m.files, errAll)
      }, errAll ? 9000 : 5000);
      loadOrdini();
    } catch (e) {
      setCompModal(x => x ? {
        ...x,
        busy: false,
        err: e.message
      } : x);
    }
  };
  const salvaAttesa = async (chi, entro) => {
    try {
      applicaGiro(await postJson(API.risposta_attesa, {
        local_id: sn.local_id,
        chi,
        entro
      }, "Data attesa"));
    } catch (e) {
      flash({
        ok: false,
        text: "Errore: " + e.message
      }, 7000);
    }
  };
  const renderGiro = () => {
    if (!sn.local_id) return null;
    const voci = DESTINATARI.filter(d => !!sn[`segnalato_${d.chi}`]);
    const compiti = sn.compiti || [];
    if (!voci.length && !compiti.length) return null;
    const gestisce = !!sn.puo_gestire_risposta && !sn.chiudere;
    const ultimo = compiti[compiti.length - 1];
    return /*#__PURE__*/React.createElement("div", {
      className: "ga-giro"
    }, voci.map(d => {
      const reg = sn[`segnalato_${d.chi}`];
      const risposte = (sn.risposte || []).filter(r => r.chi === d.chi);
      const att = (sn.attesa || {})[d.chi];
      const aspetta = !risposte.length && !sn.chiudere;
      return /*#__PURE__*/React.createElement("div", {
        key: d.chi,
        className: `ga-giro__voce${aspetta ? " is-attesa" : ""}${att && att.in_ritardo && aspetta ? " is-ritardo" : ""}`
      }, /*#__PURE__*/React.createElement("div", {
        className: "ga-giro__testa"
      }, /*#__PURE__*/React.createElement("span", {
        className: "ga-giro__t"
      }, aspetta ? `In attesa della risposta ${d.chi === "cliente" ? "del cliente" : "del terzista"}` : d.risposta), /*#__PURE__*/React.createElement("span", {
        className: "ga-hint"
      }, "segnalato il ", reg.il, reg.da ? ` da ${reg.da}` : ""), aspetta && /*#__PURE__*/React.createElement("label", {
        className: "ga-giro__entro"
      }, /*#__PURE__*/React.createElement("span", {
        className: "ga-hint"
      }, "attesa entro"), /*#__PURE__*/React.createElement("input", {
        type: "date",
        className: "ga-input ga-input--data",
        value: att && att.iso || "",
        disabled: !gestisce,
        onChange: e => salvaAttesa(d.chi, e.target.value)
      }), att && att.in_ritardo && /*#__PURE__*/React.createElement("span", {
        className: "ga-ritardo"
      }, "in ritardo")), gestisce && /*#__PURE__*/React.createElement("button", {
        type: "button",
        className: `ga-btn ga-btn--xs ${aspetta ? "ga-btn--accent" : "ga-btn--ghost-dark"}`,
        onClick: () => apriRisposta(d.chi)
      }, risposte.length ? "Un'altra risposta…" : "Registra risposta…")), risposte.map((r, i) => /*#__PURE__*/React.createElement("div", {
        key: i,
        className: "ga-risposta__gia"
      }, /*#__PURE__*/React.createElement("span", {
        className: "ga-hint"
      }, r.da, " \xB7 ", r.il), /*#__PURE__*/React.createElement("div", null, r.testo))));
    }), compiti.map(c => /*#__PURE__*/React.createElement("div", {
      key: c.id,
      className: `ga-giro__voce ga-compito${c.aperto ? " is-attesa" : ""}${c.in_ritardo ? " is-ritardo" : ""}`
    }, /*#__PURE__*/React.createElement("div", {
      className: "ga-giro__testa"
    }, /*#__PURE__*/React.createElement("span", {
      className: "ga-giro__t"
    }, c.aperto ? `Tocca a ${c.a}` : `Fatto da ${c.fatto_da || c.a}`), /*#__PURE__*/React.createElement("span", {
      className: "ga-hint"
    }, c.aperto ? /*#__PURE__*/React.createElement(React.Fragment, null, "affidato da ", c.da, " il ", c.il, c.scadenza ? /*#__PURE__*/React.createElement(React.Fragment, null, " \xB7 ", /*#__PURE__*/React.createElement("span", {
      className: c.in_ritardo ? "ga-ritardo" : ""
    }, "entro il ", c.scadenza, c.in_ritardo ? " · in ritardo" : "")) : "") : `il ${c.fatto_il}`), c.aperto && !sn.chiudere && (c.mio || gestisce) && /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-btn ga-btn--accent ga-btn--xs",
      onClick: () => setCompModal({
        tipo: "fatto",
        id: c.id,
        cosa: c.cosa,
        nota: "",
        files: [],
        busy: false,
        err: ""
      })
    }, "Segna fatto\u2026")), /*#__PURE__*/React.createElement("div", {
      className: "ga-compito__cosa"
    }, c.cosa), !c.aperto && c.fatto_nota && /*#__PURE__*/React.createElement("div", {
      className: "ga-richiesta__risp"
    }, c.fatto_nota))), gestisce && ultimo && !ultimo.aperto && ultimo.da_verificare && /*#__PURE__*/React.createElement("div", {
      className: "ga-giro__dopo"
    }, /*#__PURE__*/React.createElement("span", {
      className: "ga-hint"
    }, "Il compito \xE8 fatto: chiudi l'anomalia oppure"), /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-btn ga-btn--ghost-dark ga-btn--xs",
      onClick: () => {
        caricaPersoneCompito();
        setCompModal({
          tipo: "nuovo",
          cosa: "",
          nota: "",
          persona: "",
          scadenza: "",
          busy: false,
          err: ""
        });
      }
    }, "Affida un altro passo\u2026")));
  };

  // Riapertura: capocommessa, CAR, controllore o chi modifica l'OP (deciso dal server).
  const riapri = async () => {
    if (!sn.local_id || !API.riapri) return;
    setSaving(true);
    try {
      const r = await fetch(API.riapri, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken()
        },
        body: JSON.stringify({
          local_id: sn.local_id
        }),
        credentials: "same-origin"
      });
      const data = await readJsonOrThrow(r, "Riapertura anomalia");
      if (!data.success) throw new Error(data.error || "risposta non valida");
      setAnomalie(prev => prev.map(a => a.item_id === sn.item_id ? {
        ...a,
        chiudere: false,
        avanzamento: "In attesa",
        can_riaprire: false
      } : a));
      setAvanzamento("In attesa");
      flash({
        ok: true,
        text: `Anomalia ${codiceAnomalia(sn.local_id)} riaperta · in attesa di decisione`
      });
      loadOrdini();
      caricaChat();
    } catch (e) {
      flash({
        ok: false,
        text: "Errore: " + e.message
      }, 7000);
    }
    setSaving(false);
  };

  // «+ Crea SMO»: la finestra legge i dati proposti, poi crea la SMO in bozza collegata all'anomalia.
  const apriSmo = async () => {
    if (!sn.local_id) return;
    setSmoModal({
      loading: true
    });
    try {
      const r = await fetch(`${API_SMO}?anomalia=${encodeURIComponent(sn.local_id)}`, {
        credentials: "same-origin"
      });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) {
        setSmoModal(null);
        flash({
          ok: false,
          text: d.errore || "SMO: dati non letti."
        }, 7000);
        return;
      }
      setSmoModal({
        dati: d,
        tipologie: [],
        programma: "",
        revisione_prima: "",
        utensili: "",
        ciclo_fasi: "",
        descrizione: "",
        metodo_controllo: "",
        esecutore: d.esecutori.length === 1 ? String(d.esecutori[0].id) : "",
        priorita: "NORMALE",
        anche: [],
        err: "",
        busy: false
      });
    } catch (e) {
      setSmoModal(null);
      flash({
        ok: false,
        text: "SMO: " + e.message
      }, 7000);
    }
  };
  const collegaSmo = async (smoId, numero) => {
    const m = smoModal;
    if (!m || !m.dati) return;
    setSmoModal({
      ...m,
      busy: true,
      err: ""
    });
    try {
      const r = await fetch(API_SMO, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken()
        },
        body: JSON.stringify({
          collega: smoId,
          anomalia: m.dati.anomalia.id,
          anche: m.anche
        })
      });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) {
        setSmoModal({
          ...m,
          busy: false,
          err: d.errore || "Collegamento non riuscito."
        });
        return;
      }
      setSmoModal(null);
      flash({
        ok: true,
        text: `Collegata a ${numero}.`
      }, 5000);
      ricaricaAnomalie().catch(() => {});
    } catch (e) {
      setSmoModal({
        ...m,
        busy: false,
        err: e.message
      });
    }
  };
  const creaSmo = async firma => {
    const m = smoModal;
    if (!m || !m.dati) return;
    if (!m.tipologie.length) {
      setSmoModal({
        ...m,
        err: "Scegli cosa va modificato."
      });
      return;
    }
    if (!m.descrizione.trim()) {
      setSmoModal({
        ...m,
        err: "Scrivi cosa cambiare."
      });
      return;
    }
    setSmoModal({
      ...m,
      busy: true,
      err: ""
    });
    try {
      const r = await fetch(API_SMO, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken()
        },
        body: JSON.stringify({
          anomalia: m.dati.anomalia.id,
          anche: m.anche,
          tipologie: m.tipologie,
          programma: m.programma,
          revisione_prima: m.revisione_prima,
          utensili: m.utensili,
          ciclo_fasi: m.ciclo_fasi,
          descrizione: m.descrizione,
          metodo_controllo: m.metodo_controllo,
          esecutore: m.esecutore,
          priorita: m.priorita,
          esponente: m.dati.esponente,
          denominazione: m.dati.denominazione
        })
      });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) {
        setSmoModal({
          ...m,
          busy: false,
          err: d.errore || "SMO non creata."
        });
        return;
      }
      if (firma) {
        window.location.href = d.url_firma;
        return;
      }
      setSmoModal(null);
      flash({
        ok: true,
        text: `${d.numero} salvata in bozza: firmala dalla scheda SMO per mandarla all'esecutore.`
      }, 7000);
      ricaricaAnomalie().catch(() => {});
    } catch (e) {
      setSmoModal({
        ...m,
        busy: false,
        err: e.message
      });
    }
  };
  const apriCorreggi = () => setCorreggi({
    testo: sn.desc || "",
    note: sn.note || "",
    motivo: "",
    busy: false,
    err: ""
  });
  const salvaCorreggi = async () => {
    if (!correggi || !sn.local_id || !API.correggi_chiusa) return;
    const puo = sn.correggi_chiusa || {};
    const body = {
      local_id: sn.local_id,
      motivo: correggi.motivo.trim()
    };
    if (puo.testo && correggi.testo !== (sn.desc || "")) body.testo = correggi.testo;
    if (puo.note && correggi.note !== (sn.note || "")) body.note = correggi.note;
    if (!("testo" in body) && !("note" in body)) {
      setCorreggi({
        ...correggi,
        err: "Nessuna modifica da salvare."
      });
      return;
    }
    if (body.motivo.length < 3) {
      setCorreggi({
        ...correggi,
        err: "Scrivi il motivo della correzione."
      });
      return;
    }
    setCorreggi({
      ...correggi,
      busy: true,
      err: ""
    });
    try {
      const r = await fetch(API.correggi_chiusa, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken()
        },
        body: JSON.stringify(body),
        credentials: "same-origin"
      });
      const data = await readJsonOrThrow(r, "Correzione anomalia chiusa");
      if (!data.success) throw new Error(data.error || "risposta non valida");
      setCorreggi(null);
      await ricaricaAnomalie();
      setVersioneEsiti(v => v + 1);
      flash({
        ok: true,
        text: `Anomalia ${codiceAnomalia(sn.local_id)} corretta · resta chiusa`
      });
    } catch (e) {
      setCorreggi(c => c ? {
        ...c,
        busy: false,
        err: e.message
      } : c);
    }
  };
  const ricaricaAnomalie = async () => {
    if (!op || !op.item_id) return;
    const r = await fetch(`${API.anomalie}?op_item_id=${encodeURIComponent(op.item_id)}&op_id=${encodeURIComponent(op.id || "")}`, {
      credentials: "same-origin"
    });
    const list = await readJsonOrThrow(r, "Caricamento anomalie");
    setAnomalie(Array.isArray(list) ? list : []);
    return Array.isArray(list) ? list : [];
  };
  // «+ Aggiungi» dei pannelli delle quote (quota_pannello.js): la misura è entrata nell'anomalia, si rilegge l'elenco.
  useEffect(() => {
    const dopo = () => {
      ricaricaAnomalie().catch(() => {});
    };
    document.addEventListener("prot:misura-aggiunta", dopo);
    return () => document.removeEventListener("prot:misura-aggiunta", dopo);
  }, [op && op.item_id]);
  const postAzione = async (url, body, contesto) => {
    const r = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCsrfToken()
      },
      body: JSON.stringify(body),
      credentials: "same-origin"
    });
    const data = await readJsonOrThrow(r, contesto);
    if (!data.success) throw new Error(data.error || "risposta non valida");
    return data;
  };
  const apriTaglia = () => {
    setAzAnom({
      tipo: "taglia",
      op: op.id || "",
      sn: "",
      seriali: [],
      busy: false,
      err: ""
    });
  };
  // S/N noti dell'OP di destinazione, come suggerimenti.
  useEffect(() => {
    if (!azAnom || azAnom.tipo !== "taglia" || !API.seriali_op) return undefined;
    const opDest = String(azAnom.op || "").trim();
    if (!opDest) return undefined;
    let alive = true;
    const t = setTimeout(() => {
      fetch(`${API.seriali_op}?op_id=${encodeURIComponent(opDest)}`, {
        credentials: "same-origin"
      }).then(r => r.ok ? r.json() : {
        seriali: []
      }).then(d => {
        if (alive) setAzAnom(p => p ? {
          ...p,
          seriali: Array.isArray(d.seriali) ? d.seriali : []
        } : p);
      }).catch(() => {});
    }, 300);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [azAnom && azAnom.tipo, azAnom && azAnom.op]);
  const confermaAzione = async () => {
    if (!azAnom || !sn.local_id) return;
    const id = sn.local_id;
    if (azAnom.tipo === "taglia") {
      if (!String(azAnom.op || "").trim()) {
        setAzAnom({
          ...azAnom,
          err: "Indica l'OP."
        });
        return;
      }
      if (!String(azAnom.sn || "").trim()) {
        setAzAnom({
          ...azAnom,
          err: "Indica il S/N di destinazione."
        });
        return;
      }
    }
    setAzAnom({
      ...azAnom,
      busy: true,
      err: ""
    });
    try {
      if (azAnom.tipo === "elimina") {
        await postAzione(API.elimina, {
          local_id: id
        }, "Elimina anomalia");
        flash({
          ok: true,
          text: `Anomalia ${codiceAnomalia(id)} eliminata`
        });
      } else {
        const dest = ordini.find(o => String(o.id || "").toLowerCase() === String(azAnom.op).trim().toLowerCase());
        const seriali = String(azAnom.sn).split(/[,;\n]+/).map(s => s.trim()).filter(Boolean);
        const data = await postAzione(API.sposta, {
          local_id: id,
          op_id: String(azAnom.op).trim(),
          op_item_id: dest ? dest.item_id : null,
          seriali
        }, "Taglia");
        flash({
          ok: true,
          text: `Anomalia ${codiceAnomalia(id)}: ${data.nota || "spostata"}`
        }, 6000);
      }
      setAzAnom(null);
      setCurrentItemId(null);
      const list = await ricaricaAnomalie();
      const ancora = (list || []).find(a => a.local_id === id);
      const first = ancora || (list || []).find(isDaDecidere) || (list || []).find(a => !a.chiudere);
      setSelectedSnId(first ? first.item_id : "");
      loadOrdini();
    } catch (e) {
      setAzAnom(p => p ? {
        ...p,
        busy: false,
        err: e.message
      } : p);
    }
  };
  const apriModificaOp = async o => {
    if (!API.op_modifica) return;
    setModOp({
      titolo: o.id,
      dati: null,
      iniz: null,
      motivo: "",
      busy: true,
      err: ""
    });
    try {
      const r = await fetch(`${API.op_modifica}?item_id=${encodeURIComponent(o.item_id)}`, {
        credentials: "same-origin"
      });
      const d = await readJsonOrThrow(r, "Modifica OP");
      setModOp({
        titolo: o.id,
        dati: {
          ...d.op
        },
        iniz: {
          ...d.op
        },
        causali: d.causali || [],
        motivo: "",
        busy: false,
        err: ""
      });
    } catch (e) {
      setModOp({
        titolo: o.id,
        dati: null,
        iniz: null,
        motivo: "",
        busy: false,
        err: e.message
      });
    }
  };
  const campoModOp = (campo, valore) => setModOp(p => p ? {
    ...p,
    dati: {
      ...p.dati,
      [campo]: valore
    },
    err: ""
  } : p);
  // Cambiato = un campo toccato, oppure il numero composto è diverso dal titolo attuale: per un numero fuori
  // schema causale/anno/numero arrivano già proposti e, senza toccarli, il pulsante restava spento.
  const modOpCambiato = !!(modOp && modOp.dati && modOp.iniz && (["causale", "anno", "numero", "pn", "capocommessa", "car", "fase", "note", "benestare"].some(k => String(modOp.dati[k] ?? "").trim() !== String(modOp.iniz[k] ?? "").trim()) || `${modOp.dati.causale}/${modOp.dati.anno}/${modOp.dati.numero}` !== modOp.dati.op_id));
  const salvaModificaOp = async () => {
    if (!modOp || !modOp.dati) return;
    if (!modOpCambiato) {
      setModOp({
        ...modOp,
        err: "Non hai cambiato nessun dato."
      });
      return;
    }
    if (String(modOp.motivo || "").trim().length < 5) {
      setModOp({
        ...modOp,
        err: "Scrivi il motivo della modifica."
      });
      return;
    }
    setModOp({
      ...modOp,
      busy: true,
      err: ""
    });
    try {
      const {
        item_id,
        causale,
        anno,
        numero,
        pn,
        capocommessa,
        car,
        fase,
        note: noteOp,
        benestare
      } = modOp.dati;
      const data = await postAzione(API.op_modifica, {
        item_id,
        causale,
        anno,
        numero,
        pn,
        capocommessa,
        car,
        fase,
        note: noteOp,
        benestare,
        motivazione: modOp.motivo
      }, "Modifica OP");
      setModOp(null);
      const nuovoId = data.op && data.op.id;
      flash({
        ok: true,
        text: nuovoId && nuovoId !== modOp.titolo ? `OP ${modOp.titolo} rinominato in ${nuovoId}: anomalie, controlli e cronologia seguono il nuovo numero` : `${modOp.titolo}: ${(data.modifiche || []).map(m => m.etichetta).join(", ") || "dati"} modificati`
      }, 6000);
      loadOrdini();
    } catch (e) {
      setModOp(p => p ? {
        ...p,
        busy: false,
        err: e.message
      } : p);
    }
  };
  const duplica = () => {
    setMenuOpen(false);
    setCurrentItemId(null);
    flash({
      ok: true,
      text: "Copia pronta: modifica e salva per creare un nuovo record"
    });
  };

  // Ctrl+S salva, frecce Alt+↑/↓ scorrono le anomalie.
  useEffect(() => {
    const onKey = e => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        if (canEditSelected && !saving) handleSave();
      } else if (e.altKey && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
        e.preventDefault();
        vaiA(e.key === "ArrowDown" ? 1 : -1);
      } else if (e.key === "Escape") {
        chiudiFoto();
        setMenuOpen(false);
      } else if (lightbox && !fotoAttesa && (e.key === "ArrowLeft" || e.key === "ArrowRight")) {
        e.preventDefault();
        fotoSpostata(e.key === "ArrowRight" ? 1 : -1);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });
  useEffect(() => {
    const handler = e => {
      if (dirty) {
        e.preventDefault();
        e.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [dirty]);
  const handleOpenReport = format => {
    setMenuOpen(false);
    const params = new URLSearchParams();
    if (op.item_id) params.set("op_item_id", op.item_id);else if (op.id) params.set("op_id", op.id);else if (currentLocalId) params.set("id", currentLocalId);else return;
    if (format === "pdf") params.set("format", "pdf");
    window.open(`${API.report}?${params.toString()}`, "_blank", "noopener");
  };
  const statoSel = statoAnomalia(sn);
  const isBenestare = String(op.stato || "").toLowerCase() === "benestare";
  const showCol = name => !isMobile || mobilePanel === name;

  // ── Rendering elenco anomalie (con intestazione per blocco di seriali) ──
  // RDC, cliente, terzista e qualità: le stesse etichette nell'elenco e nelle «Scelte a mano».
  const pilloleAnomalia = a => /*#__PURE__*/React.createElement(React.Fragment, null, a.aprire_rdc && /*#__PURE__*/React.createElement("span", {
    className: "ga-pill ga-pill--rdc"
  }, a.numero_rdc ? `RDC ${a.numero_rdc}` : a.chiudere ? "RDC" : "RDC · manca N°"), a.segnalare && /*#__PURE__*/React.createElement("span", {
    className: "ga-pill ga-pill--cli"
  }, a.chiudere || a.segnalato_cliente ? "Cliente" : "Cliente · da segnalare"), a.segnala_terzista && /*#__PURE__*/React.createElement("span", {
    className: "ga-pill ga-pill--ter"
  }, a.chiudere || a.segnalato_terzista ? "Terzista" : "Terzista · da segnalare"), a.avanzamento_qualita && !a.chiudere && /*#__PURE__*/React.createElement("span", {
    className: "ga-pill ga-pill--muted",
    title: "Avanzamento qualit\xE0"
  }, "Qualit\xE0 \xB7 ", a.avanzamento_qualita));
  const rigaScelta = (x, scelta, cambia) => {
    const st = statoAnomalia(x);
    return /*#__PURE__*/React.createElement("label", {
      key: x.item_id,
      className: `ga-apply__row${scelta ? " is-on" : ""}`
    }, /*#__PURE__*/React.createElement("input", {
      type: "checkbox",
      checked: scelta,
      onChange: e => cambia(e.target.checked)
    }), /*#__PURE__*/React.createElement("span", {
      className: "ga-apply__stato"
    }, /*#__PURE__*/React.createElement("span", {
      className: `ga-pill ga-pill--${st.variant}`
    }, st.text)), /*#__PURE__*/React.createElement("span", {
      className: "ga-apply__txt",
      title: x.testo || x.desc || undefined
    }, x.testo || x.desc || "—"), /*#__PURE__*/React.createElement("span", {
      className: "ga-apply__pill"
    }, pilloleAnomalia(x)), /*#__PURE__*/React.createElement("span", {
      className: "ga-hint"
    }, codiceAnomalia(x.local_id)));
  };
  const renderAnomalia = a => {
    const st = statoAnomalia(a);
    const selected = a.item_id === sn.item_id;
    const inClona = clonaIds && clonaIds.includes(a.local_id);
    return /*#__PURE__*/React.createElement("button", {
      type: "button",
      key: a.item_id,
      className: `ga-an${selected ? " is-sel" : ""}${a.chiudere ? " is-closed" : ""}${inClona ? " is-clona" : ""}`,
      onClick: () => {
        if (clonaIds) toggleClona([a.local_id], !inClona);
        selectSn(a);
      }
    }, clonaIds ? /*#__PURE__*/React.createElement("span", {
      className: `ga-an__check${inClona ? " is-on" : ""}`,
      "aria-hidden": "true"
    }, inClona ? Ico.check : null) : /*#__PURE__*/React.createElement("span", {
      className: `ga-an__dot ga-an__dot--${st.variant}`
    }), /*#__PURE__*/React.createElement("span", {
      className: "ga-an__main"
    }, /*#__PURE__*/React.createElement("span", {
      className: "ga-an__txt"
    }, a.blocco_id ? a.testo || a.desc || "(nessuna descrizione)" : a.sn ? `S/N ${a.sn}` : a.testo || a.desc || "—"), /*#__PURE__*/React.createElement("span", {
      className: "ga-an__meta"
    }, nonLettiDi(a.local_id) > 0 && /*#__PURE__*/React.createElement("span", {
      className: "cv-badge"
    }, nonLettiDi(a.local_id), " nuov", nonLettiDi(a.local_id) === 1 ? "o" : "i"), raggruppa !== "stato" && /*#__PURE__*/React.createElement("span", {
      className: `ga-pill ga-pill--${st.variant}`
    }, st.text), pilloleAnomalia(a), (a.smo || []).map(s => /*#__PURE__*/React.createElement("span", {
      key: s.id,
      className: "ga-pill ga-pill--cli",
      title: "Scheda modifica lavorazione"
    }, etichettaSmo(s))), a.in_carico_a_me && pageFilter !== "in_carico" && /*#__PURE__*/React.createElement("span", {
      className: "ga-pill ga-pill--tocca"
    }, "Tocca a te"), a.seriali_parziali && /*#__PURE__*/React.createElement("span", {
      className: "ga-pill ga-pill--muted",
      title: `Solo sui S/N: ${a.seriali_parziali}`
    }, "Solo ", a.seriali_parziali), !a.blocco_id && (a.testo || a.desc) && /*#__PURE__*/React.createElement("span", {
      className: "ga-an__sub"
    }, a.testo || a.desc), /*#__PURE__*/React.createElement("span", {
      className: "ga-an__id"
    }, codiceAnomalia(a.local_id)))));
  };
  // Un gruppo: intestazione cliccabile (apre/chiude, scelta ricordata) e righe.
  // Chiuso, mostra comunque l'anomalia aperta a destra se è sua. Durante «Clona»
  // i gruppi sono tutti aperti per poter spuntare anche le chiuse.
  const renderGruppo = g => {
    const chiuso = !clonaIds && gruppoChiuso(g);
    const daDec = g.items.filter(isDaDecidere).length;
    const ids = g.items.map(y => y.local_id);
    const tutto = Boolean(clonaIds) && ids.every(x => clonaIds.includes(x));
    const b = g.blocco;
    // Fase, controllore e data sono nella testata della fase: qui solo se la fase ne ha più d'uno.
    const faseDelGruppo = g.faseK !== undefined && fasiOp.find(f => f.k === g.faseK);
    const meta = b && !(faseDelGruppo && faseDelGruppo.controllori.length < 2) ? [faseDelGruppo ? "" : b.fase ? `Fase ${b.fase}` : "", b.controllo_operatore, fmtData(b.controllo_data)].filter(Boolean).join(" · ") : "";
    const visibili = chiuso ? g.items.filter(a => a.item_id === sn.item_id) : g.items;
    return /*#__PURE__*/React.createElement("div", {
      key: g.key,
      className: `ga-grp ga-grp--${g.tone}${chiuso ? " is-chiuso" : ""}`
    }, /*#__PURE__*/React.createElement("div", {
      className: "ga-grp__head"
    }, clonaIds && /*#__PURE__*/React.createElement("label", {
      className: "ga-blk__clona",
      title: "Copia tutte le anomalie del gruppo"
    }, /*#__PURE__*/React.createElement("input", {
      type: "checkbox",
      checked: tutto,
      onChange: e => toggleClona(ids, e.target.checked)
    })), /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-grp__toggle",
      "aria-expanded": !chiuso,
      onClick: () => toggleGruppo(g),
      title: chiuso ? "Apri il gruppo" : "Chiudi il gruppo"
    }, /*#__PURE__*/React.createElement("span", {
      className: "ga-grp__line"
    }, /*#__PURE__*/React.createElement("span", {
      className: "ga-grp__caret",
      "aria-hidden": "true"
    }, "\u25BE"), /*#__PURE__*/React.createElement("span", {
      className: `ga-grp__label${g.tone === "blocco" ? " ga-grp__label--sn" : ""}`
    }, g.label), /*#__PURE__*/React.createElement("span", {
      className: "ga-grp__n"
    }, g.items.length), g.tone === "blocco" && daDec > 0 && /*#__PURE__*/React.createElement("span", {
      className: "ga-blk__todo"
    }, daDec, " da decidere")), meta && !chiuso && /*#__PURE__*/React.createElement("span", {
      className: "ga-grp__meta"
    }, meta))), visibili.length > 0 ? /*#__PURE__*/React.createElement("div", {
      className: "ga-grp__body"
    }, visibili.map(renderAnomalia)) : !chiuso && /*#__PURE__*/React.createElement("div", {
      className: "ga-grp__body"
    }, /*#__PURE__*/React.createElement("div", {
      className: "ga-hint"
    }, "Nessuna.")));
  };

  // CAR nella scheda dell'OP: uno solo, o uno per fase quando cambia.
  const testoCarOp = fasiOp.some(f => f.items.some(a => a.fase_car)) ? fasiOp.filter(f => f.k).map(f => `Fase ${f.nome} ${f.car.join(", ") || "—"}`).join(" · ") : op.car || "—";
  // Sezione di una fase di controllo: si apre e si chiude come i gruppi di S/N.
  const gFase = f => ({
    key: `fase:${opKey(op)}:${f.k}`
  });
  const renderFase = f => {
    const gruppi = gruppiAnomalie.filter(g => g.faseK === f.k);
    if (!gruppi.length) return null;
    const chiusa = !clonaIds && gruppoChiuso(gFase(f));
    const n = gruppi.reduce((t, g) => t + g.items.length, 0);
    const daDec = gruppi.reduce((t, g) => t + g.items.filter(isDaDecidere).length, 0);
    const visibili = chiusa ? gruppi.filter(g => g.items.some(a => a.item_id === sn.item_id)) : gruppi;
    return /*#__PURE__*/React.createElement("section", {
      key: f.k || "senza",
      className: `ga-fase${f.nuova ? " is-nuova" : ""}${chiusa ? " is-chiuso" : ""}`
    }, /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-fase__head",
      "aria-expanded": !chiusa,
      onClick: () => toggleGruppo(gFase(f)),
      title: chiusa ? "Apri la fase" : "Chiudi la fase"
    }, /*#__PURE__*/React.createElement("span", {
      className: "ga-fase__t"
    }, /*#__PURE__*/React.createElement("span", {
      className: "ga-grp__caret",
      "aria-hidden": "true"
    }, "\u25BE"), /*#__PURE__*/React.createElement("span", {
      className: "ga-fase__nome"
    }, f.k ? `Fase ${f.nome}` : "Senza fase"), f.nuova && /*#__PURE__*/React.createElement("span", {
      className: "ga-fase__nuova"
    }, "Nuova"), /*#__PURE__*/React.createElement("span", {
      className: "ga-fase__n"
    }, n, " anomali", n === 1 ? "a" : "e", chiusa && daDec > 0 ? ` · ${daDec} da decidere` : "")), f.controllori.length > 0 && /*#__PURE__*/React.createElement("span", {
      className: "ga-fase__r"
    }, "Controllore ", /*#__PURE__*/React.createElement("b", null, f.controllori.join(", ")), f.data ? ` · ${fmtData(f.data)}` : ""), f.k && f.car.length > 0 && /*#__PURE__*/React.createElement("span", {
      className: "ga-fase__r"
    }, "Caporeparto ", /*#__PURE__*/React.createElement("b", null, f.car.join(", ")))), visibili.length > 0 && /*#__PURE__*/React.createElement("div", {
      className: "ga-fase__body"
    }, visibili.map(renderGruppo)));
  };

  // Riga compatta dell'elenco OP: numero, P/N e contatori; il resto è nella scheda
  // dell'OP in cima alla colonna Anomalie.
  // Messaggi non letti: per l'OP aperto vale il conteggio della conversazione, già aggiornato.
  const badgeMsg = o => {
    const n = chat && opKey(o) === opKey(op) ? chat.non_letti : Number(o.messaggi_non_letti || 0);
    return n > 0 ? /*#__PURE__*/React.createElement("span", {
      className: "cv-n",
      title: n === 1 ? "1 messaggio non letto" : `${n} messaggi non letti`
    }, Ico.chat, n) : null;
  };
  // «contr»: riga sotto un controllore, con i conteggi delle sue sole anomalie.
  const renderOpRiga = (o, contr) => {
    const sel = opKey(o) === opKey(op) && (!contr || soloDiQui && soloDiQui.id === contr.id);
    const tot = contr ? contr.totale : Number(o.anomalie_count || 0);
    const aperte = contr ? contr.aperte : apertiDi(o);
    const daDec = contr ? contr.da_decidere : daDecidereDi(o);
    const inCorso = Math.max(0, aperte - daDec);
    return /*#__PURE__*/React.createElement("button", {
      type: "button",
      key: opKey(o),
      className: `ga-opr${sel ? " is-sel" : ""}`,
      onClick: () => selectOp(o, contr),
      title: `Capocommessa ${o.capo || "—"} · CAR ${o.car || "—"}${controlloriDi(o, "tutti").length ? ` · Inserite da ${controlloriDi(o, "tutti").map(c => c.nome).join(", ")}` : ""}`
    }, /*#__PURE__*/React.createElement("span", {
      className: "ga-opr__id"
    }, o.id, String(o.stato || "").toLowerCase() === "benestare" && /*#__PURE__*/React.createElement("span", {
      className: "ga-pill ga-pill--ben"
    }, "Benestare")), /*#__PURE__*/React.createElement("span", {
      className: "ga-opr__cnt"
    }, badgeMsg(o), daDec > 0 && /*#__PURE__*/React.createElement("span", {
      className: "ga-cnt ga-cnt--dec",
      title: "Da decidere"
    }, daDec), inCorso > 0 && /*#__PURE__*/React.createElement("span", {
      className: "ga-cnt ga-cnt--corso",
      title: "Aperte con una decisione, in corso"
    }, inCorso), tot > 0 && aperte === 0 && /*#__PURE__*/React.createElement("span", {
      className: "ga-cnt ga-cnt--ok",
      title: "Tutte chiuse"
    }, "\u2713")), /*#__PURE__*/React.createElement("span", {
      className: "ga-opr__pn"
    }, o.pn && o.pn !== "—" ? o.pn : "—"));
  };
  // Fase del percorso di un'anomalia (vista «Percorso»).
  const faseDi = a => {
    if (a.chiudere) return "chiuse";
    if (richiestaAperta(a)) return "chiarimenti";
    if (STATI_RISPOSTA.includes(statoCanonico(a.avanzamento))) return "attesa";
    if (isDaDecidere(a)) return "decidere";
    return "qualita";
  };
  const giorniDa = iso => {
    if (!iso) return null;
    const d = new Date(String(iso).replace(" ", "T"));
    return Number.isNaN(d.getTime()) ? null : Math.max(0, Math.floor((Date.now() - d.getTime()) / 864e5));
  };
  const RUOLI_NOMI = {
    cc: "Capocommessa",
    qualita: "Qualità",
    controllore: "Controllore",
    car: "CAR segnalato",
    car_op: "CAR dell'OP"
  };
  const nomeRuolo = r => RUOLI_NOMI[r] || (String(r).startsWith("p:") ? "Persona indicata" : r);
  // Chi ha il ruolo sull'anomalia: l'incaricato, se c'è, se no chi lo ha di serie.
  const chiHaRuolo = (a, r) => {
    if (String(r).startsWith("p:")) return (a.persone_in_carico || {})[r.slice(2)] || "persona indicata";
    const inc = (a.incaricati || {})[r];
    if (inc) return inc.nome;
    if (r === "car_op") return op.car && op.car !== "—" ? op.car : "CAR dell'OP";
    if (r === "cc") return op.capo && op.capo !== "—" ? op.capo : "capocommessa dell'OP";
    if (r === "qualita") return "referenti RDC";
    if (r === "car") return (a.car_segnalati || []).join(", ") || "CAR segnalati";
    return a.controllo_operatore || a.autore || "chi l'ha inserita";
  };
  const inCaricoTesto = a => a.in_carico_a_me ? "Tu" : (a.ruoli_in_carico || []).map(r => `${nomeRuolo(r)} · ${chiHaRuolo(a, r)}`).join("; ") || "—";
  const schedaAnomalia = a => /*#__PURE__*/React.createElement("button", {
    type: "button",
    key: a.item_id,
    className: `ga-kcard${a.item_id === sn.item_id ? " is-sel" : ""}${a.in_carico_a_me ? " is-tua" : ""}`,
    onClick: () => selectSn(a)
  }, /*#__PURE__*/React.createElement("span", {
    className: "ga-kcard__row"
  }, /*#__PURE__*/React.createElement("span", {
    className: "ga-kcard__cod"
  }, codiceAnomalia(a.local_id)), /*#__PURE__*/React.createElement("span", {
    className: "ga-hint"
  }, a.sn)), /*#__PURE__*/React.createElement("span", {
    className: "ga-kcard__txt"
  }, a.testo || a.desc || "—"), /*#__PURE__*/React.createElement("span", {
    className: "ga-kcard__pills"
  }, a.aprire_rdc && !a.numero_rdc && !a.chiudere && /*#__PURE__*/React.createElement("span", {
    className: "ga-pill ga-pill--rdc"
  }, "RDC \xB7 manca N\xB0"), a.segnalare && !a.segnalato_cliente && !a.chiudere && /*#__PURE__*/React.createElement("span", {
    className: "ga-pill ga-pill--cli"
  }, "Cliente \xB7 da segnalare"), a.avanzamento_qualita && !a.chiudere && /*#__PURE__*/React.createElement("span", {
    className: "ga-pill ga-pill--muted"
  }, "Qualit\xE0 \xB7 ", a.avanzamento_qualita)));
  const renderVistaAnomalie = () => {
    const lista = filteredSeriali;
    if (raggruppa === "kanban") {
      const colonne = [["decidere", "Da decidere"], ["qualita", "Qualità"], ["attesa", "Attesa cliente / terzista"], ["chiarimenti", "Chiarimenti"], ["chiuse", "Chiuse"]];
      return /*#__PURE__*/React.createElement("div", {
        className: "ga-kanban"
      }, colonne.map(([k, t]) => {
        const qui = lista.filter(a => faseDi(a) === k);
        return /*#__PURE__*/React.createElement("div", {
          key: k,
          className: `ga-kcol${gruppoChiuso({
            key: `percorso:${k}`
          }) ? " is-chiuso" : ""}`
        }, /*#__PURE__*/React.createElement("button", {
          type: "button",
          className: "ga-kcol__t",
          "aria-expanded": !gruppoChiuso({
            key: `percorso:${k}`
          }),
          onClick: () => toggleGruppo({
            key: `percorso:${k}`
          })
        }, /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("span", {
          className: "ga-grp__caret",
          "aria-hidden": "true"
        }, "\u25BE"), " ", t), /*#__PURE__*/React.createElement("span", {
          className: "ga-grp__n"
        }, qui.length)), !gruppoChiuso({
          key: `percorso:${k}`
        }) && (qui.length ? qui.map(schedaAnomalia) : /*#__PURE__*/React.createElement("span", {
          className: "ga-hint"
        }, "\u2014")));
      }));
    }
    if (raggruppa === "ruolo") {
      const gruppi = ["cc", "qualita", "controllore", "car", "car_op"].map(r => [r, lista.filter(a => (a.ruoli_in_carico || []).includes(r))]).concat([["p", lista.filter(a => (a.ruoli_in_carico || []).some(x => String(x).startsWith("p:")))]]).filter(([r, qui]) => qui.length || ["cc", "qualita", "controllore"].includes(r));
      const chiuse = lista.filter(a => a.chiudere);
      return /*#__PURE__*/React.createElement("div", {
        className: "ga-grps"
      }, gruppi.map(([r, qui]) => renderGruppo({
        key: `ruolo:${r}`,
        tone: "aperto",
        label: r === "p" ? "Persona indicata" : nomeRuolo(r),
        items: qui
      })), chiuse.length > 0 && renderGruppo({
        key: "ruolo:chiuse",
        tone: "chiuso",
        label: "Chiuse",
        items: chiuse,
        chiusoDiSerie: true
      }));
    }
    if (raggruppa === "tabella") {
      const righe = [...lista].sort((x, y) => (giorniDa(y.modified) ?? -1) - (giorniDa(x.modified) ?? -1));
      return /*#__PURE__*/React.createElement("div", {
        className: "ga-tabwrap"
      }, /*#__PURE__*/React.createElement("table", {
        className: "ga-tab ga-tab--compatta ga-tab--anomalie"
      }, /*#__PURE__*/React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "Codice"), /*#__PURE__*/React.createElement("th", null, "S/N"), /*#__PURE__*/React.createElement("th", null, "Anomalia"), /*#__PURE__*/React.createElement("th", null, "Stato"), /*#__PURE__*/React.createElement("th", null, "In carico a"), /*#__PURE__*/React.createElement("th", {
        className: "r"
      }, "Ferma da"))), /*#__PURE__*/React.createElement("tbody", null, righe.map(a => {
        const st = statoAnomalia(a);
        return /*#__PURE__*/React.createElement("tr", {
          key: a.item_id,
          className: a.item_id === sn.item_id ? "is-sel" : "",
          onClick: () => selectSn(a)
        }, /*#__PURE__*/React.createElement("td", {
          className: "ga-kcard__cod"
        }, codiceAnomalia(a.local_id)), /*#__PURE__*/React.createElement("td", {
          "data-l": "S/N"
        }, a.sn), /*#__PURE__*/React.createElement("td", {
          className: "ga-tab__txt ga-tab__lungo"
        }, a.testo || a.desc || "—"), /*#__PURE__*/React.createElement("td", {
          className: "ga-tab__stato"
        }, /*#__PURE__*/React.createElement("span", {
          className: `ga-pill ga-pill--${st.variant}`
        }, st.text), a.avanzamento_qualita && !a.chiudere && /*#__PURE__*/React.createElement("div", {
          className: "ga-hint"
        }, "Qualit\xE0 \xB7 ", a.avanzamento_qualita)), /*#__PURE__*/React.createElement("td", {
          className: "ga-tab__txt ga-tab__txt--stretto",
          "data-l": "In carico a"
        }, a.in_carico_a_me ? /*#__PURE__*/React.createElement("b", null, "Tu") : inCaricoTesto(a)), /*#__PURE__*/React.createElement("td", {
          className: "r",
          "data-l": "Ferma da"
        }, a.chiudere ? "—" : `${giorniDa(a.modified) ?? "—"} gg`));
      }))));
    }
    if (raggruppa === "pezzi") {
      // Una riga per S/N e una colonna per fase di controllo, dalla prima all'ultima; le colonne si chiudono.
      const colonne = fasiOp.length ? [...fasiOp].reverse() : [{
        k: "",
        nome: "",
        controllori: [],
        car: [],
        data: ""
      }];
      const perSn = new Map();
      lista.forEach(a => (a.pezzi_sn && a.pezzi_sn.length ? a.pezzi_sn : [a.sn || "—"]).forEach(s2 => {
        const k = String(s2).toLowerCase();
        if (!perSn.has(k)) perSn.set(k, {
          sn: s2,
          items: []
        });
        perSn.get(k).items.push(a);
      }));
      const righe = [...perSn.values()].sort((x, y) => x.sn.localeCompare(y.sn, "it", {
        numeric: true
      }));
      const classe = a => a.chiudere ? "ok" : isDaDecidere(a) ? "dec" : "corso";
      const pezzo = a => /*#__PURE__*/React.createElement("button", {
        type: "button",
        key: a.item_id,
        className: `ga-pz${a.item_id === sn.item_id ? " is-sel" : ""}`,
        title: a.tipo_difetto || undefined,
        onClick: () => selectSn(a)
      }, /*#__PURE__*/React.createElement("span", {
        className: `ga-pezzo ga-pezzo--${classe(a)}${a.item_id === sn.item_id ? " is-sel" : ""}`
      }, codiceAnomalia(a.local_id)), /*#__PURE__*/React.createElement("span", {
        className: "ga-pz__t"
      }, a.testo || a.desc || "—"));
      const gCol = f => ({
        key: `pezzi:${opKey(op)}:${f.k}`
      });
      const titolo = f => f.k ? `Fase ${f.nome}` : fasiOp.length ? "Senza fase" : "Anomalie";
      const testata = f => /*#__PURE__*/React.createElement("button", {
        type: "button",
        key: f.k || "senza",
        className: `ga-pf${f.nuova ? " is-nuova" : ""}${gruppoChiuso(gCol(f)) ? " is-chiuso" : ""}`,
        "aria-expanded": !gruppoChiuso(gCol(f)),
        title: gruppoChiuso(gCol(f)) ? "Apri la fase" : "Chiudi la fase",
        onClick: () => toggleGruppo(gCol(f))
      }, /*#__PURE__*/React.createElement("span", {
        className: "ga-pf__t"
      }, /*#__PURE__*/React.createElement("span", {
        className: "ga-grp__caret",
        "aria-hidden": "true"
      }, "\u25BE"), " ", titolo(f)), !gruppoChiuso(gCol(f)) && f.k && /*#__PURE__*/React.createElement("small", null, [f.controllori.join(", "), fmtData(f.data), f.car.length ? `CAR ${f.car.join(", ")}` : ""].filter(Boolean).join(" · ")));
      const della = (r, f) => r.items.filter(a => !fasiOp.length || chiaveFase(a.fase) === f.k);
      if (isMobile) {
        // Da telefono: una fase sotto l'altra, dentro i S/N che hanno anomalie.
        return /*#__PURE__*/React.createElement("div", {
          className: "ga-pezzi-m"
        }, colonne.map(f => /*#__PURE__*/React.createElement("div", {
          key: f.k || "senza",
          className: "ga-pezzi-m__sn"
        }, testata(f), !gruppoChiuso(gCol(f)) && righe.filter(r => della(r, f).length).map(r => /*#__PURE__*/React.createElement("div", {
          key: r.sn,
          className: "ga-pezzi-m__tipo"
        }, /*#__PURE__*/React.createElement("span", {
          className: "ga-kcard__cod"
        }, r.sn), della(r, f).map(pezzo))))));
      }
      return /*#__PURE__*/React.createElement("div", {
        className: "ga-tabwrap"
      }, /*#__PURE__*/React.createElement("div", {
        className: "ga-pezzi",
        style: {
          gridTemplateColumns: `120px ${colonne.map(f => gruppoChiuso(gCol(f)) ? "minmax(96px, max-content)" : "minmax(180px, 1fr)").join(" ")}`
        }
      }, /*#__PURE__*/React.createElement("span", {
        className: "ga-pezzi__h"
      }, "S/N"), colonne.map(testata), righe.map(r => /*#__PURE__*/React.createElement(React.Fragment, {
        key: r.sn
      }, /*#__PURE__*/React.createElement("span", {
        className: "ga-kcard__cod ga-pezzi__sn"
      }, r.sn), colonne.map(f => {
        const qui = della(r, f);
        return /*#__PURE__*/React.createElement("span", {
          key: f.k || "senza",
          className: "ga-pezzi__cella"
        }, !qui.length ? /*#__PURE__*/React.createElement("span", {
          className: "ga-hint"
        }, "\u2014") : gruppoChiuso(gCol(f)) ? /*#__PURE__*/React.createElement("span", {
          className: "ga-hint"
        }, qui.length) : qui.map(pezzo));
      })))));
    }
    if (raggruppa === "sn" && fasiOp.length) return /*#__PURE__*/React.createElement("div", {
      className: "ga-grps"
    }, fasiOp.map(renderFase));
    return /*#__PURE__*/React.createElement("div", {
      className: "ga-grps"
    }, gruppiAnomalie.map(renderGruppo));
  };
  const rigaOp = o => {
    const sel = opKey(o) === opKey(op);
    const aperte = apertiDi(o);
    const daDec = daDecidereDi(o);
    const inCorso = Math.max(0, aperte - daDec);
    return {
      sel,
      aperte,
      daDec,
      inCorso,
      tot: Number(o.anomalie_count || 0)
    };
  };
  const renderVistaOrdini = () => {
    if (vistaOp === "coda") {
      const lista = [...filteredOrdini].sort((x, y) => (y.anomalie_in_carico_count > 0) - (x.anomalie_in_carico_count > 0) || (y.ferma_da_giorni ?? -1) - (x.ferma_da_giorni ?? -1));
      return lista.map(o => {
        const {
          sel
        } = rigaOp(o);
        const n = Number(o.anomalie_in_carico_count || 0);
        const g = o.ferma_da_giorni;
        return /*#__PURE__*/React.createElement("button", {
          type: "button",
          key: opKey(o),
          className: `ga-coda${sel ? " is-sel" : ""}`,
          onClick: () => selectOp(o)
        }, /*#__PURE__*/React.createElement("span", {
          className: "ga-coda__id"
        }, o.id, " ", badgeMsg(o)), /*#__PURE__*/React.createElement("span", {
          className: "ga-coda__sub"
        }, o.pn && o.pn !== "—" ? o.pn : "—", " \xB7 ", n ? `${n} tu${n === 1 ? "a" : "e"}` : "niente per te"), /*#__PURE__*/React.createElement("span", {
          className: `ga-coda__eta${g >= 3 ? " is-hot" : ""}`
        }, n && g != null ? /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("b", null, g), /*#__PURE__*/React.createElement("small", null, g === 1 ? "giorno" : "giorni")) : /*#__PURE__*/React.createElement("small", null, "\u2014")));
      });
    }
    if (vistaOp === "persona") {
      const per = {};
      filteredOrdini.forEach(o => {
        (per[o.capo || "—"] = per[o.capo || "—"] || []).push(o);
      });
      return Object.keys(per).sort().map(capo => {
        const g = {
          key: `capo:${capo}`,
          chiusoDiSerie: false
        };
        const chiuso = gruppoChiuso(g);
        const daDec = per[capo].reduce((n, o) => n + daDecidereDi(o), 0);
        return /*#__PURE__*/React.createElement("div", {
          key: capo,
          className: `ga-grp ga-grp--blocco${chiuso ? " is-chiuso" : ""}`
        }, /*#__PURE__*/React.createElement("div", {
          className: "ga-grp__head"
        }, /*#__PURE__*/React.createElement("button", {
          type: "button",
          className: "ga-grp__toggle",
          "aria-expanded": !chiuso,
          onClick: () => toggleGruppo(g)
        }, /*#__PURE__*/React.createElement("span", {
          className: "ga-grp__line"
        }, /*#__PURE__*/React.createElement("span", {
          className: "ga-grp__caret",
          "aria-hidden": "true"
        }, "\u25BE"), /*#__PURE__*/React.createElement("span", {
          className: "ga-grp__label"
        }, capo), /*#__PURE__*/React.createElement("span", {
          className: "ga-grp__n"
        }, per[capo].length), daDec > 0 && /*#__PURE__*/React.createElement("span", {
          className: "ga-blk__todo"
        }, daDec, " da decidere")))), !chiuso && /*#__PURE__*/React.createElement("div", {
          className: "ga-grp__body"
        }, per[capo].map(o => renderOpRiga(o))));
      });
    }
    if (vistaOp === "controllore") {
      // Un OP con anomalie di più persone sta sotto ognuna. Se si cerca un nome, restano solo i controllori che
      // corrispondono; cercando OP, P/N o capocommessa restano tutti quelli degli OP trovati.
      const q = searchOp.trim().toLowerCase();
      const per = {};
      filteredOrdini.forEach(o => controlloriDi(o, pageFilter).forEach(c => {
        (per[c.id] = per[c.id] || {
          id: c.id,
          nome: c.nome,
          righe: []
        }).righe.push([o, c]);
      }));
      const tutti = Object.values(per).sort((a, b) => a.nome.localeCompare(b.nome));
      const trovati = q ? tutti.filter(p => nomeCorrisponde(p.nome, q)) : [];
      const gruppi = trovati.length ? trovati : tutti;
      if (!gruppi.length) return /*#__PURE__*/React.createElement("div", {
        className: "ga-empty"
      }, "Nessun controllore per questi OP.");
      return gruppi.map(p => {
        const g = {
          key: `contr:${p.id}`,
          chiusoDiSerie: !trovati.length
        };
        const chiuso = gruppoChiuso(g);
        const somma = k => p.righe.reduce((n, [, c]) => n + c[k], 0);
        const aperte = somma("aperte"),
          daDec = somma("da_decidere");
        return /*#__PURE__*/React.createElement("div", {
          key: p.id,
          className: `ga-grp ga-grp--blocco${chiuso ? " is-chiuso" : ""}`
        }, /*#__PURE__*/React.createElement("div", {
          className: "ga-grp__head"
        }, /*#__PURE__*/React.createElement("button", {
          type: "button",
          className: "ga-grp__toggle",
          "aria-expanded": !chiuso,
          onClick: () => toggleGruppo(g)
        }, /*#__PURE__*/React.createElement("span", {
          className: "ga-grp__line"
        }, /*#__PURE__*/React.createElement("span", {
          className: "ga-grp__caret",
          "aria-hidden": "true"
        }, "\u25BE"), /*#__PURE__*/React.createElement("span", {
          className: "ga-grp__label"
        }, p.nome), /*#__PURE__*/React.createElement("span", {
          className: "ga-grp__n",
          title: "Anomalie aperte inserite da questa persona"
        }, aperte, " apert", aperte === 1 ? "a" : "e"), daDec > 0 && /*#__PURE__*/React.createElement("span", {
          className: "ga-blk__todo"
        }, daDec, " da decidere")))), !chiuso && /*#__PURE__*/React.createElement("div", {
          className: "ga-grp__body"
        }, p.righe.map(([o, c]) => renderOpRiga(o, c))));
      });
    }
    if (vistaOp === "tabella") {
      const val = (o, k) => ({
        op: o.id,
        pn: o.pn,
        capo: o.capo,
        car: o.car,
        dec: daDecidereDi(o),
        corso: rigaOp(o).inCorso,
        chiuse: Number(o.anomalie_count || 0) - apertiDi(o),
        tue: Number(o.anomalie_in_carico_count || 0),
        ferma: o.ferma_da_giorni ?? -1
      })[k];
      const lista = [...filteredOrdini].sort((x, y) => {
        const a = val(x, ordineTab.k),
          b = val(y, ordineTab.k);
        const c = typeof a === "number" ? a - b : String(a || "").localeCompare(String(b || ""));
        return ordineTab.desc ? -c : c;
      });
      const th = (k, l, r) => /*#__PURE__*/React.createElement("th", {
        className: r ? "r" : ""
      }, /*#__PURE__*/React.createElement("button", {
        type: "button",
        className: "ga-tab__sort",
        onClick: () => setOrdineTab(p => ({
          k,
          desc: p.k === k ? !p.desc : true
        }))
      }, l, ordineTab.k === k ? ordineTab.desc ? " ↓" : " ↑" : ""));
      const ORDINA = [["ferma", "Ferma da"], ["dec", "Da decidere"], ["tue", "Tue"], ["corso", "In corso"], ["chiuse", "Chiuse"], ["op", "OP"], ["pn", "P/N"], ["capo", "Capocommessa"], ["car", "CAR"]];
      return /*#__PURE__*/React.createElement("div", {
        className: "ga-tabwrap"
      }, isMobile && /*#__PURE__*/React.createElement("div", {
        className: "ga-ordina"
      }, /*#__PURE__*/React.createElement("label", null, /*#__PURE__*/React.createElement("span", null, "Ordina per"), /*#__PURE__*/React.createElement("select", {
        className: "ga-input",
        value: ordineTab.k,
        onChange: e => setOrdineTab(p => ({
          ...p,
          k: e.target.value
        }))
      }, ORDINA.map(([k, l]) => /*#__PURE__*/React.createElement("option", {
        key: k,
        value: k
      }, l)))), /*#__PURE__*/React.createElement("button", {
        type: "button",
        className: "ga-chip-opt",
        onClick: () => setOrdineTab(p => ({
          ...p,
          desc: !p.desc
        }))
      }, ordineTab.desc ? "↓ Decrescente" : "↑ Crescente")), /*#__PURE__*/React.createElement("table", {
        className: "ga-tab ga-tab--op"
      }, /*#__PURE__*/React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, th("op", "OP"), th("pn", "P/N"), th("capo", "Capocommessa"), th("car", "CAR"), th("dec", "Da decidere", 1), th("corso", "In corso", 1), th("chiuse", "Chiuse", 1), th("tue", "Tue", 1), th("ferma", "Ferma da", 1))), /*#__PURE__*/React.createElement("tbody", null, lista.map(o => {
        const {
          sel,
          daDec,
          inCorso
        } = rigaOp(o);
        return /*#__PURE__*/React.createElement("tr", {
          key: opKey(o),
          className: sel ? "is-sel" : "",
          onClick: () => {
            selectOp(o);
            setVistaOp("elenco");
          },
          title: "Apri l'OP"
        }, /*#__PURE__*/React.createElement("td", {
          className: "ga-tab__op"
        }, /*#__PURE__*/React.createElement("b", null, o.id), " ", badgeMsg(o)), /*#__PURE__*/React.createElement("td", {
          className: "ga-tab__pn"
        }, o.pn), /*#__PURE__*/React.createElement("td", {
          "data-l": "Capocommessa"
        }, o.capo), /*#__PURE__*/React.createElement("td", {
          "data-l": "CAR"
        }, o.car), /*#__PURE__*/React.createElement("td", {
          className: "r",
          "data-l": "Da decidere"
        }, daDec ? /*#__PURE__*/React.createElement("span", {
          className: "ga-cnt ga-cnt--dec"
        }, daDec) : "—"), /*#__PURE__*/React.createElement("td", {
          className: "r",
          "data-l": "In corso"
        }, inCorso || "—"), /*#__PURE__*/React.createElement("td", {
          className: "r",
          "data-l": "Chiuse"
        }, Number(o.anomalie_count || 0) - apertiDi(o) || "—"), /*#__PURE__*/React.createElement("td", {
          className: "r",
          "data-l": "Tue"
        }, o.anomalie_in_carico_count || "—"), /*#__PURE__*/React.createElement("td", {
          className: "r",
          "data-l": "Ferma da"
        }, o.anomalie_in_carico_count && o.ferma_da_giorni != null ? `${o.ferma_da_giorni} gg` : "—"));
      }))));
    }
    return filteredOrdini.map(o => renderOpRiga(o));
  };
  const apriDalRegistro = e => {
    setPagina(null);
    setSoloDi(null);
    const o = ordini.find(x => String(x.id || "").toLowerCase() === String(e.op_id || "").toLowerCase());
    if (!o) {
      flash({
        ok: false,
        text: `OP ${e.op_id} non presente nell'elenco`
      });
      return;
    }
    if (opKey(o) === opKey(op)) {
      const a = anomalie.find(x => String(x.local_id) === String(e.anomalia_id));
      if (a) setSelectedSnId(a.item_id);
      return;
    }
    daAprireRef.current = e.anomalia_id;
    setSelectedOpKey(opKey(o));
  };
  const STRISCIA = "40px";
  const chatColonna = !isMobile && !!chatOp;
  const conChat = g => chatColonna ? {
    gridTemplateColumns: `${g.gridTemplateColumns} ${!colChiuse.chat && !chatSopra ? "clamp(340px,22vw,440px)" : STRISCIA}`
  } : g;
  const gridCols = isMobile ? undefined : conChat((() => {
    const base = isTablet ? ["250px", "270px", "minmax(0,1fr)"] : ["310px", "330px", "minmax(0,1fr)"];
    const c1 = colChiuse.op ? STRISCIA : base[0];
    if (vistaOp === "tabella" && !colChiuse.op) return {
      gridTemplateColumns: "minmax(0,1fr) minmax(0,0.9fr)"
    };
    if (vistaOp === "tabella") return {
      gridTemplateColumns: `${STRISCIA} minmax(0,1fr)`
    };
    if (colChiuse.sn) return {
      gridTemplateColumns: `${c1} ${STRISCIA} minmax(0,1fr)`
    };
    if (raggruppa === "kanban") return {
      gridTemplateColumns: `${c1} minmax(0,2.3fr) minmax(340px,1fr)`
    };
    if (VISTE_LARGHE.includes(raggruppa)) return {
      gridTemplateColumns: `${c1} minmax(0,1.6fr) minmax(360px,1fr)`
    };
    return {
      gridTemplateColumns: `${c1} ${base[1]} ${base[2]}`
    };
  })());
  // ── Comandi della decisione: gli stessi nella scheda e nella conversazione ──
  const renderDecisioneFlag = () => /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("div", {
    className: "ga-flags"
  }, /*#__PURE__*/React.createElement(FlagToggle, {
    label: "Aprire RDC",
    checked: aprireRdc,
    disabled: !canEditSelected,
    onChange: () => setAprireRdc(!aprireRdc)
  }), /*#__PURE__*/React.createElement(FlagToggle, {
    label: "Segnalare al cliente",
    checked: segnalare,
    disabled: !canEditSelected,
    onChange: toggleSegnalare
  }), /*#__PURE__*/React.createElement(FlagToggle, {
    label: "Segnala a terzista",
    checked: terzista,
    disabled: !canEditSelected,
    onChange: toggleTerzista
  }), /*#__PURE__*/React.createElement(FlagToggle, {
    label: "Segnala a CAR",
    hint: "I CAR scelti ricevono una mail con questa anomalia",
    checked: segnalaCar,
    disabled: !canEditSelected,
    onChange: toggleSegnalaCar
  }), /*#__PURE__*/React.createElement(FlagToggle, {
    label: "Pezzi precedenti al benestare",
    checked: pezziPrec,
    disabled: !canEditSelected,
    onChange: () => setPezziPrec(!pezziPrec)
  }), sn.local_id && !sn.chiudere && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-chip-opt",
    onClick: apriSmo,
    disabled: !SMO_REDIGE || !canEditSelected,
    title: SMO_REDIGE ? "Scheda modifica lavorazione (MOD.003): attrezzatura, programma o ciclo" : "Serve un ruolo della casella Redattore nelle Impostazioni SMO"
  }, "\uFF0B Crea SMO")), (segnalare || terzista || segnalaCar) && /*#__PURE__*/React.createElement("div", {
    className: "ga-segnalati-riga"
  }, /*#__PURE__*/React.createElement("span", {
    className: "ga-hint"
  }, "Hai gi\xE0 fatto tu la segnalazione? Spunta \xABSegnalato\xBB."), [["cliente", segnalare, "Segnalato al cliente"], ["terzista", terzista, "Segnalato al terzista"]].filter(([, on]) => on).map(([chi,, label]) => {
    const reg = sn[`segnalato_${chi}`];
    return /*#__PURE__*/React.createElement("span", {
      key: chi,
      className: "ga-segnalato-voce"
    }, /*#__PURE__*/React.createElement(FlagToggle, {
      label: label,
      checked: segnalati[chi],
      disabled: !canEditSelected || !!reg && ruoloSegnalato(sn, chi) === "qualita",
      onChange: () => toggleSegnalato(chi)
    }), reg && /*#__PURE__*/React.createElement("span", {
      className: "ga-hint"
    }, "il ", reg.il, reg.da ? ` da ${reg.da}` : "", ruoloSegnalato(sn, chi) === "qualita" ? " (qualità)" : ""));
  }), segnalaCar && /*#__PURE__*/React.createElement("span", {
    className: "ga-segnalato-voce"
  }, /*#__PURE__*/React.createElement(FlagToggle, {
    label: "Segnalato al CAR",
    checked: !!sn.segnalato_car,
    disabled: true,
    onChange: () => {}
  }), /*#__PURE__*/React.createElement("span", {
    className: "ga-hint"
  }, sn.segnalato_car ? `il ${sn.segnalato_car.il} · mail dal portale` : "si spunta da solo quando parte la mail ai CAR scelti"))), /*#__PURE__*/React.createElement(SmoCollegate, {
    lista: sn.smo,
    anomaliaChiusa: !!sn.chiudere
  }), !sn.chiudere && sn.item_id && (() => {
    // Cosa succede al salvataggio della decisione del capocommessa.
    const info = infoAttesa && !chiudere;
    const infoSalvata = info && !!passaA && passaA === baseline.passaA && normalizeChoice(baseline.avanzamento) === AVANZAMENTO_INFO_RICHIESTE;
    const attesa = STATI_RISPOSTA.includes(statoCanonico(avanzamento));
    const manca = [];
    if (aprireRdc && !String(rdcNum || "").trim()) manca.push("il numero RDC");
    if (segnalare && !segnalati.cliente) manca.push("la segnalazione al cliente");
    if (terzista && !segnalati.terzista) manca.push("la segnalazione al terzista");
    const variante = info ? "info" : chiudere ? "ok" : "aperta";
    const testo = info && infoDaQualita && !passaA ? "Torna al capocommessa: servono ulteriori informazioni" : infoSenzaChi ? "Scegli in «Poi passa a» a chi chiedere le informazioni" : info && passaA === "ruolo:cc" ? "Resta in carico al capocommessa, in attesa di informazioni" : infoSalvata && passaA !== "persona:" ? `In attesa di informazioni da ${etichettaPassa(passaA)}` : chiudere ? "✓ Al salvataggio l'anomalia si chiude" : attesa ? "Al salvataggio resta in attesa della risposta: la registra chi ha fatto la segnalazione" : richiestaAperta(sn) ? "C'è una richiesta di informazioni aperta: l'anomalia resta aperta finché non arriva la risposta" : passaA === "persona:" ? "Scegli in «Poi passa a» la persona che prende l'anomalia" : passaA && passaA !== "chiudi" ? `Al salvataggio passa a ${etichettaPassa(passaA)}` : aprireRdc || segnalare || terzista || segnalaCar || baseline.avanzamento !== DEFAULT_AVANZAMENTO || note.trim() ? "Al salvataggio passa alla qualità" : "";
    if (!testo) return null;
    return /*#__PURE__*/React.createElement("div", {
      className: `ga-chiusura ga-chiusura--${variante}`,
      role: "status"
    }, /*#__PURE__*/React.createElement("div", {
      className: "ga-chiusura__t"
    }, testo), infoSenzaChi && /*#__PURE__*/React.createElement("div", {
      className: "ga-chiusura__d"
    }, "Chi scegli prende in carico l'anomalia e riceve le tue note. Senza una scelta la decisione non si salva."), !chiudere && !info && !attesa && manca.length > 0 && /*#__PURE__*/React.createElement("div", {
      className: "ga-chiusura__d"
    }, "La qualit\xE0 completa ", manca.join(", "), "; senza RDC le segnalazioni fatte chiudono l'anomalia."));
  })(), segnalaCar && /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement(FieldLabel, null, "A quale CAR?"), carOpzioni.length === 0 ? /*#__PURE__*/React.createElement("div", {
    className: "ga-hint"
  }, "Nessun CAR sull'OP e nessun capo reparto in Configurazione.") : /*#__PURE__*/React.createElement("div", {
    className: "ga-chips"
  }, carOpzioni.map(nome => /*#__PURE__*/React.createElement(Chip, {
    key: nome,
    active: carScelti.some(n => stessaPersona(n, nome)),
    onClick: () => canEditSelected && toggleCarScelto(nome)
  }, nome, sn.fase_car && stessaPersona(sn.fase_car, nome) ? " · CAR della fase" : isCarDellOp(nome) ? " · CAR dell'OP" : ""))), /*#__PURE__*/React.createElement("div", {
    className: "ga-hint"
  }, carScelti.length ? `Al salvataggio la mail «Segnala a CAR» va solo a: ${carScelti.join(", ")} (chi l'ha già ricevuta non la riceve di nuovo).` : "Scegli almeno un CAR: senza scelta la segnalazione non parte.", " ", "Il CAR ", sn.fase_car ? "della fase" : "dell'OP", " riceve comunque il riepilogo delle modifiche, come sempre.")));
  const renderDecisioneCampi = () => /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("div", {
    className: "ga-grid2"
  }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement(FieldLabel, null, "Avanzamento"), /*#__PURE__*/React.createElement("select", {
    className: `ga-input${canEditSelected && (notaSenzaStato || rispostaSenzaStato) ? " is-invalid" : ""}`,
    value: avanzamento,
    onChange: e => setAvanzamento(e.target.value),
    disabled: !canEditSelected
  }, avanzamentoOptions.map(opt => /*#__PURE__*/React.createElement("option", {
    key: opt
  }, opt))))), !sn.chiudere && /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement(FieldLabel, null, "Poi passa a"), chiudereAuto ? /*#__PURE__*/React.createElement("div", {
    className: "ga-hint"
  }, "Con questa decisione l'anomalia si chiude da sola.") : /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("div", {
    className: "ga-passa"
  }, PASSA_A_RUOLI.map(([v]) => /*#__PURE__*/React.createElement("button", {
    key: v,
    type: "button",
    className: `ga-chip-opt${passaA === v ? " is-on" : ""}`,
    disabled: !canEditSelected,
    onClick: () => scegliPassa(passaA === v ? "" : v)
  }, etichettaPassa(v))), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: `ga-chip-opt${String(passaA).startsWith("persona:") ? " is-on" : ""}`,
    disabled: !canEditSelected,
    onClick: () => scegliPassa(String(passaA).startsWith("persona:") ? "" : "persona:")
  }, String(passaA).startsWith("persona:") && passaA !== "persona:" ? `Altra persona · ${etichettaPassa(passaA)}` : "Altra persona…"), CC_PUO_CHIUDERE && /*#__PURE__*/React.createElement("span", {
    className: "ga-passa__sep",
    "aria-hidden": "true"
  }), CC_PUO_CHIUDERE && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: `ga-chip-opt${passaA === "chiudi" ? " is-on" : ""}`,
    disabled: !canEditSelected,
    onClick: () => scegliPassa(passaA === "chiudi" ? "" : "chiudi")
  }, "\u2713 ", segnalare || terzista ? "Segnala e chiudi l'anomalia" : "Chiudi l'anomalia")), String(passaA).startsWith("persona:") && /*#__PURE__*/React.createElement("select", {
    className: `ga-input ga-input--sotto${passaA === "persona:" ? " is-invalid" : ""}`,
    value: passaA.slice(8),
    disabled: !canEditSelected || personePassa === null,
    onChange: e => {
      setPassaToccato(true);
      setPassaA(`persona:${e.target.value}`);
    }
  }, /*#__PURE__*/React.createElement("option", {
    value: ""
  }, personePassa && personePassa.length ? "Scegli la persona…" : "Caricamento…"), sn.passa_a && sn.passa_a.startsWith("persona:") && !(personePassa || []).some(x => `persona:${x.id}` === sn.passa_a) && /*#__PURE__*/React.createElement("option", {
    value: sn.passa_a.slice(8)
  }, sn.passa_a_nome || "persona indicata"), (personePassa || []).map(x => /*#__PURE__*/React.createElement("option", {
    key: x.id,
    value: String(x.id)
  }, x.nome))), /*#__PURE__*/React.createElement("div", {
    className: "ga-hint ga-passa__hint"
  }, passaA === "chiudi" ? segnalare || terzista ? "Registra la segnalazione come fatta e chiude l'anomalia al salvataggio." : "Chiude al salvataggio anche se mancano dei passi." : infoSenzaChi ? "Da scegliere: con «In attesa di ulteriori informazioni» serve sapere a chi le chiedi." : !passaA ? "Nessuna scelta: decide la tabella «Chi ha in carico» di Configurazione (di solito la qualità)." : `${passaA === propostaPassaA(avanzamento) ? `Proposto da «${normalizeChoice(avanzamento)}». ` : ""}Riceve notifica e mail; la qualità vede il riepilogo.`))), notaCongelata ? /*#__PURE__*/React.createElement("div", {
    className: "ga-nota-ferma"
  }, /*#__PURE__*/React.createElement(FieldLabel, null, "Note gi\xE0 inviate"), /*#__PURE__*/React.createElement("div", {
    className: "ga-nota-ferma__testo"
  }, baseline.note), /*#__PURE__*/React.createElement("div", {
    className: "ga-hint"
  }, "Congelate mentre si aspetta la risposta: quando arriva usa \xABRegistra risposta\u2026\xBB qui sopra.")) : /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement(FieldLabel, null, "Risposta / note per il reparto"), /*#__PURE__*/React.createElement("textarea", {
    className: "ga-input",
    rows: 3,
    value: note,
    onChange: e => setNote(e.target.value),
    disabled: !canEditSelected,
    placeholder: "Decisione, istruzioni di rilavorazione, riferimenti\u2026"
  })), canEditSelected && notaSenzaStato && /*#__PURE__*/React.createElement("div", {
    className: "ga-note ga-note--warn"
  }, NOTA_STATO_MSG), canEditSelected && chiudere && !sn.chiudere && !aprireRdc && esitiInfo && esitiInfo.serve_azione && /*#__PURE__*/React.createElement("div", {
    className: "ga-note ga-note--warn"
  }, "La prima decisione \xE8 stata \xABAzione di recupero\xBB: per chiudere registra l'azione effettuata in \xABTempi ed esiti\xBB."), canEditSelected && (altreAperte.length > 0 || giaDecise > 0) && /*#__PURE__*/React.createElement("div", {
    className: "ga-apply ga-apply--ambito"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-apply__t"
  }, "Applica la stessa decisione anche a"), /*#__PURE__*/React.createElement("div", {
    className: "ga-apply__opts",
    role: "radiogroup",
    "aria-label": "Applica la stessa decisione anche a"
  }, [["solo", "Solo questa", null], ...(sn.blocco_id ? [["blocco", "Stesso blocco di seriali", stessoBlocco.length]] : []), ["op", "Tutte le aperte dell'OP", altreAperte.length], ["mano", "Scelte a mano", null]].map(([k, label, n]) => /*#__PURE__*/React.createElement("button", {
    key: k,
    type: "button",
    role: "radio",
    "aria-checked": ambito === k,
    className: `ga-chip-opt${ambito === k ? " is-on" : ""}`,
    disabled: n === 0,
    onClick: () => setAmbito(k)
  }, label, n != null ? /*#__PURE__*/React.createElement("span", {
    className: "ga-chip-opt__n"
  }, n) : null))), ambito === "blocco" && /*#__PURE__*/React.createElement(PezziInteressati, {
    sn: sn,
    compact: true
  }), ambito === "mano" && /*#__PURE__*/React.createElement("div", {
    className: "ga-apply__mano"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-apply__mano-acts"
  }, /*#__PURE__*/React.createElement("span", {
    className: "ga-hint"
  }, scelteMano.filter(id => altreAperte.some(x => x.item_id === id)).length, " scelte su ", altreAperte.length), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-link",
    onClick: () => setScelteMano(altreAperte.map(x => x.item_id))
  }, "Tutte"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-link",
    onClick: () => setScelteMano([])
  }, "Nessuna")), altreAperte.length === 0 ? /*#__PURE__*/React.createElement("div", {
    className: "ga-hint"
  }, "Nessun'altra anomalia ", includiDecise ? "aperta" : "da decidere", ".") : gruppiPerSn(altreAperte).map(g => /*#__PURE__*/React.createElement("div", {
    key: g.chiave,
    className: "ga-apply__grp"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-apply__grp-t"
  }, "S/N ", g.titolo), g.righe.map(x => rigaScelta(x, scelteMano.includes(x.item_id), on => setScelteMano(p => on ? [...p, x.item_id] : p.filter(id => id !== x.item_id))))))), giaDecise > 0 && ambito !== "solo" && /*#__PURE__*/React.createElement("label", {
    className: "ga-apply__decise"
  }, /*#__PURE__*/React.createElement("input", {
    type: "checkbox",
    checked: includiDecise,
    onChange: e => setIncludiDecise(e.target.checked)
  }), /*#__PURE__*/React.createElement("span", null, "Includi anche le ", giaDecise, " gi\xE0 decise (la loro decisione viene sostituita)"))));
  const renderQualitaCampi = () => /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("div", {
    className: "ga-grid2"
  }, sn.aprire_rdc && /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement(FieldLabel, null, "Numero RDC"), /*#__PURE__*/React.createElement("input", {
    className: `ga-input${puoQualita && !qNum.trim() ? " is-invalid" : ""}`,
    placeholder: "Es. RDC-2026-014",
    value: qNum,
    onChange: e => setQNum(e.target.value),
    disabled: !puoQualita
  })), /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement(FieldLabel, null, "Avanzamento qualit\xE0"), /*#__PURE__*/React.createElement("select", {
    className: "ga-input",
    value: qAv,
    onChange: e => setQAv(e.target.value),
    disabled: !puoQualita
  }, /*#__PURE__*/React.createElement("option", {
    value: ""
  }, "\u2014 nessuno stato \u2014"), [...AVANZAMENTI_QUALITA, ...(qAv && !AVANZAMENTI_QUALITA.includes(qAv) ? [qAv] : [])].map(o => /*#__PURE__*/React.createElement("option", {
    key: o
  }, o))))), (sn.segnalare || sn.segnala_terzista) && /*#__PURE__*/React.createElement("div", {
    className: "ga-segnalati-riga"
  }, DESTINATARI.filter(d => d.chi === "cliente" ? sn.segnalare : sn.segnala_terzista).map(d => {
    const reg = sn[`segnalato_${d.chi}`];
    const delCc = !!reg && ruoloSegnalato(sn, d.chi) === "cc";
    return /*#__PURE__*/React.createElement("span", {
      key: d.chi,
      className: "ga-segnalato-voce"
    }, /*#__PURE__*/React.createElement(FlagToggle, {
      label: d.segnalato,
      checked: qSeg[d.chi],
      disabled: !puoQualita || delCc,
      onChange: () => setQSeg(p => ({
        ...p,
        [d.chi]: !p[d.chi]
      }))
    }), /*#__PURE__*/React.createElement("span", {
      className: "ga-hint"
    }, reg ? `il ${reg.il}${reg.da ? ` da ${reg.da}` : ""}${delCc ? " (capocommessa)" : ""}` : "se il capocommessa non l'ha fatto"));
  })), /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement(FieldLabel, null, "Note della qualit\xE0"), /*#__PURE__*/React.createElement("textarea", {
    className: "ga-input",
    rows: 3,
    value: qNote,
    onChange: e => setQNote(e.target.value),
    disabled: !puoQualita,
    placeholder: "Valutazione, riferimenti RDC, indicazioni\u2026"
  })));
  const renderQualitaAmbito = () => qPossibili.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "ga-apply ga-apply--ambito"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-apply__t"
  }, "Applica anche a"), /*#__PURE__*/React.createElement("div", {
    className: "ga-apply__opts",
    role: "radiogroup",
    "aria-label": "Applica la decisione qualit\xE0 anche a"
  }, [["solo", "Solo questa", null], ["sn", "Stesso S/N", qStessoSn.length], ["op", "Tutte le aperte dell'OP", qAltre.length], ["mano", "Scelte a mano", null]].map(([k, label, n]) => /*#__PURE__*/React.createElement("button", {
    key: k,
    type: "button",
    role: "radio",
    "aria-checked": qAmbito === k,
    className: `ga-chip-opt${qAmbito === k ? " is-on" : ""}`,
    disabled: n === 0 && qAmbito !== k,
    onClick: () => setQAmbito(k)
  }, label, n != null ? /*#__PURE__*/React.createElement("span", {
    className: "ga-chip-opt__n"
  }, n) : null))), sn.aprire_rdc && /*#__PURE__*/React.createElement("div", {
    className: "ga-apply__opts",
    role: "radiogroup",
    "aria-label": "Cosa applicare alle altre"
  }, [["tutto", "Tutta la decisione"], ["rdc", "Solo il numero RDC"]].map(([k, label]) => /*#__PURE__*/React.createElement("button", {
    key: k,
    type: "button",
    role: "radio",
    "aria-checked": qCosaVale === k,
    className: `ga-chip-opt${qCosaVale === k ? " is-on" : ""}`,
    onClick: () => setQCosa(k)
  }, label))), qAmbito === "mano" && /*#__PURE__*/React.createElement("div", {
    className: "ga-apply__mano"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-apply__mano-acts"
  }, /*#__PURE__*/React.createElement("span", {
    className: "ga-hint"
  }, qBersagli.length, " scelte su ", qAltre.length), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-link",
    onClick: () => setQScelte(qAltre.map(x => x.item_id))
  }, "Tutte"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-link",
    onClick: () => setQScelte([])
  }, "Nessuna")), qAltre.length === 0 ? /*#__PURE__*/React.createElement("div", {
    className: "ga-hint"
  }, "Nessun'altra anomalia.") : gruppiPerSn(qAltre).map(g => /*#__PURE__*/React.createElement("div", {
    key: g.chiave,
    className: "ga-apply__grp"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-apply__grp-t"
  }, "S/N ", g.titolo), g.righe.map(x => rigaScelta(x, qScelte.includes(x.item_id), on => setQScelte(p => on ? [...p, x.item_id] : p.filter(id => id !== x.item_id))))))), qGiaFatte > 0 && /*#__PURE__*/React.createElement("label", {
    className: "ga-apply__decise"
  }, /*#__PURE__*/React.createElement("input", {
    type: "checkbox",
    checked: qIncludi,
    onChange: e => setQIncludi(e.target.checked)
  }), /*#__PURE__*/React.createElement("span", null, qCosaVale === "rdc" ? qGiaFatte === 1 ? "Includi anche quella con un altro numero RDC (viene sostituito)" : `Includi anche le ${qGiaFatte} con un altro numero RDC (viene sostituito)` : qGiaFatte === 1 ? "Includi anche quella già gestita dalla qualità (la sua decisione viene sostituita)" : `Includi anche le ${qGiaFatte} già gestite dalla qualità (la loro decisione viene sostituita)`)));
  const renderQualitaAzioni = () => {
    const chiudeQ = chiudeQualita(sn);
    return /*#__PURE__*/React.createElement(React.Fragment, null, renderQualitaAmbito(), chiudeQ && /*#__PURE__*/React.createElement("div", {
      className: "ga-note ga-note--ok"
    }, "Al salvataggio l'anomalia si chiude."), /*#__PURE__*/React.createElement("div", {
      className: "ga-qualita__acts"
    }, /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-btn ga-btn--ghost-dark",
      disabled: qBusy,
      onClick: () => apriChat({
        modo: "domanda",
        a: "cc"
      })
    }, "Richiedi info aggiuntive\u2026"), /*#__PURE__*/React.createElement("span", {
      className: "ga-qualita__spacer"
    }), /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-btn ga-btn--outline",
      disabled: qBusy,
      onClick: () => salvaQualita(false)
    }, qBusy ? "Salvataggio…" : "Salva"), /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-btn ga-btn--accent",
      disabled: qBusy,
      onClick: () => salvaQualita(true)
    }, "Chiudi l'anomalia")));
  };
  // Azioni nella conversazione dell'anomalia aperta: chi può decidere le trova anche lì.
  const azioniChat = [...(canEditSelected ? [{
    k: "az_cc",
    label: "Decidi",
    render: () => /*#__PURE__*/React.createElement(React.Fragment, null, renderGiro(), renderDecisioneFlag(), renderDecisioneCampi(), /*#__PURE__*/React.createElement("div", {
      className: "cv-acts"
    }, dirty && /*#__PURE__*/React.createElement("span", {
      className: "ga-hint cv-acts__t"
    }, "Modifiche non salvate"), dirty && /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-btn ga-btn--ghost-dark ga-btn--xs",
      disabled: saving,
      onClick: annullaModifiche
    }, "Annulla"), /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-btn ga-btn--outline ga-btn--xs",
      disabled: saving,
      onClick: () => handleSave()
    }, saving ? "Salvataggio…" : "Salva"), /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-btn ga-btn--accent ga-btn--xs",
      disabled: saving,
      onClick: salvaEProssima
    }, "Salva e prossima")))
  }] : []), ...(puoQualita ? [{
    k: "az_q",
    label: "Decisione qualità",
    render: () => /*#__PURE__*/React.createElement(React.Fragment, null, !canEditSelected && renderGiro(), renderQualitaCampi(), renderQualitaAzioni())
  }] : []), ...(!sn.chiudere && sn.puo_cambiare_incaricato && sn.local_id ? [{
    k: "az_inc",
    label: "Cambia incaricato",
    subito: () => apriCambiaIncaricato()
  }] : []), ...(sn.chiudere && sn.can_riaprire ? [{
    k: "az_riapri",
    label: saving ? "Riapertura…" : "Riapri anomalia",
    subito: riapri
  }] : []), ...(sn.chiudere && sn.correggi_chiusa ? [{
    k: "az_corr",
    label: "Correggi (resta chiusa)",
    subito: apriCorreggi
  }] : [])];
  const renderChat = () => {
    const perMe = (sn.richieste_info || []).some(r => r.aperta && (sn.ruoli_risposta || []).some(x => (r.destinatari || []).includes(x) && x !== r.mittente_ruolo));
    return /*#__PURE__*/React.createElement(Conversazione, {
      dati: chat,
      errore: chatErrore,
      opId: chatOp,
      anomaliaId: sn.local_id || "",
      livello: chatLivello,
      setLivello: setChatLivello,
      vista: chatVista,
      setVista: setChatVista,
      onApri: chatApriAnomalia,
      onVai: chatVai,
      onChiudi: isMobile ? null : () => toggleColonna("chat"),
      onInviato: chatInviato,
      onLetto: chatLetto,
      nomiDest: NOMI_DESTINATARI,
      ruoliRichiesta: sn.chiudere ? [] : sn.ruoli_richiesta || [],
      puoRispondere: perMe,
      puoAffidare: !!sn.puo_gestire_risposta && !sn.chiudere,
      citabili: citabili,
      caricaCitabili: caricaCitabili,
      azioni: azioniChat,
      persone: personeCompito,
      caricaPersone: caricaPersoneCompito,
      onDomanda: chatDomanda,
      onRisposta: chatRisposta,
      onPasso: chatPasso,
      onAffida: chatAffida,
      onFatto: v => setCompModal({
        tipo: "fatto",
        id: v.id_compito,
        cosa: v.testo,
        nota: "",
        files: [],
        busy: false,
        err: ""
      }),
      richiesta: chatRichiesta,
      onRichiestaLetta: () => setChatRichiesta(null)
    });
  };
  // Colonna chiusa: una striscia verticale con il titolo, un clic la riapre.
  const strisciaColonna = (k, titolo, sotto) => /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-col-strip",
    onClick: () => toggleColonna(k),
    title: `Apri «${titolo}»`
  }, /*#__PURE__*/React.createElement("span", {
    className: "ga-col-strip__ico",
    "aria-hidden": "true"
  }, "\u203A"), /*#__PURE__*/React.createElement("span", {
    className: "ga-col-strip__t"
  }, titolo, sotto ? ` · ${sotto}` : ""));
  const chiudiColonna = (k, titolo) => !isMobile && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-col__chiudi",
    onClick: () => toggleColonna(k),
    title: `Chiudi «${titolo}» e allarga il dettaglio`,
    "aria-label": `Chiudi la colonna ${titolo}`
  }, "\u2039");
  return /*#__PURE__*/React.createElement("div", {
    className: `ga${isMobile ? " ga--mobile" : ""}`
  }, /*#__PURE__*/React.createElement("header", {
    className: "ga-top"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-top__left"
  }, pagina ? /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-iconbtn",
    title: "Torna a Gestione anomalie",
    onClick: () => setPagina(null)
  }, Ico.back) : /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement(PercorsoHub, null), /*#__PURE__*/React.createElement("a", {
    href: "/anomalie-menu",
    className: "ga-iconbtn",
    title: "Torna al menu anomalie",
    "data-hub-percorso-indietro": ""
  }, Ico.back)), /*#__PURE__*/React.createElement("h1", {
    className: "ga-top__title"
  }, pagina ? "Registro attività" : isMobile && mobilePanel !== "ordini" && op.id ? op.id : "Gestione anomalie"), !isMobile && op.id && !pagina && /*#__PURE__*/React.createElement("span", {
    className: "ga-top__op"
  }, op.id, op.pn && op.pn !== "—" ? ` · ${op.pn}` : "")), /*#__PURE__*/React.createElement("div", {
    className: "ga-top__right"
  }, /*#__PURE__*/React.createElement("a", {
    className: "ga-btn ga-btn--accent",
    href: nuovaAnomaliaUrl,
    title: "Apri un nuovo controllo con segnalazione di anomalie"
  }, Ico.plus, !isMobile && /*#__PURE__*/React.createElement("span", null, "Nuova segnalazione")), CAN_REGISTRO && !pagina && !isMobile && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--ghost",
    onClick: () => setPagina({
      filtro: {}
    })
  }, "Registro attivit\xE0"), /*#__PURE__*/React.createElement("div", {
    className: "ga-menu"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-iconbtn",
    title: "Altre azioni",
    "aria-expanded": menuOpen,
    onClick: () => setMenuOpen(v => !v)
  }, Ico.more), menuOpen && /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("div", {
    className: "ga-menu__scrim",
    onClick: () => setMenuOpen(false)
  }), /*#__PURE__*/React.createElement("div", {
    className: "ga-menu__pop",
    role: "menu"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    role: "menuitem",
    disabled: !op.id,
    onClick: () => handleOpenReport()
  }, "Report OP"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    role: "menuitem",
    disabled: !op.id,
    onClick: () => handleOpenReport("pdf")
  }, "Report OP in PDF"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    role: "menuitem",
    disabled: !canEditSelected,
    onClick: duplica
  }, "Duplica anomalia come nuovo record"), isMobile && CAN_REGISTRO && !pagina && /*#__PURE__*/React.createElement("button", {
    type: "button",
    role: "menuitem",
    onClick: () => {
      setMenuOpen(false);
      setPagina({
        filtro: {}
      });
    }
  }, "Registro attivit\xE0"), IS_ADMIN && ADMIN_URL && /*#__PURE__*/React.createElement("a", {
    role: "menuitem",
    href: ADMIN_URL
  }, "Configurazione modulo")))))), pagina ? /*#__PURE__*/React.createElement(RegistroAttivita, {
    filtroIniziale: pagina.filtro,
    onApri: apriDalRegistro,
    onChiudi: () => setPagina(null),
    onCambiaIncaricato: e => {
      incDaStoriaRef.current = e.anomalia_id;
      apriDalRegistro(e);
    }
  }) : /*#__PURE__*/React.createElement("div", {
    className: "ga-cols",
    style: gridCols
  }, /*#__PURE__*/React.createElement("section", {
    className: `ga-col ga-col--op${!isMobile && colChiuse.op ? " is-chiusa" : ""}`,
    style: {
      display: showCol("ordini") ? undefined : "none"
    }
  }, !isMobile && colChiuse.op ? strisciaColonna("op", "Ordini di produzione", op.id || "") : /*#__PURE__*/React.createElement(React.Fragment, null, chiudiColonna("op", "Ordini di produzione"), /*#__PURE__*/React.createElement("div", {
    className: "ga-col__head"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-col__titlerow"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-col__title"
  }, "Ordini di produzione"), /*#__PURE__*/React.createElement("label", {
    className: "ga-vista"
  }, "Vista", /*#__PURE__*/React.createElement("select", {
    value: vistaOp,
    onChange: e => setVistaOp(e.target.value),
    "aria-label": "Vista della colonna ordini"
  }, VISTE_ORDINI.map(([k, l]) => /*#__PURE__*/React.createElement("option", {
    key: k,
    value: k
  }, l))))), /*#__PURE__*/React.createElement("div", {
    className: "ga-chips"
  }, [["aperte", "Con aperte"], ["in_carico", "In carico a me"], ["tutti", "Tutti"]].map(([v, l]) => /*#__PURE__*/React.createElement(Chip, {
    key: v,
    active: pageFilter === v,
    count: loadingOrdini ? "…" : contatoriFiltro[v],
    onClick: () => setPageFilter(v)
  }, l))), /*#__PURE__*/React.createElement("div", {
    className: "ga-search"
  }, Ico.search, /*#__PURE__*/React.createElement("input", {
    value: searchOp,
    onChange: e => setSearchOp(e.target.value),
    placeholder: "Cerca OP, P/N, capocommessa, CAR, controllore\u2026"
  }))), /*#__PURE__*/React.createElement("div", {
    className: "ga-col__body"
  }, loadingOrdini ? /*#__PURE__*/React.createElement("div", {
    className: "ga-empty"
  }, "Caricamento ordini\u2026") : filteredOrdini.length === 0 ? /*#__PURE__*/React.createElement("div", {
    className: "ga-empty"
  }, pageFilter === "in_carico" ? "Nessun OP con anomalie aperte in carico a te." : pageFilter === "aperte" ? "Nessun OP con anomalie aperte." : "Nessun ordine trovato.") : renderVistaOrdini()))), /*#__PURE__*/React.createElement("section", {
    className: `ga-col ga-col--sn${!isMobile && colChiuse.sn ? " is-chiusa" : ""}`,
    style: {
      display: showCol("serie") && !(vistaOp === "tabella" && !isMobile) ? undefined : "none"
    }
  }, !isMobile && colChiuse.sn ? strisciaColonna("sn", "Anomalie", sn.local_id ? codiceAnomalia(sn.local_id) : "") : /*#__PURE__*/React.createElement(React.Fragment, null, chiudiColonna("sn", "Anomalie"), op.id && (() => {
    // Scheda dell'OP scelto: persone, avanzamento e azioni sull'OP. Stessi
    // contatori della riga a sinistra (apertiDi / daDecidereDi).
    const tot = Number(op.anomalie_count || 0);
    const aperte = apertiDi(op);
    const daDec = daDecidereDi(op);
    const inCorso = Math.max(0, aperte - daDec);
    const chiuse = Math.max(0, tot - aperte);
    const perc = n => `${tot ? n / tot * 100 : 0}%`;
    return /*#__PURE__*/React.createElement("div", {
      className: "ga-opsheet"
    }, /*#__PURE__*/React.createElement("div", {
      className: "ga-opsheet__row"
    }, /*#__PURE__*/React.createElement("span", {
      className: "ga-opsheet__id"
    }, op.id), op.pn && op.pn !== "—" && /*#__PURE__*/React.createElement("span", {
      className: "ga-opsheet__pn"
    }, op.pn), /*#__PURE__*/React.createElement("span", {
      className: "ga-opsheet__acts"
    }, op.can_modifica_op && /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-op__clona",
      title: "Correggi il numero o i dati dell'OP inserito dal portale",
      onClick: () => apriModificaOp(op)
    }, Ico.edit, /*#__PURE__*/React.createElement("span", null, "Modifica OP")), tot > 0 && /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: `ga-op__clona${clonaIds ? " is-on" : ""}`,
      title: "Clona: scegli le anomalie da copiare su un nuovo OP",
      onClick: () => avviaClona(op)
    }, Ico.copy, /*#__PURE__*/React.createElement("span", null, "Clona")))), /*#__PURE__*/React.createElement("div", {
      className: "ga-opsheet__people"
    }, /*#__PURE__*/React.createElement("span", {
      title: op.capo_affidato ? `Affidato da ${op.capo_affidato.da}${op.capo_affidato.il ? ` il ${op.capo_affidato.il}` : ""} su tutto l'OP · di serie ${op.capo_di_serie}` : undefined
    }, /*#__PURE__*/React.createElement("b", null, "Capocommessa"), " ", op.capo || "—", op.capo_affidato ? ` · al posto di ${op.capo_di_serie}` : "", anomalie.some(a => a.puo_cambiare_capo_op) && /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-link",
      title: "Cambia il capocommessa di tutto l'OP (o solo di alcune anomalie)",
      onClick: () => apriCambiaCapo(sn.local_id && !sn.chiudere ? [sn.local_id] : []),
      style: {
        marginLeft: 8
      }
    }, "Cambia")), /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("b", null, "CAR"), " ", testoCarOp)), tot > 0 ? /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("div", {
      className: "ga-seg",
      role: "img",
      "aria-label": `${daDec} da decidere, ${inCorso} in corso, ${chiuse} chiuse`
    }, /*#__PURE__*/React.createElement("i", {
      className: "ga-seg--dec",
      style: {
        width: perc(daDec)
      }
    }), /*#__PURE__*/React.createElement("i", {
      className: "ga-seg--corso",
      style: {
        width: perc(inCorso)
      }
    }), /*#__PURE__*/React.createElement("i", {
      className: "ga-seg--ok",
      style: {
        width: perc(chiuse)
      }
    })), /*#__PURE__*/React.createElement("div", {
      className: "ga-opsheet__leg"
    }, /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("i", {
      className: "ga-seg--dec"
    }), daDec, " da decidere"), /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("i", {
      className: "ga-seg--corso"
    }), inCorso, " in corso"), /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("i", {
      className: "ga-seg--ok"
    }), chiuse, " chius", chiuse === 1 ? "a" : "e"))) : /*#__PURE__*/React.createElement("div", {
      className: "ga-opsheet__leg"
    }, "Nessuna anomalia"));
  })(), /*#__PURE__*/React.createElement("div", {
    className: "ga-col__head"
  }, !op.id && /*#__PURE__*/React.createElement("div", {
    className: "ga-col__title"
  }, "Anomalie"), clonaIds && /*#__PURE__*/React.createElement("div", {
    className: "ga-note ga-note--info"
  }, /*#__PURE__*/React.createElement("b", null, "Clona ", op.id), ": spunta le anomalie da copiare sul nuovo OP (anche le chiuse), poi \xABContinua\xBB."), /*#__PURE__*/React.createElement("div", {
    className: "ga-raggr"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-seg-ctl ga-seg-ctl--viste",
    role: "group",
    "aria-label": "Vista delle anomalie"
  }, VISTE_ANOMALIE.map(([k, l]) => /*#__PURE__*/React.createElement("button", {
    key: k,
    type: "button",
    className: raggruppa === k ? "is-on" : "",
    "aria-pressed": raggruppa === k,
    onClick: () => setRaggruppa(k)
  }, l))), pageFilter === "in_carico" && anomalie.length > 0 && /*#__PURE__*/React.createElement("label", {
    className: "ga-mostra-tutte",
    title: "In \xABIn carico a me\xBB compaiono solo le anomalie che toccano a te"
  }, /*#__PURE__*/React.createElement("input", {
    type: "checkbox",
    checked: mostraTutte,
    onChange: e => setMostraTutte(e.target.checked)
  }), /*#__PURE__*/React.createElement("span", null, "Mostra tutte (", anomalie.length, ") \xB7 tue ", nInCarico)), soloDiQui && /*#__PURE__*/React.createElement("div", {
    className: "ga-chips"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-chip-opt is-on",
    title: "Mostra le anomalie di tutti",
    onClick: () => setSoloDi(null)
  }, "Solo di ", soloDiQui.nome, " \u2715")), raggruppa === "sn" && /*#__PURE__*/React.createElement("div", {
    className: "ga-chips"
  }, /*#__PURE__*/React.createElement(Chip, {
    active: snFilter === "tutte",
    onClick: () => setSnFilter("tutte"),
    count: anomalieDiChi.length
  }, "Tutte"), /*#__PURE__*/React.createElement(Chip, {
    active: snFilter === "da_decidere",
    onClick: () => setSnFilter("da_decidere"),
    count: anomalieDiChi.filter(isDaDecidere).length,
    tone: "warn"
  }, "Da decidere"))), /*#__PURE__*/React.createElement("div", {
    className: "ga-search"
  }, Ico.search, /*#__PURE__*/React.createElement("input", {
    value: searchSn,
    onChange: e => setSearchSn(e.target.value),
    placeholder: "Cerca S/N, testo, controllore, codice AN-\u2026"
  }))), /*#__PURE__*/React.createElement("div", {
    className: "ga-col__body"
  }, loadingAnom ? /*#__PURE__*/React.createElement("div", {
    className: "ga-empty"
  }, "Caricamento\u2026") : !op.id ? /*#__PURE__*/React.createElement("div", {
    className: "ga-empty"
  }, "Seleziona un ordine.") : filteredSeriali.length === 0 ? /*#__PURE__*/React.createElement("div", {
    className: "ga-empty"
  }, soloDiQui && anomalie.length ? `Nessuna anomalia di ${soloDiQui.nome} con questi filtri.` : pageFilter === "in_carico" && !mostraTutte && anomalie.length ? "Nessuna anomalia di questo OP tocca a te. «Mostra tutte» per vederle." : raggruppa === "sn" && snFilter === "da_decidere" && anomalie.length ? "Nessuna anomalia da decidere: tutto gestito. ✓" : searchSn ? "Nessuna anomalia corrisponde alla ricerca." : "Nessuna anomalia registrata.", canEditCurrentOp && !anomalie.length && /*#__PURE__*/React.createElement("a", {
    className: "ga-btn ga-btn--accent ga-btn--sm",
    href: nuovaAnomaliaUrl
  }, Ico.plus, "Nuova segnalazione")) : renderVistaAnomalie()), clonaIds && /*#__PURE__*/React.createElement("div", {
    className: "ga-clona"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-clona__top"
  }, /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("b", null, clonaIds.length), " da copiare"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-link",
    onClick: () => toggleClona(anomalie.map(a => a.local_id), true)
  }, "Tutte"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-link",
    onClick: () => toggleClona(anomalie.filter(a => !a.chiudere).map(a => a.local_id), true)
  }, "Aperte"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-link",
    onClick: () => setClona(p => p ? {
      ...p,
      ids: []
    } : p)
  }, "Nessuna")), /*#__PURE__*/React.createElement("div", {
    className: "ga-clona__acts"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--ghost-dark ga-btn--xs",
    onClick: () => setClona(null)
  }, "Annulla"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--accent ga-btn--xs",
    disabled: !clonaIds.length,
    onClick: continuaClona
  }, "Continua ", Ico.next))))), /*#__PURE__*/React.createElement("section", {
    className: "ga-col ga-col--det",
    style: {
      display: showCol("dettaglio") ? undefined : "none"
    }
  }, coda && coda.n > 0 && (() => {
    const min = Math.max(0, Math.ceil((new Date(coda.partenza).getTime() - Date.now()) / 60000));
    return /*#__PURE__*/React.createElement("div", {
      className: "ga-coda",
      role: "status",
      title: "Il riepilogo a capocommessa, CAR e segnalanti parte dopo una pausa sull'OP; ogni salvataggio fa ripartire l'attesa"
    }, /*#__PURE__*/React.createElement("span", {
      className: "ga-coda__dot"
    }), /*#__PURE__*/React.createElement("span", {
      className: "ga-coda__txt"
    }, /*#__PURE__*/React.createElement("b", null, coda.n), " decision", coda.n === 1 ? "e" : "i", " in attesa di invio \xB7 ", min > 0 ? `il riepilogo parte fra ${min} min` : "in partenza"), /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-btn ga-btn--outline ga-btn--xs",
      disabled: inviando,
      onClick: inviaOra
    }, inviando ? "Invio…" : "Invia ora"));
  })(), !sn.item_id ? /*#__PURE__*/React.createElement("div", {
    className: "ga-empty ga-empty--big"
  }, op.id ? "Seleziona un'anomalia dall'elenco." : "Seleziona un ordine di produzione.") : /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("div", {
    className: "ga-det__head"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-det__crumb"
  }, /*#__PURE__*/React.createElement("span", null, op.id), op.pn && op.pn !== "—" && /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("span", {
    className: "ga-det__sep"
  }, "\xB7"), /*#__PURE__*/React.createElement("span", null, "P/N ", /*#__PURE__*/React.createElement("b", {
    className: "ga-det__pn"
  }, op.pn))), sn.fase && /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("span", {
    className: "ga-det__sep"
  }, "\u203A"), /*#__PURE__*/React.createElement("span", null, "Fase ", sn.fase)), /*#__PURE__*/React.createElement("span", {
    className: `ga-pill ${isBenestare ? "ga-pill--ben" : "ga-pill--muted"}`
  }, isBenestare ? "Collaudo di benestare" : "Altro controllo")), /*#__PURE__*/React.createElement("div", {
    className: "ga-det__titlerow"
  }, /*#__PURE__*/React.createElement("h2", {
    className: "ga-det__title"
  }, "Anomalia ", codiceAnomalia(sn.local_id)), sn.local_id && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-link",
    title: "Tutto quello che \xE8 stato fatto su questa anomalia: note, passi, cambio incaricato",
    onClick: () => setPagina({
      filtro: {
        codice: codiceAnomalia(sn.local_id),
        giorni: "365"
      }
    })
  }, "Storia"), /*#__PURE__*/React.createElement("span", {
    className: `ga-pill ga-pill--${statoSel.variant} ga-pill--lg`
  }, statoSel.text), /*#__PURE__*/React.createElement("div", {
    className: "ga-det__nav"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-iconbtn ga-iconbtn--light",
    disabled: posizione <= 0,
    onClick: () => vaiA(-1),
    title: "Anomalia precedente (Alt+\u2191)"
  }, Ico.prev), /*#__PURE__*/React.createElement("span", null, posizione + 1, " di ", ordineVisibile.length), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-iconbtn ga-iconbtn--light",
    disabled: posizione < 0 || posizione >= ordineVisibile.length - 1,
    onClick: () => vaiA(1),
    title: "Anomalia successiva (Alt+\u2193)"
  }, Ico.next))), /*#__PURE__*/React.createElement(PezziInteressati, {
    sn: sn
  }), /*#__PURE__*/React.createElement("div", {
    className: "ga-det__people"
  }, isMobile && /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("b", null, "Capocommessa"), " ", op.capo || "—"), (isMobile || sn.fase_car) && /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("b", null, sn.fase_car ? "Caporeparto della fase" : "CAR"), " ", sn.fase_car || op.car || "—"), sn.controllo_operatore && /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("b", null, "Segnalata da"), " ", sn.controllo_operatore, sn.controllo_data ? ` il ${fmtData(sn.controllo_data)}` : "")), !sn.chiudere && ((sn.ruoli_in_carico || []).length > 0 || Object.values(sn.incaricati || {}).some(i => !i.fase)) && /*#__PURE__*/React.createElement("div", {
    className: "ga-carico"
  }, /*#__PURE__*/React.createElement("span", {
    className: "ga-carico__t"
  }, "In carico"), (sn.ruoli_in_carico || []).map(r => {
    const inc = (sn.incaricati || {})[r];
    return /*#__PURE__*/React.createElement("span", {
      key: r,
      className: `ga-carico__p${inc ? " is-inc" : ""}`,
      title: inc && inc.fase ? `Caporeparto della fase ${inc.fase}` : inc ? `Affidata da ${inc.da}${inc.il ? ` il ${inc.il}` : ""}${inc.nota ? ` · ${inc.nota}` : ""}` : "Di serie"
    }, /*#__PURE__*/React.createElement("b", null, nomeRuolo(r)), " ", chiHaRuolo(sn, r), inc ? inc.fase ? ` · fase ${inc.fase}` : " · incaricato" : "");
  }), Object.entries(sn.incaricati || {}).filter(([r, inc]) => !inc.fase && !(sn.ruoli_in_carico || []).includes(r)).map(([r, inc]) => /*#__PURE__*/React.createElement("span", {
    key: r,
    className: "ga-carico__p is-inc is-dopo",
    title: `Affidata da ${inc.da}${inc.il ? ` il ${inc.il}` : ""}: oggi l'anomalia non è in mano al ${RUOLI_NOMI[r].toLowerCase()}`
  }, /*#__PURE__*/React.createElement("b", null, RUOLI_NOMI[r]), " ", inc.nome, " \xB7 subentra quando tocca al ", RUOLI_NOMI[r].toLowerCase())), sn.puo_cambiare_incaricato && sn.local_id && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--outline ga-btn--xs",
    onClick: () => apriCambiaIncaricato()
  }, "Cambia incaricato"))), /*#__PURE__*/React.createElement("div", {
    className: "ga-det__body"
  }, !canEditCurrentOp && /*#__PURE__*/React.createElement("div", {
    className: "ga-note ga-note--warn"
  }, "Sola lettura: puoi consultare ma non decidere su questo OP."), isSelectedClosed && (canEditCurrentOp || sn.can_riaprire || sn.correggi_chiusa) && /*#__PURE__*/React.createElement("div", {
    className: "ga-note ga-note--ok ga-note--row"
  }, /*#__PURE__*/React.createElement("span", null, sn.correggi_chiusa ? "Anomalia chiusa: puoi correggerla senza riaprirla, con il motivo." : "Anomalia chiusa: i dati restano consultabili ma non modificabili."), sn.correggi_chiusa && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--outline ga-btn--xs",
    onClick: apriCorreggi,
    disabled: saving
  }, "\u270E Correggi (resta chiusa)"), sn.can_riaprire && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--outline ga-btn--xs",
    onClick: riapri,
    disabled: saving
  }, saving ? "Riapertura…" : "Riapri anomalia")), /*#__PURE__*/React.createElement("div", {
    "data-sez": "ctrl",
    className: `ga-card${sezChiusa("ctrl") ? " is-chiusa" : ""}`
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-card__head"
  }, /*#__PURE__*/React.createElement(TitoloSezione, {
    chiusa: sezChiusa("ctrl"),
    onToggle: () => toggleSez("ctrl")
  }, "Controllore \xB7 segnalazione"), sn.stato_superficie && /*#__PURE__*/React.createElement("span", {
    className: "ga-pill ga-pill--sup"
  }, sn.stato_superficie), canEditSelected && !editDesc && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-link",
    onClick: () => setEditDesc(true)
  }, "Modifica testo"), sn.can_sposta && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-link",
    title: "Sposta su un altro S/N dello stesso OP o di un altro OP",
    onClick: apriTaglia
  }, "\u2702 Taglia"), sn.can_elimina && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-link ga-link--danger",
    title: "Solo chi l'ha inserita, finch\xE9 nessuno ci ha lavorato",
    onClick: () => setAzAnom({
      tipo: "elimina",
      busy: false,
      err: ""
    })
  }, "Elimina"), parlane({
    k: "sezione:ctrl",
    tipo: "sezione",
    testo: "Segnalazione"
  })), editDesc ? /*#__PURE__*/React.createElement("textarea", {
    className: "ga-input",
    rows: 4,
    value: desc,
    onChange: e => setDesc(e.target.value),
    autoFocus: true
  }) : /*#__PURE__*/React.createElement("div", {
    className: "ga-desc"
  }, sn.testo || sn.desc || "(nessuna descrizione)"), Array.isArray(sn.descrizioni) && sn.descrizioni.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "ga-multi"
  }, sn.descrizioni.map((detail, index) => /*#__PURE__*/React.createElement("div", {
    key: detail.id,
    className: "ga-multi__item"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-multi__title"
  }, "Descrizione ", index + 1, " \xB7 S/N ", (detail.seriali || []).join(", ") || "—"), /*#__PURE__*/React.createElement("div", {
    className: "ga-desc"
  }, detail.testo), /*#__PURE__*/React.createElement("textarea", {
    className: "ga-input",
    rows: 2,
    placeholder: "Risposta per questa descrizione\u2026",
    value: descrizioneAnswers[String(detail.id)] || "",
    disabled: !canEditSelected,
    onChange: e => setDescrizioneAnswers(prev => ({
      ...prev,
      [String(detail.id)]: e.target.value
    }))
  }), detail.risposta_da && /*#__PURE__*/React.createElement("div", {
    className: "ga-hint"
  }, "Risposta di ", detail.risposta_da, detail.risposta_il ? ` · ${new Date(detail.risposta_il).toLocaleString("it-IT")}` : "")))), (sn.dove_pezzi || (sn.dettaglio_righe || []).length > 0 || sn.tipo_difetto || sn.quadro_cmm) && /*#__PURE__*/React.createElement("div", {
    className: "ga-ctrl"
  }, sn.dove_pezzi && /*#__PURE__*/React.createElement("div", null, "\uD83D\uDCE6 Dove sono i pezzi: ", /*#__PURE__*/React.createElement("b", null, sn.dove_pezzi)), (sn.dettaglio_righe || []).map((r, ri) => /*#__PURE__*/React.createElement("div", {
    key: ri,
    className: "ga-ctrl__r"
  }, r, (sn.misure_prima || [])[ri] && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-era",
    title: `Stessa quota sugli stessi S/N: apri ${codiceAnomalia(sn.misure_prima[ri].local_id)}`,
    onClick: () => {
      const a = anomalie.find(x => String(x.local_id) === String(sn.misure_prima[ri].local_id));
      if (a) selectSn(a);
    }
  }, "in fase ", sn.misure_prima[ri].fase, " era ", sn.misure_prima[ri].ril), (sn.quote_cmm || [])[ri] && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--outline ga-btn--xs ga-ctrl__quota",
    "data-quota-pannello": sn.quote_cmm[ri],
    "data-titolo": "Analisi della quota",
    title: "Andamento, Cpk e storia della quota sugli ultimi pezzi del programma"
  }, "Analisi quota"), (sn.quote_cmm || [])[ri] && parlane({
    k: `quota:${ri}`,
    tipo: "quota",
    testo: r
  }), !(sn.quote_cmm || [])[ri] && sn.quadro_cmm && /*#__PURE__*/React.createElement("span", {
    className: "ga-hint ga-ctrl__nolink",
    title: "\xABAnalisi quota\xBB compare se la misura \xE8 stata presa dal report CMM (\xABApri segnalazione con N quote\xBB o \xAB+ Aggiungi\xBB dalle quote del pezzo) o se porta il nome della caratteristica (\xABcar. nome\xBB). Per collegarla: \xABQuote del pezzo\xBB qui sotto."
  }, "non collegata al report CMM \u24D8"))), sn.tipo_difetto && /*#__PURE__*/React.createElement("div", {
    className: "ga-hint"
  }, "Tipo di difetto: ", sn.tipo_difetto), sn.quadro_cmm && /*#__PURE__*/React.createElement("div", {
    className: "ga-ctrl__cmm"
  }, /*#__PURE__*/React.createElement("span", {
    className: "ga-hint"
  }, "Report CMM"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--outline ga-btn--xs",
    "data-quadro-pannello": sn.quadro_cmm.pezzo,
    "data-titolo": `Quote del pezzo · anomalia ${codiceAnomalia(sn.local_id)}`
  }, "Quote del pezzo", sn.quadro_cmm.pezzo_da_segnalare ? ` · ${sn.quadro_cmm.pezzo_da_segnalare} da segnalare` : ""), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--outline ga-btn--xs",
    "data-quadro-pannello": sn.quadro_cmm.op,
    "data-titolo": `Quote dell'OP ${sn.op_id || ""}`
  }, "Quote dell'OP", sn.quadro_cmm.op_da_segnalare ? ` · ${sn.quadro_cmm.op_da_segnalare} da segnalare` : ""))), /*#__PURE__*/React.createElement("div", {
    className: `ga-att${dropOver ? " is-over" : ""}`,
    tabIndex: canEditCurrentOp ? 0 : -1,
    onDragOver: e => {
      if (!canEditCurrentOp) return;
      e.preventDefault();
      setDropOver(true);
    },
    onDragLeave: () => setDropOver(false),
    onDrop: e => {
      e.preventDefault();
      setDropOver(false);
      if (canEditCurrentOp) uploadFiles(Array.from(e.dataTransfer.files || []));
    },
    onPaste: e => {
      const files = fileDaAppunti(e);
      if (files.length && canEditCurrentOp) {
        e.preventDefault();
        uploadFiles(files);
      }
    }
  }, /*#__PURE__*/React.createElement("input", {
    ref: fileInputRef,
    type: "file",
    multiple: true,
    hidden: true,
    accept: ALLEGATI_ACCEPT,
    onChange: e => {
      const f = Array.from(e.target.files || []);
      e.target.value = "";
      uploadFiles(f);
    }
  }), /*#__PURE__*/React.createElement("div", {
    className: "ga-att__head"
  }, /*#__PURE__*/React.createElement("span", {
    className: "ga-card__sub"
  }, Ico.clip, " Allegati ", attAnomalia.length ? `(${attAnomalia.length})` : ""), canEditCurrentOp && /*#__PURE__*/React.createElement("span", {
    className: "ga-hint"
  }, uploadingAttachments ? "Caricamento…" : /*#__PURE__*/React.createElement(React.Fragment, null, "Trascina qui, ", /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-link",
    onClick: () => fileInputRef.current && fileInputRef.current.click()
  }, "sfoglia"), " o clicca e premi Ctrl+V"))), loadingAttachments ? /*#__PURE__*/React.createElement("div", {
    className: "ga-hint"
  }, "Caricamento allegati\u2026") : attAnomalia.length === 0 ? /*#__PURE__*/React.createElement("div", {
    className: "ga-hint"
  }, "Nessun allegato.") : renderAttGrid(attAnomalia), removedAttachments.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "ga-att__tolti"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-link",
    "aria-expanded": showRemoved,
    onClick: () => setShowRemoved(v => !v)
  }, "Allegati tolti (", removedAttachments.length, ")"), showRemoved && /*#__PURE__*/React.createElement("ul", null, removedAttachments.map(file => /*#__PURE__*/React.createElement("li", {
    key: file.file_id
  }, /*#__PURE__*/React.createElement("span", {
    title: `${file.name} · ${formatBytes(file.size)}`
  }, file.name), canEditCurrentOp && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-link",
    onClick: () => handleRestoreAttachment(file.file_id)
  }, "Ripristina"))))))), /*#__PURE__*/React.createElement("div", {
    "data-sez": "cc",
    className: `ga-card ga-card--decision${dirty ? " is-dirty" : ""}${sezChiusa("cc") ? " is-chiusa" : ""}`
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-card__head"
  }, /*#__PURE__*/React.createElement(TitoloSezione, {
    chiusa: sezChiusa("cc"),
    onToggle: () => toggleSez("cc")
  }, "Capocommessa"), parlane({
    k: "sezione:cc",
    tipo: "sezione",
    testo: "Capocommessa"
  })), /*#__PURE__*/React.createElement(PercorsoAnomalia, {
    passi: esitiInfo && esitiInfo.local_id === sn.local_id ? esitiInfo.percorso : null
  }), renderRichieste(), renderGiro(), renderDecisioneFlag(), /*#__PURE__*/React.createElement("div", {
    className: `ga-att ga-att--dec${dropOverDec ? " is-over" : ""}`,
    tabIndex: canEditCurrentOp && sn.local_id ? 0 : -1,
    onDragOver: e => {
      if (canEditCurrentOp && sn.local_id) {
        e.preventDefault();
        setDropOverDec(true);
      }
    },
    onDragLeave: () => setDropOverDec(false),
    onDrop: e => {
      e.preventDefault();
      setDropOverDec(false);
      if (canEditCurrentOp && sn.local_id) uploadFiles(Array.from(e.dataTransfer.files || []), "decisione");
    },
    onPaste: e => {
      const files = fileDaAppunti(e);
      if (files.length && canEditCurrentOp && sn.local_id) {
        e.preventDefault();
        uploadFiles(files, "decisione");
      }
    }
  }, /*#__PURE__*/React.createElement("input", {
    ref: fileInputDecRef,
    type: "file",
    multiple: true,
    hidden: true,
    accept: ALLEGATI_ACCEPT,
    onChange: e => {
      const f = Array.from(e.target.files || []);
      e.target.value = "";
      uploadFiles(f, "decisione");
    }
  }), /*#__PURE__*/React.createElement("div", {
    className: "ga-att__head"
  }, /*#__PURE__*/React.createElement("span", {
    className: "ga-card__sub"
  }, Ico.clip, " Allegati della decisione ", attDecisione.length ? `(${attDecisione.length})` : ""), canEditCurrentOp && sn.local_id && /*#__PURE__*/React.createElement("span", {
    className: "ga-hint"
  }, uploadingAttachments ? "Caricamento…" : /*#__PURE__*/React.createElement(React.Fragment, null, "Trascina qui, ", /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-link",
    onClick: () => fileInputDecRef.current && fileInputDecRef.current.click()
  }, "sfoglia"), " o clicca e premi Ctrl+V"))), attDecisione.length === 0 ? /*#__PURE__*/React.createElement("div", {
    className: "ga-hint"
  }, "Nessun allegato alla decisione.") : renderAttGrid(attDecisione)), renderDecisioneCampi()), sn.local_id && (() => {
    const puo = puoQualita;
    return /*#__PURE__*/React.createElement("div", {
      "data-sez": "qualita",
      className: `ga-card ga-card--qualita${sezChiusa("qualita") ? " is-chiusa" : ""}`
    }, /*#__PURE__*/React.createElement("div", {
      className: "ga-card__head"
    }, /*#__PURE__*/React.createElement(TitoloSezione, {
      chiusa: sezChiusa("qualita"),
      onToggle: () => toggleSez("qualita")
    }, "Decisione qualit\xE0"), sezChiusa("qualita") && sn.avanzamento_qualita && /*#__PURE__*/React.createElement("span", {
      className: "ga-pill ga-pill--muted"
    }, sn.avanzamento_qualita), sn.qualita_da && /*#__PURE__*/React.createElement("span", {
      className: "ga-hint"
    }, sn.qualita_da, sn.qualita_il ? ` · ${sn.qualita_il}` : ""), parlane({
      k: "sezione:qualita",
      tipo: "sezione",
      testo: "Decisione qualità"
    })), !puo && !sn.avanzamento_qualita && !sn.note_qualita && !sn.numero_rdc && !attQualita.length && !(sn.richieste_info || []).length ? /*#__PURE__*/React.createElement("div", {
      className: "ga-hint"
    }, sn.chiudere ? "Nessuna decisione qualità." : "La decide la qualità (Configurazione → «Qualità»).") : /*#__PURE__*/React.createElement(React.Fragment, null, renderQualitaCampi(), /*#__PURE__*/React.createElement("div", {
      className: `ga-att ga-att--dec${dropOverQ ? " is-over" : ""}`,
      tabIndex: puo ? 0 : -1,
      onDragOver: e => {
        if (puo) {
          e.preventDefault();
          setDropOverQ(true);
        }
      },
      onDragLeave: () => setDropOverQ(false),
      onDrop: e => {
        e.preventDefault();
        setDropOverQ(false);
        if (puo) uploadFiles(Array.from(e.dataTransfer.files || []), "qualita");
      },
      onPaste: e => {
        const files = fileDaAppunti(e);
        if (files.length && puo) {
          e.preventDefault();
          uploadFiles(files, "qualita");
        }
      }
    }, /*#__PURE__*/React.createElement("input", {
      ref: fileInputQRef,
      type: "file",
      multiple: true,
      hidden: true,
      accept: ALLEGATI_ACCEPT,
      onChange: e => {
        const f = Array.from(e.target.files || []);
        e.target.value = "";
        uploadFiles(f, "qualita");
      }
    }), /*#__PURE__*/React.createElement("div", {
      className: "ga-att__head"
    }, /*#__PURE__*/React.createElement("span", {
      className: "ga-card__sub"
    }, Ico.clip, " Allegati della qualit\xE0 ", attQualita.length ? `(${attQualita.length})` : ""), puo && /*#__PURE__*/React.createElement("span", {
      className: "ga-hint"
    }, uploadingAttachments ? "Caricamento…" : /*#__PURE__*/React.createElement(React.Fragment, null, "Trascina qui, ", /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-link",
      onClick: () => fileInputQRef.current && fileInputQRef.current.click()
    }, "sfoglia"), " o clicca e premi Ctrl+V"))), attQualita.length === 0 ? /*#__PURE__*/React.createElement("div", {
      className: "ga-hint"
    }, "Nessun allegato della qualit\xE0.") : renderAttGrid(attQualita)), puo && renderQualitaAzioni()));
  })(), sn.local_id && /*#__PURE__*/React.createElement(EsitiAnomalia, {
    localId: sn.local_id,
    avanzamento: sn.avanzamento,
    chiusa: Boolean(sn.chiudere),
    segnalare: Boolean(sn.segnalare),
    versione: versioneEsiti,
    sezChiusa: sezChiusa("esiti"),
    onToggleSez: () => toggleSez("esiti"),
    flash: flash,
    onInfo: setEsitiInfo,
    onSaved: ({
      chiusa
    }) => {
      if (chiusa) {
        setAnomalie(prev => prev.map(a => a.item_id === sn.item_id ? {
          ...a,
          chiudere: true,
          can_riaprire: true
        } : a));
        loadOrdini();
      }
      loadAttachments(sn.local_id);
    }
  }), op.id && op.id !== "—" && /*#__PURE__*/React.createElement(TimelineOp, {
    opId: op.id,
    opItemId: op.item_id
  })), canEditSelected && /*#__PURE__*/React.createElement("div", {
    className: "ga-det__foot"
  }, /*#__PURE__*/React.createElement("span", {
    className: `ga-det__state${dirty ? " is-dirty" : ""}`
  }, dirty ? "● Modifiche non salvate" : "Nessuna modifica"), dirty && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--ghost-dark",
    onClick: annullaModifiche,
    disabled: saving
  }, "Annulla"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--outline",
    onClick: () => handleSave(),
    disabled: saving,
    title: "Ctrl+S"
  }, saving ? "Salvataggio…" : "Salva"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--accent",
    onClick: salvaEProssima,
    disabled: saving
  }, "Salva e prossima ", Ico.next)))), isMobile && chatOp && mobilePanel === "chat" && /*#__PURE__*/React.createElement("section", {
    className: "ga-col cv"
  }, renderChat()), chatColonna && (colChiuse.chat || chatSopra) && /*#__PURE__*/React.createElement("section", {
    className: "ga-col cv is-chiusa"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-col-strip",
    onClick: () => toggleColonna("chat"),
    "aria-expanded": !colChiuse.chat,
    title: "Apri la conversazione"
  }, /*#__PURE__*/React.createElement("span", {
    className: "ga-col-strip__ico",
    "aria-hidden": "true"
  }, "\u2039"), chat && chat.non_letti > 0 && /*#__PURE__*/React.createElement("span", {
    className: "cv-n",
    title: "Messaggi non letti sull'OP"
  }, chat.non_letti), /*#__PURE__*/React.createElement("span", {
    className: "ga-col-strip__t"
  }, "Conversazione"))), chatColonna && !colChiuse.chat && /*#__PURE__*/React.createElement("section", {
    className: `ga-col cv${chatSopra ? " cv--sopra" : ""}`
  }, renderChat())), azAnom && sn.local_id && /*#__PURE__*/React.createElement("div", {
    className: "ga-modal",
    role: "dialog",
    "aria-modal": "true",
    "aria-labelledby": "ga-az-t"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-modal__box"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-modal__title",
    id: "ga-az-t"
  }, azAnom.tipo === "elimina" ? `Eliminare l'anomalia ${codiceAnomalia(sn.local_id)}?` : `✂ Taglia l'anomalia ${codiceAnomalia(sn.local_id)}`), /*#__PURE__*/React.createElement("div", {
    className: "ga-hint ga-az__ctx"
  }, "S/N ", sn.sn || "—", " \xB7 ", sn.testo || sn.desc || "(nessuna descrizione)"), azAnom.tipo === "elimina" ? /*#__PURE__*/React.createElement("div", {
    className: "ga-note ga-note--warn"
  }, "Sparisce dall'OP con i suoi dati; gli allegati restano recuperabili dall'amministratore. Non si pu\xF2 annullare.") : /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("label", {
    className: "ga-field"
  }, /*#__PURE__*/React.createElement("span", null, "OP di destinazione"), /*#__PURE__*/React.createElement("input", {
    className: "ga-input",
    list: "ga-taglia-op",
    value: azAnom.op,
    disabled: azAnom.busy,
    onChange: e => setAzAnom({
      ...azAnom,
      op: e.target.value,
      err: ""
    })
  }), /*#__PURE__*/React.createElement("datalist", {
    id: "ga-taglia-op"
  }, ordini.slice(0, 500).map(o => /*#__PURE__*/React.createElement("option", {
    key: opKey(o),
    value: o.id
  })))), /*#__PURE__*/React.createElement("label", {
    className: "ga-field"
  }, /*#__PURE__*/React.createElement("span", null, "S/N di destinazione"), /*#__PURE__*/React.createElement("input", {
    className: "ga-input",
    list: "ga-taglia-sn",
    value: azAnom.sn,
    disabled: azAnom.busy,
    autoFocus: true,
    placeholder: "Es. LCN00012 o LCN00012-LCN00015",
    onChange: e => setAzAnom({
      ...azAnom,
      sn: e.target.value,
      err: ""
    }),
    onKeyDown: e => {
      if (e.key === "Enter") {
        e.preventDefault();
        confermaAzione();
      }
    }
  }), /*#__PURE__*/React.createElement("datalist", {
    id: "ga-taglia-sn"
  }, (azAnom.seriali || []).slice(0, 500).map(s => /*#__PURE__*/React.createElement("option", {
    key: s,
    value: s
  })))), /*#__PURE__*/React.createElement("div", {
    className: "ga-hint"
  }, String(azAnom.op || "").trim().toLowerCase() === String(op.id || "").toLowerCase() ? "Stesso OP: cambia solo il S/N (nel controllo va nel blocco che ha già quel S/N)." : "Altro OP: il suo capocommessa la trova nel riepilogo delle modifiche.")), azAnom.err && /*#__PURE__*/React.createElement("div", {
    className: "ga-note ga-note--warn"
  }, azAnom.err), /*#__PURE__*/React.createElement("div", {
    className: "ga-modal__acts"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--ghost-dark",
    disabled: azAnom.busy,
    onClick: () => setAzAnom(null)
  }, "Annulla"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: `ga-btn ${azAnom.tipo === "elimina" ? "ga-btn--danger" : "ga-btn--accent"}`,
    disabled: azAnom.busy,
    onClick: confermaAzione
  }, azAnom.busy ? "Attendere…" : azAnom.tipo === "elimina" ? "Elimina" : "Sposta qui")))), correggi && sn.local_id && /*#__PURE__*/React.createElement("div", {
    className: "ga-modal",
    role: "dialog",
    "aria-modal": "true",
    "aria-labelledby": "ga-corr-t"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-modal__box"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-modal__title",
    id: "ga-corr-t"
  }, "\u270E Correggi ", codiceAnomalia(sn.local_id), " \xB7 resta chiusa"), /*#__PURE__*/React.createElement("div", {
    className: "ga-hint ga-az__ctx"
  }, "S/N ", sn.sn || "—", " \xB7 stato ", sn.avanzamento || "—"), (sn.correggi_chiusa || {}).testo && /*#__PURE__*/React.createElement("label", {
    className: "ga-field"
  }, /*#__PURE__*/React.createElement("span", null, "Testo della segnalazione"), /*#__PURE__*/React.createElement("textarea", {
    className: "ga-input",
    rows: 4,
    value: correggi.testo,
    disabled: correggi.busy,
    onChange: e => setCorreggi({
      ...correggi,
      testo: e.target.value,
      err: ""
    })
  })), (sn.correggi_chiusa || {}).note && /*#__PURE__*/React.createElement("label", {
    className: "ga-field"
  }, /*#__PURE__*/React.createElement("span", null, "Note del capocommessa"), /*#__PURE__*/React.createElement("textarea", {
    className: "ga-input",
    rows: 3,
    value: correggi.note,
    disabled: correggi.busy,
    onChange: e => setCorreggi({
      ...correggi,
      note: e.target.value,
      err: ""
    })
  })), /*#__PURE__*/React.createElement("label", {
    className: "ga-field"
  }, /*#__PURE__*/React.createElement("span", null, "Motivo della correzione"), /*#__PURE__*/React.createElement("input", {
    className: "ga-input",
    value: correggi.motivo,
    disabled: correggi.busy,
    autoFocus: true,
    placeholder: "Es. errore di battitura, quota scritta male",
    onChange: e => setCorreggi({
      ...correggi,
      motivo: e.target.value,
      err: ""
    }),
    onKeyDown: e => {
      if (e.key === "Enter") {
        e.preventDefault();
        salvaCorreggi();
      }
    }
  })), /*#__PURE__*/React.createElement("div", {
    className: "ga-hint"
  }, "Resta chiusa; nel registro restano \xABprima \u2192 dopo\xBB, chi e il motivo. Gli allegati si aggiungono dal riquadro \xABAllegati\xBB."), correggi.err && /*#__PURE__*/React.createElement("div", {
    className: "ga-note ga-note--warn"
  }, correggi.err), /*#__PURE__*/React.createElement("div", {
    className: "ga-modal__acts"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--ghost-dark",
    disabled: correggi.busy,
    onClick: () => setCorreggi(null)
  }, "Annulla"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--accent",
    disabled: correggi.busy,
    onClick: salvaCorreggi
  }, correggi.busy ? "Salvataggio…" : "Salva correzione")))), smoModal && /*#__PURE__*/React.createElement("div", {
    className: "ga-modal",
    role: "dialog",
    "aria-modal": "true",
    "aria-labelledby": "ga-smo-t"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-modal__box ga-modal__box--smo"
  }, smoModal.loading || !smoModal.dati ? /*#__PURE__*/React.createElement("div", {
    className: "ga-hint"
  }, "Caricamento\u2026") : (() => {
    const m = smoModal,
      d = m.dati,
      set = campi => setSmoModal({
        ...m,
        ...campi,
        err: ""
      });
    const tip = k => m.tipologie.includes(k);
    return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("div", {
      className: "ga-modal__title",
      id: "ga-smo-t"
    }, "Nuova SMO da ", d.anomalia.codice, d.anomalia.seriale ? ` · S/N ${d.anomalia.seriale}` : ""), /*#__PURE__*/React.createElement("div", {
      className: "ga-hint"
    }, "P/N ", /*#__PURE__*/React.createElement("b", null, d.pn), d.esponente ? ` · ESP ${d.esponente}` : "", d.denominazione ? ` · ${d.denominazione}` : "", " \xB7 OP ", /*#__PURE__*/React.createElement("b", null, d.op), ". Motivazione: il testo ", m.anche.length ? "delle anomalie" : "dell'anomalia", "."), /*#__PURE__*/React.createElement("div", {
      className: "ga-smo-body"
    }, (d.smo_aperte_op || []).length > 0 && /*#__PURE__*/React.createElement("div", {
      className: "ga-att ga-att--dec"
    }, /*#__PURE__*/React.createElement("div", {
      className: "ga-att__head"
    }, /*#__PURE__*/React.createElement("span", {
      className: "ga-card__sub"
    }, "SMO gi\xE0 aperte su questo OP"), /*#__PURE__*/React.createElement("span", {
      className: "ga-hint"
    }, "se la modifica \xE8 la stessa, collega l'anomalia invece di crearne un'altra")), d.smo_aperte_op.map(s => /*#__PURE__*/React.createElement("div", {
      key: s.id,
      className: "ga-segnalati-riga"
    }, /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("a", {
      className: "ga-link",
      href: s.url
    }, /*#__PURE__*/React.createElement("b", null, s.numero)), " \xB7 ", s.stato_label.toLowerCase(), " \xB7 ", s.programma || s.tipologie.join(", "), " \u2014 ", s.descrizione, /*#__PURE__*/React.createElement("span", {
      className: "ga-hint"
    }, " (vale per ", s.anomalie.join(", "), ")")), /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-chip-opt",
      disabled: m.busy,
      onClick: () => collegaSmo(s.id, s.numero)
    }, "Collega ", m.anche.length ? `${1 + m.anche.length} anomalie` : d.anomalia.codice)))), d.smo_aperte_pn.length > 0 && /*#__PURE__*/React.createElement("div", {
      className: "ga-note ga-note--warn"
    }, "SMO gi\xE0 aperte sullo stesso P/N: ", d.smo_aperte_pn.map((s, i) => /*#__PURE__*/React.createElement("span", {
      key: s.numero
    }, i ? " · " : "", /*#__PURE__*/React.createElement("a", {
      className: "ga-link",
      href: s.url
    }, s.numero), " (", s.stato.toLowerCase(), ")"))), /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement(FieldLabel, {
      required: true
    }, "Cosa va modificato"), /*#__PURE__*/React.createElement("div", {
      className: "ga-passa"
    }, SMO_TIPOLOGIE.map(([k, l]) => /*#__PURE__*/React.createElement("button", {
      key: k,
      type: "button",
      className: `ga-chip-opt${tip(k) ? " is-on" : ""}`,
      disabled: m.busy,
      onClick: () => set({
        tipologie: tip(k) ? m.tipologie.filter(x => x !== k) : [...m.tipologie, k]
      })
    }, tip(k) ? "✓ " : "", l)))), tip("programma") && /*#__PURE__*/React.createElement("div", {
      className: "ga-grid2"
    }, /*#__PURE__*/React.createElement("label", {
      className: "ga-field"
    }, /*#__PURE__*/React.createElement("span", null, "Programma"), /*#__PURE__*/React.createElement("input", {
      className: "ga-input",
      autoComplete: "off",
      value: m.programma,
      disabled: m.busy,
      onChange: e => set({
        programma: e.target.value
      })
    })), /*#__PURE__*/React.createElement("label", {
      className: "ga-field"
    }, /*#__PURE__*/React.createElement("span", null, "Revisione attuale"), /*#__PURE__*/React.createElement("input", {
      className: "ga-input",
      value: m.revisione_prima,
      disabled: m.busy,
      onChange: e => set({
        revisione_prima: e.target.value
      })
    }))), tip("programma") && (() => {
      // Programmi già usati sul P/N come scelte nella finestra: la tendina del browser (datalist)
      // restava ferma mentre la finestra scorreva e usciva dallo schermo (n.41).
      const q = m.programma.trim().toLowerCase();
      const vis = d.programmi.filter(p => p !== m.programma && (!q || p.toLowerCase().includes(q))).slice(0, 8);
      return vis.length > 0 && /*#__PURE__*/React.createElement("div", {
        className: "ga-smo-sugg"
      }, /*#__PURE__*/React.createElement("span", {
        className: "ga-hint"
      }, "Gi\xE0 usati su questo P/N:"), vis.map(p => /*#__PURE__*/React.createElement("button", {
        key: p,
        type: "button",
        className: "ga-chip-opt",
        disabled: m.busy,
        onClick: () => set({
          programma: p
        })
      }, p)));
    })(), tip("attrezzatura") && /*#__PURE__*/React.createElement("label", {
      className: "ga-field"
    }, /*#__PURE__*/React.createElement("span", null, "Attrezzatura / utensili"), /*#__PURE__*/React.createElement("input", {
      className: "ga-input",
      value: m.utensili,
      disabled: m.busy,
      placeholder: "Es. AT-0123, alesatore T14",
      onChange: e => set({
        utensili: e.target.value
      })
    })), tip("ciclo") && /*#__PURE__*/React.createElement("label", {
      className: "ga-field"
    }, /*#__PURE__*/React.createElement("span", null, "Ciclo \u2013 n\xB0 fasi"), /*#__PURE__*/React.createElement("input", {
      className: "ga-input",
      value: m.ciclo_fasi,
      disabled: m.busy,
      onChange: e => set({
        ciclo_fasi: e.target.value
      })
    })), /*#__PURE__*/React.createElement("label", {
      className: "ga-field"
    }, /*#__PURE__*/React.createElement("span", null, "Cosa cambiare"), /*#__PURE__*/React.createElement("textarea", {
      className: "ga-input",
      rows: 3,
      value: m.descrizione,
      disabled: m.busy,
      placeholder: "Cosa modificare, nel dettaglio",
      onChange: e => set({
        descrizione: e.target.value
      })
    })), /*#__PURE__*/React.createElement("div", {
      className: "ga-grid2 ga-grid2--alto"
    }, (() => {
      // Elenco dentro la finestra (scorre con lei) invece della tendina del browser (n.41).
      const q = (m.cercaEsec || "").trim().toLowerCase();
      const vis = d.esecutori.filter(u => !q || u.nome.toLowerCase().includes(q) || String(u.id) === m.esecutore);
      const ruoli = (d.ruoli_esecutore || []).join(", ");
      return /*#__PURE__*/React.createElement("div", {
        className: "ga-field"
      }, /*#__PURE__*/React.createElement("span", null, "Chi esegue"), d.esecutori.length > 6 && /*#__PURE__*/React.createElement("input", {
        className: "ga-input",
        type: "search",
        "aria-label": "Cerca chi esegue",
        placeholder: "Cerca per nome\u2026",
        value: m.cercaEsec || "",
        disabled: m.busy,
        onChange: e => set({
          cercaEsec: e.target.value
        })
      }), /*#__PURE__*/React.createElement("div", {
        className: "ga-smo-esec",
        role: "radiogroup",
        "aria-label": "Chi esegue"
      }, [{
        id: "",
        nome: "Nessuno: la prende chi è libero"
      }, ...vis].map(u => /*#__PURE__*/React.createElement("label", {
        key: u.id || "nessuno",
        className: `ga-smo-esec__v${m.esecutore === String(u.id) ? " is-on" : ""}`
      }, /*#__PURE__*/React.createElement("input", {
        type: "radio",
        name: "ga-smo-esec",
        checked: m.esecutore === String(u.id),
        disabled: m.busy,
        onChange: () => set({
          esecutore: String(u.id)
        })
      }), /*#__PURE__*/React.createElement("span", null, u.nome))), q && vis.length === 0 && /*#__PURE__*/React.createElement("div", {
        className: "ga-hint ga-smo-esec__vuoto"
      }, "Nessun nome con \xAB", m.cercaEsec, "\xBB.")), /*#__PURE__*/React.createElement("span", {
        className: "ga-hint"
      }, d.esecutori.length ? `${d.esecutori.length} ${d.esecutori.length === 1 ? "persona" : "persone"} con un ruolo della casella Esecutore${ruoli ? ` (${ruoli})` : ""}. ` : "Nessuno ha oggi un ruolo della casella Esecutore. ", d.impostazioni_url ? /*#__PURE__*/React.createElement("a", {
        className: "ga-link",
        href: d.impostazioni_url,
        target: "_blank",
        rel: "noopener"
      }, "Cambia in Impostazioni SMO") : "L'elenco lo cambia chi ha il permesso «SMO - Impostazioni»."));
    })(), /*#__PURE__*/React.createElement("div", {
      className: "ga-field"
    }, /*#__PURE__*/React.createElement("span", null, "Priorit\xE0"), /*#__PURE__*/React.createElement("div", {
      className: "ga-passa"
    }, [["NORMALE", "Normale"], ["URGENTE", "Urgente"]].map(([k, l]) => /*#__PURE__*/React.createElement("button", {
      key: k,
      type: "button",
      className: `ga-chip-opt${m.priorita === k ? " is-on" : ""}`,
      disabled: m.busy,
      onClick: () => set({
        priorita: k
      })
    }, l, " \xB7 entro ", d.scadenze[k]))))), /*#__PURE__*/React.createElement("label", {
      className: "ga-field"
    }, /*#__PURE__*/React.createElement("span", null, "Metodo di controllo"), /*#__PURE__*/React.createElement("input", {
      className: "ga-input",
      value: m.metodo_controllo,
      disabled: m.busy,
      placeholder: "Es. CMM sulla quota sui primi 3 pezzi dopo la modifica",
      onChange: e => set({
        metodo_controllo: e.target.value
      })
    })), d.altre.length > 0 && (() => {
      const tutte = m.anche.length === d.altre.length;
      const aperto = m.scegli || d.altre.length <= 6;
      const toggle = id => set({
        anche: m.anche.includes(id) ? m.anche.filter(x => x !== id) : [...m.anche, id]
      });
      return /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement(FieldLabel, null, "Vale anche per le altre anomalie aperte dell'OP"), /*#__PURE__*/React.createElement("div", {
        className: "ga-flags"
      }, /*#__PURE__*/React.createElement("button", {
        type: "button",
        className: `ga-chip-opt${tutte ? " is-on" : ""}`,
        disabled: m.busy,
        onClick: () => set({
          anche: tutte ? [] : d.altre.map(a => a.id)
        })
      }, tutte ? "✓ " : "", "Tutte le aperte dell'OP (", d.altre.length + 1, ")"), d.altre.length > 6 && /*#__PURE__*/React.createElement("button", {
        type: "button",
        className: "ga-chip-opt",
        disabled: m.busy,
        onClick: () => set({
          scegli: !m.scegli
        })
      }, m.scegli ? "Chiudi l'elenco" : "Scegli una per una"), /*#__PURE__*/React.createElement("span", {
        className: "ga-hint ga-smo-conta"
      }, m.anche.length ? `La SMO vale per ${m.anche.length + 1} anomalie: ${d.anomalia.codice} e altre ${m.anche.length}` : `La SMO vale solo per ${d.anomalia.codice}`)), aperto && /*#__PURE__*/React.createElement("div", {
        className: "ga-smo-altre"
      }, d.altre.map(a => /*#__PURE__*/React.createElement("label", {
        key: a.id,
        className: `ga-smo-altra${m.anche.includes(a.id) ? " is-on" : ""}`
      }, /*#__PURE__*/React.createElement("input", {
        type: "checkbox",
        checked: m.anche.includes(a.id),
        disabled: m.busy,
        onChange: () => toggle(a.id)
      }), /*#__PURE__*/React.createElement("b", null, a.codice), a.seriale ? /*#__PURE__*/React.createElement("span", {
        className: "ga-hint"
      }, "S/N ", a.seriale) : null, /*#__PURE__*/React.createElement("span", {
        className: "ga-smo-altra__d",
        title: a.descrizione
      }, a.descrizione)))));
    })(), /*#__PURE__*/React.createElement("div", {
      className: "ga-hint"
    }, "La SMO nasce in bozza; \xABCrea e firma\xBB apre la scheda SMO per la firma con il tuo timbro, che la manda all'esecutore. Quando il CQU la chiude conforme, ti arriva l'avviso per chiudere l'anomalia.")), m.err && /*#__PURE__*/React.createElement("div", {
      className: "ga-note ga-note--warn"
    }, m.err), /*#__PURE__*/React.createElement("div", {
      className: "ga-modal__acts"
    }, /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-btn ga-btn--ghost-dark",
      disabled: m.busy,
      onClick: () => setSmoModal(null)
    }, "Annulla"), /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-btn ga-btn--outline",
      disabled: m.busy,
      onClick: () => creaSmo(false)
    }, "Salva in bozza"), /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-btn ga-btn--accent",
      disabled: m.busy,
      onClick: () => creaSmo(true)
    }, m.busy ? "Salvataggio…" : "Crea e firma")));
  })())), rispModal && (() => {
    const m = rispModal;
    const set = campi => setRispModal({
      ...m,
      ...campi
    });
    const d = DESTINATARI.find(x => x.chi === m.chi) || DESTINATARI[0];
    return /*#__PURE__*/React.createElement("div", {
      className: "ga-modal",
      role: "dialog",
      "aria-modal": "true",
      "aria-labelledby": "ga-risp-t"
    }, /*#__PURE__*/React.createElement("div", {
      className: "ga-modal__box"
    }, /*#__PURE__*/React.createElement("div", {
      className: "ga-modal__title",
      id: "ga-risp-t"
    }, d.risposta, " \xB7 ", codiceAnomalia(sn.local_id)), /*#__PURE__*/React.createElement("label", {
      className: "ga-field"
    }, /*#__PURE__*/React.createElement(FieldLabel, null, "Cosa ha risposto ", d.a), /*#__PURE__*/React.createElement("textarea", {
      className: "ga-input",
      rows: 3,
      autoFocus: true,
      value: m.testo,
      placeholder: "Riferimento della mail, decisione, condizioni\u2026",
      onChange: e => set({
        testo: e.target.value
      })
    })), campoAllegati(m.files, files => set({
      files
    }), "Allegati della risposta"), /*#__PURE__*/React.createElement("div", {
      className: "ga-field"
    }, /*#__PURE__*/React.createElement(FieldLabel, null, "Esito"), /*#__PURE__*/React.createElement("div", {
      className: "ga-scelte",
      role: "radiogroup",
      "aria-label": "Esito della risposta"
    }, ESITI_RISPOSTA.map(([v, l]) => /*#__PURE__*/React.createElement("button", {
      key: v,
      type: "button",
      role: "radio",
      "aria-checked": m.esito === v,
      className: `ga-scelta${m.esito === v ? " is-on" : ""}`,
      onClick: () => set({
        esito: v,
        come: m.come || (v === "accetta" ? "chiudi" : "compito")
      })
    }, l)))), /*#__PURE__*/React.createElement("div", {
      className: "ga-field"
    }, /*#__PURE__*/React.createElement(FieldLabel, null, "Come prosegue"), /*#__PURE__*/React.createElement("div", {
      className: "ga-scelte",
      role: "radiogroup",
      "aria-label": "Come prosegue"
    }, /*#__PURE__*/React.createElement("button", {
      type: "button",
      role: "radio",
      "aria-checked": m.come === "chiudi",
      className: `ga-scelta${m.come === "chiudi" ? " is-on" : ""}`,
      onClick: () => set({
        come: "chiudi"
      })
    }, "Chiudi l'anomalia"), /*#__PURE__*/React.createElement("button", {
      type: "button",
      role: "radio",
      "aria-checked": m.come === "compito",
      className: `ga-scelta${m.come === "compito" ? " is-on" : ""}`,
      onClick: () => set({
        come: "compito"
      })
    }, "Affida il passo successivo"))), m.come === "compito" && /*#__PURE__*/React.createElement("div", {
      className: "ga-compito-form"
    }, /*#__PURE__*/React.createElement("label", {
      className: "ga-field"
    }, /*#__PURE__*/React.createElement(FieldLabel, null, "Chi"), personeCompito === null ? /*#__PURE__*/React.createElement("div", {
      className: "ga-hint"
    }, "Caricamento\u2026") : /*#__PURE__*/React.createElement("select", {
      className: "ga-input",
      value: m.persona,
      onChange: e => set({
        persona: e.target.value
      })
    }, /*#__PURE__*/React.createElement("option", {
      value: ""
    }, "\u2014 scegli \u2014"), personeCompito.map(p => /*#__PURE__*/React.createElement("option", {
      key: p.id,
      value: String(p.id)
    }, p.nome)))), /*#__PURE__*/React.createElement("label", {
      className: "ga-field"
    }, /*#__PURE__*/React.createElement(FieldLabel, null, "Entro il"), /*#__PURE__*/React.createElement("input", {
      type: "date",
      className: "ga-input ga-input--data",
      value: m.scadenza,
      onChange: e => set({
        scadenza: e.target.value
      })
    })), /*#__PURE__*/React.createElement("label", {
      className: "ga-field ga-compito-form__cosa"
    }, /*#__PURE__*/React.createElement(FieldLabel, null, "Cosa deve fare"), /*#__PURE__*/React.createElement("textarea", {
      className: "ga-input",
      rows: 2,
      value: m.cosa,
      placeholder: "Es. ripassare il foro B e ricontrollare",
      onChange: e => set({
        cosa: e.target.value
      })
    })), /*#__PURE__*/React.createElement("div", {
      className: "ga-hint ga-compito-form__cosa"
    }, "Riceve notifica e mail con la risposta e i dati dell'anomalia: resta in carico a lei finch\xE9 non segna \xABFatto\xBB, poi torna a te.")), m.err && /*#__PURE__*/React.createElement("div", {
      className: "ga-note ga-note--warn"
    }, m.err), /*#__PURE__*/React.createElement("div", {
      className: "ga-modal__acts"
    }, /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-btn ga-btn--ghost-dark",
      disabled: m.busy,
      onClick: () => setRispModal(null)
    }, "Annulla"), /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-btn ga-btn--accent",
      disabled: m.busy,
      onClick: registraRisposta
    }, m.busy ? "Salvataggio…" : m.come === "chiudi" ? "Registra e chiudi" : m.come === "compito" ? "Registra e affida" : "Registra"))));
  })(), compModal && (() => {
    const m = compModal;
    const set = campi => setCompModal({
      ...m,
      ...campi
    });
    return /*#__PURE__*/React.createElement("div", {
      className: "ga-modal",
      role: "dialog",
      "aria-modal": "true",
      "aria-labelledby": "ga-comp-t"
    }, /*#__PURE__*/React.createElement("div", {
      className: "ga-modal__box"
    }, /*#__PURE__*/React.createElement("div", {
      className: "ga-modal__title",
      id: "ga-comp-t"
    }, m.tipo === "fatto" ? "Compito fatto" : "Affida un altro passo", " \xB7 ", codiceAnomalia(sn.local_id)), m.tipo === "fatto" ? /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("div", {
      className: "ga-compito__cosa"
    }, m.cosa), /*#__PURE__*/React.createElement("label", {
      className: "ga-field"
    }, /*#__PURE__*/React.createElement(FieldLabel, null, "Cosa \xE8 stato fatto"), /*#__PURE__*/React.createElement("textarea", {
      className: "ga-input",
      rows: 3,
      autoFocus: true,
      value: m.nota,
      placeholder: "Es. foro ripassato, ricontrollato in tolleranza",
      onChange: e => set({
        nota: e.target.value
      })
    })), campoAllegati(m.files, files => set({
      files
    })), /*#__PURE__*/React.createElement("div", {
      className: "ga-hint"
    }, "L'anomalia torna a chi ti ha affidato il compito, che la chiude o affida il passo successivo.")) : /*#__PURE__*/React.createElement("div", {
      className: "ga-compito-form"
    }, /*#__PURE__*/React.createElement("label", {
      className: "ga-field"
    }, /*#__PURE__*/React.createElement(FieldLabel, null, "Chi"), personeCompito === null ? /*#__PURE__*/React.createElement("div", {
      className: "ga-hint"
    }, "Caricamento\u2026") : /*#__PURE__*/React.createElement("select", {
      className: "ga-input",
      value: m.persona,
      onChange: e => set({
        persona: e.target.value
      })
    }, /*#__PURE__*/React.createElement("option", {
      value: ""
    }, "\u2014 scegli \u2014"), personeCompito.map(p => /*#__PURE__*/React.createElement("option", {
      key: p.id,
      value: String(p.id)
    }, p.nome)))), /*#__PURE__*/React.createElement("label", {
      className: "ga-field"
    }, /*#__PURE__*/React.createElement(FieldLabel, null, "Entro il"), /*#__PURE__*/React.createElement("input", {
      type: "date",
      className: "ga-input ga-input--data",
      value: m.scadenza,
      onChange: e => set({
        scadenza: e.target.value
      })
    })), /*#__PURE__*/React.createElement("label", {
      className: "ga-field ga-compito-form__cosa"
    }, /*#__PURE__*/React.createElement(FieldLabel, null, "Cosa deve fare"), /*#__PURE__*/React.createElement("textarea", {
      className: "ga-input",
      rows: 2,
      autoFocus: true,
      value: m.cosa,
      onChange: e => set({
        cosa: e.target.value
      })
    }))), m.err && /*#__PURE__*/React.createElement("div", {
      className: "ga-note ga-note--warn"
    }, m.err), /*#__PURE__*/React.createElement("div", {
      className: "ga-modal__acts"
    }, /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-btn ga-btn--ghost-dark",
      disabled: m.busy,
      onClick: () => setCompModal(null)
    }, "Annulla"), /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-btn ga-btn--accent",
      disabled: m.busy,
      onClick: salvaCompito
    }, m.busy ? "Salvataggio…" : m.tipo === "fatto" ? "Segna fatto" : "Affida"))));
  })(), incModal && /*#__PURE__*/React.createElement("div", {
    className: "ga-modal",
    role: "dialog",
    "aria-modal": "true",
    "aria-labelledby": "ga-inc-t"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-modal__box"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-modal__title",
    id: "ga-inc-t"
  }, "Cambia incaricato \xB7 ", codiceAnomalia(sn.local_id)), /*#__PURE__*/React.createElement("div", {
    className: "ga-carico"
  }, /*#__PURE__*/React.createElement("span", {
    className: "ga-carico__t"
  }, "Ora in carico a"), /*#__PURE__*/React.createElement("span", {
    className: "ga-carico__p"
  }, /*#__PURE__*/React.createElement("b", null, nomeRuolo(incModal.ruolo)), " ", chiHaRuolo(sn, incModal.ruolo))), /*#__PURE__*/React.createElement("div", {
    className: "ga-hint"
  }, "L'anomalia passa subito alla persona che scegli: la trova in \xABIn carico a me\xBB e riceve notifica e mail. Resta sua finch\xE9 l'anomalia \xE8 in mano a \xAB", nomeRuolo(incModal.ruolo), "\xBB; quando passa a un altro, decide la tabella di Configurazione."), /*#__PURE__*/React.createElement("label", {
    className: "ga-field"
  }, /*#__PURE__*/React.createElement(FieldLabel, null, "Affida a"), incModal.persone === null ? /*#__PURE__*/React.createElement("div", {
    className: "ga-hint"
  }, "Caricamento\u2026") : /*#__PURE__*/React.createElement("select", {
    className: "ga-input",
    value: incModal.persona,
    disabled: incModal.busy,
    onChange: e => setIncModal({
      ...incModal,
      persona: e.target.value
    })
  }, /*#__PURE__*/React.createElement("option", {
    value: ""
  }, "\u2014 scegli \u2014"), incModal.persone.map(p => /*#__PURE__*/React.createElement("option", {
    key: p.id,
    value: String(p.id)
  }, p.nome)))), /*#__PURE__*/React.createElement("textarea", {
    className: "ga-input",
    rows: 2,
    value: incModal.nota,
    placeholder: "Nota (facoltativa): arriva nella mail",
    onChange: e => setIncModal({
      ...incModal,
      nota: e.target.value
    })
  }), incModal.err && /*#__PURE__*/React.createElement("div", {
    className: "ga-note ga-note--warn"
  }, incModal.err), /*#__PURE__*/React.createElement("div", {
    className: "ga-modal__acts"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--ghost-dark",
    disabled: incModal.busy,
    onClick: () => setIncModal(null)
  }, "Annulla"), (sn.incaricati || {})[incModal.ruolo] && !sn.incaricati[incModal.ruolo].fase && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--outline",
    disabled: incModal.busy,
    onClick: () => salvaIncaricato(true)
  }, "Torna di serie"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--accent",
    disabled: incModal.busy || !incModal.persona,
    onClick: () => salvaIncaricato(false)
  }, incModal.busy ? "Salvataggio…" : "Affida")))), capoModal && (() => {
    const aperte = anomalie.filter(a => !a.chiudere && a.local_id);
    const spunta = id => setCapoModal(m => ({
      ...m,
      scelte: m.scelte.includes(String(id)) ? m.scelte.filter(x => x !== String(id)) : [...m.scelte, String(id)]
    }));
    const proprie = aperte.filter(a => {
      const i = (a.incaricati || {}).cc;
      return i && !i.op;
    });
    const puoTornare = capoModal.ambito === "op" ? !!op.capo_affidato || proprie.length > 0 : capoModal.scelte.some(id => proprie.some(a => String(a.local_id) === id));
    return /*#__PURE__*/React.createElement("div", {
      className: "ga-modal",
      role: "dialog",
      "aria-modal": "true",
      "aria-labelledby": "ga-capo-t"
    }, /*#__PURE__*/React.createElement("div", {
      className: "ga-modal__box"
    }, /*#__PURE__*/React.createElement("div", {
      className: "ga-modal__title",
      id: "ga-capo-t"
    }, "Cambia capocommessa \xB7 OP ", op.id), /*#__PURE__*/React.createElement("div", {
      className: "ga-carico"
    }, /*#__PURE__*/React.createElement("span", {
      className: "ga-carico__t"
    }, "Ora"), /*#__PURE__*/React.createElement("span", {
      className: "ga-carico__p"
    }, /*#__PURE__*/React.createElement("b", null, "Capocommessa"), " ", op.capo || "—", op.capo_affidato ? ` (al posto di ${op.capo_di_serie})` : "")), /*#__PURE__*/React.createElement("div", {
      className: "ga-field"
    }, /*#__PURE__*/React.createElement(FieldLabel, null, "Vale per"), /*#__PURE__*/React.createElement("label", {
      className: "ga-check"
    }, /*#__PURE__*/React.createElement("input", {
      type: "radio",
      name: "ga-capo-ambito",
      checked: capoModal.ambito === "op",
      disabled: capoModal.busy,
      onChange: () => setCapoModal({
        ...capoModal,
        ambito: "op"
      })
    }), /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("b", null, "Tutto l'OP"), " \xB7 tutte le anomalie, anche quelle che si apriranno, e le mail dell'OP")), /*#__PURE__*/React.createElement("label", {
      className: "ga-check"
    }, /*#__PURE__*/React.createElement("input", {
      type: "radio",
      name: "ga-capo-ambito",
      checked: capoModal.ambito === "anomalie",
      disabled: capoModal.busy || !aperte.length,
      onChange: () => setCapoModal({
        ...capoModal,
        ambito: "anomalie"
      })
    }), /*#__PURE__*/React.createElement("span", null, "Solo alcune anomalie / S/N"))), capoModal.ambito === "anomalie" && /*#__PURE__*/React.createElement("div", {
      className: "ga-capo__lista"
    }, /*#__PURE__*/React.createElement("div", {
      className: "ga-hint"
    }, capoModal.scelte.length, " di ", aperte.length, " aperte \xB7", " ", /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-link",
      onClick: () => setCapoModal({
        ...capoModal,
        scelte: aperte.map(a => String(a.local_id))
      })
    }, "Tutte"), " ", /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-link",
      onClick: () => setCapoModal({
        ...capoModal,
        scelte: []
      })
    }, "Nessuna")), aperte.map(a => /*#__PURE__*/React.createElement("label", {
      key: a.local_id,
      className: "ga-check"
    }, /*#__PURE__*/React.createElement("input", {
      type: "checkbox",
      checked: capoModal.scelte.includes(String(a.local_id)),
      disabled: capoModal.busy,
      onChange: () => spunta(a.local_id)
    }), /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("b", null, codiceAnomalia(a.local_id)), " \xB7 S/N ", a.seriale || "—", " \xB7 ", String(a.descrizione || "—").slice(0, 70), (a.incaricati || {}).cc && !(a.incaricati || {}).cc.op ? ` · ora ${(a.incaricati || {}).cc.nome}` : "")))), /*#__PURE__*/React.createElement("div", {
      className: "ga-hint"
    }, capoModal.ambito === "op" ? "Il nuovo capocommessa trova le anomalie in «In carico a me», decide e riceve notifica, mail e riepiloghi dell'OP. Le anomalie a cui avevi dato un capocommessa a parte tornano a seguire l'OP." : "Solo le anomalie spuntate passano alla persona scelta; il resto dell'OP non cambia."), /*#__PURE__*/React.createElement("label", {
      className: "ga-field"
    }, /*#__PURE__*/React.createElement(FieldLabel, null, "Affida a"), capoModal.persone === null ? /*#__PURE__*/React.createElement("div", {
      className: "ga-hint"
    }, "Caricamento\u2026") : /*#__PURE__*/React.createElement("select", {
      className: "ga-input",
      value: capoModal.persona,
      disabled: capoModal.busy,
      onChange: e => setCapoModal({
        ...capoModal,
        persona: e.target.value
      })
    }, /*#__PURE__*/React.createElement("option", {
      value: ""
    }, "\u2014 scegli \u2014"), capoModal.persone.map(p => /*#__PURE__*/React.createElement("option", {
      key: p.id,
      value: String(p.id)
    }, p.nome)))), /*#__PURE__*/React.createElement("textarea", {
      className: "ga-input",
      rows: 2,
      value: capoModal.nota,
      placeholder: "Nota (facoltativa): arriva nella mail",
      onChange: e => setCapoModal({
        ...capoModal,
        nota: e.target.value
      })
    }), capoModal.err && /*#__PURE__*/React.createElement("div", {
      className: "ga-note ga-note--warn"
    }, capoModal.err), /*#__PURE__*/React.createElement("div", {
      className: "ga-modal__acts"
    }, /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-btn ga-btn--ghost-dark",
      disabled: capoModal.busy,
      onClick: () => setCapoModal(null)
    }, "Annulla"), puoTornare && /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-btn ga-btn--outline",
      disabled: capoModal.busy,
      onClick: () => salvaCapo(true),
      title: capoModal.ambito === "op" ? "Tutto l'OP torna al capocommessa del gestionale" : "Le anomalie spuntate tornano a seguire l'OP"
    }, "Torna di serie"), /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "ga-btn ga-btn--accent",
      disabled: capoModal.busy || !capoModal.persona,
      onClick: () => salvaCapo(false)
    }, capoModal.busy ? "Salvataggio…" : capoModal.ambito === "op" ? "Affida tutto l'OP" : "Affida le anomalie"))));
  })(), modOp && /*#__PURE__*/React.createElement("div", {
    className: "ga-modal",
    role: "dialog",
    "aria-modal": "true",
    "aria-labelledby": "ga-modop-t"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-modal__box"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-modal__title",
    id: "ga-modop-t"
  }, "Modifica OP ", modOp.titolo), !modOp.dati ? /*#__PURE__*/React.createElement("div", {
    className: "ga-hint"
  }, modOp.busy ? "Caricamento…" : "") : /*#__PURE__*/React.createElement(React.Fragment, null, modOp.dati.numero_da_correggere && /*#__PURE__*/React.createElement("div", {
    className: "ga-note ga-note--warn"
  }, "Il numero \xAB", modOp.dati.op_id, "\xBB non segue lo schema causale/anno/numero (es. OP/2026/1729): correggilo qui sotto."), modOp.dati.numero_gia_usato && `${modOp.dati.causale}/${modOp.dati.anno}/${modOp.dati.numero}` === `${modOp.iniz.causale}/${modOp.iniz.anno}/${modOp.iniz.numero}` && /*#__PURE__*/React.createElement("div", {
    className: "ga-note ga-note--warn"
  }, modOp.dati.causale, "/", modOp.dati.anno, "/", modOp.dati.numero, ": ", modOp.dati.numero_gia_usato, ". \xC8 un doppione: chiudi qui e sposta le anomalie su quell'OP con \xAB\u2702 Taglia\xBB."), /*#__PURE__*/React.createElement("div", {
    className: "ga-modop__grid ga-modop__grid--num"
  }, /*#__PURE__*/React.createElement("label", {
    className: "ga-field"
  }, /*#__PURE__*/React.createElement("span", null, "Causale *"), /*#__PURE__*/React.createElement("select", {
    className: "ga-input",
    value: modOp.dati.causale,
    disabled: modOp.busy,
    onChange: e => campoModOp("causale", e.target.value)
  }, !(modOp.causali || []).includes(modOp.dati.causale) && /*#__PURE__*/React.createElement("option", {
    value: modOp.dati.causale
  }, modOp.dati.causale || "—"), (modOp.causali || []).map(c => /*#__PURE__*/React.createElement("option", {
    key: c,
    value: c
  }, c)))), /*#__PURE__*/React.createElement("label", {
    className: "ga-field"
  }, /*#__PURE__*/React.createElement("span", null, "Anno *"), /*#__PURE__*/React.createElement("input", {
    className: "ga-input",
    inputMode: "numeric",
    maxLength: 4,
    value: modOp.dati.anno,
    disabled: modOp.busy,
    onChange: e => campoModOp("anno", e.target.value.replace(/\D/g, ""))
  })), /*#__PURE__*/React.createElement("label", {
    className: "ga-field"
  }, /*#__PURE__*/React.createElement("span", null, "Numero *"), /*#__PURE__*/React.createElement("input", {
    className: "ga-input",
    inputMode: "numeric",
    maxLength: 6,
    value: modOp.dati.numero,
    disabled: modOp.busy,
    placeholder: "1729",
    onChange: e => campoModOp("numero", e.target.value.replace(/\D/g, ""))
  }))), `${modOp.dati.causale}/${modOp.dati.anno}/${modOp.dati.numero}` !== modOp.dati.op_id && /*#__PURE__*/React.createElement("div", {
    className: "ga-hint"
  }, "Diventa ", /*#__PURE__*/React.createElement("b", null, modOp.dati.causale, "/", modOp.dati.anno, "/", modOp.dati.numero), ": anomalie, controlli, incarichi e cronologia passano sul nuovo numero."), /*#__PURE__*/React.createElement("div", {
    className: "ga-modop__grid"
  }, /*#__PURE__*/React.createElement("label", {
    className: "ga-field"
  }, /*#__PURE__*/React.createElement("span", null, "P/N *"), /*#__PURE__*/React.createElement("input", {
    className: "ga-input",
    value: modOp.dati.pn,
    disabled: modOp.busy,
    onChange: e => campoModOp("pn", e.target.value)
  })), /*#__PURE__*/React.createElement("label", {
    className: "ga-field"
  }, /*#__PURE__*/React.createElement("span", null, "Fase"), /*#__PURE__*/React.createElement("input", {
    className: "ga-input",
    value: modOp.dati.fase,
    disabled: modOp.busy,
    onChange: e => campoModOp("fase", e.target.value)
  })), /*#__PURE__*/React.createElement("label", {
    className: "ga-field"
  }, /*#__PURE__*/React.createElement("span", null, "Capocommessa *"), /*#__PURE__*/React.createElement("input", {
    className: "ga-input",
    list: "ga-modop-capi",
    value: modOp.dati.capocommessa,
    disabled: modOp.busy,
    onChange: e => campoModOp("capocommessa", e.target.value)
  }), /*#__PURE__*/React.createElement("datalist", {
    id: "ga-modop-capi"
  }, (Array.isArray(CONFIG_LISTS.capi_commessa) ? CONFIG_LISTS.capi_commessa : []).map(n => /*#__PURE__*/React.createElement("option", {
    key: n,
    value: n
  })))), /*#__PURE__*/React.createElement("label", {
    className: "ga-field"
  }, /*#__PURE__*/React.createElement("span", null, "CAR *"), /*#__PURE__*/React.createElement("input", {
    className: "ga-input",
    list: "ga-modop-car",
    value: modOp.dati.car,
    disabled: modOp.busy,
    onChange: e => campoModOp("car", e.target.value)
  }), /*#__PURE__*/React.createElement("datalist", {
    id: "ga-modop-car"
  }, (Array.isArray(CONFIG_LISTS.capi_reparto) ? CONFIG_LISTS.capi_reparto : []).map(n => /*#__PURE__*/React.createElement("option", {
    key: n,
    value: n
  }))))), /*#__PURE__*/React.createElement("label", {
    className: "ga-field"
  }, /*#__PURE__*/React.createElement("span", null, "Note"), /*#__PURE__*/React.createElement("input", {
    className: "ga-input",
    value: modOp.dati.note,
    maxLength: 180,
    disabled: modOp.busy,
    onChange: e => campoModOp("note", e.target.value)
  })), modOp.dati.benestare_modificabile && /*#__PURE__*/React.createElement("label", {
    className: "ga-modop__check"
  }, /*#__PURE__*/React.createElement("input", {
    type: "checkbox",
    checked: !!modOp.dati.benestare,
    disabled: modOp.busy,
    onChange: e => campoModOp("benestare", e.target.checked)
  }), "Collaudo di benestare"), /*#__PURE__*/React.createElement("label", {
    className: "ga-field"
  }, /*#__PURE__*/React.createElement("span", null, "Motivo della modifica *"), /*#__PURE__*/React.createElement("textarea", {
    className: "ga-input",
    rows: 2,
    value: modOp.motivo,
    maxLength: 500,
    disabled: modOp.busy,
    placeholder: "Es. numero OP scritto male in apertura",
    onChange: e => setModOp({
      ...modOp,
      motivo: e.target.value,
      err: ""
    })
  })), /*#__PURE__*/React.createElement("div", {
    className: "ga-hint"
  }, "Se \xE8 proprio un altro OP (anomalie finite sull'OP sbagliato) usa \xABTaglia\xBB sulle anomalie. La modifica resta nella cronologia dell'OP.")), modOp.err && /*#__PURE__*/React.createElement("div", {
    className: "ga-note ga-note--warn"
  }, modOp.err), /*#__PURE__*/React.createElement("div", {
    className: "ga-modal__acts"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--ghost-dark",
    disabled: modOp.busy && !!modOp.dati,
    onClick: () => setModOp(null)
  }, "Annulla"), modOp.dati && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--accent",
    disabled: modOp.busy || !modOpCambiato,
    onClick: salvaModificaOp
  }, modOp.busy ? "Salvataggio…" : "Salva modifica")))), qRiep && /*#__PURE__*/React.createElement("div", {
    className: "ga-modal",
    role: "dialog",
    "aria-modal": "true",
    "aria-labelledby": "ga-qriep-t"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-modal__box ga-modal__box--wide"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-modal__title",
    id: "ga-qriep-t"
  }, qCosaVale === "rdc" ? "Numero RDC" : "Decisione qualità", " su ", qBersagli.length + 1, " anomalie"), /*#__PURE__*/React.createElement("div", {
    className: "ga-riep__dec"
  }, testoDi(qNum) && sn.aprire_rdc && /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("b", null, "RDC"), " ", testoDi(qNum)), qCosaVale === "tutto" && qAv && /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("b", null, "Avanzamento qualit\xE0"), " ", qAv), qCosaVale === "tutto" && sn.segnalare && qSeg.cliente && /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("b", null, "Segnalato al cliente")), qCosaVale === "tutto" && sn.segnala_terzista && qSeg.terzista && /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("b", null, "Segnalato al terzista")), qCosaVale === "tutto" && qRiep.chiudi && /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("b", null, "Chiude tutte")), qCosaVale === "tutto" && testoDi(qNote) && /*#__PURE__*/React.createElement("span", {
    className: "ga-riep__nota"
  }, /*#__PURE__*/React.createElement("b", null, "Note"), " ", testoDi(qNote))), /*#__PURE__*/React.createElement("div", {
    className: "ga-riep__list"
  }, gruppiPerSn([sn, ...qBersagli]).map(g => /*#__PURE__*/React.createElement("div", {
    key: g.chiave,
    className: "ga-riep__grp"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-apply__grp-t"
  }, "S/N ", g.titolo), g.righe.map(x => {
    const questa = x.item_id === sn.item_id;
    const bloccata = x.serve_azione && !x.aprire_rdc;
    const chiude = chiudeQualita(x) || qRiep.chiudi && (questa || qCosaVale === "tutto") && !bloccata;
    return /*#__PURE__*/React.createElement("div", {
      key: x.item_id,
      className: "ga-riep__row"
    }, /*#__PURE__*/React.createElement("span", {
      className: "ga-apply__txt"
    }, codiceAnomalia(x.local_id), " ", x.testo || x.desc || "—", questa ? " (questa)" : ""), /*#__PURE__*/React.createElement("span", {
      className: "ga-riep__stato"
    }, !testoDi(qNum) ? "" : !x.aprire_rdc ? "senza «Aprire RDC»: nessun numero" : x.numero_rdc && testoDi(x.numero_rdc) !== testoDi(qNum) ? `${x.numero_rdc} → ${testoDi(qNum)}` : `${testoDi(qNum)}`), chiude && /*#__PURE__*/React.createElement("span", {
      className: "ga-pill ga-pill--chiuso"
    }, "Si chiude"));
  })))), qRiep.chiudi && qCosaVale === "tutto" && [sn, ...qBersagli].some(x => x.serve_azione && !x.aprire_rdc) && /*#__PURE__*/React.createElement("div", {
    className: "ga-note ga-note--warn"
  }, "Le anomalie in \xABAzione di recupero\xBB non si chiudono finch\xE9 non si registra l'azione effettuata: su quelle la decisione non viene salvata."), /*#__PURE__*/React.createElement("div", {
    className: "ga-modal__acts"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--ghost-dark",
    onClick: () => setQRiep(null)
  }, "Annulla"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--accent",
    disabled: qBusy,
    onClick: () => {
      const c = qRiep.chiudi;
      setQRiep(null);
      salvaQualita(c, true);
    }
  }, "Conferma e salva ", qBersagli.length + 1, " anomalie")))), riepilogo && /*#__PURE__*/React.createElement("div", {
    className: "ga-modal",
    role: "dialog",
    "aria-modal": "true",
    "aria-labelledby": "ga-riep-t"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-modal__box ga-modal__box--wide"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-modal__title",
    id: "ga-riep-t"
  }, "Applica la decisione a ", bersagli.length + 1, " anomalie"), /*#__PURE__*/React.createElement("div", {
    className: "ga-riep__dec"
  }, /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("b", null, "Avanzamento"), " ", avanzamento), aprireRdc && /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("b", null, "RDC"), " ", rdcNum || "da aprire"), segnalare && /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("b", null, "Segnalata al cliente")), terzista && /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("b", null, "Segnalata al terzista")), segnalaCar && carScelti.length > 0 && /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("b", null, "Segnalata al CAR"), " ", carScelti.join(", ")), note.trim() && /*#__PURE__*/React.createElement("span", {
    className: "ga-riep__nota"
  }, /*#__PURE__*/React.createElement("b", null, "Note"), " ", note.trim())), /*#__PURE__*/React.createElement("div", {
    className: "ga-riep__list"
  }, gruppiPerSn([sn, ...bersagli]).map(g => /*#__PURE__*/React.createElement("div", {
    key: g.chiave,
    className: "ga-riep__grp"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-apply__grp-t"
  }, "S/N ", g.titolo), g.righe.map(x => {
    const chiude = x.item_id === sn.item_id ? chiudereAuto : chiudeBersaglio(x);
    return /*#__PURE__*/React.createElement("div", {
      key: x.item_id,
      className: "ga-riep__row"
    }, /*#__PURE__*/React.createElement("span", {
      className: "ga-apply__txt"
    }, codiceAnomalia(x.local_id), " ", x.testo || x.desc || "—", x.item_id === sn.item_id ? " (questa)" : ""), /*#__PURE__*/React.createElement("span", {
      className: "ga-riep__stato"
    }, x.avanzamento || "In attesa", " \u2192 ", avanzamento), chiude ? /*#__PURE__*/React.createElement("span", {
      className: "ga-pill ga-pill--chiuso"
    }, "Si chiude") : chiudereAuto && x.serve_azione ? /*#__PURE__*/React.createElement("span", {
      className: "ga-pill ga-pill--attesa",
      title: "Prima decisione \xABAzione di recupero\xBB: serve l'azione effettuata"
    }, "Resta aperta") : null);
  })))), chiudereAuto && bersagli.some(x => x.serve_azione) && !aprireRdc && /*#__PURE__*/React.createElement("div", {
    className: "ga-note ga-note--warn"
  }, "Le anomalie in \xABAzione di recupero\xBB ricevono la decisione ma restano aperte finch\xE9 non si registra l'azione effettuata."), /*#__PURE__*/React.createElement("div", {
    className: "ga-modal__acts"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--ghost-dark",
    onClick: () => setRiepilogo(null)
  }, "Annulla"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--accent",
    disabled: saving,
    onClick: async () => {
      const prossima = riepilogo.prossima ? trovaProssima(bersagli.map(x => x.item_id)) : null;
      const vaiAvanti = riepilogo.prossima;
      setRiepilogo(null);
      if ((await handleSave(true)) && vaiAvanti) vaiAllaProssima(prossima);
    }
  }, "Conferma e salva ", bersagli.length + 1, " anomalie")))), pendingNav && /*#__PURE__*/React.createElement("div", {
    className: "ga-modal",
    role: "dialog",
    "aria-modal": "true"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-modal__box"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ga-modal__title"
  }, "Modifiche non salvate"), /*#__PURE__*/React.createElement("p", null, "Hai cambiato la decisione sull'anomalia ", codiceAnomalia(sn.local_id), " senza salvarla."), /*#__PURE__*/React.createElement("div", {
    className: "ga-modal__acts"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--ghost-dark",
    onClick: () => setPendingNav(null)
  }, "Resta qui"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--outline",
    onClick: () => {
      const nav = pendingNav;
      setPendingNav(null);
      annullaModifiche();
      nav();
    }
  }, "Scarta"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "ga-btn ga-btn--accent",
    onClick: async () => {
      const nav = pendingNav;
      setPendingNav(null);
      if (await handleSave()) nav();
    }
  }, "Salva e continua")))), lightbox && (lightboxIdx >= 0 || fotoAttesa) && /*#__PURE__*/React.createElement("div", {
    className: "ga-lightbox",
    onClick: chiudiFoto
  }, lightboxIdx >= 0 ? /*#__PURE__*/React.createElement("img", {
    src: getAttachmentUrl(lightbox),
    alt: immagini[lightboxIdx].name,
    onClick: e => e.stopPropagation()
  }) : /*#__PURE__*/React.createElement("div", {
    className: "ga-lightbox__wait"
  }, "Cerco le foto dell'anomalia ", fotoAttesa.dir > 0 ? "successiva" : "precedente", "\u2026"), /*#__PURE__*/React.createElement("div", {
    className: "ga-lightbox__bar",
    onClick: e => e.stopPropagation()
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    disabled: !!fotoAttesa || lightboxIdx <= 0 && posizione <= 0,
    onClick: () => fotoSpostata(-1),
    title: lightboxIdx > 0 ? "Foto precedente (←)" : "Ultima foto dell'anomalia precedente (←)"
  }, Ico.prev), lightboxIdx >= 0 && /*#__PURE__*/React.createElement("span", {
    title: immagini[lightboxIdx].name
  }, sn.local_id ? `${codiceAnomalia(sn.local_id)} · ` : "", "foto ", lightboxIdx + 1, "/", immagini.length, posizione >= 0 && ordineVisibile.length > 1 ? ` · anomalia ${posizione + 1} di ${ordineVisibile.length}` : ""), /*#__PURE__*/React.createElement("button", {
    type: "button",
    disabled: !!fotoAttesa || lightboxIdx >= immagini.length - 1 && (posizione < 0 || posizione >= ordineVisibile.length - 1),
    onClick: () => fotoSpostata(1),
    title: lightboxIdx < immagini.length - 1 ? "Foto successiva (→)" : "Prima foto dell'anomalia successiva (→)"
  }, Ico.next), lightboxIdx >= 0 && /*#__PURE__*/React.createElement("a", {
    href: getAttachmentUrl(lightbox, true)
  }, "Scarica"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    onClick: chiudiFoto
  }, "Chiudi"))), saveMsg && /*#__PURE__*/React.createElement("div", {
    className: `ga-toast${saveMsg.ok ? "" : " is-err"}`
  }, saveMsg.text), isMobile && /*#__PURE__*/React.createElement("nav", {
    className: "ga-tabs"
  }, [["ordini", "Ordini", Ico.list], ["serie", "Anomalie", Ico.rows], ["dettaglio", "Dettaglio", Ico.edit], ["chat", "Chat", Ico.chat]].map(([id, label, icon]) => /*#__PURE__*/React.createElement("button", {
    key: id,
    type: "button",
    className: mobilePanel === id ? "is-on" : "",
    onClick: () => setMobilePanel(id)
  }, icon, label, id === "serie" && nDaDecidere > 0 ? /*#__PURE__*/React.createElement("span", {
    className: "ga-tabs__n"
  }, nDaDecidere) : null, id === "chat" && chat && chat.non_letti > 0 ? /*#__PURE__*/React.createElement("span", {
    className: "ga-tabs__n"
  }, chat.non_letti) : null))));
}
class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = {
      error: null
    };
  }
  static getDerivedStateFromError(e) {
    return {
      error: e
    };
  }
  componentDidCatch(e, info) {
    console.error("React render error:", e, info);
  }
  render() {
    if (this.state.error) {
      return React.createElement("div", {
        style: {
          color: "red",
          padding: 24,
          fontFamily: "monospace",
          whiteSpace: "pre-wrap"
        }
      }, "ERRORE RENDERING: " + this.state.error.message);
    }
    return this.props.children;
  }
}
console.log("Babel script eseguito OK");
const root = ReactDOM.createRoot(document.getElementById("root"));
root.render(React.createElement(ErrorBoundary, null, React.createElement(GestioneAnomalie, null)));
