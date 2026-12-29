/* eslint-disable */
/* GENERATO da tools/build_anomalie_apertura.js da src/apertura_segnalazione.jsx: non modificare a mano. */
"use strict";

var _excluded = ["key"];
function _extends() { return _extends = Object.assign ? Object.assign.bind() : function (n) { for (var e = 1; e < arguments.length; e++) { var t = arguments[e]; for (var r in t) ({}).hasOwnProperty.call(t, r) && (n[r] = t[r]); } return n; }, _extends.apply(null, arguments); }
function _createForOfIteratorHelper(r, e) { var t = "undefined" != typeof Symbol && r[Symbol.iterator] || r["@@iterator"]; if (!t) { if (Array.isArray(r) || (t = _unsupportedIterableToArray(r)) || e && r && "number" == typeof r.length) { t && (r = t); var _n = 0, F = function F() {}; return { s: F, n: function n() { return _n >= r.length ? { done: !0 } : { done: !1, value: r[_n++] }; }, e: function e(r) { throw r; }, f: F }; } throw new TypeError("Invalid attempt to iterate non-iterable instance.\nIn order to be iterable, non-array objects must have a [Symbol.iterator]() method."); } var o, a = !0, u = !1; return { s: function s() { t = t.call(r); }, n: function n() { var r = t.next(); return a = r.done, r; }, e: function e(r) { u = !0, o = r; }, f: function f() { try { a || null == t["return"] || t["return"](); } finally { if (u) throw o; } } }; }
function _objectWithoutProperties(e, t) { if (null == e) return {}; var o, r, i = _objectWithoutPropertiesLoose(e, t); if (Object.getOwnPropertySymbols) { var n = Object.getOwnPropertySymbols(e); for (r = 0; r < n.length; r++) o = n[r], -1 === t.indexOf(o) && {}.propertyIsEnumerable.call(e, o) && (i[o] = e[o]); } return i; }
function _objectWithoutPropertiesLoose(r, e) { if (null == r) return {}; var t = {}; for (var n in r) if ({}.hasOwnProperty.call(r, n)) { if (-1 !== e.indexOf(n)) continue; t[n] = r[n]; } return t; }
function _typeof(o) { "@babel/helpers - typeof"; return _typeof = "function" == typeof Symbol && "symbol" == typeof Symbol.iterator ? function (o) { return typeof o; } : function (o) { return o && "function" == typeof Symbol && o.constructor === Symbol && o !== Symbol.prototype ? "symbol" : typeof o; }, _typeof(o); }
function _toConsumableArray(r) { return _arrayWithoutHoles(r) || _iterableToArray(r) || _unsupportedIterableToArray(r) || _nonIterableSpread(); }
function _nonIterableSpread() { throw new TypeError("Invalid attempt to spread non-iterable instance.\nIn order to be iterable, non-array objects must have a [Symbol.iterator]() method."); }
function _iterableToArray(r) { if ("undefined" != typeof Symbol && null != r[Symbol.iterator] || null != r["@@iterator"]) return Array.from(r); }
function _arrayWithoutHoles(r) { if (Array.isArray(r)) return _arrayLikeToArray(r); }
function _slicedToArray(r, e) { return _arrayWithHoles(r) || _iterableToArrayLimit(r, e) || _unsupportedIterableToArray(r, e) || _nonIterableRest(); }
function _nonIterableRest() { throw new TypeError("Invalid attempt to destructure non-iterable instance.\nIn order to be iterable, non-array objects must have a [Symbol.iterator]() method."); }
function _unsupportedIterableToArray(r, a) { if (r) { if ("string" == typeof r) return _arrayLikeToArray(r, a); var t = {}.toString.call(r).slice(8, -1); return "Object" === t && r.constructor && (t = r.constructor.name), "Map" === t || "Set" === t ? Array.from(r) : "Arguments" === t || /^(?:Ui|I)nt(?:8|16|32)(?:Clamped)?Array$/.test(t) ? _arrayLikeToArray(r, a) : void 0; } }
function _arrayLikeToArray(r, a) { (null == a || a > r.length) && (a = r.length); for (var e = 0, n = Array(a); e < a; e++) n[e] = r[e]; return n; }
function _iterableToArrayLimit(r, l) { var t = null == r ? null : "undefined" != typeof Symbol && r[Symbol.iterator] || r["@@iterator"]; if (null != t) { var e, n, i, u, a = [], f = !0, o = !1; try { if (i = (t = t.call(r)).next, 0 === l) { if (Object(t) !== t) return; f = !1; } else for (; !(f = (e = i.call(t)).done) && (a.push(e.value), a.length !== l); f = !0); } catch (r) { o = !0, n = r; } finally { try { if (!f && null != t["return"] && (u = t["return"](), Object(u) !== u)) return; } finally { if (o) throw n; } } return a; } }
function _arrayWithHoles(r) { if (Array.isArray(r)) return r; }
function ownKeys(e, r) { var t = Object.keys(e); if (Object.getOwnPropertySymbols) { var o = Object.getOwnPropertySymbols(e); r && (o = o.filter(function (r) { return Object.getOwnPropertyDescriptor(e, r).enumerable; })), t.push.apply(t, o); } return t; }
function _objectSpread(e) { for (var r = 1; r < arguments.length; r++) { var t = null != arguments[r] ? arguments[r] : {}; r % 2 ? ownKeys(Object(t), !0).forEach(function (r) { _defineProperty(e, r, t[r]); }) : Object.getOwnPropertyDescriptors ? Object.defineProperties(e, Object.getOwnPropertyDescriptors(t)) : ownKeys(Object(t)).forEach(function (r) { Object.defineProperty(e, r, Object.getOwnPropertyDescriptor(t, r)); }); } return e; }
function _defineProperty(e, r, t) { return (r = _toPropertyKey(r)) in e ? Object.defineProperty(e, r, { value: t, enumerable: !0, configurable: !0, writable: !0 }) : e[r] = t, e; }
function _toPropertyKey(t) { var i = _toPrimitive(t, "string"); return "symbol" == _typeof(i) ? i : i + ""; }
function _toPrimitive(t, r) { if ("object" != _typeof(t) || !t) return t; var e = t[Symbol.toPrimitive]; if (void 0 !== e) { var i = e.call(t, r || "default"); if ("object" != _typeof(i)) return i; throw new TypeError("@@toPrimitive must return a primitive value."); } return ("string" === r ? String : Number)(t); }
function _regenerator() { /*! regenerator-runtime -- Copyright (c) 2014-present, Facebook, Inc. -- license (MIT): https://github.com/babel/babel/blob/main/packages/babel-helpers/LICENSE */ var e, t, r = "function" == typeof Symbol ? Symbol : {}, n = r.iterator || "@@iterator", o = r.toStringTag || "@@toStringTag"; function i(r, n, o, i) { var c = n && n.prototype instanceof Generator ? n : Generator, u = Object.create(c.prototype); return _regeneratorDefine2(u, "_invoke", function (r, n, o) { var i, c, u, f = 0, p = o || [], y = !1, G = { p: 0, n: 0, v: e, a: d, f: d.bind(e, 4), d: function d(t, r) { return i = t, c = 0, u = e, G.n = r, a; } }; function d(r, n) { for (c = r, u = n, t = 0; !y && f && !o && t < p.length; t++) { var o, i = p[t], d = G.p, l = i[2]; r > 3 ? (o = l === n) && (u = i[(c = i[4]) ? 5 : (c = 3, 3)], i[4] = i[5] = e) : i[0] <= d && ((o = r < 2 && d < i[1]) ? (c = 0, G.v = n, G.n = i[1]) : d < l && (o = r < 3 || i[0] > n || n > l) && (i[4] = r, i[5] = n, G.n = l, c = 0)); } if (o || r > 1) return a; throw y = !0, n; } return function (o, p, l) { if (f > 1) throw TypeError("Generator is already running"); for (y && 1 === p && d(p, l), c = p, u = l; (t = c < 2 ? e : u) || !y;) { i || (c ? c < 3 ? (c > 1 && (G.n = -1), d(c, u)) : G.n = u : G.v = u); try { if (f = 2, i) { if (c || (o = "next"), t = i[o]) { if (!(t = t.call(i, u))) throw TypeError("iterator result is not an object"); if (!t.done) return t; u = t.value, c < 2 && (c = 0); } else 1 === c && (t = i["return"]) && t.call(i), c < 2 && (u = TypeError("The iterator does not provide a '" + o + "' method"), c = 1); i = e; } else if ((t = (y = G.n < 0) ? u : r.call(n, G)) !== a) break; } catch (t) { i = e, c = 1, u = t; } finally { f = 1; } } return { value: t, done: y }; }; }(r, o, i), !0), u; } var a = {}; function Generator() {} function GeneratorFunction() {} function GeneratorFunctionPrototype() {} t = Object.getPrototypeOf; var c = [][n] ? t(t([][n]())) : (_regeneratorDefine2(t = {}, n, function () { return this; }), t), u = GeneratorFunctionPrototype.prototype = Generator.prototype = Object.create(c); function f(e) { return Object.setPrototypeOf ? Object.setPrototypeOf(e, GeneratorFunctionPrototype) : (e.__proto__ = GeneratorFunctionPrototype, _regeneratorDefine2(e, o, "GeneratorFunction")), e.prototype = Object.create(u), e; } return GeneratorFunction.prototype = GeneratorFunctionPrototype, _regeneratorDefine2(u, "constructor", GeneratorFunctionPrototype), _regeneratorDefine2(GeneratorFunctionPrototype, "constructor", GeneratorFunction), GeneratorFunction.displayName = "GeneratorFunction", _regeneratorDefine2(GeneratorFunctionPrototype, o, "GeneratorFunction"), _regeneratorDefine2(u), _regeneratorDefine2(u, o, "Generator"), _regeneratorDefine2(u, n, function () { return this; }), _regeneratorDefine2(u, "toString", function () { return "[object Generator]"; }), (_regenerator = function _regenerator() { return { w: i, m: f }; })(); }
function _regeneratorDefine2(e, r, n, t) { var i = Object.defineProperty; try { i({}, "", {}); } catch (e) { i = 0; } _regeneratorDefine2 = function _regeneratorDefine(e, r, n, t) { function o(r, n) { _regeneratorDefine2(e, r, function (e) { return this._invoke(r, n, e); }); } r ? i ? i(e, r, { value: n, enumerable: !t, configurable: !t, writable: !t }) : e[r] = n : (o("next", 0), o("throw", 1), o("return", 2)); }, _regeneratorDefine2(e, r, n, t); }
function asyncGeneratorStep(n, t, e, r, o, a, c) { try { var i = n[a](c), u = i.value; } catch (n) { return void e(n); } i.done ? t(u) : Promise.resolve(u).then(r, o); }
function _asyncToGenerator(n) { return function () { var t = this, e = arguments; return new Promise(function (r, o) { var a = n.apply(t, e); function _next(n) { asyncGeneratorStep(a, r, o, _next, _throw, "next", n); } function _throw(n) { asyncGeneratorStep(a, r, o, _next, _throw, "throw", n); } _next(void 0); }); }; }
/* eslint-disable */
/* SORGENTE del bundle UI «Controllo anomalie» (apertura_segnalazione).
   Estratto dallo <script type="text/babel"> inline (prima Babel nel browser a ogni apertura)
   e transpilato offline (solo JSX) con tools/build_anomalie_ui.ps1 in
   anomalie/static/anomalie/js/apertura_segnalazione.bundle.js. Modificare QUI, poi ricompilare. */
var _React = React,
  useState = _React.useState,
  useEffect = _React.useEffect,
  useRef = _React.useRef;

/* Percorso del portale (core/components/percorso.html con variante="testata"): la barra sta
   nella pagina fuori da React; qui la si sposta dentro la testata e la si rimette a posto
   quando il componente sparisce. Finché il percorso non c'è resta il link «indietro». */
function PercorsoHub() {
  var ref = useRef(null);
  useEffect(function () {
    var nav = document.querySelector("[data-hub-percorso]");
    var casa = document.querySelector("[data-hub-percorso-casa]");
    if (!nav || !ref.current) return undefined;
    ref.current.appendChild(nav);
    return function () {
      if (casa) casa.appendChild(nav);
    };
  }, []);
  return /*#__PURE__*/React.createElement("span", {
    className: "hub-percorso-slot",
    ref: ref
  });
}
// Codice dell'anomalia («AN-00123»), stesso di mail e link (anomalie/codice.py).
var codiceAnomalia = function codiceAnomalia(id) {
  var n = parseInt(String(id || "").split(":").pop(), 10);
  return n > 0 ? "AN-".concat(String(n).padStart(5, "0")) : "";
};
var API = window._AP_API || {
  db_ordini: '/api/anomalie/db/ordini',
  db_ordini_crea: '/api/anomalie/db/ordini/crea',
  salva: '/api/anomalie/salva',
  notifica_op: '/api/anomalie/notifica-op',
  seriali_op: '/api/anomalie/seriali-op',
  allegati_upload: '/api/anomalie/allegati/upload',
  copilota: '/api/anomalie/copilota',
  controlli: '/api/anomalie/controlli',
  controllo_apri: '/api/anomalie/controlli/apri',
  controlli_sospesi: '/api/anomalie/controlli/sospesi',
  controllo_prendi: '/api/anomalie/controlli/0/prendi',
  controllo_dettaglio: '/api/anomalie/controlli/0',
  controllo_impostazioni: '/api/anomalie/controlli/0/impostazioni',
  controllo_blocco: '/api/anomalie/controlli/0/blocco',
  controllo_termina: '/api/anomalie/controlli/0/termina',
  controllo_cambia_op: '/api/anomalie/controlli/0/cambia-op',
  controllo_bozza: '/api/anomalie/controlli/0/bozza',
  controllo_destinatari: '/api/anomalie/controlli/destinatari',
  controllo_persone: '/api/anomalie/controlli/persone',
  clona: '/api/anomalie/clona',
  allegati_copia: '/api/anomalie/allegati/copia',
  report_cmm: '/api/anomalie/report-cmm/leggi',
  report_cmm_archivio: '/api/anomalie/report-cmm/archivio',
  elimina: '/api/anomalie/elimina',
  sposta: '/api/anomalie/sposta'
};

/* Clonazione da Gestione anomalie: ?clona_da=<OP>&anomalie=<id,id,…> */
var CLONA_PARAMS = function () {
  var q = new URLSearchParams(window.location.search);
  var da = (q.get('clona_da') || '').trim();
  var ids = (q.get('anomalie') || '').split(',').map(function (x) {
    return x.trim();
  }).filter(function (x) {
    return /^\d+$/.test(x);
  });
  return da && ids.length ? {
    da: da,
    ids: ids
  } : null;
}();
/* Da Ordini di produzione › Report CMM: ?op_id=<id>&report_cmm=<id> apre il pannello del report
   già letto dalla share, appena si arriva all'elenco delle anomalie. Vale una volta sola. */
var REPORT_DA_URL = function () {
  var v = new URLSearchParams(window.location.search).get('report_cmm') || '';
  return /^\d+$/.test(v) ? {
    id: v,
    usato: false
  } : null;
}();
/* Quote scelte in Controllo dimensionale: ?quote=<idReport>:<indice>,… (o solo <indice>,… con ?report_cmm=).
   I report indicati si leggono da soli e arrivano con quelle righe già spuntate. */
var QUOTE_DA_URL = function () {
  var q = new URLSearchParams(window.location.search);
  var base = /^\d+$/.test(q.get('report_cmm') || '') ? q.get('report_cmm') : '';
  var per = {};
  (q.get('quote') || '').split(',').forEach(function (v) {
    var m = /^(?:(\d+):)?(\d+)$/.exec(v.trim());
    var rid = m ? m[1] || base : '';
    if (rid) (per[rid] = per[rid] || new Set()).add(Number(m[2]));
  });
  return Object.keys(per).length ? {
    per: per,
    usato: false
  } : null;
}();
var ApriReportDaUrl = function ApriReportDaUrl(_ref) {
  var onApri = _ref.onApri;
  useEffect(function () {
    if (REPORT_DA_URL && !REPORT_DA_URL.usato || QUOTE_DA_URL && !QUOTE_DA_URL.usato) onApri();
  }, []);
  return null;
};
var contaClona = function contaClona(c) {
  return c ? c.blocchi.reduce(function (n, b) {
    return n + b.anomalie.length;
  }, 0) : 0;
};
var cfgLists = window._AP_CONFIG_LISTS || {};
var CFG_CAPI_REPARTO = Array.isArray(cfgLists.capi_reparto) ? cfgLists.capi_reparto : [];
var CFG_CAPI_COMMESSA = Array.isArray(cfgLists.capi_commessa) ? cfgLists.capi_commessa : [];
var CFG_CAUSALI_DOC = Array.isArray(cfgLists.causali_doc) && cfgLists.causali_doc.length ? cfgLists.causali_doc : ['OP', 'OG'];
var CFG_STATI_SUPERFICIE = Array.isArray(cfgLists.stati_superficie) && cfgLists.stati_superficie.length ? cfgLists.stati_superficie : ['Finito macchinato', 'Con sovrametallo', 'Finito trattato'];

/* ── CSRF ── */
var getCsrf = function getCsrf() {
  return (document.cookie.split(';').find(function (c) {
    return c.trim().startsWith('csrftoken=');
  }) || '').split('=')[1] || '';
};
var parseJsonSafe = /*#__PURE__*/function () {
  var _ref2 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee(resp) {
    var fallback,
      _args = arguments,
      _t;
    return _regenerator().w(function (_context) {
      while (1) switch (_context.p = _context.n) {
        case 0:
          fallback = _args.length > 1 && _args[1] !== undefined ? _args[1] : null;
          _context.p = 1;
          _context.n = 2;
          return resp.json();
        case 2:
          return _context.a(2, _context.v);
        case 3:
          _context.p = 3;
          _t = _context.v;
          return _context.a(2, fallback);
      }
    }, _callee, null, [[1, 3]]);
  }));
  return function parseJsonSafe(_x) {
    return _ref2.apply(this, arguments);
  };
}();
var parseJsonStrict = /*#__PURE__*/function () {
  var _ref3 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee2(resp, context) {
    var ct, txt, _t2;
    return _regenerator().w(function (_context2) {
      while (1) switch (_context2.p = _context2.n) {
        case 0:
          ct = String(resp.headers.get('content-type') || '').toLowerCase();
          if (ct.includes('application/json')) {
            _context2.n = 3;
            break;
          }
          _context2.n = 1;
          return resp.text();
        case 1:
          txt = _context2.v;
          if (!/<!doctype html/i.test(txt || '')) {
            _context2.n = 2;
            break;
          }
          throw new Error("".concat(context, ": risposta HTML (login/sessione/404)"));
        case 2:
          throw new Error("".concat(context, ": risposta non JSON (HTTP ").concat(resp.status, ")"));
        case 3:
          _context2.p = 3;
          _context2.n = 4;
          return resp.json();
        case 4:
          return _context2.a(2, _context2.v);
        case 5:
          _context2.p = 5;
          _t2 = _context2.v;
          throw new Error("".concat(context, ": JSON non valido"));
        case 6:
          return _context2.a(2);
      }
    }, _callee2, null, [[3, 5]]);
  }));
  return function parseJsonStrict(_x2, _x3) {
    return _ref3.apply(this, arguments);
  };
}();
var formatBytes = function formatBytes(value) {
  var bytes = Number(value || 0);
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B';
  var units = ['B', 'KB', 'MB', 'GB'];
  var idx = 0;
  var n = bytes;
  while (n >= 1024 && idx < units.length - 1) {
    n /= 1024;
    idx += 1;
  }
  return "".concat(n.toFixed(n >= 10 || idx === 0 ? 0 : 1), " ").concat(units[idx]);
};
var ALLEGATI_ALLOWED_EXT = new Set(['.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.pdf', '.doc', '.docx', '.xls', '.xlsx', '.xlsm', '.csv']);
var ALLEGATI_MAX_MB = window._AP_UPLOAD_MAX_MB || 100;
var ALLEGATI_MAX_SIZE = ALLEGATI_MAX_MB * 1024 * 1024;

/* ── Step 1: Selezione OP ── */
var makeNewOpDraft = function makeNewOpDraft() {
  return {
    causale_doc: CFG_CAUSALI_DOC[0] || 'OP',
    anno: String(new Date().getFullYear()),
    numero: '',
    fase: '',
    pn: '',
    capocommessa: '',
    car: '',
    collaudo_benestare: false,
    note: ''
  };
};

/* Bozza del nuovo OP dai dati dell'OP clonato: resta da scrivere il numero. */
var newOpDaClona = function newOpDaClona(c) {
  var base = makeNewOpDraft();
  if (!c) return base;
  var parti = String(c.op.id || '').split('/');
  return _objectSpread(_objectSpread({}, base), {}, {
    causale_doc: parti.length === 3 && parti[0] ? parti[0] : base.causale_doc,
    pn: c.op.pn || '',
    capocommessa: c.op.capo || '',
    car: c.op.car || '',
    collaudo_benestare: String(c.op.stato || '').toLowerCase().includes('benestare')
  });
};
var ClonaBanner = function ClonaBanner(_ref4) {
  var clona = _ref4.clona,
    children = _ref4.children;
  return /*#__PURE__*/React.createElement("div", {
    className: "clona-banner"
  }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("strong", null, "Copia da ", clona.op.id), clona.op.pn ? " \xB7 P/N ".concat(clona.op.pn) : '', ": ", contaClona(clona), " anomali", contaClona(clona) === 1 ? 'a' : 'e', " in ", clona.blocchi.length, " blocch", clona.blocchi.length === 1 ? 'o' : 'i', "."), children && /*#__PURE__*/React.createElement("div", {
    className: "field-hint"
  }, children));
};
var Step1SelectOP = function Step1SelectOP(_ref5) {
  var onSelect = _ref5.onSelect,
    clona = _ref5.clona;
  var _useState = useState([]),
    _useState2 = _slicedToArray(_useState, 2),
    ordini = _useState2[0],
    setOrdini = _useState2[1];
  var _useState3 = useState(true),
    _useState4 = _slicedToArray(_useState3, 2),
    loading = _useState4[0],
    setLoading = _useState4[1];
  var _useState5 = useState(''),
    _useState6 = _slicedToArray(_useState5, 2),
    err = _useState6[0],
    setErr = _useState6[1];
  var _useState7 = useState(''),
    _useState8 = _slicedToArray(_useState7, 2),
    search = _useState8[0],
    setSearch = _useState8[1];
  var _useState9 = useState(!!clona),
    _useState0 = _slicedToArray(_useState9, 2),
    showCreate = _useState0[0],
    setShowCreate = _useState0[1];
  var _useState1 = useState(false),
    _useState10 = _slicedToArray(_useState1, 2),
    creating = _useState10[0],
    setCreating = _useState10[1];
  var _useState11 = useState(''),
    _useState12 = _slicedToArray(_useState11, 2),
    createErr = _useState12[0],
    setCreateErr = _useState12[1];
  var _useState13 = useState(function () {
      return newOpDaClona(clona);
    }),
    _useState14 = _slicedToArray(_useState13, 2),
    newOp = _useState14[0],
    setNewOp = _useState14[1];
  var loadOrdini = function loadOrdini() {
    setLoading(true);
    setErr('');
    fetch(API.db_ordini, {
      credentials: 'same-origin'
    }).then(/*#__PURE__*/function () {
      var _ref6 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee3(r) {
        var data;
        return _regenerator().w(function (_context3) {
          while (1) switch (_context3.n) {
            case 0:
              _context3.n = 1;
              return parseJsonSafe(r, []);
            case 1:
              data = _context3.v;
              if (r.ok) {
                _context3.n = 2;
                break;
              }
              throw new Error(data && data.error || 'HTTP ' + r.status);
            case 2:
              return _context3.a(2, data);
          }
        }, _callee3);
      }));
      return function (_x4) {
        return _ref6.apply(this, arguments);
      };
    }()).then(function (data) {
      setOrdini(Array.isArray(data) ? data : []);
      setLoading(false);
    })["catch"](function (e) {
      setErr(e.message || 'Errore caricamento ordini');
      setLoading(false);
    });
  };
  useEffect(function () {
    loadOrdini();
  }, []);
  var filtered = ordini.filter(function (op) {
    if (!search.trim()) return true;
    var q = search.toLowerCase();
    return (op.id || '').toLowerCase().includes(q) || (op.pn || '').toLowerCase().includes(q) || (op.capo || '').toLowerCase().includes(q) || (op.car || '').toLowerCase().includes(q);
  });

  // Una persona una volta sola anche se gli OP la scrivono in un altro ordine
  // («Mario Rossi» / «ROSSI MARIO»): vince la scrittura della Configurazione.
  var chiavePersona = function chiavePersona(v) {
    return String(v || '').normalize('NFKD').replace(/[̀-ͯ]/g, '').trim().toLowerCase().split(/\s+/).filter(Boolean).sort().join(' ');
  };
  var senzaDoppioni = function senzaDoppioni(valori) {
    var visti = new Set();
    return valori.filter(function (v) {
      var k = chiavePersona(v);
      if (!k || visti.has(k)) return false;
      visti.add(k);
      return true;
    });
  };
  var capocommessaOptions = senzaDoppioni([].concat(_toConsumableArray(CFG_CAPI_COMMESSA), _toConsumableArray(ordini.map(function (op) {
    return String(op.capo || '').trim();
  }).filter(function (v) {
    return v && v !== '—';
  }))));
  var carOptions = senzaDoppioni([].concat(_toConsumableArray(CFG_CAPI_REPARTO), _toConsumableArray(ordini.map(function (op) {
    return String(op.car || '').trim();
  }).filter(function (v) {
    return v && v !== '—';
  }))));
  var updateNewOp = function updateNewOp(field, value) {
    setNewOp(function (prev) {
      return _objectSpread(_objectSpread({}, prev), {}, _defineProperty({}, field, value));
    });
  };

  // Sblocco progressivo: P/N -> dati OP (anno/numero/fase) -> Capocommessa/CAR.
  var opUnlocked = !!newOp.pn.trim();
  var ccCarUnlocked = opUnlocked && !!newOp.anno.trim() && !!newOp.numero.trim();
  var newOpValid = ccCarUnlocked && !!newOp.capocommessa.trim() && !!newOp.car.trim();
  var validateNewOp = function validateNewOp() {
    if (!newOp.pn.trim()) return 'P/N obbligatorio.';
    if (!newOp.anno.trim()) return 'Anno obbligatorio.';
    if (!newOp.numero.trim()) return 'Numero obbligatorio.';
    if (!newOp.capocommessa.trim()) return 'Capocommessa obbligatorio.';
    if (!newOp.car.trim()) return 'CAR obbligatorio.';
    return '';
  };
  var handleCreateOp = /*#__PURE__*/function () {
    var _ref7 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee4() {
      var vErr, csrf, r, j, _t3;
      return _regenerator().w(function (_context4) {
        while (1) switch (_context4.p = _context4.n) {
          case 0:
            vErr = validateNewOp();
            if (!vErr) {
              _context4.n = 1;
              break;
            }
            setCreateErr(vErr);
            return _context4.a(2);
          case 1:
            setCreateErr('');
            setCreating(true);
            _context4.p = 2;
            csrf = getCsrf(); // Solo verifica: l'OP si crea davvero al primo «Salva blocco» (Step 2).
            _context4.n = 3;
            return fetch(API.db_ordini_crea, {
              method: 'POST',
              headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': csrf
              },
              body: JSON.stringify(_objectSpread(_objectSpread({}, newOp), {}, {
                verifica: true
              })),
              credentials: 'same-origin'
            });
          case 3:
            r = _context4.v;
            _context4.n = 4;
            return parseJsonSafe(r, {});
          case 4:
            j = _context4.v;
            if (!(!r.ok || !j.success)) {
              _context4.n = 5;
              break;
            }
            throw new Error(j.error || 'Errore verifica OP (HTTP ' + r.status + ')');
          case 5:
            if (!(!j.op || !j.op.id)) {
              _context4.n = 6;
              break;
            }
            throw new Error('Risposta verifica OP non valida.');
          case 6:
            setShowCreate(false);
            setNewOp(newOpDaClona(clona));
            onSelect(_objectSpread(_objectSpread({}, j.op), {}, {
              item_id: null,
              daCreare: _objectSpread({}, newOp)
            }));
            _context4.n = 8;
            break;
          case 7:
            _context4.p = 7;
            _t3 = _context4.v;
            setCreateErr(_t3.message || 'Errore creazione OP');
          case 8:
            _context4.p = 8;
            setCreating(false);
            return _context4.f(8);
          case 9:
            return _context4.a(2);
        }
      }, _callee4, null, [[2, 7, 8, 9]]);
    }));
    return function handleCreateOp() {
      return _ref7.apply(this, arguments);
    };
  }();
  var handleCancelCreate = function handleCancelCreate() {
    if (creating) return;
    setShowCreate(false);
    setCreateErr('');
    setNewOp(newOpDaClona(clona));
  };
  return /*#__PURE__*/React.createElement("div", {
    className: "step-card"
  }, /*#__PURE__*/React.createElement("div", {
    className: "step-header"
  }, /*#__PURE__*/React.createElement("div", {
    className: "step-num"
  }, "1"), /*#__PURE__*/React.createElement("h2", null, "Seleziona Ordine di Produzione")), !window._AP_HAS_ORDINI && /*#__PURE__*/React.createElement("div", {
    style: {
      padding: '24px 28px'
    }
  }, /*#__PURE__*/React.createElement("div", {
    className: "error-msg"
  }, "Tabella ", /*#__PURE__*/React.createElement("code", null, "ordini_produzione"), " non disponibile nel database.")), clona && /*#__PURE__*/React.createElement("div", {
    style: {
      padding: '16px 28px 0'
    }
  }, /*#__PURE__*/React.createElement(ClonaBanner, {
    clona: clona
  }, "P/N, capocommessa e CAR sono gi\xE0 copiati: scrivi il ", /*#__PURE__*/React.createElement("strong", null, "numero"), " del nuovo OP e premi \xABContinua\xBB (l\u2019OP si crea solo quando salvi il primo blocco). Se il nuovo OP esiste gi\xE0, sceglilo dall\u2019elenco sotto. Le anomalie arriveranno gi\xE0 divise in blocchi, da controllare prima di salvarle.")), window._AP_HAS_ORDINI && /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("div", {
    className: "create-op-wrap"
  }, /*#__PURE__*/React.createElement("button", {
    className: "btn-primary create-op-btn",
    onClick: function onClick() {
      setShowCreate(function (v) {
        return !v;
      });
      setCreateErr('');
    },
    disabled: creating
  }, showCreate ? 'Chiudi inserimento nuovo OP' : '+ Nuovo OP'), /*#__PURE__*/React.createElement("div", {
    className: "create-op-hint"
  }, "Prima scelta: puoi inserire un nuovo OP e passare direttamente alla segnalazione; l\u2019OP si crea solo quando salvi il primo blocco di anomalie. Compila prima il ", /*#__PURE__*/React.createElement("strong", null, "P/N"), ", poi i dati dell'OP (anno e numero), infine Capocommessa e CAR: i campi si sbloccano in ordine."), showCreate && /*#__PURE__*/React.createElement("div", {
    className: "create-op-panel"
  }, /*#__PURE__*/React.createElement("div", {
    className: "create-grid"
  }, /*#__PURE__*/React.createElement("div", {
    className: "field-group"
  }, /*#__PURE__*/React.createElement("label", {
    className: "field-label"
  }, "P/N ", /*#__PURE__*/React.createElement("span", {
    className: "req"
  }, "*")), /*#__PURE__*/React.createElement("input", {
    className: "text-input",
    type: "text",
    placeholder: "Part number",
    value: newOp.pn,
    onChange: function onChange(e) {
      return updateNewOp('pn', e.target.value);
    },
    autoFocus: !clona
  })), /*#__PURE__*/React.createElement("div", {
    className: "field-group"
  }, /*#__PURE__*/React.createElement("label", {
    className: "field-label"
  }, "Causale doc."), /*#__PURE__*/React.createElement("select", {
    className: "text-input",
    value: newOp.causale_doc,
    onChange: function onChange(e) {
      return updateNewOp('causale_doc', e.target.value);
    },
    disabled: !opUnlocked
  }, !CFG_CAUSALI_DOC.includes(newOp.causale_doc) && /*#__PURE__*/React.createElement("option", {
    value: newOp.causale_doc
  }, newOp.causale_doc || '—'), CFG_CAUSALI_DOC.map(function (v) {
    return /*#__PURE__*/React.createElement("option", {
      key: v,
      value: v
    }, v);
  }))), /*#__PURE__*/React.createElement("div", {
    className: "field-group"
  }, /*#__PURE__*/React.createElement("label", {
    className: "field-label"
  }, "Anno ", /*#__PURE__*/React.createElement("span", {
    className: "req"
  }, "*")), /*#__PURE__*/React.createElement("input", {
    className: "text-input",
    type: "text",
    inputMode: "numeric",
    placeholder: "2026",
    value: newOp.anno,
    maxLength: 4,
    onChange: function onChange(e) {
      return updateNewOp('anno', e.target.value.replace(/\D/g, ''));
    },
    disabled: !opUnlocked
  })), /*#__PURE__*/React.createElement("div", {
    className: "field-group"
  }, /*#__PURE__*/React.createElement("label", {
    className: "field-label"
  }, "Numero ", /*#__PURE__*/React.createElement("span", {
    className: "req"
  }, "*")), /*#__PURE__*/React.createElement("input", {
    className: "text-input",
    type: "text",
    inputMode: "numeric",
    maxLength: 6,
    placeholder: "123",
    title: "Solo il numero, senza anno, P/N o codice cliente",
    value: newOp.numero,
    onChange: function onChange(e) {
      return updateNewOp('numero', e.target.value.replace(/\D/g, ''));
    },
    disabled: !opUnlocked
  })), /*#__PURE__*/React.createElement("div", {
    className: "field-group"
  }, /*#__PURE__*/React.createElement("label", {
    className: "field-label"
  }, "Fase"), /*#__PURE__*/React.createElement("input", {
    className: "text-input",
    type: "text",
    placeholder: "Opzionale",
    value: newOp.fase,
    onChange: function onChange(e) {
      return updateNewOp('fase', e.target.value);
    },
    disabled: !opUnlocked
  })), /*#__PURE__*/React.createElement("div", {
    className: "field-group"
  }, /*#__PURE__*/React.createElement("label", {
    className: "field-label"
  }, "Capocommessa ", /*#__PURE__*/React.createElement("span", {
    className: "req"
  }, "*")), /*#__PURE__*/React.createElement("input", {
    className: "text-input",
    type: "text",
    value: newOp.capocommessa,
    onChange: function onChange(e) {
      return updateNewOp('capocommessa', e.target.value);
    },
    list: "capocommessa-options",
    disabled: !ccCarUnlocked
  }), /*#__PURE__*/React.createElement("datalist", {
    id: "capocommessa-options"
  }, capocommessaOptions.map(function (v) {
    return /*#__PURE__*/React.createElement("option", {
      key: v,
      value: v
    });
  }))), /*#__PURE__*/React.createElement("div", {
    className: "field-group"
  }, /*#__PURE__*/React.createElement("label", {
    className: "field-label"
  }, "CAR ", /*#__PURE__*/React.createElement("span", {
    className: "req"
  }, "*")), /*#__PURE__*/React.createElement("input", {
    className: "text-input",
    type: "text",
    value: newOp.car,
    onChange: function onChange(e) {
      return updateNewOp('car', e.target.value);
    },
    list: "car-options",
    disabled: !ccCarUnlocked
  }), /*#__PURE__*/React.createElement("datalist", {
    id: "car-options"
  }, carOptions.map(function (v) {
    return /*#__PURE__*/React.createElement("option", {
      key: v,
      value: v
    });
  }))), /*#__PURE__*/React.createElement("div", {
    className: "field-group full"
  }, /*#__PURE__*/React.createElement("label", {
    className: "create-op-checkbox"
  }, /*#__PURE__*/React.createElement("input", {
    type: "checkbox",
    checked: newOp.collaudo_benestare,
    onChange: function onChange(e) {
      return updateNewOp('collaudo_benestare', e.target.checked);
    },
    disabled: !ccCarUnlocked
  }), /*#__PURE__*/React.createElement("span", null, "Collaudo di benestare"))), /*#__PURE__*/React.createElement("div", {
    className: "field-group full"
  }, /*#__PURE__*/React.createElement("label", {
    className: "field-label"
  }, "Note"), /*#__PURE__*/React.createElement("textarea", {
    className: "textarea-input",
    rows: 2,
    placeholder: "Note opzionali OP",
    value: newOp.note,
    onChange: function onChange(e) {
      return updateNewOp('note', e.target.value);
    },
    disabled: !ccCarUnlocked
  }))), createErr && /*#__PURE__*/React.createElement("div", {
    className: "error-msg"
  }, createErr), /*#__PURE__*/React.createElement("div", {
    className: "create-actions"
  }, /*#__PURE__*/React.createElement("button", {
    className: "btn-secondary",
    onClick: handleCancelCreate,
    disabled: creating
  }, "Annulla"), /*#__PURE__*/React.createElement("button", {
    className: "btn-primary",
    onClick: handleCreateOp,
    disabled: creating || !newOpValid
  }, creating ? 'Verifica OP...' : 'Continua')))), /*#__PURE__*/React.createElement("div", {
    className: "search-wrap"
  }, /*#__PURE__*/React.createElement("input", {
    className: "search-input",
    type: "text",
    placeholder: "Cerca per titolo OP, P/N, capocommessa, CAR...",
    value: search,
    onChange: function onChange(e) {
      return setSearch(e.target.value);
    },
    autoFocus: true
  })), loading && /*#__PURE__*/React.createElement("div", {
    className: "loading-msg"
  }, "Caricamento ordini in corso..."), err && /*#__PURE__*/React.createElement("div", {
    style: {
      padding: '12px 28px'
    }
  }, /*#__PURE__*/React.createElement("div", {
    className: "error-msg"
  }, err)), !loading && !err && filtered.length === 0 && /*#__PURE__*/React.createElement("div", {
    className: "empty-msg"
  }, "Nessun ordine trovato."), !loading && !err && filtered.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "op-list"
  }, filtered.map(function (op, idx) {
    var _op$item_id;
    return /*#__PURE__*/React.createElement("div", {
      key: (_op$item_id = op.item_id) !== null && _op$item_id !== void 0 ? _op$item_id : idx,
      className: "op-row",
      onClick: function onClick() {
        return onSelect(op);
      }
    }, /*#__PURE__*/React.createElement("div", {
      className: "op-row-title"
    }, op.id || '—'), /*#__PURE__*/React.createElement("div", {
      className: "op-row-meta"
    }, op.pn && /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("span", {
      className: "meta-label"
    }, "P/N"), op.pn), op.capo && /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("span", {
      className: "meta-label"
    }, "Capo"), op.capo), op.car && /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("span", {
      className: "meta-label"
    }, "CAR"), op.car), op.anomalie_count > 0 && /*#__PURE__*/React.createElement("span", {
      className: "badge"
    }, op.anomalie_count, " anomali", op.anomalie_count === 1 ? 'a' : 'e')));
  }))));
};

/* ── Step 2: controllo dell'OP a blocchi di seriali ──
   Un blocco = un gruppo di seriali (singoli, liste, range) con una o più anomalie.
   Ogni anomalia diventa una riga a sé: il capocommessa decide su ciascuna. */
var STATI_SUPERFICIE = CFG_STATI_SUPERFICIE;
var MSG_SUP = 'Indica lo stato superficie del blocco.';
var MSG_SN_ANOM = 'Scegli su quali seriali è presente l’anomalia';
var SN_PATTERN = /^[A-Za-z]{3}\d{5}$/;
var MAX_RANGE = 1000;
// La mail al capocommessa parte solo con «Termina controllo»; dopo 15 minuti dall'ultimo
// salvataggio senza invio arriva un promemoria al controllore, dopo 4 ore parte da sola.
// I due tempi si impostano in Configurazione → Notifiche.
var TEMPI = window._AP_TEMPI || {
  promemoria: 15,
  invio_auto: 60
};
var durata = function durata(min) {
  var h = Math.floor(min / 60),
    m = min % 60;
  var parti = [];
  if (h) parti.push("".concat(h, " or").concat(h === 1 ? 'a' : 'e'));
  if (m || !h) parti.push("".concat(m, " minut").concat(m === 1 ? 'o' : 'i'));
  return parti.join(' e ');
};
var MAIL_FINE_HINT = "La mail parte quando premi \xABTermina controllo\xBB. Se ".concat(durata(TEMPI.promemoria), " dopo l\u2019ultimo salvataggio non \xE8 ancora partita ricevi un promemoria per inviarla; dopo ").concat(durata(TEMPI.invio_auto), " parte da sola.");
var urlFor = function urlFor(tpl, id) {
  return String(tpl).replace('/controlli/0', "/controlli/".concat(id));
};
var postJson = /*#__PURE__*/function () {
  var _ref8 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee5(url, body, context) {
    var r, j, err;
    return _regenerator().w(function (_context5) {
      while (1) switch (_context5.n) {
        case 0:
          _context5.n = 1;
          return fetch(url, {
            method: 'POST',
            credentials: 'same-origin',
            headers: {
              'Content-Type': 'application/json',
              'X-CSRFToken': getCsrf()
            },
            body: JSON.stringify(body || {})
          });
        case 1:
          r = _context5.v;
          _context5.n = 2;
          return parseJsonStrict(r, context);
        case 2:
          j = _context5.v;
          if (!(!r.ok && r.status !== 207)) {
            _context5.n = 3;
            break;
          }
          err = new Error(j.error || "".concat(context, ": HTTP ").concat(r.status));
          err.data = j;
          throw err;
        case 3:
          return _context5.a(2, j);
      }
    }, _callee5);
  }));
  return function postJson(_x5, _x6, _x7) {
    return _ref8.apply(this, arguments);
  };
}();
var getJson = /*#__PURE__*/function () {
  var _ref9 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee6(url, context) {
    var r, j;
    return _regenerator().w(function (_context6) {
      while (1) switch (_context6.n) {
        case 0:
          _context6.n = 1;
          return fetch(url, {
            credentials: 'same-origin'
          });
        case 1:
          r = _context6.v;
          _context6.n = 2;
          return parseJsonStrict(r, context);
        case 2:
          j = _context6.v;
          if (r.ok) {
            _context6.n = 3;
            break;
          }
          throw new Error(j.error || "".concat(context, ": HTTP ").concat(r.status));
        case 3:
          return _context6.a(2, j);
      }
    }, _callee6);
  }));
  return function getJson(_x8, _x9) {
    return _ref9.apply(this, arguments);
  };
}();

/* Seriali: stessa logica di anomalie/seriali.py */
var parseVoce = function parseVoce(raw) {
  var voce = String(raw || '').trim().replace(/\s*-\s*/g, '-');
  if (!voce) return null;
  var m = voce.match(/^(.*?)(\d+)-(.*?)(\d+)$/);
  if (m && (!m[3] || m[3].toLowerCase() === m[1].toLowerCase())) {
    var a = parseInt(m[2], 10),
      b = parseInt(m[4], 10);
    if (a <= b && b - a <= MAX_RANGE) {
      var tokens = [];
      for (var i = a; i <= b; i += 1) tokens.push("".concat(m[1]).concat(String(i).padStart(m[2].length, '0')));
      return {
        voce: voce,
        range: true,
        da: tokens[0],
        a: tokens[tokens.length - 1],
        tokens: tokens
      };
    }
  }
  return {
    voce: voce,
    range: false,
    tokens: [voce]
  };
};
var splitSerialText = function splitSerialText(text) {
  return String(text || '').replace(/\s*-\s*/g, '-').split(/[\s,;]+/).map(function (v) {
    return v.trim();
  }).filter(Boolean);
};
var tokensOf = function tokensOf(voci) {
  var seen = new Set();
  var out = [];
  (voci || []).forEach(function (v) {
    var p = parseVoce(v);
    (p ? p.tokens : []).forEach(function (t) {
      var k = t.toLowerCase();
      if (!seen.has(k)) {
        seen.add(k);
        out.push(t);
      }
    });
  });
  return out;
};
var labelVoci = function labelVoci(voci) {
  var n = tokensOf(voci).length;
  var txt = (voci || []).join(', ');
  return n > 1 ? "".concat(txt, " (").concat(n, " pezzi)") : txt;
};
var fileExt = function fileExt(name) {
  var dot = String(name || '').lastIndexOf('.');
  return dot >= 0 ? String(name).slice(dot).toLowerCase() : '';
};
var isImageFile = function isImageFile(f) {
  return /^image\//.test(String(f.type || '')) || ['.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp'].includes(fileExt(f.name));
};
var stamp = function stamp() {
  var d = new Date();
  var p = function p(n) {
    return String(n).padStart(2, '0');
  };
  return "".concat(d.getFullYear()).concat(p(d.getMonth() + 1)).concat(p(d.getDate()), "-").concat(p(d.getHours())).concat(p(d.getMinutes())).concat(p(d.getSeconds()));
};
/* Le immagini incollate dagli appunti arrivano come "image.png": nome leggibile e univoco. */
var nameClipboardFiles = function nameClipboardFiles(files) {
  return files.map(function (f, i) {
    var ext = fileExt(f.name) || (String(f.type || '').split('/')[1] ? ".".concat(String(f.type).split('/')[1]) : '.png');
    if (f.name && !/^image\.\w+$/i.test(f.name)) return f;
    try {
      return new File([f], "appunti-".concat(stamp(), "-").concat(i + 1).concat(ext === '.jpeg' ? '.jpg' : ext), {
        type: f.type || 'image/png'
      });
    } catch (_) {
      return f;
    }
  });
};
var validateFiles = function validateFiles(files) {
  var ok = [];
  var errors = [];
  files.forEach(function (f) {
    if (!ALLEGATI_ALLOWED_EXT.has(fileExt(f.name))) errors.push("".concat(f.name || 'file', ": formato non supportato"));else if (Number(f.size || 0) <= 0) errors.push("".concat(f.name || 'file', ": file vuoto"));else if (Number(f.size || 0) > ALLEGATI_MAX_SIZE) errors.push("".concat(f.name || 'file', ": supera ").concat(ALLEGATI_MAX_MB, " MB"));else ok.push(f);
  });
  return {
    ok: ok,
    errors: errors
  };
};
var _uid = 0;
var uid = function uid() {
  return "n".concat(Date.now(), "_").concat(_uid += 1);
};

/* Dati strutturati facoltativi dell'anomalia: stessa logica di anomalie/dettaglio_controllo.py. */
var DETT = window._AP_DETTAGLIO || {};
var CARATT = DETT.caratteristiche || [];
var CARATT_BY = Object.fromEntries(CARATT.map(function (c) {
  return [c.codice, c];
}));
var GENERI = DETT.generi || [];
var GENERI_BY = Object.fromEntries(GENERI.map(function (g) {
  return [g.codice, g];
}));
var DOC_LIST = DETT.documenti || [];
var TIPI_DIFETTO = DETT.tipi_difetto || [];
// Parti accese da Configurazione → «Campi del blocco del controllore» (di serie tutte).
// Regole «Visibile se» (Configurazione → «Campi del blocco del controllore»): persone e ruoli
// li valuta il server; fase del controllo e tipo di difetto dell'anomalia si valutano qui.
var CAMPI = window._AP_CAMPI || {};
// ignoraTipi: per i campi usati per compilare la misura stessa (il tipo proposto cambia con le righe aggiunte).
var campoVisibile = function campoVisibile(chiave) {
  var ctx = arguments.length > 1 && arguments[1] !== undefined ? arguments[1] : {};
  var ignoraTipi = arguments.length > 2 && arguments[2] !== undefined ? arguments[2] : false;
  var r = CAMPI[chiave];
  if (!r) return true;
  if (!r.visibile) return false;
  var fase = String(ctx.fase || '').toLowerCase();
  if ((r.fasi || []).length && !r.fasi.some(function (f) {
    return fase.includes(String(f).toLowerCase());
  })) return false;
  if (!ignoraTipi && (r.tipi || []).length && !r.tipi.includes(ctx.tipo || '')) return false;
  return true;
};
var TUTTI_I_CASI = [['misura', 'Misura fuori tolleranza'], ['difetto', 'Difetto sul pezzo'], ['documenti', 'Marcatura / documenti']];
var casiVisibili = function casiVisibili(ctx) {
  return campoVisibile('caso', ctx) ? TUTTI_I_CASI.filter(function (_ref0) {
    var _ref1 = _slicedToArray(_ref0, 1),
      k = _ref1[0];
    return campoVisibile("caso_".concat(k), ctx);
  }) : [];
};
// Tipo di difetto dell'anomalia per le regole: quello scelto, altrimenti quello proposto.
var codiceTipoAnomalia = function codiceTipoAnomalia(d, testo) {
  var scelto = d && d.tipoDifettoId ? TIPI_DIFETTO.find(function (t) {
    return t.id === d.tipoDifettoId;
  }) : null;
  return scelto ? scelto.codice : codiceSuggerito(d, testo);
};
var SIMBOLI = ['Ø', '±', '°', '⊥', '∥', '◎', '⌖', '⌯', '⏥', '○', '⌒', '↗', '≤', '≥', 'µm', 'Ra'];
var emptyMisura = function emptyMisura() {
  return {
    key: uid(),
    car: 'diametro',
    nome: '',
    modo: 'minmax',
    nom: '',
    a: '',
    b: '',
    ril: '',
    dove: ''
  };
};
var emptyDett = function emptyDett() {
  return {
    tipo: '',
    misure: [],
    difetto: {},
    documenti: {
      docs: []
    },
    rif: {},
    rifAperto: false,
    tipoDifettoId: null
  };
};
var dettDaServer = function dettDaServer(d, tipoDifettoId) {
  var x = d && _typeof(d) === 'object' ? d : {};
  var rif = x.rif || {};
  return {
    tipo: x.tipo || '',
    misure: (x.misure || []).map(function (m) {
      return _objectSpread(_objectSpread(_objectSpread({}, emptyMisura()), m), {}, {
        key: uid()
      });
    }),
    difetto: x.difetto || {},
    documenti: _objectSpread({
      docs: []
    }, x.documenti || {}),
    rif: rif,
    rifAperto: !!(rif.disegno || rif.sezione || rif.fase),
    tipoDifettoId: tipoDifettoId || null
  };
};
var dettPayload = function dettPayload(d) {
  if (!d) return {};
  var out = {};
  if (d.tipo) out.tipo = d.tipo;
  if (d.tipo === 'misura') out.misure = (d.misure || []).map(function (_ref10) {
    var key = _ref10.key,
      m = _objectWithoutProperties(_ref10, _excluded);
    return m;
  });
  if (d.tipo === 'difetto') out.difetto = d.difetto || {};
  if (d.tipo === 'documenti') out.documenti = d.documenti || {};
  if (d.rif && (d.rif.disegno || d.rif.sezione || d.rif.fase)) out.rif = d.rif;
  return out;
};
var numero = function numero(v) {
  var t = String(v == null ? '' : v).trim().replace(',', '.').replace('−', '-').replace('±', '');
  if (!t) return null;
  var n = Number(t);
  return Number.isFinite(n) ? n : null;
};
var fmtNum = function fmtNum(v) {
  var t = (Math.round(v * 10000) / 10000).toString();
  return t === '-0' ? '0' : t;
};
var esitoMisura = function esitoMisura(m) {
  var ril = numero(m.ril),
    nom = numero(m.nom),
    a = numero(m.a),
    b = numero(m.b);
  var lo = null,
    hi = null;
  if (m.modo === 'minmax') {
    lo = a;
    hi = b;
    if (lo != null && hi != null && lo > hi) {
      var _ref11 = [hi, lo];
      lo = _ref11[0];
      hi = _ref11[1];
    }
  } else if (m.modo === 'pm' && nom != null && a != null) {
    lo = nom - Math.abs(a);
    hi = nom + Math.abs(b != null ? b : a);
  } else if (m.modo === 'max') {
    hi = a;
  }
  if (ril == null || lo == null && hi == null) return {
    fuori: null,
    scarto: null
  };
  if (hi != null && ril > hi) return {
    fuori: true,
    scarto: Math.round((ril - hi) * 10000) / 10000
  };
  if (lo != null && ril < lo) return {
    fuori: true,
    scarto: Math.round((ril - lo) * 10000) / 10000
  };
  return {
    fuori: false,
    scarto: 0
  };
};
var fraseMisura = function fraseMisura(m) {
  var c = CARATT_BY[m.car] || {
    simbolo: '',
    nome: 'Misura'
  };
  var nome = m.nome || c.nome;
  var testa = (c.simbolo === 'Ø' || c.simbolo === 'R') && !m.nome ? c.simbolo : "".concat(c.simbolo || '', " ").concat(nome).trim();
  var tol;
  if (m.modo === 'minmax') tol = "".concat(m.a || '?', "/").concat(m.b || '?');else if (m.modo === 'pm') tol = !m.b || m.b === m.a ? "".concat(m.nom || '?', " \xB1").concat(m.a || '?') : "".concat(m.nom || '?', " \u2212").concat(m.a, "/+").concat(m.b);else tol = "max ".concat(m.a || '?');
  var parti = ["".concat(testa, " ").concat(tol).trim()];
  if (m.ril) parti.push("rilevato ".concat(m.ril));
  var e = esitoMisura(m);
  if (e.fuori) parti.push("(".concat(e.scarto > 0 ? '+' : '−').concat(fmtNum(Math.abs(e.scarto)), ")"));
  return parti.join(' ') + (m.dove ? " \xB7 ".concat(m.dove) : '');
};
var misuraUtile = function misuraUtile(m) {
  return !!(m.nom || m.a || m.b || m.ril || m.dove || m.nome);
};
var frasiDett = function frasiDett(d) {
  if (!d) return [];
  var out = [];
  if (d.tipo === 'misura') (d.misure || []).filter(misuraUtile).forEach(function (m) {
    return out.push(fraseMisura(m));
  });else if (d.tipo === 'difetto') {
    var x = d.difetto || {};
    if (x.genere || x.dove || x.lung || x.larg || x.prof || x.est) {
      var dim = [['lung', 'lunghezza'], ['larg', 'larghezza/altezza'], ['prof', 'profondità'], ['est', 'estensione']].filter(function (_ref12) {
        var _ref13 = _slicedToArray(_ref12, 1),
          k = _ref13[0];
        return x[k];
      }).map(function (_ref14) {
        var _ref15 = _slicedToArray(_ref14, 2),
          k = _ref15[0],
          l = _ref15[1];
        return "".concat(l, " ").concat(x[k]);
      });
      out.push(((GENERI_BY[x.genere] || {}).nome || 'Difetto') + (x.dove ? " \xB7 ".concat(x.dove) : '') + (dim.length ? " \xB7 ".concat(dim.join(', ')) : ''));
    }
  } else if (d.tipo === 'documenti') {
    var _x0 = d.documenti || {};
    var parti = [];
    if (_x0.trovato) parti.push("sul pezzo ".concat(_x0.trovato));
    if (_x0.atteso) parti.push("atteso ".concat(_x0.atteso));
    if ((_x0.docs || []).length) parti.push("documenti: ".concat(_x0.docs.join(', ')));
    if (parti.length) out.push('Marcatura/documenti non coincidenti · ' + parti.join(' · '));
  }
  var r = d.rif || {};
  var pezzi = [r.disegno, r.sezione ? "sez. ".concat(r.sezione) : '', r.fase].filter(Boolean);
  if (pezzi.length) out.push('Rif.: ' + pezzi.join(' · '));
  return out;
};
var PAROLE = [[/\bbav[ae]\b|spigol/i, 'bave-spigoli'], [/marcat|ddt|cartellino/i, 'marcatura-documenti'], [/concentricit|simmetri|posizione|planarit|perpendicolar|parallelis|circolarit|oscillazion/i, 'geometria'], [/filett/i, 'filettatura'], [/rugosit|\bRa\b/i, 'rugosita'], [/testimone|porosit|fusione|graff|ammacc|impront/i, 'difetto-superficiale'], [/Ø|diametr|quota|lunghezz|smusso|\bOT\b|fuori toll|rilevat|risulta/i, 'fuori-tolleranza']];
var codiceSuggerito = function codiceSuggerito(d, testo) {
  if (d && d.tipo === 'misura') {
    var m = (d.misure || [])[0];
    return m ? (CARATT_BY[m.car] || {}).famiglia || 'fuori-tolleranza' : 'fuori-tolleranza';
  }
  if (d && d.tipo === 'difetto') return (GENERI_BY[(d.difetto || {}).genere] || {}).famiglia || 'difetto-superficiale';
  if (d && d.tipo === 'documenti') return 'marcatura-documenti';
  var hit = PAROLE.find(function (_ref16) {
    var _ref17 = _slicedToArray(_ref16, 1),
      re = _ref17[0];
    return re.test(testo || '');
  });
  return hit ? hit[1] : '';
};
/* Testo effettivo dell'anomalia: la descrizione o, se vuota, le frasi dei dati strutturati. */
var testoAnomalia = function testoAnomalia(a) {
  return (a.testo || '').trim() || frasiDett(a.dett).join('\n');
};
/* Inserisce un simbolo nel campo di testo attivo (React: setter nativo + evento input). */
var inserisciNelCampo = function inserisciNelCampo(el, testo) {
  if (!el || !('value' in el) || el.disabled || el.readOnly) return false;
  var start = el.selectionStart != null ? el.selectionStart : el.value.length;
  var end = el.selectionEnd != null ? el.selectionEnd : el.value.length;
  var nuovo = el.value.slice(0, start) + testo + el.value.slice(end);
  var proto = el.tagName === 'TEXTAREA' ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, nuovo);
  el.dispatchEvent(new Event('input', {
    bubbles: true
  }));
  var pos = start + testo.length;
  try {
    el.setSelectionRange(pos, pos);
  } catch (e) {/* input number */}
  return true;
};

/* Pulsanti dei simboli: scrivono nel campo dove si trova il cursore (di serie la descrizione). */
var BarraSimboli = function BarraSimboli(_ref18) {
  var disabled = _ref18.disabled,
    fallbackRef = _ref18.fallbackRef;
  return /*#__PURE__*/React.createElement("div", {
    className: "sym-bar",
    role: "group",
    "aria-label": "Simboli"
  }, /*#__PURE__*/React.createElement("span", {
    className: "sym-bar__lbl"
  }, "Simboli:"), SIMBOLI.map(function (sym) {
    return /*#__PURE__*/React.createElement("button", {
      key: sym,
      type: "button",
      className: "sym-btn",
      disabled: disabled,
      title: "Inserisci ".concat(sym),
      onMouseDown: function onMouseDown(e) {
        return e.preventDefault();
      },
      onClick: function onClick() {
        var el = document.activeElement;
        var card = fallbackRef.current && fallbackRef.current.closest('.anom-card');
        var target = el && card && card.contains(el) && ['TEXTAREA', 'INPUT'].includes(el.tagName) && el.type !== 'checkbox' ? el : fallbackRef.current;
        if (target) {
          target.focus();
          inserisciNelCampo(target, sym);
        }
      }
    }, sym);
  }));
};

/* «Incolla dal report ZEISS»: screenshot di righe del protocollo -> misure proposte da confermare.
   L'immagine va solo alla lettura (OCR sul server) e non diventa un allegato. */
var LetturaReport = function LetturaReport(_ref19) {
  var opId = _ref19.opId,
    disabled = _ref19.disabled,
    onAggiungi = _ref19.onAggiungi;
  var _useState15 = useState(''),
    _useState16 = _slicedToArray(_useState15, 2),
    stato = _useState16[0],
    setStato = _useState16[1]; // '' | 'lettura' | errore
  var _useState17 = useState(null),
    _useState18 = _slicedToArray(_useState17, 2),
    proposte = _useState18[0],
    setProposte = _useState18[1];
  var _useState19 = useState([]),
    _useState20 = _slicedToArray(_useState19, 2),
    testoLetto = _useState20[0],
    setTestoLetto = _useState20[1];
  var _useState21 = useState({}),
    _useState22 = _slicedToArray(_useState21, 2),
    scelte = _useState22[0],
    setScelte = _useState22[1];
  var _useState23 = useState(false),
    _useState24 = _slicedToArray(_useState23, 2),
    over = _useState24[0],
    setOver = _useState24[1];
  var fileRef = useRef(null);
  var leggi = /*#__PURE__*/function () {
    var _ref20 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee7(file) {
      var form, r, j, righe, _t4;
      return _regenerator().w(function (_context7) {
        while (1) switch (_context7.p = _context7.n) {
          case 0:
            if (!(!file || disabled)) {
              _context7.n = 1;
              break;
            }
            return _context7.a(2);
          case 1:
            if (/^image\//.test(file.type || '')) {
              _context7.n = 2;
              break;
            }
            setStato('Serve un\'immagine: cattura le righe del report e incollale qui.');
            return _context7.a(2);
          case 2:
            setStato('lettura');
            setProposte(null);
            _context7.p = 3;
            form = new FormData();
            form.append('op_id', opId || '');
            form.append('immagine', file, file.name || 'report.png');
            _context7.n = 4;
            return fetch(API.report_cmm, {
              method: 'POST',
              headers: {
                'X-CSRFToken': getCsrf()
              },
              body: form,
              credentials: 'same-origin'
            });
          case 4:
            r = _context7.v;
            _context7.n = 5;
            return parseJsonStrict(r, 'Lettura del report');
          case 5:
            j = _context7.v;
            if (!(!r.ok || !j.success)) {
              _context7.n = 6;
              break;
            }
            throw new Error(j.error || "HTTP ".concat(r.status));
          case 6:
            righe = j.righe || [];
            setTestoLetto(j.testo || []);
            if (righe.length) {
              _context7.n = 7;
              break;
            }
            setStato('Nessuna riga di misura riconosciuta: cattura le righe con valori (Actual, Nominal, tolleranze) e riprova, magari ingrandendo il PDF.');
            return _context7.a(2);
          case 7:
            setProposte(righe);
            setScelte(Object.fromEntries(righe.map(function (x, i) {
              return [i, !!x.fuori];
            })));
            setStato('');
            _context7.n = 9;
            break;
          case 8:
            _context7.p = 8;
            _t4 = _context7.v;
            setStato(_t4.message);
          case 9:
            return _context7.a(2);
        }
      }, _callee7, null, [[3, 8]]);
    }));
    return function leggi(_x1) {
      return _ref20.apply(this, arguments);
    };
  }();
  var onPaste = function onPaste(e) {
    var items = Array.from(e.clipboardData && e.clipboardData.items || []);
    var file = items.filter(function (it) {
      return it.kind === 'file';
    }).map(function (it) {
      return it.getAsFile();
    }).find(Boolean);
    if (!file) return;
    e.preventDefault();
    e.stopPropagation();
    leggi(file);
  };
  var nScelte = proposte ? proposte.filter(function (_, i) {
    return scelte[i];
  }).length : 0;
  return /*#__PURE__*/React.createElement("div", {
    className: "dett"
  }, /*#__PURE__*/React.createElement("div", {
    className: "cmm-box".concat(over ? ' is-over' : ''),
    tabIndex: disabled ? -1 : 0,
    onPaste: onPaste,
    onDragOver: function onDragOver(e) {
      e.preventDefault();
      setOver(true);
    },
    onDragLeave: function onDragLeave() {
      return setOver(false);
    },
    onDrop: function onDrop(e) {
      e.preventDefault();
      e.stopPropagation();
      setOver(false);
      leggi((e.dataTransfer.files || [])[0]);
    },
    onClick: function onClick(e) {
      return e.currentTarget.focus();
    },
    "aria-label": "Incolla qui lo screenshot del report ZEISS"
  }, /*#__PURE__*/React.createElement("input", {
    ref: fileRef,
    type: "file",
    accept: "image/*",
    hidden: true,
    onChange: function onChange(e) {
      var f = (e.target.files || [])[0];
      e.target.value = '';
      leggi(f);
    }
  }), /*#__PURE__*/React.createElement("div", {
    className: "cmm-box__hint"
  }, "\uD83D\uDCCB ", /*#__PURE__*/React.createElement("strong", null, "Dal report ZEISS:"), " cattura le righe del protocollo (Win+Maiusc+S), clicca qui e premi ", /*#__PURE__*/React.createElement("kbd", null, "Ctrl"), "+", /*#__PURE__*/React.createElement("kbd", null, "V"), ' ', "oppure ", /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "link-btn",
    disabled: disabled,
    onClick: function onClick(e) {
      e.stopPropagation();
      fileRef.current && fileRef.current.click();
    }
  }, "scegli l\u2019immagine"), ".", /*#__PURE__*/React.createElement("span", null, "L\u2019immagine non viene allegata: serve solo a proporre le misure.")), stato === 'lettura' && /*#__PURE__*/React.createElement("div", {
    className: "field-hint"
  }, "Lettura del report in corso\u2026"), stato && stato !== 'lettura' && /*#__PURE__*/React.createElement("div", {
    className: "error-msg"
  }, stato)), proposte && /*#__PURE__*/React.createElement("div", {
    className: "dett-panel"
  }, /*#__PURE__*/React.createElement("div", {
    className: "dett-panel__head"
  }, "Righe lette dal report ", /*#__PURE__*/React.createElement("small", null, "\u2014 spunta quelle da aggiungere (gi\xE0 spuntate le fuori tolleranza)")), /*#__PURE__*/React.createElement("div", {
    className: "cmm-prop"
  }, proposte.map(function (p, i) {
    var e = esitoMisura(p);
    return /*#__PURE__*/React.createElement("label", {
      key: i
    }, /*#__PURE__*/React.createElement("input", {
      type: "checkbox",
      checked: !!scelte[i],
      onChange: function onChange(ev) {
        return setScelte(function (prev) {
          return _objectSpread(_objectSpread({}, prev), {}, _defineProperty({}, i, ev.target.checked));
        });
      }
    }), e.fuori === true ? /*#__PURE__*/React.createElement("span", {
      className: "mis-esito is-ko"
    }, "Fuori ", e.scarto > 0 ? '+' : '−', fmtNum(Math.abs(e.scarto))) : e.fuori === false ? /*#__PURE__*/React.createElement("span", {
      className: "mis-esito is-ok"
    }, "Dentro") : null, /*#__PURE__*/React.createElement("span", {
      className: "mis-frase"
    }, fraseMisura(p)), p.da_verificare && /*#__PURE__*/React.createElement("span", {
      className: "pill-verifica",
      title: "Lo scostamento letto non tornava con misurato \u2212 nominale: controlla i valori"
    }, "da verificare"));
  })), /*#__PURE__*/React.createElement("details", {
    className: "field-hint"
  }, /*#__PURE__*/React.createElement("summary", null, "Lette ", proposte.length, " righe. Ne manca qualcuna? Testo letto dall\u2019immagine"), /*#__PURE__*/React.createElement("pre", {
    style: {
      whiteSpace: 'pre-wrap',
      margin: '6px 0 0',
      fontSize: 11
    }
  }, testoLetto.join('\n')), /*#__PURE__*/React.createElement("div", null, "Se mancano righe o i valori sono sbagliati: ingrandisci il PDF (almeno 125%) e cattura di nuovo, anche a pezzi.")), /*#__PURE__*/React.createElement("div", {
    className: "dett-actions"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "btn-outline",
    disabled: !nScelte,
    onClick: function onClick() {
      onAggiungi(proposte.filter(function (_, i) {
        return scelte[i];
      }));
      setProposte(null);
    }
  }, "Aggiungi ", nScelte, " misur", nScelte === 1 ? 'a' : 'e'), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "link-btn",
    onClick: function onClick() {
      return setProposte(null);
    }
  }, "Annulla"), /*#__PURE__*/React.createElement("span", {
    className: "field-hint"
  }, "I valori restano modificabili nelle righe qui sopra: controllali sul report."))));
};

/* «Report CMM (PDF)»: pannello laterale con tutte le righe dei report completi caricati.
   Il PDF si legge sul server dal testo (niente OCR) e non diventa un allegato; ogni riga
   spuntata diventa un'anomalia sul S/N scritto nel report. */
var soloCifre = function soloCifre(v) {
  return String(v || '').replace(/\D/g, '');
};
// P/N confrontati senza spazi, trattini e maiuscole: «ec6510d503 043» = «EC6510D503-043».
var soloCodice = function soloCodice(v) {
  return String(v || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
};
var ReportPdfPannello = function ReportPdfPannello(_ref21) {
  var opId = _ref21.opId,
    opPn = _ref21.opPn,
    onInserisci = _ref21.onInserisci,
    onChiudi = _ref21.onChiudi;
  var _useState25 = useState([]),
    _useState26 = _slicedToArray(_useState25, 2),
    report = _useState26[0],
    setReport = _useState26[1]; // [{id, file, intestazione, righe, pagine, metodo}]
  var _useState27 = useState({}),
    _useState28 = _slicedToArray(_useState27, 2),
    scelte = _useState28[0],
    setScelte = _useState28[1]; // "idReport:indice" -> bool
  var _useState29 = useState(''),
    _useState30 = _slicedToArray(_useState29, 2),
    stato = _useState30[0],
    setStato = _useState30[1];
  var _useState31 = useState(true),
    _useState32 = _slicedToArray(_useState31, 2),
    soloFuori = _useState32[0],
    setSoloFuori = _useState32[1];
  var _useState33 = useState(''),
    _useState34 = _slicedToArray(_useState33, 2),
    cerca = _useState34[0],
    setCerca = _useState34[1]; // quota o descrizione, anche più parole; cerca fra tutte le righe
  var _useState35 = useState(false),
    _useState36 = _slicedToArray(_useState35, 2),
    over = _useState36[0],
    setOver = _useState36[1];
  var fileRef = useRef(null);
  useEffect(function () {
    var onKey = function onKey(e) {
      if (e.key === 'Escape') onChiudi();
    };
    document.addEventListener('keydown', onKey);
    return function () {
      return document.removeEventListener('keydown', onKey);
    };
  }, []);
  var leggiUno = /*#__PURE__*/function () {
    var _ref22 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee8(form, nome) {
      var r, j, id, volute;
      return _regenerator().w(function (_context8) {
        while (1) switch (_context8.n) {
          case 0:
            form.append('op_id', opId || '');
            _context8.n = 1;
            return fetch(API.report_cmm, {
              method: 'POST',
              headers: {
                'X-CSRFToken': getCsrf()
              },
              body: form,
              credentials: 'same-origin'
            });
          case 1:
            r = _context8.v;
            _context8.n = 2;
            return parseJsonStrict(r, 'Lettura del report');
          case 2:
            j = _context8.v;
            if (!(!r.ok || !j.success)) {
              _context8.n = 3;
              break;
            }
            throw new Error(j.error || "HTTP ".concat(r.status));
          case 3:
            if ((j.righe || []).length) {
              _context8.n = 4;
              break;
            }
            throw new Error('nessuna riga di misura trovata: è il report CMM esportato in PDF?');
          case 4:
            id = uid();
            setReport(function (prev) {
              return [].concat(_toConsumableArray(prev.filter(function (x) {
                return x.file !== (j.file || nome);
              })), [{
                id: id,
                file: j.file || nome,
                intestazione: j.intestazione || {},
                righe: j.righe,
                pagine: j.pagine,
                metodo: j.metodo
              }]);
            });
            // Righe già scelte in Controllo dimensionale: valgono quelle; altrimenti si propongono le fuori tolleranza.
            volute = QUOTE_DA_URL && j.report_cmm ? QUOTE_DA_URL.per[String(j.report_cmm)] : null;
            setScelte(function (prev) {
              return _objectSpread(_objectSpread({}, prev), Object.fromEntries(j.righe.map(function (x) {
                return ["".concat(id, ":").concat(x.indice), volute ? volute.has(x.indice) : !!x.fuori];
              })));
            });
          case 5:
            return _context8.a(2);
        }
      }, _callee8);
    }));
    return function leggiUno(_x10, _x11) {
      return _ref22.apply(this, arguments);
    };
  }();
  var leggi = /*#__PURE__*/function () {
    var _ref23 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee9(lista) {
      var files, errori, _iterator, _step, file, form, _t5, _t6;
      return _regenerator().w(function (_context9) {
        while (1) switch (_context9.p = _context9.n) {
          case 0:
            files = Array.from(lista || []).filter(function (f) {
              return /\.pdf$/i.test(f.name || '') || f.type === 'application/pdf';
            });
            if (files.length) {
              _context9.n = 1;
              break;
            }
            setStato('Scegli uno o più report in PDF.');
            return _context9.a(2);
          case 1:
            errori = [];
            _iterator = _createForOfIteratorHelper(files);
            _context9.p = 2;
            _iterator.s();
          case 3:
            if ((_step = _iterator.n()).done) {
              _context9.n = 8;
              break;
            }
            file = _step.value;
            setStato("Lettura di ".concat(file.name, "\u2026"));
            _context9.p = 4;
            form = new FormData();
            form.append('pdf', file, file.name || 'report.pdf');
            _context9.n = 5;
            return leggiUno(form, file.name);
          case 5:
            _context9.n = 7;
            break;
          case 6:
            _context9.p = 6;
            _t5 = _context9.v;
            errori.push("".concat(file.name, ": ").concat(_t5.message));
          case 7:
            _context9.n = 3;
            break;
          case 8:
            _context9.n = 10;
            break;
          case 9:
            _context9.p = 9;
            _t6 = _context9.v;
            _iterator.e(_t6);
          case 10:
            _context9.p = 10;
            _iterator.f();
            return _context9.f(10);
          case 11:
            setStato(errori.join(' · '));
          case 12:
            return _context9.a(2);
        }
      }, _callee9, null, [[4, 6], [2, 9, 10, 11]]);
    }));
    return function leggi(_x12) {
      return _ref23.apply(this, arguments);
    };
  }();
  // Report dell'OP già letti dalla cartella Collaudo (Ordini di produzione): si scelgono senza caricare il file.
  var _useState37 = useState([]),
    _useState38 = _slicedToArray(_useState37, 2),
    archivio = _useState38[0],
    setArchivio = _useState38[1];
  useEffect(function () {
    if (!opId) return;
    getJson("".concat(API.report_cmm_archivio, "?op_id=").concat(encodeURIComponent(opId)), 'Report della cartella').then(function (j) {
      return setArchivio(Array.isArray(j.report) ? j.report : []);
    })["catch"](function () {
      return setArchivio([]);
    });
  }, [opId]);
  var leggiArchivio = /*#__PURE__*/function () {
    var _ref24 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee0(a) {
      var form, _t7;
      return _regenerator().w(function (_context0) {
        while (1) switch (_context0.p = _context0.n) {
          case 0:
            setStato("Lettura di ".concat(a.file, "\u2026"));
            _context0.p = 1;
            form = new FormData();
            form.append('report_cmm', String(a.id));
            _context0.n = 2;
            return leggiUno(form, a.file);
          case 2:
            setStato('');
            _context0.n = 4;
            break;
          case 3:
            _context0.p = 3;
            _t7 = _context0.v;
            setStato("".concat(a.file, ": ").concat(_t7.message));
          case 4:
            return _context0.a(2);
        }
      }, _callee0, null, [[1, 3]]);
    }));
    return function leggiArchivio(_x13) {
      return _ref24.apply(this, arguments);
    };
  }();
  // Report già letto dalla share (link da Ordini di produzione).
  useEffect(function () {
    if (QUOTE_DA_URL && !QUOTE_DA_URL.usato) {
      QUOTE_DA_URL.usato = true;
      if (REPORT_DA_URL) REPORT_DA_URL.usato = true;
      setSoloFuori(false);
      _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee1() {
        var errori, _i, _Object$keys, rid, _form, _t8;
        return _regenerator().w(function (_context1) {
          while (1) switch (_context1.p = _context1.n) {
            case 0:
              errori = [];
              _i = 0, _Object$keys = Object.keys(QUOTE_DA_URL.per);
            case 1:
              if (!(_i < _Object$keys.length)) {
                _context1.n = 6;
                break;
              }
              rid = _Object$keys[_i];
              setStato('Lettura dei report dalla cartella dei report CMM…');
              _context1.p = 2;
              _form = new FormData();
              _form.append('report_cmm', rid);
              _context1.n = 3;
              return leggiUno(_form, "report ".concat(rid));
            case 3:
              _context1.n = 5;
              break;
            case 4:
              _context1.p = 4;
              _t8 = _context1.v;
              errori.push(_t8.message);
            case 5:
              _i++;
              _context1.n = 1;
              break;
            case 6:
              setStato(errori.length ? "Report dalla cartella: ".concat(errori.join(' · ')) : '');
            case 7:
              return _context1.a(2);
          }
        }, _callee1, null, [[2, 4]]);
      }))();
      return;
    }
    if (!REPORT_DA_URL || REPORT_DA_URL.usato) return;
    REPORT_DA_URL.usato = true;
    setStato('Lettura del report dalla cartella dei report CMM…');
    var form = new FormData();
    form.append('report_cmm', REPORT_DA_URL.id);
    leggiUno(form, 'report').then(function () {
      return setStato('');
    })["catch"](function (e) {
      return setStato("Report dalla cartella: ".concat(e.message));
    });
  }, []);
  var scelteRighe = report.flatMap(function (rep) {
    return rep.righe.filter(function (x) {
      return scelte["".concat(rep.id, ":").concat(x.indice)];
    }).map(function (x) {
      return {
        rep: rep,
        x: x
      };
    });
  });
  var imposta = function imposta(rep, righe, valore) {
    return setScelte(function (prev) {
      return _objectSpread(_objectSpread({}, prev), Object.fromEntries(righe.map(function (x) {
        return ["".concat(rep.id, ":").concat(x.indice), valore];
      })));
    });
  };
  var nFuori = report.reduce(function (n, rep) {
    return n + rep.righe.filter(function (x) {
      return x.fuori;
    }).length;
  }, 0);
  var nTutte = report.reduce(function (n, rep) {
    return n + rep.righe.length;
  }, 0);
  var parole = cerca.toLowerCase().split(/\s+/).filter(Boolean);
  var trovata = function trovata(x) {
    var t = "".concat(x.caratteristica || '', " ").concat(x.sezione || '').toLowerCase();
    return parole.every(function (p) {
      return t.includes(p);
    });
  };
  var opNum = soloCifre(opId);
  var pnOp = soloCodice(opPn);
  return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("div", {
    className: "cmm-velo",
    onClick: onChiudi
  }), /*#__PURE__*/React.createElement("aside", {
    className: "cmm-side",
    role: "dialog",
    "aria-modal": "true",
    "aria-label": "Righe dal report CMM"
  }, /*#__PURE__*/React.createElement("div", {
    className: "cmm-side__head"
  }, /*#__PURE__*/React.createElement("strong", null, "\uD83D\uDCC4 Report CMM"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "cmm-side__x",
    onClick: onChiudi,
    "aria-label": "Chiudi"
  }, "\xD7")), /*#__PURE__*/React.createElement("div", {
    className: "cmm-side__body"
  }, /*#__PURE__*/React.createElement("div", {
    className: "cmm-box".concat(over ? ' is-over' : ''),
    onDragOver: function onDragOver(e) {
      e.preventDefault();
      setOver(true);
    },
    onDragLeave: function onDragLeave() {
      return setOver(false);
    },
    onDrop: function onDrop(e) {
      e.preventDefault();
      e.stopPropagation();
      setOver(false);
      leggi(e.dataTransfer.files);
    }
  }, /*#__PURE__*/React.createElement("input", {
    ref: fileRef,
    type: "file",
    accept: "application/pdf,.pdf",
    multiple: true,
    hidden: true,
    onChange: function onChange(e) {
      var f = e.target.files;
      leggi(Array.from(f || []));
      e.target.value = '';
    }
  }), /*#__PURE__*/React.createElement("div", {
    className: "cmm-box__hint"
  }, "Trascina qui i report PDF completi (uno per S/N) oppure ", /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "link-btn",
    onClick: function onClick() {
      return fileRef.current && fileRef.current.click();
    }
  }, "scegli i file"), ".", /*#__PURE__*/React.createElement("span", null, "Il PDF non viene allegato: serve solo a leggere le righe.")), stato && /*#__PURE__*/React.createElement("div", {
    className: stato.startsWith('Lettura') ? 'field-hint' : 'error-msg'
  }, stato)), archivio.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "cmm-archivio"
  }, /*#__PURE__*/React.createElement("div", {
    className: "field-hint"
  }, "Report di questo OP nella cartella Collaudo:"), /*#__PURE__*/React.createElement("div", {
    className: "cmm-archivio__lista"
  }, archivio.map(function (a) {
    var letto = report.some(function (x) {
      return x.file === a.file;
    });
    return /*#__PURE__*/React.createElement("button", {
      type: "button",
      key: a.id,
      className: "cmm-archivio__voce".concat(letto ? ' is-letto' : ''),
      disabled: letto,
      onClick: function onClick() {
        return leggiArchivio(a);
      },
      title: a.programma || a.file
    }, /*#__PURE__*/React.createElement("strong", null, a.seriale), " ", a.data, a.fuori ? /*#__PURE__*/React.createElement("em", null, " \xB7 ", a.fuori, " fuori") : ' · ok');
  }))), nTutte > 0 && /*#__PURE__*/React.createElement("input", {
    type: "search",
    className: "cmm-side__cerca",
    value: cerca,
    placeholder: "Cerca quota o descrizione",
    "aria-label": "Cerca quota o descrizione",
    onChange: function onChange(e) {
      return setCerca(e.target.value);
    }
  }), nTutte > 0 && !parole.length && /*#__PURE__*/React.createElement("div", {
    className: "cmm-side__filtro",
    role: "group",
    "aria-label": "Righe da mostrare"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: soloFuori ? 'is-on' : '',
    onClick: function onClick() {
      return setSoloFuori(true);
    }
  }, "Solo fuori tolleranza (", nFuori, ")"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: !soloFuori ? 'is-on' : '',
    onClick: function onClick() {
      return setSoloFuori(false);
    }
  }, "Tutte le righe (", nTutte, ")")), report.map(function (rep) {
    var t = rep.intestazione;
    var righe = rep.righe.filter(function (x) {
      return parole.length ? trovata(x) : !soloFuori || x.fuori || scelte["".concat(rep.id, ":").concat(x.indice)];
    });
    var altroOp = opNum && t.odl && soloCifre(t.odl) !== opNum;
    var altroPn = pnOp && t.part_number && soloCodice(t.part_number) !== pnOp;
    var sezione = null;
    return /*#__PURE__*/React.createElement("div", {
      className: "cmm-rep",
      key: rep.id
    }, /*#__PURE__*/React.createElement("div", {
      className: "cmm-rep__head"
    }, /*#__PURE__*/React.createElement("span", null, /*#__PURE__*/React.createElement("strong", null, "S/N ", t.seriale || '—'), " \xB7 ", [t.programma, t.data, t.ispettore].filter(Boolean).join(' · ') || rep.file), /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "link-btn",
      onClick: function onClick() {
        setReport(function (prev) {
          return prev.filter(function (x) {
            return x.id !== rep.id;
          });
        });
      }
    }, "Togli")), !t.seriale && /*#__PURE__*/React.createElement("div", {
      className: "sn-warn"
    }, "\u26A0 S/N non trovato nel report: le anomalie andranno su tutti i seriali del blocco."), altroOp && /*#__PURE__*/React.createElement("div", {
      className: "sn-warn"
    }, "\u26A0 Il report \xE8 dell\u2019ordine ", t.odl, ", non di ", opId, ": controlla di aver scelto il file giusto."), altroPn && /*#__PURE__*/React.createElement("div", {
      className: "sn-warn"
    }, "\u26A0 Il report \xE8 del P/N ", t.part_number, ", non di ", opPn, ": controlla di aver scelto il file giusto."), rep.metodo === 'ocr' && /*#__PURE__*/React.createElement("div", {
      className: "sn-warn"
    }, "\u26A0 PDF scansionato: righe lette dall\u2019immagine, controlla i valori."), !righe.length && /*#__PURE__*/React.createElement("div", {
      className: "field-hint"
    }, parole.length ? 'Nessuna quota trovata' : 'Nessuna riga fuori tolleranza', " su ", rep.righe.length, " lette."), righe.length > 0 && /*#__PURE__*/React.createElement("table", {
      className: "cmm-tab"
    }, /*#__PURE__*/React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, /*#__PURE__*/React.createElement("input", {
      type: "checkbox",
      "aria-label": "Tutte le righe mostrate",
      checked: righe.every(function (x) {
        return scelte["".concat(rep.id, ":").concat(x.indice)];
      }),
      onChange: function onChange(e) {
        return imposta(rep, righe, e.target.checked);
      }
    })), /*#__PURE__*/React.createElement("th", null, "Car."), /*#__PURE__*/React.createElement("th", null, "Tipo"), /*#__PURE__*/React.createElement("th", null, "Rilevato"), /*#__PURE__*/React.createElement("th", null, "Nominale"), /*#__PURE__*/React.createElement("th", null, "Toll."), /*#__PURE__*/React.createElement("th", null, "Esito"))), /*#__PURE__*/React.createElement("tbody", null, righe.map(function (x) {
      var k = "".concat(rep.id, ":").concat(x.indice);
      var testa = x.sezione !== sezione ? (sezione = x.sezione, x.sezione) : null;
      var inf = x.tol_inf_limite != null ? x.tol_inf_limite : x.tol_inf <= 0 ? x.tol_inf : -x.tol_inf;
      var di = x.fuori_di != null && x.fuori_di !== 0 ? x.fuori_di : x.eccedenza != null && x.eccedenza !== 0 ? x.eccedenza : x.scostamento;
      return /*#__PURE__*/React.createElement(React.Fragment, {
        key: k
      }, testa && /*#__PURE__*/React.createElement("tr", {
        className: "cmm-tab__sez"
      }, /*#__PURE__*/React.createElement("td", {
        colSpan: 7
      }, testa)), /*#__PURE__*/React.createElement("tr", {
        className: "".concat(x.fuori ? 'is-ko' : '').concat(scelte[k] ? ' is-sel' : ''),
        onClick: function onClick(e) {
          if (e.target.tagName !== 'INPUT') setScelte(function (prev) {
            return _objectSpread(_objectSpread({}, prev), {}, _defineProperty({}, k, !prev[k]));
          });
        }
      }, /*#__PURE__*/React.createElement("td", null, /*#__PURE__*/React.createElement("input", {
        type: "checkbox",
        checked: !!scelte[k],
        onChange: function onChange(e) {
          return setScelte(function (prev) {
            return _objectSpread(_objectSpread({}, prev), {}, _defineProperty({}, k, e.target.checked));
          });
        },
        "aria-label": "Riga ".concat(x.caratteristica)
      })), /*#__PURE__*/React.createElement("td", null, x.caratteristica || '—'), /*#__PURE__*/React.createElement("td", null, (CARATT_BY[x.car] || {}).nome || x.tipo_zeiss || '—'), /*#__PURE__*/React.createElement("td", {
        className: "num"
      }, fmtNum(x.misurato)), /*#__PURE__*/React.createElement("td", {
        className: "num"
      }, fmtNum(x.nominale)), /*#__PURE__*/React.createElement("td", {
        className: "num"
      }, x.senza_tolleranza ? 'senza toll.' : /*#__PURE__*/React.createElement(React.Fragment, null, "+", fmtNum(x.tol_sup), " / ", inf > 0 ? "+" : "", fmtNum(inf))), /*#__PURE__*/React.createElement("td", null, x.fuori ? /*#__PURE__*/React.createElement("span", {
        className: "mis-esito is-ko"
      }, "Fuori ", di > 0 ? '+' : '−', fmtNum(Math.abs(di))) : x.senza_tolleranza ? '—' : /*#__PURE__*/React.createElement("span", {
        className: "mis-esito is-ok"
      }, "Dentro"), x.da_verificare && /*#__PURE__*/React.createElement("span", {
        className: "pill-verifica",
        title: "I valori letti non tornano fra loro: controllali sul report"
      }, "da verificare"))));
    }))));
  })), /*#__PURE__*/React.createElement("div", {
    className: "cmm-side__foot"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "btn-primary",
    disabled: !scelteRighe.length,
    onClick: function onClick() {
      return onInserisci(scelteRighe.map(function (_ref26) {
        var rep = _ref26.rep,
          x = _ref26.x;
        return {
          seriale: rep.intestazione.seriale || '',
          misura: x
        };
      }));
    }
  }, "Inserisci ", scelteRighe.length, " anomali", scelteRighe.length === 1 ? 'a' : 'e'), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "link-btn",
    onClick: onChiudi
  }, "Annulla"), /*#__PURE__*/React.createElement("span", {
    className: "field-hint"
  }, "Una anomalia per riga spuntata, sul S/N del report. Poi puoi modificarle prima di salvare."))));
};

/* Pannello laterale generico (stesso aspetto di «Report CMM»): Esc o velo chiudono. */
var PannelloLaterale = function PannelloLaterale(_ref27) {
  var titolo = _ref27.titolo,
    onChiudi = _ref27.onChiudi,
    piede = _ref27.piede,
    children = _ref27.children;
  useEffect(function () {
    var onKey = function onKey(e) {
      if (e.key === 'Escape') onChiudi();
    };
    document.addEventListener('keydown', onKey);
    return function () {
      return document.removeEventListener('keydown', onKey);
    };
  }, []);
  return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("div", {
    className: "cmm-velo",
    onClick: onChiudi
  }), /*#__PURE__*/React.createElement("aside", {
    className: "cmm-side",
    role: "dialog",
    "aria-modal": "true",
    "aria-label": titolo
  }, /*#__PURE__*/React.createElement("div", {
    className: "cmm-side__head"
  }, /*#__PURE__*/React.createElement("strong", null, titolo), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "cmm-side__x",
    onClick: onChiudi,
    "aria-label": "Chiudi"
  }, "\xD7")), /*#__PURE__*/React.createElement("div", {
    className: "cmm-side__body"
  }, children), /*#__PURE__*/React.createElement("div", {
    className: "cmm-side__foot"
  }, piede)));
};

/* «Da elenco»: un file di testo o righe incollate, una riga = un'anomalia distinta. */
var righeElenco = function righeElenco(testo) {
  return String(testo || '').split(/\r?\n/).map(function (r) {
    return r.replace(/^\s*(?:[-*•]|\d+[.)])\s+/, '').trim();
  }).filter(Boolean).slice(0, 200);
};
var ElencoPannello = function ElencoPannello(_ref28) {
  var onInserisci = _ref28.onInserisci,
    onChiudi = _ref28.onChiudi;
  var _useState39 = useState(''),
    _useState40 = _slicedToArray(_useState39, 2),
    testo = _useState40[0],
    setTesto = _useState40[1];
  var _useState41 = useState({}),
    _useState42 = _slicedToArray(_useState41, 2),
    tolte = _useState42[0],
    setTolte = _useState42[1]; // indice -> true se tolta la spunta
  var _useState43 = useState(''),
    _useState44 = _slicedToArray(_useState43, 2),
    stato = _useState44[0],
    setStato = _useState44[1];
  var _useState45 = useState(false),
    _useState46 = _slicedToArray(_useState45, 2),
    over = _useState46[0],
    setOver = _useState46[1];
  var fileRef = useRef(null);
  var righe = righeElenco(testo);
  var scelte = righe.filter(function (_, i) {
    return !tolte[i];
  });
  var leggiFile = /*#__PURE__*/function () {
    var _ref29 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee10(file) {
      var t, _t9;
      return _regenerator().w(function (_context10) {
        while (1) switch (_context10.p = _context10.n) {
          case 0:
            if (file) {
              _context10.n = 1;
              break;
            }
            return _context10.a(2);
          case 1:
            if (!(file.size > 1024 * 1024)) {
              _context10.n = 2;
              break;
            }
            setStato('Il file è troppo grande: serve un elenco di testo.');
            return _context10.a(2);
          case 2:
            _context10.p = 2;
            _context10.n = 3;
            return file.text();
          case 3:
            t = _context10.v;
            if (!/[\u0000-\u0008]/.test(t.slice(0, 2000))) {
              _context10.n = 4;
              break;
            }
            setStato('Il file non è di testo: salvalo come .txt (una anomalia per riga).');
            return _context10.a(2);
          case 4:
            setTesto(function (prev) {
              return [prev.trim(), t.trim()].filter(Boolean).join('\n');
            });
            setTolte({});
            setStato('');
            _context10.n = 6;
            break;
          case 5:
            _context10.p = 5;
            _t9 = _context10.v;
            setStato(_t9.message);
          case 6:
            return _context10.a(2);
        }
      }, _callee10, null, [[2, 5]]);
    }));
    return function leggiFile(_x14) {
      return _ref29.apply(this, arguments);
    };
  }();
  return /*#__PURE__*/React.createElement(PannelloLaterale, {
    titolo: "\uD83D\uDCDD Anomalie da elenco",
    onChiudi: onChiudi,
    piede: /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "btn-primary",
      disabled: !scelte.length,
      onClick: function onClick() {
        return onInserisci(scelte);
      }
    }, "Inserisci ", scelte.length, " anomali", scelte.length === 1 ? 'a' : 'e'), /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "link-btn",
      onClick: onChiudi
    }, "Annulla"), /*#__PURE__*/React.createElement("span", {
      className: "field-hint"
    }, "Ogni riga diventa un\u2019anomalia su tutti i seriali del blocco: poi puoi sceglierne i S/N."))
  }, /*#__PURE__*/React.createElement("div", {
    className: "cmm-box".concat(over ? ' is-over' : ''),
    onDragOver: function onDragOver(e) {
      e.preventDefault();
      setOver(true);
    },
    onDragLeave: function onDragLeave() {
      return setOver(false);
    },
    onDrop: function onDrop(e) {
      e.preventDefault();
      e.stopPropagation();
      setOver(false);
      leggiFile((e.dataTransfer.files || [])[0]);
    }
  }, /*#__PURE__*/React.createElement("input", {
    ref: fileRef,
    type: "file",
    accept: ".txt,.csv,text/plain",
    hidden: true,
    onChange: function onChange(e) {
      var f = (e.target.files || [])[0];
      e.target.value = '';
      leggiFile(f);
    }
  }), /*#__PURE__*/React.createElement("div", {
    className: "cmm-box__hint"
  }, "Trascina qui un file di testo (.txt) oppure ", /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "link-btn",
    onClick: function onClick() {
      return fileRef.current && fileRef.current.click();
    }
  }, "scegli il file"), ", o scrivi/incolla qui sotto.", /*#__PURE__*/React.createElement("span", null, "Una riga = una anomalia; le righe vuote si saltano.")), stato && /*#__PURE__*/React.createElement("div", {
    className: "error-msg"
  }, stato)), /*#__PURE__*/React.createElement("textarea", {
    className: "textarea-input",
    rows: 6,
    value: testo,
    placeholder: 'Bava sullo spigolo del piano B\nGraffio sul diametro F\n…',
    onChange: function onChange(e) {
      setTesto(e.target.value);
      setTolte({});
    }
  }), righe.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "cmm-prop"
  }, righe.map(function (r, i) {
    return /*#__PURE__*/React.createElement("label", {
      key: i
    }, /*#__PURE__*/React.createElement("input", {
      type: "checkbox",
      checked: !tolte[i],
      onChange: function onChange(e) {
        return setTolte(function (prev) {
          return _objectSpread(_objectSpread({}, prev), {}, _defineProperty({}, i, !e.target.checked));
        });
      }
    }), /*#__PURE__*/React.createElement("span", null, r));
  })));
};

/* «Copia difetti da un S/N»: le anomalie di un S/N (del blocco in scrittura o di un blocco
   già salvato del controllo) valgono anche per altri S/N. Nel blocco in scrittura si
   aggiungono i S/N all'anomalia; da un blocco salvato si creano anomalie nuove uguali. */
var CopiaDifettiPannello = function CopiaDifettiPannello(_ref30) {
  var fonti = _ref30.fonti,
    tokensBlocco = _ref30.tokensBlocco,
    onCopia = _ref30.onCopia,
    onChiudi = _ref30.onChiudi;
  var _useState47 = useState(fonti.length ? fonti[0].sn : ''),
    _useState48 = _slicedToArray(_useState47, 2),
    da = _useState48[0],
    setDa = _useState48[1];
  var fonte = fonti.find(function (f) {
    return f.sn === da;
  }) || null;
  var _useState49 = useState({}),
    _useState50 = _slicedToArray(_useState49, 2),
    tolte = _useState50[0],
    setTolte = _useState50[1];
  var _useState51 = useState(function () {
      return tokensBlocco.filter(function (t) {
        return !fonti.length || t.toLowerCase() !== fonti[0].sn.toLowerCase();
      }).join(', ');
    }),
    _useState52 = _slicedToArray(_useState51, 2),
    verso = _useState52[0],
    setVerso = _useState52[1];
  var destinazioni = tokensOf(splitSerialText(verso)).filter(function (t) {
    return !da || t.toLowerCase() !== da.toLowerCase();
  });
  var scelte = fonte ? fonte.anomalie.filter(function (_, i) {
    return !tolte[i];
  }) : [];
  var cambiaDa = function cambiaDa(sn) {
    setDa(sn);
    setTolte({});
    setVerso(tokensBlocco.filter(function (t) {
      return t.toLowerCase() !== sn.toLowerCase();
    }).join(', '));
  };
  return /*#__PURE__*/React.createElement(PannelloLaterale, {
    titolo: "\uD83D\uDCCB Copia difetti da un S/N",
    onChiudi: onChiudi,
    piede: /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "btn-primary",
      disabled: !scelte.length || !destinazioni.length,
      onClick: function onClick() {
        return onCopia(scelte, destinazioni);
      }
    }, "Copia ", scelte.length, " anomali", scelte.length === 1 ? 'a' : 'e', " su ", destinazioni.length, " S/N"), /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "link-btn",
      onClick: onChiudi
    }, "Annulla"))
  }, !fonti.length && /*#__PURE__*/React.createElement("div", {
    className: "field-hint"
  }, "Nessun S/N ha ancora anomalie: scrivine almeno una, poi copiala sugli altri S/N."), fonti.length > 0 && /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("label", {
    className: "dett-f"
  }, /*#__PURE__*/React.createElement("span", null, "Da quale S/N"), /*#__PURE__*/React.createElement("select", {
    className: "text-input",
    value: da,
    onChange: function onChange(e) {
      return cambiaDa(e.target.value);
    }
  }, fonti.map(function (f) {
    return /*#__PURE__*/React.createElement("option", {
      key: f.sn,
      value: f.sn
    }, f.sn, " \u2014 ", f.anomalie.length, " anomali", f.anomalie.length === 1 ? 'a' : 'e', f.blocco ? " (blocco ".concat(f.blocco, ")") : ' (questo blocco)');
  }))), fonte && /*#__PURE__*/React.createElement("div", {
    className: "cmm-prop"
  }, fonte.anomalie.map(function (a, i) {
    return /*#__PURE__*/React.createElement("label", {
      key: i
    }, /*#__PURE__*/React.createElement("input", {
      type: "checkbox",
      checked: !tolte[i],
      onChange: function onChange(e) {
        return setTolte(function (prev) {
          return _objectSpread(_objectSpread({}, prev), {}, _defineProperty({}, i, !e.target.checked));
        });
      }
    }), /*#__PURE__*/React.createElement("span", null, a.titolo || /*#__PURE__*/React.createElement("em", null, "Anomalia senza descrizione")));
  })), /*#__PURE__*/React.createElement("label", {
    className: "dett-f"
  }, /*#__PURE__*/React.createElement("span", null, "Su quali S/N"), /*#__PURE__*/React.createElement("input", {
    className: "text-input",
    value: verso,
    onChange: function onChange(e) {
      return setVerso(e.target.value);
    },
    placeholder: "Es. LCN00049, LCN00050-LCN00052"
  })), /*#__PURE__*/React.createElement("div", {
    className: "field-hint"
  }, destinazioni.length ? /*#__PURE__*/React.createElement(React.Fragment, null, "Su ", /*#__PURE__*/React.createElement("strong", null, destinazioni.length), " S/N: ", comprimiTokens(destinazioni).slice(0, 8).join(', '), comprimiTokens(destinazioni).length > 8 ? '…' : '', ". ") : 'Scrivi i S/N di destinazione (anche range). ', "I S/N che non sono nel blocco vengono aggiunti.")));
};

/* «Che cosa hai trovato?»: una scelta facoltativa apre solo i campi di quel caso. */
var DettaglioAnomalia = function DettaglioAnomalia(_ref31) {
  var dett = _ref31.dett,
    testo = _ref31.testo,
    disabled = _ref31.disabled,
    onChange = _ref31.onChange,
    onCopiaNelTesto = _ref31.onCopiaNelTesto,
    opId = _ref31.opId,
    fase = _ref31.fase;
  var d = dett || emptyDett();
  var upd = function upd(patch) {
    return onChange(_objectSpread(_objectSpread({}, d), patch));
  };
  var scegli = function scegli(tipo) {
    if (d.tipo === tipo) {
      upd({
        tipo: ''
      });
      return;
    }
    var patch = {
      tipo: tipo
    };
    if (tipo === 'misura' && !(d.misure || []).length) patch.misure = [emptyMisura()];
    upd(patch);
  };
  var updMisura = function updMisura(k, patch) {
    return upd({
      misure: d.misure.map(function (m) {
        return m.key === k ? _objectSpread(_objectSpread({}, m), patch) : m;
      })
    });
  };
  var dif = d.difetto || {};
  var doc = d.documenti || {
    docs: []
  };
  var rif = d.rif || {};
  var frasi = frasiDett(d);
  var ctx = {
    fase: fase,
    tipo: codiceTipoAnomalia(d, testo)
  };
  // Il tipo di difetto delle regole cambia mentre si scrive (è proposto dal testo e dalle misure):
  // un caso già scelto, con i suoi campi, resta visibile anche se la regola ora lo nasconderebbe.
  var visibili = casiVisibili(ctx);
  var DETT_TIPI = d.tipo && !visibili.some(function (_ref32) {
    var _ref33 = _slicedToArray(_ref32, 1),
      k = _ref33[0];
    return k === d.tipo;
  }) ? TUTTI_I_CASI.filter(function (_ref34) {
    var _ref35 = _slicedToArray(_ref34, 1),
      k = _ref35[0];
    return k === d.tipo || visibili.some(function (_ref36) {
      var _ref37 = _slicedToArray(_ref36, 1),
        v = _ref37[0];
      return v === k;
    });
  }) : visibili;
  var casoAcceso = function casoAcceso(tipo) {
    return DETT_TIPI.some(function (_ref38) {
      var _ref39 = _slicedToArray(_ref38, 1),
        k = _ref39[0];
      return k === tipo;
    });
  };
  var vede = function vede(chiave) {
    return campoVisibile(chiave, ctx);
  };
  var suggerito = codiceSuggerito(d, testo);
  var tipoSugg = TIPI_DIFETTO.find(function (t) {
    return t.codice === suggerito;
  });
  var tipoSel = d.tipoDifettoId ? TIPI_DIFETTO.find(function (t) {
    return t.id === d.tipoDifettoId;
  }) : null;
  var f = function f(label, value, onCh) {
    var extra = arguments.length > 3 && arguments[3] !== undefined ? arguments[3] : {};
    return /*#__PURE__*/React.createElement("label", {
      className: "dett-f"
    }, /*#__PURE__*/React.createElement("span", null, label), /*#__PURE__*/React.createElement("input", _extends({
      className: "text-input",
      value: value || '',
      disabled: disabled,
      spellCheck: true,
      lang: "it",
      onChange: function onChange(e) {
        return onCh(e.target.value);
      }
    }, extra)));
  };
  return /*#__PURE__*/React.createElement("div", {
    className: "dett"
  }, DETT_TIPI.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "dett-ask"
  }, /*#__PURE__*/React.createElement("strong", null, "Che cosa hai trovato?"), /*#__PURE__*/React.createElement("span", null, "(facoltativo: apre i campi giusti)"), /*#__PURE__*/React.createElement("div", {
    className: "sup-chips"
  }, DETT_TIPI.map(function (_ref40) {
    var _ref41 = _slicedToArray(_ref40, 2),
      k = _ref41[0],
      l = _ref41[1];
    return /*#__PURE__*/React.createElement("button", {
      key: k,
      type: "button",
      className: "sup-chip".concat(d.tipo === k ? ' is-on' : ''),
      "aria-pressed": d.tipo === k,
      disabled: disabled,
      onClick: function onClick() {
        return scegli(k);
      }
    }, d.tipo === k ? '✓ ' : '', l);
  }))), d.tipo === 'misura' && casoAcceso('misura') && /*#__PURE__*/React.createElement("div", {
    className: "dett-panel"
  }, /*#__PURE__*/React.createElement("div", {
    className: "dett-panel__head"
  }, "\uD83D\uDCCF Misure fuori tolleranza ", /*#__PURE__*/React.createElement("small", null, "\u2014 una riga per misura")), (d.misure || []).map(function (m, mi) {
    var e = esitoMisura(m);
    return /*#__PURE__*/React.createElement(React.Fragment, {
      key: m.key
    }, mi > 0 && /*#__PURE__*/React.createElement("hr", {
      className: "mis-sep"
    }), /*#__PURE__*/React.createElement("div", {
      className: "dett-grid dett-grid--mis"
    }, /*#__PURE__*/React.createElement("label", {
      className: "dett-f"
    }, /*#__PURE__*/React.createElement("span", null, "Caratteristica"), /*#__PURE__*/React.createElement("select", {
      className: "text-input",
      value: m.car,
      disabled: disabled,
      onChange: function onChange(ev) {
        return updMisura(m.key, {
          car: ev.target.value,
          modo: (CARATT_BY[ev.target.value] || {}).famiglia === 'geometria' || ev.target.value === 'rugosita' ? 'max' : m.modo === 'max' ? 'minmax' : m.modo
        });
      }
    }, CARATT.map(function (c) {
      return /*#__PURE__*/React.createElement("option", {
        key: c.codice,
        value: c.codice
      }, c.simbolo ? "".concat(c.simbolo, " ") : '', c.nome);
    })), m.car === 'altro' && /*#__PURE__*/React.createElement("input", {
      className: "text-input",
      value: m.nome || '',
      disabled: disabled,
      placeholder: "Che misura?",
      "aria-label": "Che misura",
      onChange: function onChange(ev) {
        return updMisura(m.key, {
          nome: ev.target.value
        });
      }
    })), /*#__PURE__*/React.createElement("label", {
      className: "dett-f"
    }, /*#__PURE__*/React.createElement("span", null, "Tolleranza", /*#__PURE__*/React.createElement("span", {
      className: "seg-mini"
    }, [['minmax', 'min/max'], ['pm', '±'], ['max', 'max']].map(function (_ref42) {
      var _ref43 = _slicedToArray(_ref42, 2),
        k = _ref43[0],
        l = _ref43[1];
      return /*#__PURE__*/React.createElement("button", {
        key: k,
        type: "button",
        className: m.modo === k ? 'is-on' : '',
        disabled: disabled,
        onClick: function onClick() {
          return updMisura(m.key, {
            modo: k
          });
        }
      }, l);
    }))), /*#__PURE__*/React.createElement("div", {
      className: "dett-tol"
    }, m.modo === 'pm' && /*#__PURE__*/React.createElement("input", {
      className: "text-input",
      inputMode: "decimal",
      disabled: disabled,
      value: m.nom || '',
      placeholder: "nominale",
      "aria-label": "Nominale",
      onChange: function onChange(ev) {
        return updMisura(m.key, {
          nom: ev.target.value
        });
      }
    }), /*#__PURE__*/React.createElement("input", {
      className: "text-input",
      inputMode: "decimal",
      disabled: disabled,
      value: m.a || '',
      placeholder: m.modo === 'minmax' ? 'min' : m.modo === 'pm' ? '±' : 'max',
      "aria-label": "Tolleranza",
      onChange: function onChange(ev) {
        return updMisura(m.key, {
          a: ev.target.value
        });
      }
    }), m.modo !== 'max' && /*#__PURE__*/React.createElement("input", {
      className: "text-input",
      inputMode: "decimal",
      disabled: disabled,
      value: m.b || '',
      placeholder: m.modo === 'minmax' ? 'max' : '+ (se diverso)',
      "aria-label": "Tolleranza superiore",
      onChange: function onChange(ev) {
        return updMisura(m.key, {
          b: ev.target.value
        });
      }
    }))), f('Rilevato', m.ril, function (v) {
      return updMisura(m.key, {
        ril: v
      });
    }, {
      inputMode: 'decimal'
    }), f('Dove (quota / zona)', m.dove, function (v) {
      return updMisura(m.key, {
        dove: v
      });
    }, {
      placeholder: 'Es. sez. H-H, lato piano M'
    }), /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "dett-x",
      title: "Togli misura",
      disabled: disabled,
      onClick: function onClick() {
        return upd({
          misure: d.misure.filter(function (x) {
            return x.key !== m.key;
          })
        });
      }
    }, "\xD7")), misuraUtile(m) && /*#__PURE__*/React.createElement("div", {
      className: "mis-out"
    }, e.fuori === true && /*#__PURE__*/React.createElement("span", {
      className: "mis-esito is-ko"
    }, "Fuori tolleranza ", e.scarto > 0 ? '+' : '−', fmtNum(Math.abs(e.scarto))), e.fuori === false && /*#__PURE__*/React.createElement("span", {
      className: "mis-esito is-ok"
    }, "Dentro la tolleranza"), /*#__PURE__*/React.createElement("span", {
      className: "mis-frase"
    }, fraseMisura(m))));
  }), /*#__PURE__*/React.createElement("div", {
    className: "dett-actions"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "link-btn",
    disabled: disabled,
    onClick: function onClick() {
      return upd({
        misure: [].concat(_toConsumableArray(d.misure || []), [emptyMisura()])
      });
    }
  }, "+ Aggiungi misura")), !disabled && campoVisibile('report_zeiss', ctx, true) && /*#__PURE__*/React.createElement(LetturaReport, {
    opId: opId,
    disabled: disabled,
    onAggiungi: function onAggiungi(righe) {
      var nuove = righe.map(function (_ref44) {
        var car = _ref44.car,
          nome = _ref44.nome,
          modo = _ref44.modo,
          nom = _ref44.nom,
          a = _ref44.a,
          b = _ref44.b,
          ril = _ref44.ril,
          dove = _ref44.dove;
        return _objectSpread(_objectSpread({}, emptyMisura()), {}, {
          car: car,
          nome: nome,
          modo: modo,
          nom: nom,
          a: a,
          b: b,
          ril: ril,
          dove: dove
        });
      });
      var tenute = (d.misure || []).filter(misuraUtile);
      upd({
        misure: [].concat(_toConsumableArray(tenute), _toConsumableArray(nuove))
      });
    }
  })), d.tipo === 'difetto' && casoAcceso('difetto') && /*#__PURE__*/React.createElement("div", {
    className: "dett-panel"
  }, /*#__PURE__*/React.createElement("div", {
    className: "dett-panel__head"
  }, "\uD83D\uDD0E Difetto sul pezzo"), /*#__PURE__*/React.createElement("div", {
    className: "dett-grid dett-grid--dif"
  }, /*#__PURE__*/React.createElement("label", {
    className: "dett-f"
  }, /*#__PURE__*/React.createElement("span", null, "Che difetto"), /*#__PURE__*/React.createElement("select", {
    className: "text-input",
    value: dif.genere || '',
    disabled: disabled,
    onChange: function onChange(ev) {
      return upd({
        difetto: _objectSpread(_objectSpread({}, dif), {}, {
          genere: ev.target.value
        })
      });
    }
  }, /*#__PURE__*/React.createElement("option", {
    value: ""
  }, "\u2014 scegli \u2014"), GENERI.map(function (g) {
    return /*#__PURE__*/React.createElement("option", {
      key: g.codice,
      value: g.codice
    }, g.nome);
  }))), f('Dove sul pezzo', dif.dove, function (v) {
    return upd({
      difetto: _objectSpread(_objectSpread({}, dif), {}, {
        dove: v
      })
    });
  }, {
    placeholder: 'Es. smusso adiacente piano B, diametro AY sez. S17'
  })), /*#__PURE__*/React.createElement("div", {
    className: "dett-grid dett-grid--dim"
  }, f('Lunghezza', dif.lung, function (v) {
    return upd({
      difetto: _objectSpread(_objectSpread({}, dif), {}, {
        lung: v
      })
    });
  }), f('Larghezza / altezza', dif.larg, function (v) {
    return upd({
      difetto: _objectSpread(_objectSpread({}, dif), {}, {
        larg: v
      })
    });
  }), f('Profondità', dif.prof, function (v) {
    return upd({
      difetto: _objectSpread(_objectSpread({}, dif), {}, {
        prof: v
      })
    });
  }), f('Estensione', dif.est, function (v) {
    return upd({
      difetto: _objectSpread(_objectSpread({}, dif), {}, {
        est: v
      })
    });
  }, {
    placeholder: 'Es. 45°'
  }))), d.tipo === 'documenti' && casoAcceso('documenti') && /*#__PURE__*/React.createElement("div", {
    className: "dett-panel"
  }, /*#__PURE__*/React.createElement("div", {
    className: "dett-panel__head"
  }, "\uD83C\uDFF7\uFE0F Marcatura / documenti che non coincidono"), /*#__PURE__*/React.createElement("div", {
    className: "dett-grid dett-grid--doc"
  }, f('Sul pezzo c’è', doc.trovato, function (v) {
    return upd({
      documenti: _objectSpread(_objectSpread({}, doc), {}, {
        trovato: v
      })
    });
  }, {
    placeholder: 'Es. marcato AW340'
  }), f('Atteso (documenti)', doc.atteso, function (v) {
    return upd({
      documenti: _objectSpread(_objectSpread({}, doc), {}, {
        atteso: v
      })
    });
  }, {
    placeholder: 'Es. AW341'
  })), /*#__PURE__*/React.createElement("div", {
    className: "dett-ask"
  }, /*#__PURE__*/React.createElement("span", null, "Documenti coinvolti:"), /*#__PURE__*/React.createElement("div", {
    className: "doc-chips"
  }, DOC_LIST.map(function (x) {
    var on = (doc.docs || []).includes(x);
    return /*#__PURE__*/React.createElement("button", {
      key: x,
      type: "button",
      className: "anom-sn__chip".concat(on ? ' is-on' : ''),
      disabled: disabled,
      onClick: function onClick() {
        return upd({
          documenti: _objectSpread(_objectSpread({}, doc), {}, {
            docs: on ? doc.docs.filter(function (y) {
              return y !== x;
            }) : [].concat(_toConsumableArray(doc.docs || []), [x])
          })
        });
      }
    }, x);
  })))), !vede('riferimento') ? null : d.rifAperto || rif.disegno || rif.sezione || rif.fase ? /*#__PURE__*/React.createElement("div", {
    className: "dett-grid dett-grid--rif"
  }, f('Disegno / revisione', rif.disegno, function (v) {
    return upd({
      rif: _objectSpread(_objectSpread({}, rif), {}, {
        disegno: v
      })
    });
  }), f('Sezione / vista', rif.sezione, function (v) {
    return upd({
      rif: _objectSpread(_objectSpread({}, rif), {}, {
        sezione: v
      })
    });
  }), f('Fase del ciclo / F.OP', rif.fase, function (v) {
    return upd({
      rif: _objectSpread(_objectSpread({}, rif), {}, {
        fase: v
      })
    });
  }, {
    placeholder: 'Es. Fase 80, pag. 1/1'
  })) : !disabled && /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "link-btn",
    onClick: function onClick() {
      return upd({
        rifAperto: true
      });
    }
  }, "+ Riferimento (disegno, sezione, fase del ciclo)")), vede('tipo_difetto') && d.tipo && casoAcceso(d.tipo) && TIPI_DIFETTO.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "dett-tipo"
  }, /*#__PURE__*/React.createElement("span", {
    className: "field-label"
  }, "Tipo di difetto"), /*#__PURE__*/React.createElement("select", {
    className: "text-input",
    disabled: disabled,
    value: d.tipoDifettoId || (tipoSugg ? tipoSugg.id : ''),
    onChange: function onChange(ev) {
      return upd({
        tipoDifettoId: ev.target.value ? Number(ev.target.value) : null
      });
    }
  }, /*#__PURE__*/React.createElement("option", {
    value: ""
  }, "\u2014 non indicato \u2014"), TIPI_DIFETTO.map(function (t) {
    return /*#__PURE__*/React.createElement("option", {
      key: t.id,
      value: t.id
    }, t.nome);
  })), !tipoSel && tipoSugg && /*#__PURE__*/React.createElement("span", {
    className: "pill-auto"
  }, "proposto")), vede('copia_testo') && frasi.length > 0 && !disabled && /*#__PURE__*/React.createElement("div", {
    className: "dett-actions"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "link-btn",
    onClick: function onClick() {
      return onCopiaNelTesto(frasi);
    }
  }, "\u2193 Copia nella descrizione"), /*#__PURE__*/React.createElement("span", {
    className: "field-hint"
  }, "Se lasci vuota la descrizione, al salvataggio si usano queste righe.")));
};

// tutti: l'anomalia vale per tutti i seriali del blocco (default); altrimenti sel = S/N scelti.
var newAnomalia = function newAnomalia() {
  return {
    key: uid(),
    localId: null,
    testo: '',
    files: [],
    existing: [],
    gestita: false,
    avanzamento: '',
    tutti: true,
    sel: [],
    dett: emptyDett()
  };
};
// confermaScoperti: S/N senza anomalia già confermati dall'operatore (chiave = elenco), vale solo se l'elenco non cambia.
var newEditor = function newEditor() {
  return {
    bloccoId: null,
    voci: [],
    stati: [],
    dovePezzi: '',
    anomalie: [newAnomalia()],
    attiva: 0,
    bloccato: false,
    confermaRipetuti: false,
    confermaScoperti: '',
    confermaDubbi: ''
  };
};
var editorFromBlocco = function editorFromBlocco(b) {
  return {
    bloccoId: b.id,
    voci: _toConsumableArray(b.seriali || []),
    stati: _toConsumableArray(b.stato_superficie || []),
    dovePezzi: b.dove_pezzi || '',
    anomalie: (b.anomalie || []).map(function (a) {
      return {
        key: "s".concat(a.local_id),
        localId: a.local_id,
        testo: a.testo || '',
        files: [],
        existing: a.allegati || [],
        gestita: !!a.gestita,
        avanzamento: a.avanzamento || '',
        autoreId: a.autore_id || null,
        modificabile: a.modificabile !== false,
        tutti: a.tutti !== false,
        sel: a.tutti === false ? tokensOf(a.seriali) : [],
        dett: dettDaServer(a.dettaglio, a.tipo_difetto_id)
      };
    }),
    attiva: -1,
    bloccato: !!b.bloccato,
    confermaRipetuti: false,
    confermaScoperti: ''
  };
};
/* Bozza del blocco in scrittura, salvata in automatico sul server (senza gli allegati). */
var bozzaDa = function bozzaDa(ed) {
  return {
    bloccoId: ed.bloccoId,
    voci: ed.voci,
    stati: ed.stati,
    dovePezzi: ed.dovePezzi || '',
    anomalie: ed.anomalie.filter(function (a) {
      return a.localId || testoAnomalia(a) || a.files.length || a.dett && a.dett.tipo;
    }).map(function (a) {
      return {
        localId: a.localId,
        testo: a.testo,
        tutti: a.tutti,
        sel: a.sel,
        allegati: a.files.length,
        dett: a.dett ? _objectSpread(_objectSpread({}, dettPayload(a.dett)), {}, {
          tipoDifettoId: a.dett.tipoDifettoId || null
        }) : null,
        origineId: a.origineId || null,
        allegatiOrigine: a.allegatiOrigine || 0,
        copiaAllegati: !!a.copiaAllegati
      };
    }),
    daClona: !!ed.daClona
  };
};
var bozzaPiena = function bozzaPiena(bz) {
  return !!bz && ((bz.voci || []).length > 0 || (bz.stati || []).length > 0 || (bz.anomalie || []).length > 0 || !!bz.bloccoId);
};
// Anomalie del controllo non ancora chiuse: un controllo terminato si riapre solo se ce n'è almeno una.
var anomalieAperte = function anomalieAperte(c) {
  return (c.blocchi || []).reduce(function (n, b) {
    return n + (b.anomalie || []).filter(function (a) {
      return !a.chiusa;
    }).length;
  }, 0);
};
var editorDaBozza = function editorDaBozza(bz, blocchi) {
  var blocco = bz.bloccoId ? (blocchi || []).find(function (b) {
    return b.id === bz.bloccoId;
  }) : null;
  if (bz.bloccoId && !blocco) return newEditor();
  var base = blocco ? editorFromBlocco(blocco) : newEditor();
  var daBozza = bz.anomalie || [];
  var perId = {};
  daBozza.forEach(function (a) {
    if (a.localId) perId[a.localId] = a;
  });
  var esistenti = blocco ? base.anomalie.map(function (a) {
    var b = perId[a.localId];
    return b && !a.gestita ? _objectSpread(_objectSpread({}, a), {}, {
      testo: b.testo || '',
      tutti: b.tutti !== false,
      sel: b.sel || [],
      dett: b.dett ? dettDaServer(b.dett, b.dett.tipoDifettoId) : a.dett
    }) : a;
  }) : [];
  var nuove = daBozza.filter(function (a) {
    return !a.localId;
  }).map(function (a) {
    return _objectSpread(_objectSpread({}, newAnomalia()), {}, {
      testo: a.testo || '',
      tutti: a.tutti !== false,
      sel: a.sel || [],
      dett: a.dett ? dettDaServer(a.dett, a.dett.tipoDifettoId) : emptyDett()
    }, a.origineId ? {
      origineId: a.origineId,
      allegatiOrigine: a.allegatiOrigine || 0,
      copiaAllegati: !!a.copiaAllegati
    } : {});
  });
  var anomalie = [].concat(_toConsumableArray(esistenti), _toConsumableArray(nuove));
  return _objectSpread(_objectSpread({}, base), {}, {
    voci: base.bloccato ? base.voci : _toConsumableArray(bz.voci || []),
    stati: _toConsumableArray(bz.stati || base.stati),
    dovePezzi: bz.dovePezzi != null ? bz.dovePezzi : base.dovePezzi || '',
    anomalie: anomalie.length ? anomalie : [newAnomalia()],
    attiva: anomalie.length ? anomalie.length - 1 : 0,
    daClona: !!bz.daClona
  });
};
/* == controlli inserimento: inizio (funzioni pure, provate da tests_inserimento_errori.py) == */
var senzaSpazi = function senzaSpazi(v) {
  return String(v == null ? '' : v).replace(/\s+/g, ' ').trim().toLowerCase();
};
// Misura presa da un report CMM: il punto comincia con la caratteristica («car. 017,00 · …»).
var daReport = function daReport(m) {
  return /^car\./i.test(String(m && m.dove || '').trim());
};
var misureReport = function misureReport(a) {
  return a && a.dett && a.dett.tipo === 'misura' ? (a.dett.misure || []).filter(daReport) : [];
};
var chiaveMisura = function chiaveMisura(sn, m) {
  return [sn, m.dove, m.ril].map(senzaSpazi).join('|');
};
/* «car. 017,00» -> {n: 17, sub: 0}; null se la caratteristica non è un ballone («Dia_Cono1»). */
var balloneDi = function balloneDi(m) {
  var x = String(m.dove || '').match(/^\s*car\.\s*0*(\d{1,4})(?:[,.](\d{1,2}))?(?![\d.,])/i);
  return x ? {
    n: Number(x[1]),
    sub: x[2] ? Number(x[2]) : 0
  } : null;
};
/* Balloni citati nel testo: «BALLONI 57 E 61», «ballone 8,02», «Ball. 031,01». */
var balloniNelTesto = function balloniNelTesto(testo) {
  var out = [];
  var re = /\bball(?:on[ei]|\.)?\s*(?:n[.°]?\s*)?(\d{1,4}(?:[,.]\d{2}(?!\d))?(?:\s*(?:,|;|\be\b|\/)\s*\d{1,4}(?:[,.]\d{2}(?!\d))?(?![,.]?\d))*)/gi;
  var x;
  while (x = re.exec(String(testo || ''))) {
    x[1].split(/\s*(?:;|\be\b|\/|,(?=\s)|,(?!\d{2}(?!\d)))\s*/i).filter(Boolean).forEach(function (t) {
      var y = t.match(/^0*(\d{1,4})(?:[,.](\d{2}))?$/);
      if (y) out.push({
        n: Number(y[1]),
        sub: y[2] ? Number(y[2]) : 0
      });
    });
  }
  return out;
};
var GEOMETRIE = [['concentricita', /◎|concentricit/i], ['posizione', /⌖|posizion/i], ['simmetria', /⌯|simmetri/i], ['perpendicolarita', /⊥|perpendicolar/i], ['parallelismo', /∥|parallelis/i], ['planarita', /⏥|planarit/i], ['circolarita', /○|circolarit|rotondit/i], ['oscillazione', /↗|oscillazion/i]];
/* Il testo scritto a mano parla di questa misura del report? Prima il ballone, poi il tipo o il nominale. */
var testoCitaMisura = function testoCitaMisura(testo, m) {
  var citati = balloniNelTesto(testo);
  var suo = balloneDi(m);
  if (citati.length && suo) return citati.some(function (c) {
    return c.n === suo.n && (!c.sub || !suo.sub || c.sub === suo.sub);
  });
  var geo = GEOMETRIE.filter(function (_ref45) {
    var _ref46 = _slicedToArray(_ref45, 2),
      re = _ref46[1];
    return re.test(testo || '');
  }).map(function (_ref47) {
    var _ref48 = _slicedToArray(_ref47, 1),
      k = _ref48[0];
    return k;
  });
  if (geo.length || GEOMETRIE.some(function (_ref49) {
    var _ref50 = _slicedToArray(_ref49, 1),
      k = _ref50[0];
    return k === m.car;
  })) return geo.includes(m.car);
  var nom = numero(m.nom);
  if (nom == null || nom === 0 || /rugosit|\bR\.?a\b/i.test(testo || '')) return false;
  // Il nominale conta solo accanto alla stessa grandezza: «quota 2» non è il raggio 2.
  var prima = m.car === 'diametro' ? /(?:Ø|diametr\w*|\bdiam\.?|svasatur\w*)[^\d]{0,25}$/i : m.car === 'raggio' ? /(?:\bR|ragg\w*)[^\d]{0,15}$/i : /(?:quota|misura|lunghezz\w*|larghezz\w*|spessor\w*|distanz\w*|altezz\w*|profondit\S*|dimensione)[^\d]{0,25}$/i;
  return _toConsumableArray(String(testo || '').matchAll(/\d+(?:[.,]\d+)?/g)).some(function (x) {
    return Number(x[0].replace(',', '.')) === Math.abs(nom) && prima.test(testo.slice(0, x.index));
  });
};
var serialiDi = function serialiDi(a, tokens) {
  if (a.tutti || tokens.length <= 1) return tokens;
  var k = new Set((a.sel || []).map(function (t) {
    return t.toLowerCase();
  }));
  return tokens.filter(function (t) {
    return k.has(t.toLowerCase());
  });
};
/* Righe scritte a mano su quote che il blocco ha già dal report CMM, sugli stessi S/N. */
var righeDoppie = function righeDoppie(anomalie, tokens) {
  var daCmm = anomalie.map(function (a, i) {
    return {
      a: a,
      i: i
    };
  }).filter(function (_ref51) {
    var a = _ref51.a;
    return misureReport(a).length;
  });
  if (!daCmm.length) return [];
  return anomalie.map(function (a, i) {
    if (a.gestita || !(a.testo || '').trim() || misureReport(a).length) return null;
    var miei = new Set(serialiDi(a, tokens).map(function (t) {
      return t.toLowerCase();
    }));
    var con = daCmm.filter(function (_ref52) {
      var r = _ref52.a;
      return serialiDi(r, tokens).some(function (t) {
        return miei.has(t.toLowerCase());
      }) && misureReport(r).some(function (m) {
        return testoCitaMisura(a.testo, m);
      });
    }).map(function (_ref53) {
      var j = _ref53.i;
      return j;
    });
    return con.length ? {
      i: i,
      key: a.key,
      con: con
    } : null;
  }).filter(Boolean);
};
var PAROLE_MISURA = /maggiorat|minorat|fuori\s+toll|\bo\.?\s?t\b|fino\s+a\s+[\d,.]/i;
/* S/N senza un valore proprio in una riga che dà una sola misura per più pezzi. */
var serialiSenzaValore = function serialiSenzaValore(a, tokens) {
  var miei = serialiDi(a, tokens);
  if (a.gestita || a.localId || miei.length < 2 || misureReport(a).length) return [];
  if (!PAROLE_MISURA.test(a.testo || '') || !/\d/.test(a.testo)) return [];
  var righe = String(a.testo).split('\n').map(function (r) {
    return r.trim().toLowerCase();
  });
  return miei.filter(function (t) {
    return !righe.some(function (r) {
      return r.startsWith(t.toLowerCase()) && /^\s*[:=]\s*\S*\d/.test(r.slice(t.length));
    });
  });
};
/* S/N del report già nel blocco scritto in un altro modo: «SN5025» e «LCN05025» sono lo stesso pezzo.
   Vale solo se uno dei due non ha un prefisso suo e il numero corrisponde a un solo seriale. */
var serialeEquivalente = function serialeEquivalente(seriale, tokens) {
  var parti = function parti(t) {
    var x = String(t || '').trim().match(/^(.*?)0*(\d+)$/);
    return x ? {
      p: x[1].replace(/[\s./_-]/g, '').toLowerCase(),
      n: x[2]
    } : null;
  };
  var generico = function generico(p) {
    return p === '' || p === 'sn';
  };
  var s = parti(seriale);
  if (!s) return '';
  var uguali = tokens.filter(function (t) {
    var x = parti(t);
    return x && x.n === s.n && (x.p === s.p || generico(x.p) || generico(s.p));
  });
  return uguali.length === 1 ? uguali[0] : '';
};
// Anomalia con qualcosa dentro: anche le sole misure del report, che non hanno testo.
var anomaliaPiena = function anomaliaPiena(a) {
  return !!(a.localId || a.origineId || (a.testo || '').trim() || a.files.length || frasiDett(a.dett).length);
};
/* == controlli inserimento: fine == */

/* S/N del blocco senza nessuna anomalia (stessa regola di controllo_service.seriali_senza_anomalia). */
var serialiScoperti = function serialiScoperti(tokens, anomalie) {
  var piene = (anomalie || []).filter(anomaliaPiena);
  if (tokens.length <= 1 || !piene.length || piene.some(function (a) {
    return a.tutti;
  })) return [];
  var coperti = new Set();
  piene.forEach(function (a) {
    return a.sel.forEach(function (t) {
      return coperti.add(t.toLowerCase());
    });
  });
  return tokens.filter(function (t) {
    return !coperti.has(t.toLowerCase());
  });
};
/* Singoli S/N -> voci, con i consecutivi in range (come seriali.comprimi_seriali). */
var comprimiTokens = function comprimiTokens(tokens) {
  var out = [];
  var run = null;
  var chiudi = function chiudi() {
    if (!run) return;
    var da = "".concat(run.p).concat(String(run.a).padStart(run.w, '0'));
    out.push(run.a === run.b ? da : "".concat(da, "-").concat(run.p).concat(String(run.b).padStart(run.w, '0')));
    run = null;
  };
  tokens.forEach(function (t) {
    var m = String(t).match(/^(.*?)(\d+)$/);
    if (!m) {
      chiudi();
      out.push(t);
      return;
    }
    var n = parseInt(m[2], 10);
    if (run && run.p.toLowerCase() === m[1].toLowerCase() && run.w === m[2].length && n === run.b + 1) {
      run.b = n;
      return;
    }
    chiudi();
    run = {
      p: m[1],
      w: m[2].length,
      a: n,
      b: n
    };
  });
  chiudi();
  return out;
};
var editorDirty = function editorDirty(ed) {
  return !!ed && (ed.bloccoId !== null || ed.voci.length > 0 || ed.stati.length > 0 || ed.anomalie.some(anomaliaPiena));
};
var StatoPill = function StatoPill(_ref54) {
  var a = _ref54.a;
  if (a.chiusa) return /*#__PURE__*/React.createElement("span", {
    className: "pill pill-ok"
  }, "Chiusa");
  if (a.gestita) return /*#__PURE__*/React.createElement("span", {
    className: "pill pill-info"
  }, a.avanzamento || 'Gestita');
  return /*#__PURE__*/React.createElement("span", {
    className: "pill pill-wait"
  }, "In attesa del capocommessa");
};

/* Campo seriali a «chip»: Invio, virgola o spazio confermano; si incollano anche elenchi. */
var SerialInput = function SerialInput(_ref55) {
  var voci = _ref55.voci,
    onChange = _ref55.onChange,
    disabled = _ref55.disabled,
    inputRef = _ref55.inputRef;
  var _useState53 = useState(''),
    _useState54 = _slicedToArray(_useState53, 2),
    text = _useState54[0],
    setText = _useState54[1];
  var add = function add(parts) {
    if (!parts.length) return;
    var next = _toConsumableArray(voci);
    parts.forEach(function (p) {
      var v = p.replace(/\s*-\s*/g, '-');
      if (!next.some(function (x) {
        return x.toLowerCase() === v.toLowerCase();
      })) next.push(v);
    });
    onChange(next);
  };
  var commit = function commit() {
    var parts = splitSerialText(text);
    setText('');
    add(parts);
  };
  return /*#__PURE__*/React.createElement("div", {
    className: "sn-field".concat(disabled ? ' is-disabled' : ''),
    onClick: function onClick() {
      return inputRef && inputRef.current && inputRef.current.focus();
    }
  }, voci.map(function (v) {
    var p = parseVoce(v);
    return /*#__PURE__*/React.createElement("span", {
      key: v,
      className: "sn-chip".concat(p && p.range ? ' is-range' : '')
    }, p && p.range ? /*#__PURE__*/React.createElement(React.Fragment, null, p.da, /*#__PURE__*/React.createElement("span", {
      className: "sn-chip__arrow"
    }, "\u2192"), p.a, /*#__PURE__*/React.createElement("span", {
      className: "sn-chip__n"
    }, p.tokens.length, " pz")) : v, !disabled && /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "sn-chip__x",
      "aria-label": "Rimuovi ".concat(v),
      onClick: function onClick(e) {
        e.stopPropagation();
        onChange(voci.filter(function (x) {
          return x !== v;
        }));
      }
    }, "\xD7"));
  }), !disabled && /*#__PURE__*/React.createElement("input", {
    ref: inputRef,
    className: "sn-field__input",
    type: "text",
    value: text,
    placeholder: voci.length ? 'Aggiungi altri seriali…' : 'Es. LCN00001 · LCN00005-LCN00010 · più seriali separati da virgola',
    onChange: function onChange(e) {
      return setText(e.target.value);
    },
    onKeyDown: function onKeyDown(e) {
      if (e.key === 'Enter' || e.key === ',' || e.key === ';' || e.key === ' ' && !/-\s*$/.test(text)) {
        if (text.trim()) {
          e.preventDefault();
          commit();
        } else if (e.key === 'Enter') e.preventDefault();
      } else if (e.key === 'Backspace' && !text && voci.length) {
        onChange(voci.slice(0, -1));
      }
    },
    onBlur: commit,
    onPaste: function onPaste(e) {
      var t = e.clipboardData ? e.clipboardData.getData('text') : '';
      if (t && /[\s,;]/.test(t.trim())) {
        e.preventDefault();
        add(splitSerialText(t));
      }
    }
  }));
};
var ORDINI_CACHE = null;
/* Cambio OP dalla pagina di inserimento: si clicca su OP o P/N in alto. */
var CambiaOpPanel = function CambiaOpPanel(_ref56) {
  var opAttuale = _ref56.opAttuale,
    nSalvate = _ref56.nSalvate,
    busy = _ref56.busy,
    err = _ref56.err,
    onScegli = _ref56.onScegli,
    onCancel = _ref56.onCancel;
  var _useState55 = useState(ORDINI_CACHE || []),
    _useState56 = _slicedToArray(_useState55, 2),
    ordini = _useState56[0],
    setOrdini = _useState56[1];
  var _useState57 = useState(''),
    _useState58 = _slicedToArray(_useState57, 2),
    q = _useState58[0],
    setQ = _useState58[1];
  var _useState59 = useState(null),
    _useState60 = _slicedToArray(_useState59, 2),
    sel = _useState60[0],
    setSel = _useState60[1];
  useEffect(function () {
    if (ORDINI_CACHE) return;
    getJson(API.db_ordini, 'Elenco OP').then(function (d) {
      ORDINI_CACHE = Array.isArray(d) ? d : [];
      setOrdini(ORDINI_CACHE);
    })["catch"](function () {});
  }, []);
  var t = q.trim().toLowerCase();
  var lista = ordini.filter(function (o) {
    return String(o.id || '') !== String(opAttuale || '');
  }).filter(function (o) {
    return !t || [o.id, o.pn, o.capo, o.car].some(function (v) {
      return String(v || '').toLowerCase().includes(t);
    });
  }).slice(0, 30);
  return /*#__PURE__*/React.createElement("div", {
    className: "cambia-op"
  }, /*#__PURE__*/React.createElement("div", {
    className: "dett-panel__head"
  }, "Cambia OP / P/N ", /*#__PURE__*/React.createElement("small", null, "(ora: ", opAttuale, ")")), /*#__PURE__*/React.createElement("input", {
    className: "text-input",
    autoFocus: true,
    value: q,
    disabled: busy,
    placeholder: "Cerca per OP, P/N, capocommessa o CAR\u2026",
    onChange: function onChange(e) {
      setQ(e.target.value);
      setSel(null);
    }
  }), /*#__PURE__*/React.createElement("div", {
    className: "cambia-op__list"
  }, !ordini.length && /*#__PURE__*/React.createElement("small", null, "Caricamento degli OP\u2026"), ordini.length > 0 && !lista.length && /*#__PURE__*/React.createElement("small", null, "Nessun OP trovato."), lista.map(function (o) {
    var _o$item_id;
    return /*#__PURE__*/React.createElement("button", {
      type: "button",
      key: (_o$item_id = o.item_id) !== null && _o$item_id !== void 0 ? _o$item_id : o.id,
      className: "cambia-op__row".concat(sel && sel.id === o.id ? ' is-sel' : ''),
      disabled: busy,
      onClick: function onClick() {
        return setSel(o);
      }
    }, /*#__PURE__*/React.createElement("strong", null, o.id), /*#__PURE__*/React.createElement("span", null, "P/N ", o.pn || '—'), /*#__PURE__*/React.createElement("small", null, [o.capo, o.car].filter(function (v) {
      return v && v !== '—';
    }).join(' · ')));
  })), err && /*#__PURE__*/React.createElement("div", {
    className: "error-msg"
  }, err), /*#__PURE__*/React.createElement("div", {
    className: "cambia-op__foot"
  }, /*#__PURE__*/React.createElement("span", null, nSalvate ? "".concat(nSalvate === 1 ? "L'anomalia già salvata passa" : "Le ".concat(nSalvate, " anomalie gi\xE0 salvate passano"), " all'OP scelto (solo se nessuna \xE8 stata ancora gestita); il blocco che stai scrivendo resta com'\xE8.") : 'Il controllo prosegue sull’OP scelto; quello che stai scrivendo resta com’è.'), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "btn-secondary",
    disabled: busy,
    onClick: onCancel
  }, "Annulla"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "btn-primary",
    disabled: busy || !sel,
    onClick: function onClick() {
      return onScegli(sel);
    }
  }, busy ? 'Sposto…' : sel ? "Passa a ".concat(sel.id) : 'Scegli un OP')));
};

/* «Taglia»: sposta un'anomalia salvata su un altro S/N (stesso OP o un altro OP). */
var TagliaPanel = function TagliaPanel(_ref57) {
  var anomalia = _ref57.anomalia,
    opCorrente = _ref57.opCorrente,
    onDone = _ref57.onDone,
    onCancel = _ref57.onCancel;
  var _useState61 = useState(opCorrente || ''),
    _useState62 = _slicedToArray(_useState61, 2),
    opId = _useState62[0],
    setOpId = _useState62[1];
  var _useState63 = useState(''),
    _useState64 = _slicedToArray(_useState63, 2),
    sn = _useState64[0],
    setSn = _useState64[1];
  var _useState65 = useState(ORDINI_CACHE || []),
    _useState66 = _slicedToArray(_useState65, 2),
    ordini = _useState66[0],
    setOrdini = _useState66[1];
  var _useState67 = useState([]),
    _useState68 = _slicedToArray(_useState67, 2),
    seriali = _useState68[0],
    setSeriali = _useState68[1];
  var _useState69 = useState(false),
    _useState70 = _slicedToArray(_useState69, 2),
    busy = _useState70[0],
    setBusy = _useState70[1];
  var _useState71 = useState(''),
    _useState72 = _slicedToArray(_useState71, 2),
    err = _useState72[0],
    setErr = _useState72[1];
  useEffect(function () {
    if (ORDINI_CACHE) return;
    getJson(API.db_ordini, 'Elenco OP').then(function (d) {
      ORDINI_CACHE = Array.isArray(d) ? d : [];
      setOrdini(ORDINI_CACHE);
    })["catch"](function () {});
  }, []);
  useEffect(function () {
    var op = opId.trim();
    setSeriali([]);
    if (!op) return undefined;
    var t = setTimeout(function () {
      getJson("".concat(API.seriali_op, "?op_id=").concat(encodeURIComponent(op)), 'Seriali OP').then(function (d) {
        return setSeriali(Array.isArray(d.seriali) ? d.seriali : []);
      })["catch"](function () {});
    }, 300);
    return function () {
      return clearTimeout(t);
    };
  }, [opId]);
  var altroOp = opId.trim().toLowerCase() !== String(opCorrente || '').toLowerCase();
  var conferma = /*#__PURE__*/function () {
    var _ref58 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee11() {
      var sel, j, _t0;
      return _regenerator().w(function (_context11) {
        while (1) switch (_context11.p = _context11.n) {
          case 0:
            if (opId.trim()) {
              _context11.n = 1;
              break;
            }
            setErr('Indica l’OP.');
            return _context11.a(2);
          case 1:
            if (sn.trim()) {
              _context11.n = 2;
              break;
            }
            setErr('Indica il S/N di destinazione.');
            return _context11.a(2);
          case 2:
            sel = ordini.find(function (o) {
              return String(o.id || '').toLowerCase() === opId.trim().toLowerCase();
            });
            setBusy(true);
            setErr('');
            _context11.p = 3;
            _context11.n = 4;
            return postJson(API.sposta, {
              local_id: anomalia.localId,
              op_id: opId.trim(),
              op_item_id: sel ? sel.item_id : null,
              seriali: splitSerialText(sn)
            }, 'Taglia');
          case 4:
            j = _context11.v;
            onDone(j);
            _context11.n = 6;
            break;
          case 5:
            _context11.p = 5;
            _t0 = _context11.v;
            setErr(_t0.message);
            setBusy(false);
          case 6:
            return _context11.a(2);
        }
      }, _callee11, null, [[3, 5]]);
    }));
    return function conferma() {
      return _ref58.apply(this, arguments);
    };
  }();
  return /*#__PURE__*/React.createElement("div", {
    className: "anom-taglia"
  }, /*#__PURE__*/React.createElement("div", {
    className: "dett-panel__head"
  }, "\u2702 Taglia: sposta l\u2019anomalia ", codiceAnomalia(anomalia.localId), " su un altro S/N"), /*#__PURE__*/React.createElement("div", {
    className: "anom-taglia__row"
  }, /*#__PURE__*/React.createElement("label", null, "OP", /*#__PURE__*/React.createElement("input", {
    className: "text-input",
    list: "taglia-op",
    value: opId,
    disabled: busy,
    onChange: function onChange(e) {
      return setOpId(e.target.value);
    },
    placeholder: "Stesso OP o un altro"
  }), /*#__PURE__*/React.createElement("datalist", {
    id: "taglia-op"
  }, ordini.slice(0, 500).map(function (o) {
    var _o$item_id2;
    return /*#__PURE__*/React.createElement("option", {
      key: (_o$item_id2 = o.item_id) !== null && _o$item_id2 !== void 0 ? _o$item_id2 : o.id,
      value: o.id
    });
  }))), /*#__PURE__*/React.createElement("label", null, "S/N di destinazione", /*#__PURE__*/React.createElement("input", {
    className: "text-input",
    list: "taglia-sn",
    value: sn,
    disabled: busy,
    autoFocus: true,
    onChange: function onChange(e) {
      return setSn(e.target.value);
    },
    placeholder: "Es. LCN00012 o LCN00012-LCN00015",
    onKeyDown: function onKeyDown(e) {
      if (e.key === 'Enter') {
        e.preventDefault();
        conferma();
      }
    }
  }), /*#__PURE__*/React.createElement("datalist", {
    id: "taglia-sn"
  }, seriali.slice(0, 500).map(function (s) {
    return /*#__PURE__*/React.createElement("option", {
      key: s,
      value: s
    });
  })))), err && /*#__PURE__*/React.createElement("div", {
    className: "error-msg",
    role: "alert"
  }, err), /*#__PURE__*/React.createElement("div", {
    className: "anom-taglia__foot"
  }, /*#__PURE__*/React.createElement("small", null, altroOp ? 'Esce da questo controllo e passa all’OP indicato: il suo capocommessa la trova nel riepilogo delle modifiche.' : 'Resta in questo controllo: va nel blocco che ha già quel S/N, altrimenti in un blocco nuovo.'), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "btn-secondary",
    disabled: busy,
    onClick: onCancel
  }, "Annulla"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "btn-primary",
    disabled: busy,
    onClick: conferma
  }, busy ? 'Sposto…' : 'Sposta qui')));
};

/* Allegati di una anomalia: trascina, sfoglia o incolla (Ctrl+V) dagli appunti. */
var AttachmentZone = function AttachmentZone(_ref59) {
  var files = _ref59.files,
    existing = _ref59.existing,
    onAdd = _ref59.onAdd,
    onRemove = _ref59.onRemove,
    disabled = _ref59.disabled;
  var _useState73 = useState(false),
    _useState74 = _slicedToArray(_useState73, 2),
    over = _useState74[0],
    setOver = _useState74[1];
  var inputRef = useRef(null);
  var previews = React.useMemo(function () {
    return files.map(function (f) {
      return isImageFile(f) ? URL.createObjectURL(f) : '';
    });
  }, [files]);
  useEffect(function () {
    return function () {
      return previews.forEach(function (u) {
        return u && URL.revokeObjectURL(u);
      });
    };
  }, [previews]);
  return /*#__PURE__*/React.createElement("div", {
    className: "drop-zone".concat(over ? ' is-over' : '').concat(disabled ? ' is-disabled' : ''),
    onDragOver: function onDragOver(e) {
      if (disabled) return;
      e.preventDefault();
      setOver(true);
    },
    onDragLeave: function onDragLeave() {
      return setOver(false);
    },
    onDrop: function onDrop(e) {
      if (disabled) return;
      e.preventDefault();
      setOver(false);
      onAdd(Array.from(e.dataTransfer.files || []));
    }
  }, /*#__PURE__*/React.createElement("input", {
    ref: inputRef,
    type: "file",
    multiple: true,
    hidden: true,
    accept: ".jpg,.jpeg,.png,.gif,.bmp,.webp,.pdf,.doc,.docx,.xls,.xlsx,.xlsm,.csv",
    onChange: function onChange(e) {
      var sel = Array.from(e.target.files || []);
      e.target.value = '';
      onAdd(sel);
    }
  }), !disabled && /*#__PURE__*/React.createElement("div", {
    className: "drop-zone__hint"
  }, /*#__PURE__*/React.createElement("svg", {
    width: "18",
    height: "18",
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2",
    strokeLinecap: "round",
    strokeLinejoin: "round",
    "aria-hidden": "true"
  }, /*#__PURE__*/React.createElement("path", {
    d: "M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"
  }), /*#__PURE__*/React.createElement("polyline", {
    points: "17 8 12 3 7 8"
  }), /*#__PURE__*/React.createElement("line", {
    x1: "12",
    y1: "3",
    x2: "12",
    y2: "15"
  })), /*#__PURE__*/React.createElement("span", null, "Trascina qui foto e documenti, ", /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "link-btn",
    onClick: function onClick() {
      return inputRef.current && inputRef.current.click();
    }
  }, "sfoglia"), " oppure incolla con ", /*#__PURE__*/React.createElement("kbd", null, "Ctrl"), "+", /*#__PURE__*/React.createElement("kbd", null, "V"))), (existing.length > 0 || files.length > 0) && /*#__PURE__*/React.createElement("div", {
    className: "thumbs"
  }, existing.map(function (f) {
    return /*#__PURE__*/React.createElement("div", {
      key: f.file_id,
      className: "thumb is-saved",
      title: "".concat(f.name, " \xB7 gi\xE0 caricato")
    }, /*#__PURE__*/React.createElement("span", {
      className: "thumb__ext"
    }, fileExt(f.name).replace('.', '').toUpperCase() || 'FILE'), /*#__PURE__*/React.createElement("span", {
      className: "thumb__name"
    }, f.name));
  }), files.map(function (f, i) {
    return /*#__PURE__*/React.createElement("div", {
      key: "".concat(f.name, "-").concat(f.size, "-").concat(i),
      className: "thumb",
      title: "".concat(f.name, " \xB7 ").concat(formatBytes(f.size))
    }, previews[i] ? /*#__PURE__*/React.createElement("img", {
      src: previews[i],
      alt: ""
    }) : /*#__PURE__*/React.createElement("span", {
      className: "thumb__ext"
    }, fileExt(f.name).replace('.', '').toUpperCase() || 'FILE'), /*#__PURE__*/React.createElement("span", {
      className: "thumb__name"
    }, f.name), !disabled && /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "thumb__x",
      "aria-label": "Rimuovi ".concat(f.name),
      onClick: function onClick() {
        return onRemove(i);
      }
    }, "\xD7"));
  })));
};

/* Sezione che si apre e si chiude: la scelta resta nel browser. */
var Sezione = function Sezione(_ref60) {
  var id = _ref60.id,
    titolo = _ref60.titolo,
    className = _ref60.className,
    children = _ref60.children;
  var chiave = "segnalazione.sez.".concat(id);
  var _useState75 = useState(function () {
      try {
        return window.localStorage.getItem(chiave) !== '0';
      } catch (_) {
        return true;
      }
    }),
    _useState76 = _slicedToArray(_useState75, 2),
    aperta = _useState76[0],
    setAperta = _useState76[1];
  var cambia = function cambia() {
    try {
      window.localStorage.setItem(chiave, aperta ? '0' : '1');
    } catch (_) {/* navigazione privata */}
    setAperta(!aperta);
  };
  return /*#__PURE__*/React.createElement("div", {
    className: className
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "sez-tg field-label",
    "aria-expanded": aperta,
    onClick: cambia
  }, /*#__PURE__*/React.createElement("span", {
    className: "sez-tg__ico".concat(aperta ? ' is-aperta' : ''),
    "aria-hidden": "true"
  }, "\u203A"), titolo), aperta && children);
};

/* Caporeparto della fase: quello dell'OP o un altro capo reparto di Configurazione. */
var chiavePersona = function chiavePersona(n) {
  return String(n || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().split(/\s+/).filter(Boolean).sort().join(' ');
};
var SceltaCar = function SceltaCar(_ref61) {
  var id = _ref61.id,
    carOp = _ref61.carOp,
    value = _ref61.value,
    _onChange = _ref61.onChange,
    disabled = _ref61.disabled;
  var opzioni = CFG_CAPI_REPARTO.filter(function (n) {
    return chiavePersona(n) !== chiavePersona(carOp);
  });
  if (value && !opzioni.includes(value)) opzioni.unshift(value);
  return /*#__PURE__*/React.createElement("select", {
    id: id,
    className: "text-input",
    value: value,
    disabled: disabled,
    onChange: function onChange(e) {
      return _onChange(e.target.value);
    }
  }, /*#__PURE__*/React.createElement("option", {
    value: ""
  }, carOp && carOp !== '—' ? "".concat(carOp, " \xB7 quello dell\u2019OP") : 'Quello dell’OP'), opzioni.map(function (n) {
    return /*#__PURE__*/React.createElement("option", {
      key: n,
      value: n
    }, n);
  }));
};

/* Blocco già salvato: sola lettura, compatto. */
var BloccoCongelato = function BloccoCongelato(_ref62) {
  var b = _ref62.b,
    index = _ref62.index,
    onEdit = _ref62.onEdit,
    canEdit = _ref62.canEdit;
  var _useState77 = useState(false),
    _useState78 = _slicedToArray(_useState77, 2),
    open = _useState78[0],
    setOpen = _useState78[1];
  var _useState79 = useState(false),
    _useState80 = _slicedToArray(_useState79, 2),
    chiuso = _useState80[0],
    setChiuso = _useState80[1];
  return /*#__PURE__*/React.createElement("div", {
    className: "blk is-frozen"
  }, /*#__PURE__*/React.createElement("div", {
    className: "blk-head"
  }, /*#__PURE__*/React.createElement("div", {
    className: "blk-num"
  }, index + 1), /*#__PURE__*/React.createElement("div", {
    className: "blk-head__main"
  }, /*#__PURE__*/React.createElement("div", {
    className: "blk-sn"
  }, b.seriale_label), /*#__PURE__*/React.createElement("div", {
    className: "blk-meta"
  }, "Fase ", b.fase, " \xB7 ", tokensOf(b.seriali).length, " pezz", tokensOf(b.seriali).length === 1 ? 'o' : 'i', " \xB7 ", b.anomalie.length, " anomali", b.anomalie.length === 1 ? 'a' : 'e', b.creato_da ? " \xB7 di ".concat(b.creato_da) : '', b.stato_superficie.map(function (s) {
    return /*#__PURE__*/React.createElement("span", {
      key: s,
      className: "pill pill-sup",
      style: {
        marginLeft: 6
      }
    }, s);
  }))), /*#__PURE__*/React.createElement("span", {
    className: "blk-lock",
    title: "Blocco salvato"
  }, /*#__PURE__*/React.createElement("svg", {
    width: "14",
    height: "14",
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2.4",
    strokeLinecap: "round",
    strokeLinejoin: "round",
    "aria-hidden": "true"
  }, /*#__PURE__*/React.createElement("rect", {
    x: "3",
    y: "11",
    width: "18",
    height: "11",
    rx: "2"
  }), /*#__PURE__*/React.createElement("path", {
    d: "M7 11V7a5 5 0 0 1 10 0v4"
  })), "Salvato"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "blk-tg",
    "aria-expanded": !chiuso,
    "aria-label": chiuso ? 'Apri il blocco' : 'Chiudi il blocco',
    onClick: function onClick() {
      return setChiuso(!chiuso);
    }
  }, /*#__PURE__*/React.createElement("span", {
    className: "sez-tg__ico".concat(chiuso ? '' : ' is-aperta'),
    "aria-hidden": "true"
  }, "\u203A"))), !chiuso && /*#__PURE__*/React.createElement("ol", {
    className: "blk-list"
  }, b.anomalie.map(function (a, i) {
    return /*#__PURE__*/React.createElement("li", {
      key: a.local_id,
      className: "blk-item"
    }, /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "blk-item__btn",
      onClick: function onClick() {
        return setOpen(open === a.local_id ? false : a.local_id);
      },
      "aria-expanded": open === a.local_id
    }, /*#__PURE__*/React.createElement("span", {
      className: "blk-item__n"
    }, i + 1), /*#__PURE__*/React.createElement("span", {
      className: "blk-item__txt".concat(open === a.local_id ? ' is-open' : '')
    }, a.testo), a.tutti === false && /*#__PURE__*/React.createElement("span", {
      className: "pill pill-parz",
      title: "Solo sui S/N: ".concat(a.seriale_label)
    }, "Solo ", a.seriale_label), a.allegati.length > 0 && /*#__PURE__*/React.createElement("span", {
      className: "blk-item__att"
    }, "\uD83D\uDCCE ", a.allegati.length), /*#__PURE__*/React.createElement(StatoPill, {
      a: a
    })), open === a.local_id && a.note_capocommessa && /*#__PURE__*/React.createElement("div", {
      className: "blk-item__note"
    }, /*#__PURE__*/React.createElement("strong", null, "Capocommessa:"), " ", a.note_capocommessa));
  })), (b.seriali_scoperti || []).length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "sn-warn"
  }, "\u26A0 S/N senza anomalia: ", comprimiTokens(b.seriali_scoperti).join(', ')), canEdit && /*#__PURE__*/React.createElement("div", {
    className: "blk-foot"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "btn-secondary btn-sm",
    onClick: onEdit
  }, "Modifica o aggiungi anomalie")));
};

/* S/N presenti in più blocchi dello stesso controllo. */
var serialiMultiBlocco = function serialiMultiBlocco(blocchi) {
  var map = {};
  (blocchi || []).forEach(function (b, i) {
    return tokensOf(b.seriali).forEach(function (t) {
      var k = t.toLowerCase();
      (map[k] = map[k] || {
        token: t,
        blocchi: []
      }).blocchi.push(i + 1);
    });
  });
  return Object.values(map).filter(function (x) {
    return x.blocchi.length > 1;
  });
};

/* Riepilogo del controllo: prima di terminare (da confermare) e dopo (da stampare). */
/* Destinatari della mail: capocommessa/CAR risolti dall'OP + persone aggiunte in copia.
   Si aggiungono solo persone dell'anagrafica (ricerca per nome o email): il server
   rifiuta gli indirizzi non collegati a nessuno, perché la mail porta il link di decisione. */
var DestinatariMail = function DestinatariMail(_ref63) {
  var destinatari = _ref63.destinatari,
    extra = _ref63.extra,
    onChange = _ref63.onChange,
    disabled = _ref63.disabled,
    compact = _ref63.compact;
  var _useState81 = useState(false),
    _useState82 = _slicedToArray(_useState81, 2),
    aperto = _useState82[0],
    setAperto = _useState82[1]; // false | 'persona' | 'capo'
  var _useState83 = useState(null),
    _useState84 = _slicedToArray(_useState83, 2),
    capi = _useState84[0],
    setCapi = _useState84[1];
  var _useState85 = useState(''),
    _useState86 = _slicedToArray(_useState85, 2),
    q = _useState86[0],
    setQ = _useState86[1];
  var _useState87 = useState([]),
    _useState88 = _slicedToArray(_useState87, 2),
    sug = _useState88[0],
    setSug = _useState88[1];
  var _useState89 = useState(0),
    _useState90 = _slicedToArray(_useState89, 2),
    hi = _useState90[0],
    setHi = _useState90[1];
  var _useState91 = useState(''),
    _useState92 = _slicedToArray(_useState91, 2),
    msg = _useState92[0],
    setMsg = _useState92[1];
  var lista = extra || [];
  var gia = new Set([destinatari && destinatari.to_email, destinatari && destinatari.cc_email].concat(_toConsumableArray(lista.map(function (d) {
    return d.email;
  }))).filter(Boolean).map(function (e) {
    return e.toLowerCase();
  }));
  useEffect(function () {
    if (aperto !== 'capo' || capi) return undefined;
    var alive = true;
    getJson("".concat(API.controllo_persone, "?ruolo=capocommessa"), 'Capicommessa').then(function (j) {
      return alive && setCapi(j.results || []);
    })["catch"](function (e) {
      if (alive) {
        setCapi([]);
        setMsg(e.message);
      }
    });
    return function () {
      alive = false;
    };
  }, [aperto]);
  useEffect(function () {
    if (aperto !== 'capo') return;
    var t = q.trim().toLowerCase();
    setSug((capi || []).filter(function (p) {
      return !gia.has(p.email.toLowerCase()) && (!t || p.nome.toLowerCase().includes(t) || p.email.toLowerCase().includes(t));
    }));
    setHi(0);
  }, [aperto, capi, q, extra]);
  useEffect(function () {
    if (aperto !== 'persona') return undefined;
    var testo = q.trim();
    if (testo.length < 2) {
      setSug([]);
      return undefined;
    }
    var alive = true;
    var t = setTimeout(function () {
      getJson("".concat(API.controllo_persone, "?q=").concat(encodeURIComponent(testo)), 'Ricerca persone').then(function (j) {
        if (!alive) return;
        setSug((j.results || []).filter(function (p) {
          return !gia.has(p.email.toLowerCase());
        }));
        setHi(0);
        setMsg('');
      })["catch"](function (e) {
        return alive && setMsg(e.message);
      });
    }, 220);
    return function () {
      alive = false;
      clearTimeout(t);
    };
  }, [q, aperto]);
  var chiudi = function chiudi() {
    setAperto(false);
    setQ('');
    setSug([]);
    setMsg('');
  };
  var aggiungi = function aggiungi(p) {
    if (!p || gia.has(p.email.toLowerCase())) return;
    onChange([].concat(_toConsumableArray(lista), [{
      email: p.email,
      nome: p.nome
    }]));
    chiudi();
  };
  var onKey = function onKey(e) {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setHi(function (h) {
        return Math.min(h + 1, sug.length - 1);
      });
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setHi(function (h) {
        return Math.max(h - 1, 0);
      });
    } else if (e.key === 'Escape') chiudi();else if (e.key === 'Enter') {
      e.preventDefault();
      if (sug[hi]) aggiungi(sug[hi]);else if (aperto === 'persona' && q.includes('@')) setMsg('Nessuna persona in anagrafica con questo indirizzo: si possono aggiungere solo persone collegate a un utente.');
    }
  };
  var chip = function chip(nome, email, key) {
    return /*#__PURE__*/React.createElement("span", {
      key: key,
      className: "dest-chip",
      title: email
    }, nome);
  };
  return /*#__PURE__*/React.createElement("div", {
    className: "dest-mail".concat(compact ? ' dest-mail--compact' : ''),
    "aria-label": "Destinatari della mail"
  }, /*#__PURE__*/React.createElement("div", {
    className: "dest-mail__row"
  }, /*#__PURE__*/React.createElement("span", {
    className: "dest-mail__lbl"
  }, "A"), destinatari && destinatari.to ? chip(destinatari.to, destinatari.to_email) : /*#__PURE__*/React.createElement("span", {
    className: "copilot-err"
  }, destinatari ? 'Capocommessa e CAR dell’OP senza indirizzo email: la mail non potrà partire, avvisa l’ufficio.' : 'Lettura destinatari…')), /*#__PURE__*/React.createElement("div", {
    className: "dest-mail__row"
  }, /*#__PURE__*/React.createElement("span", {
    className: "dest-mail__lbl"
  }, "In copia"), destinatari && destinatari.cc && chip(destinatari.cc, destinatari.cc_email), lista.map(function (d) {
    return /*#__PURE__*/React.createElement("span", {
      key: d.email,
      className: "dest-chip is-extra",
      title: d.email
    }, d.nome || d.email, /*#__PURE__*/React.createElement("small", null, d.email), !disabled && /*#__PURE__*/React.createElement("button", {
      type: "button",
      "aria-label": "Togli ".concat(d.nome || d.email),
      onClick: function onClick() {
        return onChange(lista.filter(function (x) {
          return x.email !== d.email;
        }));
      }
    }, "\xD7"));
  }), destinatari && destinatari.car_senza_email && /*#__PURE__*/React.createElement("span", {
    className: "copilot-err"
  }, destinatari.car_senza_email, " non ha un indirizzo email: non ricever\xE0 la mail."), !(destinatari && (destinatari.cc || destinatari.car_senza_email)) && !lista.length && /*#__PURE__*/React.createElement("span", {
    className: "field-hint"
  }, "nessuno"), !disabled && !aperto && lista.length < 10 && /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "link-btn",
    onClick: function onClick() {
      return setAperto('capo');
    }
  }, "+ Aggiungi altro capocommessa"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "link-btn",
    onClick: function onClick() {
      return setAperto('persona');
    }
  }, "+ Aggiungi persona"))), destinatari && (destinatari.riepilogo || []).length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "dest-mail__row",
    title: "Lista \xABRiepilogo modifiche\xBB di Configurazione \u2192 Notifiche"
  }, /*#__PURE__*/React.createElement("span", {
    className: "dest-mail__lbl"
  }, "Riepilogo"), destinatari.riepilogo.map(function (d) {
    return chip(d.nome || d.email, d.email, d.email);
  }), /*#__PURE__*/React.createElement("span", {
    className: "dest-mail__note"
  }, "riepilogo senza link, da Configurazione")), destinatari && (destinatari.riepilogo_rdc || []).length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "dest-mail__row",
    title: "Lista \xABRDC / segnalazione cliente\xBB di Configurazione \u2192 Notifiche"
  }, /*#__PURE__*/React.createElement("span", {
    className: "dest-mail__lbl"
  }, "Se RDC"), destinatari.riepilogo_rdc.map(function (d) {
    return chip(d.nome || d.email, d.email, d.email);
  }), /*#__PURE__*/React.createElement("span", {
    className: "dest-mail__note"
  }, "solo se un\u2019anomalia \xE8 da aprire RDC o da segnalare al cliente")), aperto && !disabled && /*#__PURE__*/React.createElement("div", {
    className: "dest-add"
  }, /*#__PURE__*/React.createElement("input", {
    className: "text-input",
    type: "text",
    autoFocus: true,
    value: q,
    placeholder: aperto === 'capo' ? 'Filtra i capicommessa…' : 'Nome, cognome o email…',
    onFocus: function onFocus() {
      return aperto === 'capo' && setHi(0);
    },
    onChange: function onChange(e) {
      return setQ(e.target.value);
    },
    onKeyDown: onKey,
    "aria-label": aperto === 'capo' ? 'Scegli il capocommessa da aggiungere in copia' : 'Cerca persona da aggiungere in copia'
  }), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "btn-secondary btn-sm",
    onClick: chiudi
  }, "Chiudi"), sug.length > 0 && /*#__PURE__*/React.createElement("ul", {
    className: "dest-sug",
    role: "listbox"
  }, sug.map(function (p, i) {
    return /*#__PURE__*/React.createElement("li", {
      key: p.email
    }, /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: i === hi ? 'is-hi' : '',
      onMouseDown: function onMouseDown(e) {
        e.preventDefault();
        aggiungi(p);
      }
    }, /*#__PURE__*/React.createElement("strong", null, p.nome), /*#__PURE__*/React.createElement("small", null, p.email)));
  })), aperto === 'capo' && capi === null && /*#__PURE__*/React.createElement("span", {
    className: "field-hint"
  }, "Carico i capicommessa\u2026"), aperto === 'capo' && capi !== null && !sug.length && !msg && /*#__PURE__*/React.createElement("span", {
    className: "field-hint"
  }, "Nessun altro capocommessa con email disponibile."), aperto === 'persona' && q.trim().length >= 2 && !sug.length && !msg && /*#__PURE__*/React.createElement("span", {
    className: "field-hint"
  }, "Nessuna persona trovata.")), msg && /*#__PURE__*/React.createElement("div", {
    className: "copilot-err"
  }, msg));
};
var RiepilogoControllo = function RiepilogoControllo(_ref64) {
  var op = _ref64.op,
    controllo = _ref64.controllo,
    destinatari = _ref64.destinatari,
    onChangeExtra = _ref64.onChangeExtra;
  var blocchi = controllo.blocchi || [];
  var pezzi = new Set();
  blocchi.forEach(function (b) {
    return tokensOf(b.seriali).forEach(function (t) {
      return pezzi.add(t.toLowerCase());
    });
  });
  var nAnom = blocchi.reduce(function (n, b) {
    return n + b.anomalie.length;
  }, 0);
  var nAll = blocchi.reduce(function (n, b) {
    return n + b.anomalie.reduce(function (m, a) {
      return m + (a.allegati || []).length;
    }, 0);
  }, 0);
  var ripetuti = serialiMultiBlocco(blocchi);
  var senzaSup = STATI_SUPERFICIE.length ? blocchi.filter(function (b) {
    return !(b.stato_superficie || []).length;
  }).map(function (b, i) {
    return b.ordine || i + 1;
  }) : [];
  var scoperti = blocchi.map(function (b, i) {
    return {
      n: i + 1,
      sn: b.seriali_scoperti || []
    };
  }).filter(function (x) {
    return x.sn.length;
  });
  return /*#__PURE__*/React.createElement("div", {
    className: "riep"
  }, /*#__PURE__*/React.createElement("div", {
    className: "riep-kpi"
  }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("strong", null, blocchi.length), /*#__PURE__*/React.createElement("span", null, "Blocchi")), /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("strong", null, pezzi.size), /*#__PURE__*/React.createElement("span", null, "Pezzi")), /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("strong", null, nAnom), /*#__PURE__*/React.createElement("span", null, "Anomalie")), /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("strong", null, nAll), /*#__PURE__*/React.createElement("span", null, "Allegati"))), /*#__PURE__*/React.createElement("div", {
    className: "riep-mail"
  }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("strong", null, "OP ", op.id), " \xB7 fase ", /*#__PURE__*/React.createElement("strong", null, controllo.fase), controllo.operatore ? /*#__PURE__*/React.createElement(React.Fragment, null, " \xB7 operatore ", controllo.operatore) : null)), /*#__PURE__*/React.createElement("div", {
    className: "field-group"
  }, /*#__PURE__*/React.createElement("span", {
    className: "field-label"
  }, "Mail al capocommessa con il link di decisione"), /*#__PURE__*/React.createElement(DestinatariMail, {
    destinatari: destinatari,
    extra: controllo.destinatari_extra || [],
    onChange: onChangeExtra || function () {},
    disabled: !onChangeExtra
  })), ripetuti.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "riep-warn"
  }, "S/N in pi\xF9 blocchi (confermato in inserimento): ", ripetuti.slice(0, 10).map(function (r) {
    return "".concat(r.token, " \u2192 blocchi ").concat(r.blocchi.join(', '));
  }).join(' · '), ripetuti.length > 10 ? '…' : ''), senzaSup.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "riep-warn"
  }, "Stato superficie non indicato nei blocchi ", senzaSup.join(', '), "."), scoperti.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "riep-warn"
  }, "S/N senza nessuna anomalia (confermato in inserimento): ", scoperti.map(function (x) {
    return "blocco ".concat(x.n, " \u2192 ").concat(comprimiTokens(x.sn).join(', '));
  }).join(' · ')), blocchi.map(function (b, i) {
    return /*#__PURE__*/React.createElement("div", {
      className: "riep-blk",
      key: b.id
    }, /*#__PURE__*/React.createElement("div", {
      className: "riep-blk__head"
    }, /*#__PURE__*/React.createElement("div", {
      className: "blk-num"
    }, i + 1), /*#__PURE__*/React.createElement("div", {
      className: "blk-sn"
    }, b.seriale_label), (b.stato_superficie || []).map(function (s) {
      return /*#__PURE__*/React.createElement("span", {
        key: s,
        className: "pill pill-sup"
      }, s);
    }), /*#__PURE__*/React.createElement("span", {
      className: "blk-meta"
    }, "Fase ", b.fase)), /*#__PURE__*/React.createElement("ol", {
      className: "riep-list"
    }, b.anomalie.map(function (a, j) {
      return /*#__PURE__*/React.createElement("li", {
        key: a.local_id
      }, /*#__PURE__*/React.createElement("span", {
        className: "blk-item__n"
      }, j + 1), /*#__PURE__*/React.createElement("span", {
        className: "riep-list__txt"
      }, a.testo), /*#__PURE__*/React.createElement("span", {
        className: "riep-list__side"
      }, a.tutti === false && /*#__PURE__*/React.createElement("span", {
        className: "pill pill-parz",
        title: "Solo sui S/N: ".concat(a.seriale_label)
      }, "Solo ", a.seriale_label), /*#__PURE__*/React.createElement("span", {
        className: "blk-meta"
      }, codiceAnomalia(a.local_id)), (a.allegati || []).length > 0 && /*#__PURE__*/React.createElement("span", {
        className: "blk-item__att"
      }, "\uD83D\uDCCE ", a.allegati.length), /*#__PURE__*/React.createElement(StatoPill, {
        a: a
      })));
    })));
  }));
};

/* Blocco copiato da un altro OP -> editor: stessi S/N, stato superficie e testi. */
var editorDaClona = function editorDaClona(b) {
  return _objectSpread(_objectSpread({}, newEditor()), {}, {
    voci: _toConsumableArray(b.seriali || []),
    stati: (b.stato_superficie || []).filter(function (st) {
      return STATI_SUPERFICIE.includes(st);
    }),
    anomalie: (b.anomalie || []).map(function (a) {
      return _objectSpread(_objectSpread({}, newAnomalia()), {}, {
        testo: a.testo || '',
        tutti: a.tutti !== false,
        sel: a.tutti === false ? tokensOf(a.seriali || []) : [],
        origineId: a.origine_id,
        allegatiOrigine: a.allegati || 0,
        copiaAllegati: false,
        dett: dettDaServer(a.dettaglio, a.tipo_difetto_id)
      });
    }),
    attiva: -1,
    daClona: true
  });
};
var editorCorrenteBlocco = function editorCorrenteBlocco(ed) {
  return {
    seriali: ed.voci,
    stato_superficie: ed.stati,
    anomalie: ed.anomalie.filter(function (a) {
      return a.testo.trim() || a.origineId;
    }).map(function (a) {
      return {
        origine_id: a.origineId,
        testo: a.testo,
        tutti: a.tutti,
        seriali: a.sel,
        allegati: a.allegatiOrigine || 0,
        dettaglio: dettPayload(a.dett),
        tipo_difetto_id: a.dett ? a.dett.tipoDifettoId : null
      };
    })
  };
};

/* «Controlli da riprendere» su tutti gli OP, prima di scegliere l'OP: aperti (anche già
   salvati) e terminati da meno di 7 giorni con anomalie aperte, di chiunque, sugli OP
   dove puoi aprire segnalazioni. Controllo condiviso: con «Partecipa» lavorate insieme. */
var ControlliSospesi = function ControlliSospesi() {
  var _useState93 = useState([]),
    _useState94 = _slicedToArray(_useState93, 2),
    righe = _useState94[0],
    setRighe = _useState94[1];
  useEffect(function () {
    getJson(API.controlli_sospesi, 'Controlli da riprendere').then(function (j) {
      return setRighe(j.controlli || []);
    })["catch"](function () {});
  }, []);
  if (!righe.length) return null;
  var quando = function quando(iso) {
    return iso ? new Date(iso).toLocaleString('it-IT', {
      day: '2-digit',
      month: '2-digit',
      hour: '2-digit',
      minute: '2-digit'
    }) : '';
  };
  var plur = function plur(n, s, p) {
    return "".concat(n, " ").concat(n === 1 ? s : p);
  };
  var cosa = function cosa(r) {
    return [r.terminato ? "terminato \xB7 ".concat(plur(r.anomalie_aperte, 'anomalia aperta', 'anomalie aperte')) : '', r.blocchi ? plur(r.blocchi, 'blocco salvato', 'blocchi salvati') : 'nessun blocco salvato', r.anomalie_in_bozza ? "".concat(plur(r.anomalie_in_bozza, 'anomalia scritta', 'anomalie scritte'), " da salvare") : '', r.blocchi_da_copiare ? plur(r.blocchi_da_copiare, 'blocco da copiare', 'blocchi da copiare') : '', r.da_notificare ? "".concat(plur(r.da_notificare, 'anomalia', 'anomalie'), " non ancora comunicat").concat(r.da_notificare === 1 ? 'a' : 'e') : ''].filter(Boolean).join(' · ');
  };
  var etichetta = function etichetta(r) {
    return r.terminato ? 'Apri e modifica' : r.partecipo ? 'Riprendi' : 'Partecipa';
  };
  return /*#__PURE__*/React.createElement("div", {
    className: "step-card sospesi-card"
  }, /*#__PURE__*/React.createElement("div", {
    className: "resume-box"
  }, /*#__PURE__*/React.createElement(Sezione, {
    id: "sospesi",
    titolo: "Controlli da riprendere (".concat(righe.length, ")"),
    className: "sez-corpo"
  }, /*#__PURE__*/React.createElement("div", {
    className: "field-hint"
  }, "Su tutti gli OP dove puoi aprire segnalazioni. Con \xABPartecipa\xBB lavori insieme a chi c\u2019\xE8 gi\xE0: ognuno scrive il suo blocco di S/N e i blocchi salvati compaiono a tutti."), righe.map(function (r) {
    return /*#__PURE__*/React.createElement("div", {
      key: r.id,
      className: "resume-row"
    }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("strong", null, "OP ", r.op_id), r.op_nuovo ? ' (nuovo, in creazione)' : '', " \xB7 fase ", r.fase, /*#__PURE__*/React.createElement("div", {
      className: "sospesi-meta"
    }, /*#__PURE__*/React.createElement("span", {
      className: "sospesi-chi"
    }, (r.persone || []).filter(Boolean).join(', ') || r.operatore), " \xB7 ", cosa(r), " \xB7 ultimo aggiornamento ", quando(r.ultimo_at), r.mia_bozza ? ' · hai un blocco in scrittura' : '')), /*#__PURE__*/React.createElement("a", {
      className: "btn-outline",
      href: "".concat(window.location.pathname, "?controllo=").concat(r.id)
    }, etichetta(r)));
  }))));
};

/* Chi lavora sul controllo condiviso: presente adesso, sta scrivendo un blocco. */
var Partecipanti = function Partecipanti(_ref65) {
  var lista = _ref65.lista;
  var persone = (lista || []).filter(function (p) {
    return p.nome || p.mio;
  });
  if (persone.length < 2) return null;
  return /*#__PURE__*/React.createElement("div", {
    className: "ctl-persone",
    "aria-label": "Chi lavora su questo controllo"
  }, /*#__PURE__*/React.createElement("span", {
    className: "field-label"
  }, "Insieme a te"), persone.filter(function (p) {
    return !p.mio;
  }).map(function (p, i) {
    return /*#__PURE__*/React.createElement("span", {
      key: i,
      className: "ctl-persona".concat(p.presente ? ' is-on' : ''),
      title: p.scrive && p.seriali.length ? "Sta scrivendo un blocco con: ".concat(p.seriali.join(', ')) : p.presente ? 'Ha la pagina aperta' : 'Non collegato adesso'
    }, /*#__PURE__*/React.createElement("i", {
      "aria-hidden": "true"
    }), p.nome, p.scrive ? ' · scrive' : '');
  }));
};
var Step2Controllo = function Step2Controllo(_ref66) {
  var op = _ref66.op,
    onBack = _ref66.onBack,
    onDone = _ref66.onDone,
    clona = _ref66.clona,
    onOpCreato = _ref66.onOpCreato,
    riprendiId = _ref66.riprendiId,
    onCambiaOp = _ref66.onCambiaOp;
  // OP nuovo non ancora creato: nasce con il primo «Salva blocco»; uscendo prima non resta niente.
  var opRef = useRef(op);
  var daCreare = !!op.daCreare;
  var _useState95 = useState(true),
    _useState96 = _slicedToArray(_useState95, 2),
    loading = _useState96[0],
    setLoading = _useState96[1];
  var _useState97 = useState(null),
    _useState98 = _slicedToArray(_useState97, 2),
    controllo = _useState98[0],
    setControllo = _useState98[1];
  var _useState99 = useState([]),
    _useState100 = _slicedToArray(_useState99, 2),
    riprendibili = _useState100[0],
    setRiprendibili = _useState100[1];
  // Controllo di un collega del gruppo qualità aperto in lettura: si prosegue solo
  // dopo «Prendi in carico» (mai in automatico: il link del promemoria non lo ruba).
  var _useState101 = useState(null),
    _useState102 = _slicedToArray(_useState101, 2),
    daPrendere = _useState102[0],
    setDaPrendere = _useState102[1];
  var _useState103 = useState([]),
    _useState104 = _slicedToArray(_useState103, 2),
    fasiNote = _useState104[0],
    setFasiNote = _useState104[1];
  // Fasi già finite (tutto chiuso) e caporeparto della fase («» = quello dell'OP).
  var _useState105 = useState([]),
    _useState106 = _slicedToArray(_useState105, 2),
    finite = _useState106[0],
    setFinite = _useState106[1];
  var _useState107 = useState(''),
    _useState108 = _slicedToArray(_useState107, 2),
    car = _useState108[0],
    setCar = _useState108[1];
  var _useState109 = useState(clona ? clona.fase || '' : ''),
    _useState110 = _slicedToArray(_useState109, 2),
    fase = _useState110[0],
    setFase = _useState110[1];
  // Blocchi copiati non ancora caricati nell'editor (in ordine).
  var _useState111 = useState(clona ? clona.blocchi : []),
    _useState112 = _slicedToArray(_useState111, 2),
    coda = _useState112[0],
    setCoda = _useState112[1];
  var editorDopo = function editorDopo(codaAttuale) {
    if (!codaAttuale.length) return newEditor();
    setCoda(codaAttuale.slice(1));
    return editorDaClona(codaAttuale[0]);
  };
  var _useState113 = useState(false),
    _useState114 = _slicedToArray(_useState113, 2),
    editingFase = _useState114[0],
    setEditingFase = _useState114[1];
  var _useState115 = useState(newEditor()),
    _useState116 = _slicedToArray(_useState115, 2),
    editor = _useState116[0],
    setEditor = _useState116[1];
  var _useState117 = useState(false),
    _useState118 = _slicedToArray(_useState117, 2),
    saving = _useState118[0],
    setSaving = _useState118[1];
  // Cambio OP dalla barra in alto: null | { busy, err }.
  var _useState119 = useState(null),
    _useState120 = _slicedToArray(_useState119, 2),
    cambioOp = _useState120[0],
    setCambioOp = _useState120[1];
  var _useState121 = useState(''),
    _useState122 = _slicedToArray(_useState121, 2),
    error = _useState122[0],
    setError = _useState122[1];
  var _useState123 = useState(''),
    _useState124 = _slicedToArray(_useState123, 2),
    notice = _useState124[0],
    setNotice = _useState124[1];
  var _useState125 = useState(''),
    _useState126 = _slicedToArray(_useState125, 2),
    attachErr = _useState126[0],
    setAttachErr = _useState126[1];
  var _useState127 = useState(false),
    _useState128 = _slicedToArray(_useState127, 2),
    confirmTermina = _useState128[0],
    setConfirmTermina = _useState128[1];
  var _useState129 = useState(null),
    _useState130 = _slicedToArray(_useState129, 2),
    esito = _useState130[0],
    setEsito = _useState130[1];
  var _useState131 = useState(false),
    _useState132 = _slicedToArray(_useState131, 2),
    riepilogo = _useState132[0],
    setRiepilogo = _useState132[1];
  var _useState133 = useState(null),
    _useState134 = _slicedToArray(_useState133, 2),
    destinatari = _useState134[0],
    setDestinatari = _useState134[1];
  var _useState135 = useState([]),
    _useState136 = _slicedToArray(_useState135, 2),
    extraAvvio = _useState136[0],
    setExtraAvvio = _useState136[1];
  var _useState137 = useState(''),
    _useState138 = _slicedToArray(_useState137, 2),
    bozzaAt = _useState138[0],
    setBozzaAt = _useState138[1];
  var bozzaRef = useRef({
    salvata: false,
    pending: null
  });
  var _useState139 = useState(null),
    _useState140 = _slicedToArray(_useState139, 2),
    confirmRipetuti = _useState140[0],
    setConfirmRipetuti = _useState140[1];
  var _useState141 = useState({
      seriali: [],
      dettagli: {}
    }),
    _useState142 = _slicedToArray(_useState141, 2),
    serialiAperti = _useState142[0],
    setSerialiAperti = _useState142[1];
  var _useState143 = useState({
      key: '',
      loading: false,
      sug: null,
      err: ''
    }),
    _useState144 = _slicedToArray(_useState143, 2),
    copilot = _useState144[0],
    setCopilot = _useState144[1];
  var snRef = useRef(null);
  // Selezione dei S/N di un'anomalia trascinando sui chip: { anomalia, mode, last }.
  var snDragRef = useRef(null);
  useEffect(function () {
    var fine = function fine() {
      snDragRef.current = null;
    };
    window.addEventListener('pointerup', fine);
    window.addEventListener('pointercancel', fine);
    return function () {
      window.removeEventListener('pointerup', fine);
      window.removeEventListener('pointercancel', fine);
    };
  }, []);
  var impostaSeriali = function impostaSeriali(i, lista, accendi) {
    return setEditor(function (prev) {
      return _objectSpread(_objectSpread({}, prev), {}, {
        anomalie: prev.anomalie.map(function (x, idx) {
          if (idx !== i) return x;
          var chiavi = new Set(lista.map(function (t) {
            return t.toLowerCase();
          }));
          var resto = x.sel.filter(function (s) {
            return !chiavi.has(s.toLowerCase());
          });
          return _objectSpread(_objectSpread({}, x), {}, {
            sel: accendi ? [].concat(_toConsumableArray(resto), _toConsumableArray(lista)) : resto
          });
        })
      });
    });
  };
  var isBenestare = String(op.stato || '').toLowerCase().includes('benestare');
  var loadSerialiAperti = function loadSerialiAperti() {
    if (!op || !op.id || opRef.current.daCreare) return;
    fetch("".concat(API.seriali_op, "?op_id=").concat(encodeURIComponent(op.id)), {
      credentials: 'same-origin'
    }).then(function (r) {
      return r.ok ? r.json() : {
        seriali: [],
        dettagli: {}
      };
    }).then(function (d) {
      return setSerialiAperti({
        seriali: Array.isArray(d.seriali) ? d.seriali : [],
        dettagli: d.dettagli || {}
      });
    })["catch"](function () {});
  };
  useEffect(function () {
    if (riprendiId) riprendi({
      id: riprendiId
    });
    if (opRef.current.daCreare) {
      // OP non ancora creato: destinatari dai nomi scritti, e i controlli lasciati in
      // bozza sullo stesso OP nuovo (per «Riprendi»).
      var benestare = !!opRef.current.daCreare.collaudo_benestare;
      setDestinatari({
        to: benestare ? op.car : op.capo,
        cc: benestare ? op.capo : op.car
      });
      var vivo = true;
      getJson("".concat(API.controlli, "?op_id=").concat(encodeURIComponent(op.id)), 'Controlli in corso').then(function (j) {
        if (vivo) {
          setRiprendibili(j.controlli || []);
          setFasiNote(j.fasi || []);
          setFinite(j.finite || []);
        }
      })["catch"](function () {})["finally"](function () {
        return vivo && setLoading(false);
      });
      return function () {
        vivo = false;
      };
    }
    var alive = true;
    getJson("".concat(API.controlli, "?op_id=").concat(encodeURIComponent(op.id)), 'Controlli in corso').then(function (j) {
      if (!alive) return;
      setRiprendibili(j.controlli || []);
      setFasiNote(j.fasi || []);
      setFinite(j.finite || []);
    })["catch"](function (e) {
      return alive && setError(e.message);
    })["finally"](function () {
      return alive && setLoading(false);
    });
    loadSerialiAperti();
    return function () {
      alive = false;
    };
  }, [op.id]);

  // Chi riceverà la mail: in copia il caporeparto scelto per questa fase.
  var avviato = !!controllo;
  useEffect(function () {
    if (avviato || opRef.current.daCreare) return undefined;
    var alive = true;
    getJson("".concat(API.controllo_destinatari, "?op_id=").concat(encodeURIComponent(op.id)).concat(car ? "&car=".concat(encodeURIComponent(car)) : ''), 'Destinatari mail').then(function (j) {
      return alive && setDestinatari(j.destinatari || {
        to: '',
        cc: ''
      });
    })["catch"](function (e) {
      if (!alive) return;
      setDestinatari({
        to: '',
        cc: ''
      });
      if (car) setError(e.message);
    });
    return function () {
      alive = false;
    };
  }, [op.id, car, avviato]);

  // Avviso se si chiude la pagina con un blocco non salvato o una mail «a fine controllo» in sospeso.
  useEffect(function () {
    var handler = function handler(e) {
      var pendingMail = controllo && controllo.mail_mode === 'fine' && controllo.da_notificare > 0 && !controllo.terminato;
      if (editorDirty(editor) || pendingMail) {
        e.preventDefault();
        e.returnValue = '';
      }
    };
    window.addEventListener('beforeunload', handler);
    return function () {
      return window.removeEventListener('beforeunload', handler);
    };
  }, [editor, controllo]);
  var addFiles = function addFiles(index, rawFiles, fromClipboard) {
    var named = fromClipboard ? nameClipboardFiles(rawFiles) : rawFiles;
    var _validateFiles = validateFiles(named),
      ok = _validateFiles.ok,
      errors = _validateFiles.errors;
    setAttachErr(errors.join(' · '));
    if (!ok.length) return;
    setEditor(function (prev) {
      // Incolla senza un'anomalia aperta: va all'ultima ancora modificabile.
      var idx = index === null ? prev.attiva : index;
      if (idx < 0) idx = prev.anomalie.map(function (a) {
        return !a.gestita;
      }).lastIndexOf(true);
      if (idx < 0 || !prev.anomalie[idx] || prev.anomalie[idx].gestita) return prev;
      return _objectSpread(_objectSpread({}, prev), {}, {
        attiva: idx,
        anomalie: prev.anomalie.map(function (a, i) {
          if (i !== idx) return a;
          var next = _toConsumableArray(a.files);
          ok.forEach(function (f) {
            if (!next.some(function (x) {
              return x.name === f.name && x.size === f.size && x.lastModified === f.lastModified;
            })) next.push(f);
          });
          return _objectSpread(_objectSpread({}, a), {}, {
            files: next
          });
        })
      });
    });
  };

  // Ctrl+V di immagini (screenshot, foto copiate) ovunque nella pagina: va all'anomalia aperta.
  useEffect(function () {
    if (!controllo) return undefined;
    var onPaste = function onPaste(e) {
      if (e.defaultPrevented) return; // già gestito (es. riquadro «Incolla dal report»)
      var items = Array.from(e.clipboardData && e.clipboardData.items || []);
      var files = items.filter(function (it) {
        return it.kind === 'file';
      }).map(function (it) {
        return it.getAsFile();
      }).filter(Boolean);
      if (!files.length) return;
      // Testo copiato da Word/Outlook porta con sé anche un'immagine: in un campo di
      // testo vince il testo.
      var inText = e.target && /^(TEXTAREA|INPUT)$/.test(e.target.tagName);
      if (inText && items.some(function (it) {
        return it.kind === 'string' && it.type === 'text/plain';
      })) return;
      e.preventDefault();
      addFiles(null, files, true);
    };
    document.addEventListener('paste', onPaste);
    return function () {
      return document.removeEventListener('paste', onPaste);
    };
  }, [controllo]);

  // Fase scritta a mano uguale a una proposta (maiuscole/spazi a parte): si salva con la grafia proposta.
  var faseNormale = function faseNormale(t) {
    var v = String(t || '').trim().replace(/\s+/g, ' ');
    var k = v.toLowerCase();
    return fasiNote.find(function (f) {
      return String(f).trim().replace(/\s+/g, ' ').toLowerCase() === k;
    }) || v;
  };
  var apriControllo = /*#__PURE__*/function () {
    var _ref67 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee12() {
      var j, _t1;
      return _regenerator().w(function (_context12) {
        while (1) switch (_context12.p = _context12.n) {
          case 0:
            if (fase.trim()) {
              _context12.n = 1;
              break;
            }
            setError('Indica la fase del controllo.');
            return _context12.a(2);
          case 1:
            setError('');
            setSaving(true);
            _context12.p = 2;
            _context12.n = 3;
            return postJson(API.controllo_apri, opRef.current.daCreare ? {
              op_id: op.id,
              op_nuovo: opRef.current.daCreare,
              fase: faseNormale(fase),
              car: car,
              mail_mode: 'fine',
              destinatari_extra: extraAvvio
            } : {
              op_id: op.id,
              op_item_id: op.item_id,
              fase: faseNormale(fase),
              car: car,
              mail_mode: 'fine',
              destinatari_extra: extraAvvio
            }, 'Avvio controllo');
          case 3:
            j = _context12.v;
            setControllo(j.controllo);
            setEditor(editorDopo(coda));
            if (coda.length) setNotice("Caricato il primo dei ".concat(coda.length, " blocchi copiati: controlla S/N e testi, poi \xABSalva blocco\xBB."));
            setTimeout(function () {
              return snRef.current && snRef.current.focus();
            }, 50);
            _context12.n = 5;
            break;
          case 4:
            _context12.p = 4;
            _t1 = _context12.v;
            setError(_t1.message);
          case 5:
            _context12.p = 5;
            setSaving(false);
            return _context12.f(5);
          case 6:
            return _context12.a(2);
        }
      }, _callee12, null, [[2, 4, 5, 6]]);
    }));
    return function apriControllo() {
      return _ref67.apply(this, arguments);
    };
  }();
  var riprendi = /*#__PURE__*/function () {
    var _ref68 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee13(c) {
      var j, daRiaprire, _t10;
      return _regenerator().w(function (_context13) {
        while (1) switch (_context13.p = _context13.n) {
          case 0:
            setSaving(true);
            setError('');
            _context13.p = 1;
            _context13.n = 2;
            return getJson(urlFor(API.controllo_dettaglio, c.id), 'Ripresa controllo');
          case 2:
            j = _context13.v;
            // Di un collega, o terminato con anomalie aperte (si riapre): prima la conferma nel riquadro.
            daRiaprire = j.controllo.terminato && anomalieAperte(j.controllo) > 0;
            if (!(j.controllo.terminato && !daRiaprire && j.mio === false)) {
              _context13.n = 3;
              break;
            }
            setError('Il controllo è terminato e tutte le sue anomalie sono chiuse: apri un controllo nuovo.');
            return _context13.a(2);
          case 3:
            if (!(j.mio === false || daRiaprire)) {
              _context13.n = 4;
              break;
            }
            setDaPrendere(_objectSpread(_objectSpread({}, j.controllo), {}, {
              mio: j.mio !== false
            }));
            return _context13.a(2);
          case 4:
            applicaRipresa(j);
            _context13.n = 6;
            break;
          case 5:
            _context13.p = 5;
            _t10 = _context13.v;
            setError(_t10.message);
          case 6:
            _context13.p = 6;
            setSaving(false);
            return _context13.f(6);
          case 7:
            return _context13.a(2);
        }
      }, _callee13, null, [[1, 5, 6, 7]]);
    }));
    return function riprendi(_x15) {
      return _ref68.apply(this, arguments);
    };
  }();
  var prendiInCarico = /*#__PURE__*/function () {
    var _ref69 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee14() {
      var j, msg, _t11;
      return _regenerator().w(function (_context14) {
        while (1) switch (_context14.p = _context14.n) {
          case 0:
            if (daPrendere) {
              _context14.n = 1;
              break;
            }
            return _context14.a(2);
          case 1:
            setSaving(true);
            setError('');
            _context14.p = 2;
            _context14.n = 3;
            return postJson(urlFor(API.controllo_prendi, daPrendere.id), {}, 'Presa in carico');
          case 3:
            j = _context14.v;
            setDaPrendere(null);
            applicaRipresa(j);
            msg = daPrendere.terminato ? 'Controllo riaperto: aggiungi i seriali rimasti con un blocco nuovo, poi «Termina controllo».' : "Partecipi al controllo di ".concat(daPrendere.operatore, ": scrivi il tuo blocco di S/N, i blocchi salvati compaiono a tutti.");
            setNotice(function (prev) {
              return "".concat(msg, " ").concat(prev || '').trim();
            });
            _context14.n = 5;
            break;
          case 4:
            _context14.p = 4;
            _t11 = _context14.v;
            setError(_t11.message);
          case 5:
            _context14.p = 5;
            setSaving(false);
            return _context14.f(5);
          case 6:
            return _context14.a(2);
        }
      }, _callee14, null, [[2, 4, 5, 6]]);
    }));
    return function prendiInCarico() {
      return _ref69.apply(this, arguments);
    };
  }();
  var applicaRipresa = function applicaRipresa(j) {
    {
      setControllo(j.controllo);
      setDestinatari(j.destinatari || null);
      setFase(j.controllo.fase);
      var bz = j.controllo.bozza;
      // Blocchi copiati ancora da caricare: tornano in coda come erano.
      var codaBozza = bz && Array.isArray(bz.coda) ? bz.coda : null;
      if (codaBozza) setCoda(codaBozza);
      if (bozzaPiena(bz)) {
        setEditor(editorDaBozza(bz, j.controllo.blocchi));
        bozzaRef.current.salvata = true;
        setBozzaAt(j.controllo.bozza_at || '');
        var allegati = (bz.anomalie || []).reduce(function (n, a) {
          return n + (a.allegati || 0);
        }, 0);
        setNotice('Ripristinato il blocco in scrittura (salvato in automatico).' + (allegati ? " Gli allegati non si salvano in bozza: ricarica ".concat(allegati === 1 ? 'il file' : "i ".concat(allegati, " file"), ".") : ''));
      } else {
        setEditor(editorDopo(codaBozza || coda));
        if (codaBozza && codaBozza.length) setNotice("Ripresi i blocchi copiati: ".concat(codaBozza.length === 1 ? 'ne resta 1' : "ne restano ".concat(codaBozza.length), " da caricare."));
      }
    }
  };

  // Salvataggio automatico del blocco in scrittura: 1,5 s dopo l'ultima modifica.
  // Un blocco vuoto cancella la bozza; il salvataggio del blocco la svuota lato server.
  var inviaBozza = function inviaBozza(body, keepalive) {
    return fetch(urlFor(API.controllo_bozza, controllo.id), {
      method: 'POST',
      credentials: 'same-origin',
      keepalive: !!keepalive,
      headers: {
        'Content-Type': 'application/json',
        'X-CSRFToken': getCsrf()
      },
      body: JSON.stringify(body)
    });
  };
  useEffect(function () {
    if (!controllo || !controllo.id || controllo.terminato || riepilogo || saving) return undefined;
    var dirty = editorDirty(editor) || coda.length > 0;
    if (!dirty && !bozzaRef.current.salvata) {
      bozzaRef.current.pending = null;
      return undefined;
    }
    var body = {
      bozza: dirty ? _objectSpread(_objectSpread({}, editorDirty(editor) ? bozzaDa(editor) : {}), coda.length ? {
        coda: coda
      } : {}) : {}
    };
    bozzaRef.current.pending = body;
    var t = setTimeout(function () {
      inviaBozza(body).then(function (r) {
        return r.ok ? r.json() : null;
      }).then(function (j) {
        if (!j) return;
        bozzaRef.current.salvata = dirty;
        if (bozzaRef.current.pending === body) bozzaRef.current.pending = null;
        setBozzaAt(dirty ? j.bozza_at || '' : '');
      })["catch"](function () {});
    }, 1500);
    return function () {
      return clearTimeout(t);
    };
  }, [editor, coda, controllo && controllo.id, riepilogo, saving]);
  // Chiudendo la pagina prima dei 1,5 s parte comunque l'ultima bozza.
  useEffect(function () {
    if (!controllo) return undefined;
    var flush = function flush() {
      var b = bozzaRef.current.pending;
      if (b) {
        bozzaRef.current.pending = null;
        inviaBozza(b, true)["catch"](function () {});
      }
    };
    window.addEventListener('pagehide', flush);
    return function () {
      return window.removeEventListener('pagehide', flush);
    };
  }, [controllo && controllo.id]);

  // Controllo condiviso: ogni 8 s si rileggono i blocchi salvati dagli altri e chi sta
  // scrivendo. Il blocco in scrittura non si tocca mai.
  var terminatoVisto = useRef(false);
  useEffect(function () {
    if (!controllo || !controllo.id || controllo.terminato || riepilogo) return undefined;
    var vivo = true;
    var t = setInterval(function () {
      if (document.hidden) return;
      getJson("".concat(urlFor(API.controllo_dettaglio, controllo.id), "?vivo=1"), 'Aggiornamento controllo').then(function (j) {
        if (!vivo || !j || !j.controllo) return;
        var c = j.controllo;
        setControllo(function (prev) {
          return prev && prev.id === c.id ? _objectSpread(_objectSpread({}, prev), {}, {
            blocchi: c.blocchi,
            partecipanti: c.partecipanti,
            terminato: c.terminato,
            da_notificare: c.da_notificare,
            fase: c.fase,
            ultima_mail_at: c.ultima_mail_at
          }) : prev;
        });
        if (c.terminato && !terminatoVisto.current) {
          terminatoVisto.current = true;
          setNotice('Un altro partecipante ha terminato il controllo e la mail al capocommessa è partita. Se avevi un blocco non salvato resta in bozza: riapri il controllo dall’OP per salvarlo.');
        }
      })["catch"](function () {});
    }, 8000);
    return function () {
      vivo = false;
      clearInterval(t);
    };
  }, [controllo && controllo.id, controllo && controllo.terminato, riepilogo]);
  var salvaImpostazioni = /*#__PURE__*/function () {
    var _ref70 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee15(patch) {
      var j, _t12;
      return _regenerator().w(function (_context15) {
        while (1) switch (_context15.p = _context15.n) {
          case 0:
            setError('');
            _context15.p = 1;
            _context15.n = 2;
            return postJson(urlFor(API.controllo_impostazioni, controllo.id), patch, 'Impostazioni controllo');
          case 2:
            j = _context15.v;
            setControllo(function (prev) {
              return _objectSpread(_objectSpread({}, prev), {}, {
                fase: j.controllo.fase,
                car: j.controllo.car,
                mail_mode: j.controllo.mail_mode,
                destinatari_extra: j.controllo.destinatari_extra || []
              });
            });
            if (j.destinatari) setDestinatari(j.destinatari);
            if (patch.fase) setEditingFase(false);
            _context15.n = 4;
            break;
          case 3:
            _context15.p = 3;
            _t12 = _context15.v;
            setError(_t12.message);
          case 4:
            return _context15.a(2);
        }
      }, _callee15, null, [[1, 3]]);
    }));
    return function salvaImpostazioni(_x16) {
      return _ref70.apply(this, arguments);
    };
  }();

  // Descrizione dell'anomalia aperta: i simboli finiscono qui se nessun altro campo ha il cursore.
  var testoRef = useRef(null);
  var updAnomalia = function updAnomalia(i, patch) {
    return setEditor(function (prev) {
      return _objectSpread(_objectSpread({}, prev), {}, {
        anomalie: prev.anomalie.map(function (a, idx) {
          return idx === i ? _objectSpread(_objectSpread({}, a), patch) : a;
        })
      });
    });
  };
  var nuovaAnomalia = function nuovaAnomalia() {
    return setEditor(function (prev) {
      // L'ultima anomalia vuota si riusa invece di aggiungerne un'altra. Una misura del report non ha
      // testo ma non è vuota: riusarla metteva la descrizione nuova sopra la misura di un'altra quota.
      var last = prev.anomalie[prev.anomalie.length - 1];
      if (last && !anomaliaPiena(last)) return _objectSpread(_objectSpread({}, prev), {}, {
        attiva: prev.anomalie.length - 1
      });
      return _objectSpread(_objectSpread({}, prev), {}, {
        anomalie: [].concat(_toConsumableArray(prev.anomalie), [newAnomalia()]),
        attiva: prev.anomalie.length
      });
    });
  };

  // Elimina / Taglia su un'anomalia già salvata: {key, tipo: 'elimina'|'taglia', busy, err}.
  var _useState145 = useState(null),
    _useState146 = _slicedToArray(_useState145, 2),
    azAnom = _useState146[0],
    setAzAnom = _useState146[1];
  var puoAgireSu = function puoAgireSu(a) {
    return !!(a.localId && !a.gestita && a.modificabile && window._AP_ME && a.autoreId === window._AP_ME);
  };
  var dopoAzioneAnom = /*#__PURE__*/function () {
    var _ref71 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee16(a, messaggio) {
      var fresh, fb;
      return _regenerator().w(function (_context16) {
        while (1) switch (_context16.n) {
          case 0:
            _context16.n = 1;
            return getJson(urlFor(API.controllo_dettaglio, controllo.id), 'Aggiornamento controllo');
          case 1:
            fresh = _context16.v;
            setControllo(fresh.controllo);
            fb = (fresh.controllo.blocchi || []).find(function (b) {
              return b.id === editor.bloccoId;
            });
            setEditor(function (prev) {
              if (!fb) return newEditor();
              var fa = (fb.anomalie || []).find(function (x) {
                return x.local_id === a.localId;
              });
              var anomalie = fa ? prev.anomalie.map(function (x) {
                return x.key === a.key ? _objectSpread(_objectSpread({}, x), {}, {
                  tutti: fa.tutti !== false,
                  sel: fa.tutti === false ? tokensOf(fa.seriali) : []
                }) : x;
              }) : prev.anomalie.filter(function (x) {
                return x.key !== a.key;
              });
              return _objectSpread(_objectSpread({}, prev), {}, {
                anomalie: anomalie.length ? anomalie : [newAnomalia()],
                attiva: -1
              });
            });
            setAzAnom(null);
            setNotice(messaggio);
          case 2:
            return _context16.a(2);
        }
      }, _callee16);
    }));
    return function dopoAzioneAnom(_x17, _x18) {
      return _ref71.apply(this, arguments);
    };
  }();
  var eliminaAnomalia = /*#__PURE__*/function () {
    var _ref72 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee17(a) {
      var _t13;
      return _regenerator().w(function (_context17) {
        while (1) switch (_context17.p = _context17.n) {
          case 0:
            setAzAnom({
              key: a.key,
              tipo: 'elimina',
              busy: true,
              err: ''
            });
            _context17.p = 1;
            _context17.n = 2;
            return postJson(API.elimina, {
              local_id: a.localId
            }, 'Elimina anomalia');
          case 2:
            _context17.n = 3;
            return dopoAzioneAnom(a, "Anomalia ".concat(codiceAnomalia(a.localId), " eliminata."));
          case 3:
            _context17.n = 5;
            break;
          case 4:
            _context17.p = 4;
            _t13 = _context17.v;
            setAzAnom({
              key: a.key,
              tipo: 'elimina',
              busy: false,
              err: _t13.message
            });
          case 5:
            return _context17.a(2);
        }
      }, _callee17, null, [[1, 4]]);
    }));
    return function eliminaAnomalia(_x19) {
      return _ref72.apply(this, arguments);
    };
  }();
  var tagliaFatta = /*#__PURE__*/function () {
    var _ref73 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee18(a, j) {
      var _t14;
      return _regenerator().w(function (_context18) {
        while (1) switch (_context18.p = _context18.n) {
          case 0:
            _context18.p = 0;
            _context18.n = 1;
            return dopoAzioneAnom(a, "Anomalia ".concat(codiceAnomalia(a.localId), ": ").concat(j.nota || 'spostata', "."));
          case 1:
            _context18.n = 3;
            break;
          case 2:
            _context18.p = 2;
            _t14 = _context18.v;
            setAzAnom(null);
            setError(_t14.message);
          case 3:
            return _context18.a(2);
        }
      }, _callee18, null, [[0, 2]]);
    }));
    return function tagliaFatta(_x20, _x21) {
      return _ref73.apply(this, arguments);
    };
  }();

  /* Righe spuntate nel pannello del report CMM -> un'anomalia ciascuna, sul S/N del report
     (aggiunto al blocco se manca). Le anomalie già scritte restano sui seriali di prima. */
  var _useState147 = useState(false),
    _useState148 = _slicedToArray(_useState147, 2),
    reportPdfAperto = _useState148[0],
    setReportPdfAperto = _useState148[1];
  var inserisciDaReport = function inserisciDaReport(tutteLeScelte) {
    // Lo stesso S/N scritto in un altro modo nel report («SN5025» / «LCN05025») resta quello del blocco.
    var tokBlocco = tokensOf(editor.voci);
    var esatti = new Set(tokBlocco.map(function (t) {
      return t.toLowerCase();
    }));
    var ricondotti = new Set();
    var conSn = tutteLeScelte.map(function (s) {
      var sn = String(s.seriale || '').trim();
      if (!sn || esatti.has(sn.toLowerCase())) return s;
      var suo = serialeEquivalente(sn, tokBlocco);
      if (!suo) return s;
      ricondotti.add("".concat(sn, " \u2192 ").concat(suo));
      return _objectSpread(_objectSpread({}, s), {}, {
        seriale: suo
      });
    });
    // Le quote già inserite in questo controllo (stesso S/N, stessa caratteristica, stesso valore) non si ripetono.
    var presenti = new Set();
    editor.anomalie.forEach(function (a) {
      return misureReport(a).forEach(function (m) {
        return serialiDi(a, tokBlocco).forEach(function (t) {
          return presenti.add(chiaveMisura(t, m));
        });
      });
    });
    (controllo && controllo.blocchi || []).filter(function (b) {
      return b.id !== editor.bloccoId;
    }).forEach(function (b) {
      return (b.anomalie || []).forEach(function (a) {
        var sn = a.tutti !== false ? tokensOf(b.seriali) : tokensOf(a.seriali);
        misureReport({
          dett: a.dettaglio
        }).forEach(function (m) {
          return sn.forEach(function (t) {
            return presenti.add(chiaveMisura(t, m));
          });
        });
      });
    });
    var scelte = conSn.filter(function (s) {
      var sn = String(s.seriale || '').trim();
      if (!sn || !daReport(s.misura)) return true;
      var k = chiaveMisura(sn, s.misura);
      if (presenti.has(k)) return false;
      presenti.add(k);
      return true;
    });
    var saltate = conSn.length - scelte.length;
    var note = (saltate ? " ".concat(saltate === 1 ? 'Una quota era già inserita: saltata.' : "".concat(saltate, " quote erano gi\xE0 inserite: saltate.")) : '') + (ricondotti.size ? " S/N del report ricondotti a quelli del blocco: ".concat(_toConsumableArray(ricondotti).slice(0, 6).join(', ')).concat(ricondotti.size > 6 ? '…' : '', ".") : '');
    if (!scelte.length) {
      setReportPdfAperto(false);
      setNotice("Nessuna anomalia inserita.".concat(note));
      return;
    }
    setEditor(function (prev) {
      var tok = tokensOf(prev.voci);
      var perChiave = new Map(tok.map(function (t) {
        return [t.toLowerCase(), t];
      }));
      var nuoviSn = [];
      scelte.forEach(function (s) {
        var k = String(s.seriale || '').trim().toLowerCase();
        if (k && !perChiave.has(k)) {
          perChiave.set(k, s.seriale.trim());
          nuoviSn.push(s.seriale.trim());
        }
      });
      var totale = tok.length + nuoviSn.length;
      var tenute = prev.anomalie.filter(anomaliaPiena).map(function (a) {
        return nuoviSn.length && tok.length && a.tutti && !a.gestita ? _objectSpread(_objectSpread({}, a), {}, {
          tutti: false,
          sel: _toConsumableArray(tok)
        }) : a;
      });
      var nuove = scelte.map(function (_ref74) {
        var seriale = _ref74.seriale,
          misura = _ref74.misura;
        var sn = perChiave.get(String(seriale || '').trim().toLowerCase());
        var car = misura.car,
          nome = misura.nome,
          modo = misura.modo,
          nom = misura.nom,
          a = misura.a,
          b = misura.b,
          ril = misura.ril,
          dove = misura.dove,
          cmm = misura.cmm;
        return _objectSpread(_objectSpread({}, newAnomalia()), {}, {
          tutti: !sn || totale <= 1,
          sel: sn && totale > 1 ? [sn] : [],
          // «cmm»: legame con la quota del report (solo per i report letti dalla cartella dei report CMM)
          dett: _objectSpread(_objectSpread({}, emptyDett()), {}, {
            tipo: 'misura',
            misure: [_objectSpread(_objectSpread({}, emptyMisura()), {}, {
              car: car,
              nome: nome,
              modo: modo,
              nom: nom,
              a: a,
              b: b,
              ril: ril,
              dove: dove
            }, cmm ? {
              cmm: cmm
            } : {})]
          })
        });
      });
      return _objectSpread(_objectSpread({}, prev), {}, {
        voci: [].concat(_toConsumableArray(prev.voci), nuoviSn),
        anomalie: [].concat(_toConsumableArray(tenute), _toConsumableArray(nuove)),
        attiva: -1,
        confermaScoperti: ''
      });
    });
    setReportPdfAperto(false);
    setNotice("Inserite ".concat(scelte.length, " anomali").concat(scelte.length === 1 ? 'a' : 'e', " dal report CMM: controllale e salva il blocco.").concat(note, " Queste quote non vanno riscritte a mano."));
  };

  /* «Da elenco»: una riga = un'anomalia su tutti i seriali del blocco. */
  var _useState149 = useState(false),
    _useState150 = _slicedToArray(_useState149, 2),
    elencoAperto = _useState150[0],
    setElencoAperto = _useState150[1];
  var inserisciElenco = function inserisciElenco(righe) {
    setEditor(function (prev) {
      return _objectSpread(_objectSpread({}, prev), {}, {
        anomalie: [].concat(_toConsumableArray(prev.anomalie.filter(anomaliaPiena)), _toConsumableArray(righe.map(function (testo) {
          return _objectSpread(_objectSpread({}, newAnomalia()), {}, {
            testo: testo
          });
        }))),
        attiva: -1
      });
    });
    setElencoAperto(false);
    setNotice("Inserite ".concat(righe.length, " anomali").concat(righe.length === 1 ? 'a' : 'e', " dall\u2019elenco: controllale e salva il blocco."));
  };

  /* «Copia difetti da un S/N». Fonti: i S/N con anomalie del blocco in scrittura e dei blocchi salvati. */
  var _useState151 = useState(false),
    _useState152 = _slicedToArray(_useState151, 2),
    copiaAperta = _useState152[0],
    setCopiaAperta = _useState152[1];
  var fontiCopia = function fontiCopia() {
    var fonti = new Map();
    var aggiungi = function aggiungi(sn, blocco, voce) {
      var k = "".concat(sn.toLowerCase(), "|").concat(blocco || '');
      if (!fonti.has(k)) fonti.set(k, {
        sn: sn,
        blocco: blocco,
        anomalie: []
      });
      fonti.get(k).anomalie.push(voce);
    };
    var edTok = tokensOf(editor.voci);
    editor.anomalie.filter(anomaliaPiena).forEach(function (a) {
      var sel = new Set(a.sel.map(function (t) {
        return t.toLowerCase();
      }));
      (a.tutti ? edTok : edTok.filter(function (t) {
        return sel.has(t.toLowerCase());
      })).forEach(function (sn) {
        return aggiungi(sn, null, {
          titolo: testoAnomalia(a).split('\n')[0],
          key: a.key
        });
      });
    });
    (controllo && controllo.blocchi || []).forEach(function (b, bi) {
      if (b.id === editor.bloccoId) return;
      var bt = tokensOf(b.seriali);
      (b.anomalie || []).forEach(function (a) {
        var titolo = (a.testo || '').trim().split('\n')[0] || frasiDett(dettDaServer(a.dettaglio, a.tipo_difetto_id))[0] || '';
        (a.tutti !== false ? bt : tokensOf(a.seriali)).forEach(function (sn) {
          return aggiungi(sn, bi + 1, {
            titolo: titolo,
            server: a
          });
        });
      });
    });
    // Prima i S/N del blocco in scrittura, poi i blocchi salvati in ordine.
    return _toConsumableArray(fonti.values()).sort(function (x, y) {
      return (x.blocco || 0) - (y.blocco || 0);
    });
  };
  var copiaDifetti = function copiaDifetti(scelte, destinazioni) {
    var giaNelBlocco = new Set(tokensOf(editor.voci).map(function (t) {
      return t.toLowerCase();
    }));
    if (editor.bloccato && !destinazioni.some(function (t) {
      return giaNelBlocco.has(t.toLowerCase());
    })) {
      setError('Il blocco ha anomalie già gestite: non si possono aggiungere S/N, copia su S/N già nel blocco.');
      return;
    }
    setEditor(function (prev) {
      var tok = tokensOf(prev.voci);
      var perChiave = new Map(tok.map(function (t) {
        return [t.toLowerCase(), t];
      }));
      var nuoviSn = [];
      destinazioni.forEach(function (t) {
        var k = t.toLowerCase();
        if (!perChiave.has(k) && !prev.bloccato) {
          perChiave.set(k, t);
          nuoviSn.push(t);
        }
      });
      var dest = destinazioni.map(function (t) {
        return perChiave.get(t.toLowerCase());
      }).filter(Boolean);
      if (!dest.length) return prev;
      var totale = tok.length + nuoviSn.length;
      var chiavi = new Set(scelte.filter(function (s) {
        return s.key;
      }).map(function (s) {
        return s.key;
      }));
      var anomalie = prev.anomalie.filter(anomaliaPiena).map(function (a) {
        if (a.gestita) return a;
        if (chiavi.has(a.key)) {
          if (a.tutti && !nuoviSn.length) return a;
          var base = a.tutti ? tok : a.sel;
          var gia = new Set(base.map(function (x) {
            return x.toLowerCase();
          }));
          return _objectSpread(_objectSpread({}, a), {}, {
            tutti: false,
            sel: [].concat(_toConsumableArray(base), _toConsumableArray(dest.filter(function (x) {
              return !gia.has(x.toLowerCase());
            })))
          });
        }
        // Le altre anomalie «su tutti» non devono estendersi ai S/N appena aggiunti.
        return nuoviSn.length && tok.length && a.tutti ? _objectSpread(_objectSpread({}, a), {}, {
          tutti: false,
          sel: _toConsumableArray(tok)
        }) : a;
      });
      var nuove = scelte.filter(function (s) {
        return s.server;
      }).map(function (s) {
        return _objectSpread(_objectSpread({}, newAnomalia()), {}, {
          testo: s.server.testo || '',
          tutti: totale <= 1,
          sel: totale > 1 ? _toConsumableArray(dest) : [],
          dett: dettDaServer(s.server.dettaglio, s.server.tipo_difetto_id)
        });
      });
      return _objectSpread(_objectSpread({}, prev), {}, {
        voci: [].concat(_toConsumableArray(prev.voci), nuoviSn),
        anomalie: [].concat(_toConsumableArray(anomalie), _toConsumableArray(nuove)),
        attiva: -1,
        confermaScoperti: ''
      });
    });
    setCopiaAperta(false);
    setNotice("Copiate ".concat(scelte.length, " anomali").concat(scelte.length === 1 ? 'a' : 'e', " su ").concat(destinazioni.length, " S/N: controlla e salva il blocco."));
  };
  var rimuoviAnomalia = function rimuoviAnomalia(i) {
    return setEditor(function (prev) {
      var anomalie = prev.anomalie.filter(function (_, idx) {
        return idx !== i;
      });
      return _objectSpread(_objectSpread({}, prev), {}, {
        anomalie: anomalie.length ? anomalie : [newAnomalia()],
        attiva: Math.max(0, Math.min(prev.attiva, anomalie.length - 1))
      });
    });
  };
  var uploadFiles = /*#__PURE__*/function () {
    var _ref75 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee19(localId, files) {
      var form, r, j;
      return _regenerator().w(function (_context19) {
        while (1) switch (_context19.n) {
          case 0:
            form = new FormData();
            form.append('local_id', String(localId));
            files.forEach(function (f) {
              return form.append('files', f);
            });
            _context19.n = 1;
            return fetch(API.allegati_upload, {
              method: 'POST',
              headers: {
                'X-CSRFToken': getCsrf()
              },
              body: form,
              credentials: 'same-origin'
            });
          case 1:
            r = _context19.v;
            _context19.n = 2;
            return parseJsonStrict(r, 'Caricamento allegati');
          case 2:
            j = _context19.v;
            if (!(Array.isArray(j.errors) && j.errors.length)) {
              _context19.n = 3;
              break;
            }
            throw new Error(j.errors.join(' · '));
          case 3:
            if (r.ok) {
              _context19.n = 4;
              break;
            }
            throw new Error(j.error || "Caricamento allegati: HTTP ".concat(r.status));
          case 4:
            return _context19.a(2);
        }
      }, _callee19);
    }));
    return function uploadFiles(_x22, _x23) {
      return _ref75.apply(this, arguments);
    };
  }();
  var opNuovoAperto = !!(controllo && controllo.op_nuovo && Object.keys(controllo.op_nuovo).length);

  /* Righe da rivedere prima di salvare: quote già prese dal report e misure uniche per più pezzi. */
  var _useState153 = useState(null),
    _useState154 = _slicedToArray(_useState153, 2),
    confirmDubbi = _useState154[0],
    setConfirmDubbi = _useState154[1];
  var _useState155 = useState(false),
    _useState156 = _slicedToArray(_useState155, 2),
    salvaDopoDubbi = _useState156[0],
    setSalvaDopoDubbi = _useState156[1];
  var dubbiDi = function dubbiDi(ed) {
    var tok = tokensOf(ed.voci);
    var doppie = righeDoppie(ed.anomalie, tok).filter(function (d) {
      return !ed.anomalie[d.i].localId;
    });
    var via = new Set(doppie.map(function (d) {
      return d.i;
    }));
    var senzaValori = ed.anomalie.map(function (a, i) {
      return {
        i: i,
        sn: serialiSenzaValore(a, tok)
      };
    }).filter(function (x) {
      return x.sn.length && !via.has(x.i);
    });
    var chiave = [].concat(_toConsumableArray(doppie.map(function (d) {
      return "d".concat(d.key, ":").concat(ed.anomalie[d.i].testo, ":").concat(d.con.join(','));
    })), _toConsumableArray(senzaValori.map(function (x) {
      return "v".concat(ed.anomalie[x.i].key, ":").concat(ed.anomalie[x.i].testo, ":").concat(x.sn.join(','));
    }))).join('|');
    return {
      doppie: doppie,
      senzaValori: senzaValori,
      chiave: chiave
    };
  };
  var scriviPerPezzo = function scriviPerPezzo(i) {
    var a = editor.anomalie[i];
    var mancanti = serialiSenzaValore(a, tokensOf(editor.voci));
    var gia = a.testo.split('\n').map(function (r) {
      return r.trim().toLowerCase();
    });
    var righe = mancanti.filter(function (t) {
      return !gia.some(function (r) {
        return r.startsWith("".concat(t.toLowerCase(), ":"));
      });
    }).map(function (t) {
      return "".concat(t, ": ");
    });
    setConfirmDubbi(null);
    setEditor(function (prev) {
      return _objectSpread(_objectSpread({}, prev), {}, {
        attiva: i,
        anomalie: prev.anomalie.map(function (x, idx) {
          return idx === i && righe.length ? _objectSpread(_objectSpread({}, x), {}, {
            testo: [x.testo.trimEnd()].concat(_toConsumableArray(righe)).join('\n')
          }) : x;
        })
      });
    });
  };
  var confermaDubbiESalva = function confermaDubbiESalva() {
    var chiave = confirmDubbi.chiave;
    setEditor(function (prev) {
      return _objectSpread(_objectSpread({}, prev), {}, {
        confermaDubbi: chiave
      });
    });
    setConfirmDubbi(null);
    setSalvaDopoDubbi(true);
  };
  var togliDoppieESalva = function togliDoppieESalva() {
    var via = new Set(confirmDubbi.doppie.map(function (d) {
      return d.key;
    }));
    setEditor(function (prev) {
      return _objectSpread(_objectSpread({}, prev), {}, {
        anomalie: prev.anomalie.filter(function (a) {
          return !via.has(a.key) || a.files.length;
        }),
        attiva: -1
      });
    });
    setConfirmDubbi(null);
    setSalvaDopoDubbi(true);
  };
  useEffect(function () {
    if (salvaDopoDubbi) {
      setSalvaDopoDubbi(false);
      salvaBlocco();
    }
  }, [salvaDopoDubbi]);
  var salvaBlocco = /*#__PURE__*/function () {
    var _ref76 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee20() {
      var ed, anomalie, vuota, edTokens, selDi, parzialeVuota, scoperti, scopertiOk, dubbi, opNuovo, cid, j, risultati, uploadErrors, i, res, _i2, _res, byKey, fresh, n, restanti, _t15, _t16, _t17;
      return _regenerator().w(function (_context20) {
        while (1) switch (_context20.p = _context20.n) {
          case 0:
            ed = editor;
            anomalie = ed.anomalie.filter(function (a) {
              return a.localId || testoAnomalia(a) || a.files.length;
            });
            if (ed.voci.length) {
              _context20.n = 1;
              break;
            }
            setError('Inserisci almeno un seriale (premi Invio dopo averlo scritto).');
            snRef.current && snRef.current.focus();
            return _context20.a(2, false);
          case 1:
            if (anomalie.length) {
              _context20.n = 2;
              break;
            }
            setError('Descrivi almeno un’anomalia.');
            return _context20.a(2, false);
          case 2:
            if (!(STATI_SUPERFICIE.length && !ed.stati.length && !ed.bloccato)) {
              _context20.n = 3;
              break;
            }
            setError(MSG_SUP);
            return _context20.a(2, false);
          case 3:
            if (!(ripetutiEditor.length && !ed.confermaRipetuti)) {
              _context20.n = 4;
              break;
            }
            setError('');
            setConfirmRipetuti(ripetutiEditor.map(function (r) {
              return {
                seriale: r.token,
                blocco: r.blocco
              };
            }));
            return _context20.a(2, false);
          case 4:
            vuota = ed.anomalie.findIndex(function (a) {
              return (a.files.length || a.localId) && !testoAnomalia(a);
            });
            if (!(vuota >= 0)) {
              _context20.n = 5;
              break;
            }
            setError("L\u2019anomalia ".concat(vuota + 1, " ha allegati ma nessuna descrizione."));
            setEditor(function (prev) {
              return _objectSpread(_objectSpread({}, prev), {}, {
                attiva: vuota
              });
            });
            return _context20.a(2, false);
          case 5:
            edTokens = tokensOf(ed.voci);
            selDi = function selDi(a) {
              var k = new Set(a.sel.map(function (t) {
                return t.toLowerCase();
              }));
              return edTokens.filter(function (t) {
                return k.has(t.toLowerCase());
              });
            };
            parzialeVuota = ed.anomalie.findIndex(function (a) {
              return !a.gestita && anomaliaPiena(a) && !a.tutti && edTokens.length > 1 && !selDi(a).length;
            });
            if (!(parzialeVuota >= 0)) {
              _context20.n = 6;
              break;
            }
            setError("".concat(MSG_SN_ANOM, " (anomalia ").concat(parzialeVuota + 1, ")."));
            setEditor(function (prev) {
              return _objectSpread(_objectSpread({}, prev), {}, {
                attiva: parzialeVuota
              });
            });
            return _context20.a(2, false);
          case 6:
            scoperti = serialiScoperti(edTokens, ed.anomalie);
            scopertiOk = !scoperti.length || ed.confermaScoperti === scoperti.join('|');
            if (scopertiOk) {
              _context20.n = 7;
              break;
            }
            setError('');
            setConfirmScoperti(scoperti);
            return _context20.a(2, false);
          case 7:
            dubbi = dubbiDi(ed);
            if (!(dubbi.chiave && ed.confermaDubbi !== dubbi.chiave)) {
              _context20.n = 8;
              break;
            }
            setError('');
            setConfirmDubbi(dubbi);
            return _context20.a(2, false);
          case 8:
            setError('');
            setNotice('');
            setSaving(true);
            _context20.p = 9;
            opNuovo = opNuovoAperto;
            cid = controllo.id;
            _context20.n = 10;
            return postJson(urlFor(API.controllo_blocco, cid), _objectSpread(_objectSpread({
              blocco_id: ed.bloccoId,
              seriali: ed.voci,
              stato_superficie: ed.stati
            }, campoVisibile('dove_pezzi', {
              fase: controllo && controllo.fase
            }) ? {
              dove_pezzi: (ed.dovePezzi || '').trim()
            } : {}), {}, {
              conferma_seriali_ripetuti: !!ed.confermaRipetuti,
              conferma_seriali_scoperti: scoperti.length > 0 && scopertiOk,
              anomalie: anomalie.map(function (a) {
                var tutti = a.tutti || edTokens.length <= 1;
                return _objectSpread({
                  local_id: a.localId,
                  testo: testoAnomalia(a),
                  tutti: tutti,
                  seriali: tutti ? [] : selDi(a),
                  dettaglio: dettPayload(a.dett),
                  tipo_difetto_id: a.dett ? a.dett.tipoDifettoId : null
                }, a.origineId && !a.localId ? {
                  clonata_da: a.origineId
                } : {});
              })
            }), 'Salvataggio blocco');
          case 10:
            j = _context20.v;
            // Primo blocco su un OP nuovo: il server ha creato l'OP.
            if (j.op_creato) {
              opRef.current = j.op_creato;
              if (onOpCreato) onOpCreato(j.op_creato);
            }
            risultati = j.risultati || [];
            uploadErrors = [];
            i = 0;
          case 11:
            if (!(i < anomalie.length)) {
              _context20.n = 16;
              break;
            }
            res = risultati[i];
            if (!(res && res.ok && res.local_id && anomalie[i].files.length)) {
              _context20.n = 15;
              break;
            }
            _context20.p = 12;
            _context20.n = 13;
            return uploadFiles(res.local_id, anomalie[i].files);
          case 13:
            _context20.n = 15;
            break;
          case 14:
            _context20.p = 14;
            _t15 = _context20.v;
            uploadErrors.push("anomalia ".concat(i + 1, ": ").concat(_t15.message));
          case 15:
            i += 1;
            _context20.n = 11;
            break;
          case 16:
            _i2 = 0;
          case 17:
            if (!(_i2 < anomalie.length)) {
              _context20.n = 22;
              break;
            }
            _res = risultati[_i2];
            if (!(_res && _res.ok && _res.local_id && anomalie[_i2].origineId && anomalie[_i2].copiaAllegati)) {
              _context20.n = 21;
              break;
            }
            _context20.p = 18;
            _context20.n = 19;
            return postJson(API.allegati_copia, {
              da: anomalie[_i2].origineId,
              a: _res.local_id
            }, 'Copia allegati');
          case 19:
            _context20.n = 21;
            break;
          case 20:
            _context20.p = 20;
            _t16 = _context20.v;
            uploadErrors.push("anomalia ".concat(_i2 + 1, ": ").concat(_t16.message));
          case 21:
            _i2 += 1;
            _context20.n = 17;
            break;
          case 22:
            if (j.success) {
              _context20.n = 23;
              break;
            }
            // Salvataggio parziale: le anomalie riuscite tengono il loro id, così un nuovo
            // tentativo le aggiorna invece di duplicarle.
            byKey = {};
            anomalie.forEach(function (a, i) {
              if (risultati[i] && risultati[i].ok) byKey[a.key] = risultati[i].local_id;
            });
            setEditor(function (prev) {
              return _objectSpread(_objectSpread({}, prev), {}, {
                bloccoId: j.blocco_id || prev.bloccoId,
                anomalie: prev.anomalie.map(function (a) {
                  return byKey[a.key] ? _objectSpread(_objectSpread({}, a), {}, {
                    localId: byKey[a.key],
                    files: []
                  }) : a;
                })
              });
            });
            setControllo(j.controllo);
            setError("Blocco salvato solo in parte: ".concat(j.error));
            return _context20.a(2, false);
          case 23:
            _context20.n = 24;
            return getJson(urlFor(API.controllo_dettaglio, cid), 'Aggiornamento controllo');
          case 24:
            fresh = _context20.v;
            setControllo(fresh.controllo);
            setDestinatari(fresh.destinatari || null);
            setEditor(ed.bloccoId === null ? editorDopo(coda) : newEditor());
            setConfirmRipetuti(null);
            setConfirmScoperti(null);
            setConfirmDubbi(null);
            loadSerialiAperti();
            n = anomalie.length;
            restanti = ed.bloccoId === null ? coda.length : 0;
            setNotice((opNuovo ? "Creato l\u2019OP ".concat(opRef.current.id, ". ") : '') + "Salvato: ".concat(n, " anomali").concat(n === 1 ? 'a' : 'e', " su ").concat(labelVoci(ed.voci), ".") + (ed.daClona ? restanti ? " Caricato il prossimo blocco copiato (".concat(restanti === 1 ? 'ne resta 1' : "ne restano ".concat(restanti), ").") : ' Copiati tutti i blocchi: controlla e premi «Termina controllo».' : '') + (uploadErrors.length ? " Attenzione, allegati non caricati (".concat(uploadErrors.join('; '), "): riapri il blocco con \xABModifica\xBB e riallegali.") : ''));
            setTimeout(function () {
              return snRef.current && snRef.current.focus();
            }, 50);
            return _context20.a(2, true);
          case 25:
            _context20.p = 25;
            _t17 = _context20.v;
            if (_t17.data && _t17.data.code === 'seriali_ripetuti') {
              setConfirmRipetuti(_t17.data.seriali_ripetuti || []);
              setError('');
            } else if (_t17.data && _t17.data.code === 'seriali_scoperti') {
              setConfirmScoperti(_t17.data.seriali_scoperti || []);
              setError('');
            } else setError(_t17.message);
            return _context20.a(2, false);
          case 26:
            _context20.p = 26;
            setSaving(false);
            return _context20.f(26);
          case 27:
            return _context20.a(2);
        }
      }, _callee20, null, [[18, 20], [12, 14], [9, 25, 26, 27]]);
    }));
    return function salvaBlocco() {
      return _ref76.apply(this, arguments);
    };
  }();

  // Stesso S/N in un altro blocco: ammesso (es. altra fase o altro stato superficie),
  // ma va confermato esplicitamente; poi si risalva con la conferma.
  var _useState157 = useState(false),
    _useState158 = _slicedToArray(_useState157, 2),
    salvaDopoConferma = _useState158[0],
    setSalvaDopoConferma = _useState158[1];
  var confermaESalva = function confermaESalva() {
    setEditor(function (prev) {
      return _objectSpread(_objectSpread({}, prev), {}, {
        confermaRipetuti: true
      });
    });
    setConfirmRipetuti(null);
    setSalvaDopoConferma(true);
  };
  useEffect(function () {
    if (salvaDopoConferma && editor.confermaRipetuti) {
      setSalvaDopoConferma(false);
      salvaBlocco();
    }
  }, [salvaDopoConferma, editor.confermaRipetuti]);

  // S/N del blocco senza nessuna anomalia: si salva solo dopo conferma, oppure
  // togliendoli dal blocco (non se il capocommessa ha già deciso: i seriali sono fermi).
  var _useState159 = useState(null),
    _useState160 = _slicedToArray(_useState159, 2),
    confirmScoperti = _useState160[0],
    setConfirmScoperti = _useState160[1];
  var _useState161 = useState(false),
    _useState162 = _slicedToArray(_useState161, 2),
    salvaDopoScoperti = _useState162[0],
    setSalvaDopoScoperti = _useState162[1];
  var confermaScopertiESalva = function confermaScopertiESalva() {
    var chiave = (confirmScoperti || []).join('|');
    setEditor(function (prev) {
      return _objectSpread(_objectSpread({}, prev), {}, {
        confermaScoperti: chiave
      });
    });
    setConfirmScoperti(null);
    setSalvaDopoScoperti(true);
  };
  var togliScopertiESalva = function togliScopertiESalva() {
    var via = new Set((confirmScoperti || []).map(function (t) {
      return t.toLowerCase();
    }));
    setEditor(function (prev) {
      return _objectSpread(_objectSpread({}, prev), {}, {
        voci: comprimiTokens(tokensOf(prev.voci).filter(function (t) {
          return !via.has(t.toLowerCase());
        })),
        confermaScoperti: ''
      });
    });
    setConfirmScoperti(null);
    setSalvaDopoScoperti(true);
  };
  useEffect(function () {
    if (salvaDopoScoperti) {
      setSalvaDopoScoperti(false);
      salvaBlocco();
    }
  }, [salvaDopoScoperti]);

  // «Termina controllo» passa sempre dal riepilogo: l'operatore vede tutto prima della mail.
  var apriRiepilogo = /*#__PURE__*/function () {
    var _ref77 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee21(salvaPrima) {
      var fresh, _t18, _t19;
      return _regenerator().w(function (_context21) {
        while (1) switch (_context21.p = _context21.n) {
          case 0:
            _t18 = salvaPrima;
            if (!_t18) {
              _context21.n = 2;
              break;
            }
            _context21.n = 1;
            return salvaBlocco();
          case 1:
            _t18 = !_context21.v;
          case 2:
            if (!_t18) {
              _context21.n = 3;
              break;
            }
            setConfirmTermina(false);
            return _context21.a(2);
          case 3:
            if (!(!salvaPrima && opNuovoAperto && !(controllo && controllo.blocchi || []).length)) {
              _context21.n = 4;
              break;
            }
            // Nessun blocco salvato su un OP nuovo: non c'è niente da comunicare né da creare.
            setConfirmTermina(false);
            setEditor(newEditor());
            setNotice('Blocco scartato: l’OP non è stato creato.');
            return _context21.a(2);
          case 4:
            setConfirmTermina(false);
            setSaving(true);
            setError('');
            _context21.p = 5;
            _context21.n = 6;
            return getJson(urlFor(API.controllo_dettaglio, controllo.id), 'Riepilogo controllo');
          case 6:
            fresh = _context21.v;
            setControllo(fresh.controllo);
            setDestinatari(fresh.destinatari || null);
            setEditor(newEditor());
            setRiepilogo(true);
            window.scrollTo(0, 0);
            _context21.n = 8;
            break;
          case 7:
            _context21.p = 7;
            _t19 = _context21.v;
            setError(_t19.message);
          case 8:
            _context21.p = 8;
            setSaving(false);
            return _context21.f(8);
          case 9:
            return _context21.a(2);
        }
      }, _callee21, null, [[5, 7, 8, 9]]);
    }));
    return function apriRiepilogo(_x24) {
      return _ref77.apply(this, arguments);
    };
  }();
  var termina = /*#__PURE__*/function () {
    var _ref78 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee22() {
      var j, _t20;
      return _regenerator().w(function (_context22) {
        while (1) switch (_context22.p = _context22.n) {
          case 0:
            setConfirmTermina(false);
            setSaving(true);
            setError('');
            _context22.p = 1;
            _context22.n = 2;
            return postJson(urlFor(API.controllo_termina, controllo.id), {}, 'Termina controllo');
          case 2:
            j = _context22.v;
            setControllo(j.controllo);
            setEditor(newEditor());
            setRiepilogo(false);
            setEsito(j.mail || {});
            _context22.n = 4;
            break;
          case 3:
            _context22.p = 3;
            _t20 = _context22.v;
            setError(_t20.message);
          case 4:
            _context22.p = 4;
            setSaving(false);
            return _context22.f(4);
          case 5:
            return _context22.a(2);
        }
      }, _callee22, null, [[1, 3, 4, 5]]);
    }));
    return function termina() {
      return _ref78.apply(this, arguments);
    };
  }();
  var proponiCopilota = /*#__PURE__*/function () {
    var _ref79 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee23(a) {
      var r, d, _t21;
      return _regenerator().w(function (_context23) {
        while (1) switch (_context23.p = _context23.n) {
          case 0:
            if (a.testo.trim()) {
              _context23.n = 1;
              break;
            }
            setCopilot({
              key: a.key,
              loading: false,
              sug: null,
              err: 'Scrivi prima la descrizione.'
            });
            return _context23.a(2);
          case 1:
            setCopilot({
              key: a.key,
              loading: true,
              sug: null,
              err: ''
            });
            _context23.p = 2;
            _context23.n = 3;
            return fetch(API.copilota, {
              method: 'POST',
              credentials: 'same-origin',
              headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': getCsrf()
              },
              body: JSON.stringify({
                descrizione: a.testo
              })
            });
          case 3:
            r = _context23.v;
            _context23.n = 4;
            return parseJsonSafe(r, {});
          case 4:
            d = _context23.v;
            if (!r.ok || !d.success) setCopilot({
              key: a.key,
              loading: false,
              sug: null,
              err: d && d.error || 'Suggerimento non disponibile.'
            });else if (!d.proposta || !d.proposta.ai_disponibile) setCopilot({
              key: a.key,
              loading: false,
              sug: null,
              err: 'AI non disponibile al momento.'
            });else setCopilot({
              key: a.key,
              loading: false,
              sug: d.proposta,
              err: ''
            });
            _context23.n = 6;
            break;
          case 5:
            _context23.p = 5;
            _t21 = _context23.v;
            setCopilot({
              key: a.key,
              loading: false,
              sug: null,
              err: 'Errore di rete.'
            });
          case 6:
            return _context23.a(2);
        }
      }, _callee23, null, [[2, 5]]);
    }));
    return function proponiCopilota(_x25) {
      return _ref79.apply(this, arguments);
    };
  }();

  /* Avvisi sui seriali digitati: formato, prefisso diverso, anomalie già aperte. */
  // Token dei blocchi già salvati (escluso quello riaperto) → numero del blocco.
  var controlloTokens = React.useMemo(function () {
    var own = new Map();
    (controllo && controllo.blocchi || []).forEach(function (b, i) {
      if (b.id === editor.bloccoId) return;
      tokensOf(b.seriali).forEach(function (t) {
        if (!own.has(t.toLowerCase())) own.set(t.toLowerCase(), i + 1);
      });
    });
    return own;
  }, [controllo, editor.bloccoId]);
  var tokens = tokensOf(editor.voci);
  var fuoriFormato = tokens.filter(function (t) {
    return !SN_PATTERN.test(t);
  });
  var primo = tokens.find(function (t) {
    return SN_PATTERN.test(t);
  });
  var prefissoDiverso = primo ? tokens.filter(function (t) {
    return SN_PATTERN.test(t) && t.slice(0, 3).toUpperCase() !== primo.slice(0, 3).toUpperCase();
  }) : [];
  var ripetutiEditor = tokens.filter(function (t) {
    return controlloTokens.has(t.toLowerCase());
  }).map(function (t) {
    return {
      token: t,
      blocco: controlloTokens.get(t.toLowerCase())
    };
  });
  // Controllo condiviso: S/N che un collega sta scrivendo adesso in un suo blocco.
  var inScritturaAltrui = new Map();
  (controllo && controllo.partecipanti || []).filter(function (p) {
    return !p.mio && p.scrive;
  }).forEach(function (p) {
    tokensOf(p.seriali || []).forEach(function (t) {
      if (!inScritturaAltrui.has(t.toLowerCase())) inScritturaAltrui.set(t.toLowerCase(), p.nome);
    });
  });
  var giaDaAltri = tokens.filter(function (t) {
    return inScritturaAltrui.has(t.toLowerCase());
  }).map(function (t) {
    return {
      token: t,
      chi: inScritturaAltrui.get(t.toLowerCase())
    };
  });
  var scopertiEditor = serialiScoperti(tokens, editor.anomalie);
  var duplicati = function () {
    var exist = new Set((serialiAperti.seriali || []).map(function (x) {
      return x.toLowerCase();
    }));
    var out = [];
    tokens.forEach(function (t) {
      var k = t.toLowerCase();
      if (!exist.has(k) || controlloTokens.has(k)) return;
      var info = serialiAperti.dettagli[k] || {};
      out.push(_objectSpread({
        token: t
      }, info));
    });
    return out.slice(0, 6);
  }();
  var blocchi = controllo && controllo.blocchi || [];
  var dirty = editorDirty(editor);
  var nPezzi = function () {
    var set = new Set();
    blocchi.forEach(function (b) {
      return tokensOf(b.seriali).forEach(function (t) {
        return set.add(t.toLowerCase());
      });
    });
    return set.size;
  }();
  var nAnomalie = blocchi.reduce(function (n, b) {
    return n + b.anomalie.length;
  }, 0);
  if (loading) return /*#__PURE__*/React.createElement("div", {
    className: "step-card"
  }, /*#__PURE__*/React.createElement("div", {
    className: "loading-msg"
  }, "Caricamento\u2026"));
  var cambiaOp = /*#__PURE__*/function () {
    var _ref80 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee24(nuovo) {
      var b, _t22;
      return _regenerator().w(function (_context24) {
        while (1) switch (_context24.p = _context24.n) {
          case 0:
            if (!(!nuovo || !onCambiaOp)) {
              _context24.n = 1;
              break;
            }
            return _context24.a(2);
          case 1:
            if (!(!controllo || !controllo.id)) {
              _context24.n = 2;
              break;
            }
            onCambiaOp(nuovo, null);
            return _context24.a(2);
          case 2:
            setCambioOp({
              busy: true,
              err: ''
            });
            _context24.p = 3;
            // L'ultima bozza va sul server prima: il controllo si riapre sul nuovo OP.
            b = bozzaRef.current.pending;
            if (!b) {
              _context24.n = 4;
              break;
            }
            bozzaRef.current.pending = null;
            _context24.n = 4;
            return inviaBozza(b);
          case 4:
            _context24.n = 5;
            return postJson(urlFor(API.controllo_cambia_op, controllo.id), {
              op_id: nuovo.id,
              op_item_id: nuovo.item_id
            }, 'Cambio OP');
          case 5:
            onCambiaOp(nuovo, controllo.id);
            _context24.n = 7;
            break;
          case 6:
            _context24.p = 6;
            _t22 = _context24.v;
            setCambioOp({
              busy: false,
              err: _t22.message
            });
          case 7:
            return _context24.a(2);
        }
      }, _callee24, null, [[3, 6]]);
    }));
    return function cambiaOp(_x26) {
      return _ref80.apply(this, arguments);
    };
  }();
  var puoCambiareOp = !!onCambiaOp && !saving && !riepilogo && !(controllo && controllo.terminato);
  var apriCambioOp = function apriCambioOp() {
    if (puoCambiareOp) setCambioOp({
      busy: false,
      err: ''
    });
  };
  var titoloCambio = puoCambiareOp ? 'Clicca per cambiare OP / P/N' : '';
  var opBar = /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("div", {
    className: "op-info-bar"
  }, /*#__PURE__*/React.createElement("button", {
    className: "op-info-back",
    onClick: onBack,
    disabled: saving || dirty && !!controllo,
    title: dirty ? 'Salva o svuota il blocco in corso prima di cambiare OP' : ''
  }, "\u2190 Cambio OP"), /*#__PURE__*/React.createElement("div", {
    className: "op-info-items"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "op-info-chip",
    disabled: !puoCambiareOp,
    title: titoloCambio,
    onClick: apriCambioOp
  }, /*#__PURE__*/React.createElement("strong", null, op.id), puoCambiareOp && /*#__PURE__*/React.createElement("span", {
    className: "op-info-chip__edit"
  }, "\u270E")), daCreare && /*#__PURE__*/React.createElement("div", {
    className: "op-info-chip is-nuovo",
    title: "L\u2019OP si crea quando salvi il primo blocco: uscendo prima non resta niente"
  }, "Nuovo \xB7 si crea al primo salvataggio"), op.pn && op.pn !== '—' && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "op-info-chip",
    disabled: !puoCambiareOp,
    title: titoloCambio,
    onClick: apriCambioOp
  }, /*#__PURE__*/React.createElement("strong", null, "P/N"), " ", op.pn, puoCambiareOp && /*#__PURE__*/React.createElement("span", {
    className: "op-info-chip__edit"
  }, "\u270E")), op.capo && op.capo !== '—' && /*#__PURE__*/React.createElement("div", {
    className: "op-info-chip"
  }, /*#__PURE__*/React.createElement("strong", null, "Capocommessa"), " ", op.capo), op.car && op.car !== '—' && /*#__PURE__*/React.createElement("div", {
    className: "op-info-chip"
  }, /*#__PURE__*/React.createElement("strong", null, "CAR"), " ", op.car), /*#__PURE__*/React.createElement("div", {
    className: "op-info-chip ".concat(isBenestare ? 'is-benestare' : '')
  }, isBenestare ? 'Collaudo di benestare' : 'Altro controllo'))), cambioOp && /*#__PURE__*/React.createElement(CambiaOpPanel, {
    opAttuale: op.id,
    nSalvate: nAnomalie,
    busy: cambioOp.busy,
    err: cambioOp.err,
    onScegli: cambiaOp,
    onCancel: function onCancel() {
      return setCambioOp(null);
    }
  }));

  /* Esito di fine controllo */
  if (esito) {
    return /*#__PURE__*/React.createElement("div", {
      className: "step-card"
    }, opBar, /*#__PURE__*/React.createElement("div", {
      className: "form-body"
    }, /*#__PURE__*/React.createElement("div", {
      className: "esito-card"
    }, /*#__PURE__*/React.createElement("div", {
      className: "esito-card__icon"
    }, "\u2713"), /*#__PURE__*/React.createElement("h2", null, "Controllo terminato"), /*#__PURE__*/React.createElement("p", null, blocchi.length, " blocch", blocchi.length === 1 ? 'o' : 'i', " di seriali, ", blocchi.reduce(function (n, b) {
      return n + b.anomalie.length;
    }, 0), " anomalie registrate sull\u2019OP ", op.id, "."), esito.sent && /*#__PURE__*/React.createElement("p", {
      className: "esito-ok"
    }, "Mail con il link di decisione inviata a ", /*#__PURE__*/React.createElement("strong", null, esito.to), [esito.cc].concat(_toConsumableArray(esito.extra || [])).filter(Boolean).length ? /*#__PURE__*/React.createElement(React.Fragment, null, " (in copia ", [esito.cc].concat(_toConsumableArray(esito.extra || [])).filter(Boolean).join(', '), ")") : null, "."), !esito.sent && esito.reason === 'nessuna_anomalia' && /*#__PURE__*/React.createElement("p", {
      className: "esito-muted"
    }, "Nessuna mail da inviare ora: le anomalie erano gi\xE0 state comunicate al capocommessa."), !esito.sent && esito.reason === 'errore' && /*#__PURE__*/React.createElement("p", {
      className: "error-msg"
    }, "Mail al capocommessa non inviata: ", esito.error, ". Il sistema riprover\xE0 in automatico.")), blocchi.length > 0 && /*#__PURE__*/React.createElement(RiepilogoControllo, {
      op: op,
      controllo: controllo,
      destinatari: destinatari
    }), /*#__PURE__*/React.createElement("div", {
      className: "esito-card no-print"
    }, /*#__PURE__*/React.createElement("div", {
      className: "action-bar"
    }, blocchi.length > 0 && /*#__PURE__*/React.createElement("button", {
      className: "btn-outline",
      onClick: function onClick() {
        return window.print();
      }
    }, "Stampa riepilogo"), /*#__PURE__*/React.createElement("button", {
      className: "btn-secondary",
      onClick: function onClick() {
        return onDone('menu');
      }
    }, "Torna al menu"), /*#__PURE__*/React.createElement("button", {
      className: "btn-outline",
      onClick: function onClick() {
        return onDone('altro_op');
      }
    }, "Controlla un altro OP"), /*#__PURE__*/React.createElement("button", {
      className: "btn-primary",
      onClick: function onClick() {
        return onDone('stesso_op');
      }
    }, "Nuovo controllo su questo OP")))));
  }

  /* Riepilogo prima di terminare: l'operatore controlla tutto e conferma */
  if (riepilogo && controllo) {
    return /*#__PURE__*/React.createElement("div", {
      className: "step-card step-card--wide"
    }, opBar, /*#__PURE__*/React.createElement("div", {
      className: "step-header"
    }, /*#__PURE__*/React.createElement("div", {
      className: "step-num"
    }, "\u2713"), /*#__PURE__*/React.createElement("h2", null, "Riepilogo del controllo")), /*#__PURE__*/React.createElement("div", {
      className: "form-body"
    }, /*#__PURE__*/React.createElement("div", {
      className: "field-hint"
    }, "Controlla blocchi, stato superficie e anomalie. Con \xABConferma e termina\xBB il controllo si chiude", controllo.da_notificare ? ' e parte la mail al capocommessa' : '', "."), blocchi.length === 0 && /*#__PURE__*/React.createElement("div", {
      className: "info-msg"
    }, "Nessun blocco salvato: il controllo si chiude senza anomalie."), /*#__PURE__*/React.createElement(RiepilogoControllo, {
      op: op,
      controllo: controllo,
      destinatari: destinatari,
      onChangeExtra: saving ? null : function (lista) {
        return salvaImpostazioni({
          destinatari_extra: lista
        });
      }
    }), error && /*#__PURE__*/React.createElement("div", {
      className: "error-msg"
    }, error), /*#__PURE__*/React.createElement("div", {
      className: "riep-actions"
    }, /*#__PURE__*/React.createElement("button", {
      className: "btn-secondary",
      onClick: function onClick() {
        return setRiepilogo(false);
      },
      disabled: saving
    }, "\u2190 Torna al controllo"), /*#__PURE__*/React.createElement("button", {
      className: "btn-primary",
      onClick: termina,
      disabled: saving
    }, saving ? 'Chiusura…' : 'Conferma e termina'))));
  }

  /* Avvio: fase + modalità mail, oppure ripresa di un controllo lasciato aperto */
  if (!controllo) {
    return /*#__PURE__*/React.createElement("div", {
      className: "step-card"
    }, opBar, /*#__PURE__*/React.createElement("div", {
      className: "step-header"
    }, /*#__PURE__*/React.createElement("div", {
      className: "step-num"
    }, "2"), /*#__PURE__*/React.createElement("h2", null, riprendibili.length || finite.length ? 'Nuova fase di controllo' : 'Nuovo controllo')), /*#__PURE__*/React.createElement("div", {
      className: "form-body"
    }, clona && coda.length > 0 && /*#__PURE__*/React.createElement(ClonaBanner, {
      clona: clona
    }, "Conferma la fase", clona.fasi && clona.fasi.length > 1 ? " (sull\u2019OP di origine: ".concat(clona.fasi.join(', '), ")") : '', " e premi \xABInizia controllo\xBB: i blocchi copiati si caricano uno alla volta, pronti da salvare."), daPrendere && /*#__PURE__*/React.createElement("div", {
      className: "prendi-box",
      role: "alert"
    }, /*#__PURE__*/React.createElement("div", {
      className: "field-label"
    }, daPrendere.terminato ? "Controllo terminato".concat(daPrendere.mio ? '' : " di ".concat(daPrendere.operatore)) : "Controllo di ".concat(daPrendere.operatore)), /*#__PURE__*/React.createElement("div", null, "Fase ", daPrendere.fase, " \xB7 ", daPrendere.blocchi.length, " blocch", daPrendere.blocchi.length === 1 ? 'o' : 'i', " salvat", daPrendere.blocchi.length === 1 ? 'o' : 'i', daPrendere.terminato ? " \xB7 ".concat(anomalieAperte(daPrendere), " anomalie ancora aperte") : '', bozzaPiena(daPrendere.bozza) ? " \xB7 ".concat((daPrendere.bozza.anomalie || []).length, " anomalie scritte da salvare") : '', daPrendere.da_notificare ? " \xB7 ".concat(daPrendere.da_notificare, " non ancora comunicate") : ''), /*#__PURE__*/React.createElement("div", {
      className: "field-hint"
    }, daPrendere.terminato ? /*#__PURE__*/React.createElement(React.Fragment, null, "Riaprendolo aggiungi i seriali rimasti allo stesso controllo: i blocchi gi\xE0 salvati restano com\u2019erano e a \xABTermina controllo\xBB la mail riporta solo le anomalie nuove.", daPrendere.mio ? '' : " Partecipi al controllo insieme a ".concat(daPrendere.operatore, ", che riceve un avviso nel portale."), " La riapertura resta registrata.") : /*#__PURE__*/React.createElement(React.Fragment, null, "Partecipando lavori sullo stesso controllo insieme a ", daPrendere.operatore, ": ognuno scrive il suo blocco di S/N, i blocchi salvati compaiono a tutti in pochi secondi e la mail al capocommessa resta una sola. \xABTermina controllo\xBB lo pu\xF2 premere chiunque: lo chiude per tutti.")), /*#__PURE__*/React.createElement("div", {
      style: {
        display: 'flex',
        gap: 8,
        flexWrap: 'wrap'
      }
    }, /*#__PURE__*/React.createElement("button", {
      className: "btn-primary",
      onClick: prendiInCarico,
      disabled: saving
    }, saving ? daPrendere.terminato ? 'Riapertura…' : 'Un momento…' : daPrendere.terminato ? 'Riapri e prosegui' : 'Partecipa e prosegui'), /*#__PURE__*/React.createElement("button", {
      className: "btn-secondary",
      onClick: function onClick() {
        return setDaPrendere(null);
      },
      disabled: saving
    }, "Annulla"))), (riprendibili.length > 0 || finite.length > 0) && /*#__PURE__*/React.createElement(Sezione, {
      id: "fasi-op",
      titolo: "Fasi gi\xE0 controllate su questo OP (".concat(riprendibili.length + finite.length, ")"),
      className: "resume-box"
    }, riprendibili.map(function (c) {
      return /*#__PURE__*/React.createElement("div", {
        key: c.id,
        className: "resume-row"
      }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("strong", null, "Fase ", c.fase), " \xB7 ", c.operatore, " \xB7 ", new Date(c.created_at).toLocaleString('it-IT', {
        day: '2-digit',
        month: '2-digit',
        year: '2-digit',
        hour: '2-digit',
        minute: '2-digit'
      }), /*#__PURE__*/React.createElement("div", {
        className: "field-hint"
      }, c.car || op.car ? "Caporeparto ".concat(c.car || op.car, " \xB7 ") : '', c.terminato ? 'terminato · ' : 'in corso · ', c.blocchi.length, " blocch", c.blocchi.length === 1 ? 'o' : 'i', " salvat", c.blocchi.length === 1 ? 'o' : 'i', c.terminato ? " \xB7 ".concat(c.anomalie_aperte, " anomalie ancora aperte") : '', c.da_notificare ? " \xB7 ".concat(c.da_notificare, " anomalie non ancora comunicate") : '')), /*#__PURE__*/React.createElement("button", {
        className: "btn-outline",
        onClick: function onClick() {
          return riprendi(c);
        },
        disabled: saving
      }, c.terminato ? 'Apri e modifica' : c.mio === false ? 'Partecipa' : 'Riprendi'));
    }), finite.map(function (c) {
      return /*#__PURE__*/React.createElement("div", {
        key: c.id,
        className: "resume-row"
      }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("strong", null, "Fase ", c.fase), " \xB7 ", c.operatore, " \xB7 ", new Date(c.created_at).toLocaleDateString('it-IT', {
        day: '2-digit',
        month: '2-digit',
        year: '2-digit'
      }), /*#__PURE__*/React.createElement("div", {
        className: "field-hint"
      }, c.car || op.car ? "Caporeparto ".concat(c.car || op.car, " \xB7 ") : '', "tutte le anomalie chiuse")));
    }), /*#__PURE__*/React.createElement("div", {
      className: "field-hint"
    }, "Per la tua fase compila qui sotto: le anomalie saranno nuove. Quelle gi\xE0 inserite, anche da un altro controllore, si correggono finch\xE9 il capocommessa non ha deciso.")), /*#__PURE__*/React.createElement("div", {
      className: "field-group"
    }, /*#__PURE__*/React.createElement("label", {
      className: "field-label",
      htmlFor: "controllo-fase"
    }, "Fase del controllo ", /*#__PURE__*/React.createElement("span", {
      className: "req"
    }, "*")), /*#__PURE__*/React.createElement("input", {
      id: "controllo-fase",
      className: "text-input",
      type: "text",
      list: "fasi-op",
      maxLength: 100,
      autoFocus: true,
      placeholder: "Es. accettazione materiale, lavorazione, collaudo finale\u2026",
      value: fase,
      onChange: function onChange(e) {
        return setFase(e.target.value);
      },
      onKeyDown: function onKeyDown(e) {
        if (e.key === 'Enter') apriControllo();
      }
    }), /*#__PURE__*/React.createElement("datalist", {
      id: "fasi-op"
    }, fasiNote.map(function (f) {
      return /*#__PURE__*/React.createElement("option", {
        key: f,
        value: f
      });
    })), /*#__PURE__*/React.createElement("div", {
      className: "field-hint"
    }, "Scegli fra le fasi proposte (scrivendo si filtrano) o scrivine una nuova. Vale per tutti i blocchi che salverai; la puoi cambiare durante il controllo.")), !daCreare && /*#__PURE__*/React.createElement("div", {
      className: "field-group"
    }, /*#__PURE__*/React.createElement("label", {
      className: "field-label",
      htmlFor: "controllo-car"
    }, "Caporeparto di questa fase"), /*#__PURE__*/React.createElement(SceltaCar, {
      id: "controllo-car",
      carOp: op.car,
      value: car,
      onChange: function onChange(v) {
        setError('');
        setCar(v);
      },
      disabled: saving
    }), /*#__PURE__*/React.createElement("div", {
      className: "field-hint"
    }, "Cambialo se questa fase \xE8 di un altro reparto. Vale solo per le anomalie di questa fase.")), /*#__PURE__*/React.createElement(Sezione, {
      id: "mail",
      titolo: "Mail al capocommessa: una sola, a fine controllo",
      className: "field-group"
    }, /*#__PURE__*/React.createElement(DestinatariMail, {
      destinatari: destinatari,
      extra: extraAvvio,
      onChange: setExtraAvvio,
      disabled: saving
    }), /*#__PURE__*/React.createElement("div", {
      className: "field-hint"
    }, MAIL_FINE_HINT, " Capocommessa e CAR arrivano dall\u2019OP; con \xABAggiungi altro capocommessa\xBB o \xABAggiungi persona\xBB metti in copia altri colleghi, che ricevono la stessa mail con il link di decisione.")), error && /*#__PURE__*/React.createElement("div", {
      className: "error-msg"
    }, error), /*#__PURE__*/React.createElement("div", {
      className: "action-bar"
    }, /*#__PURE__*/React.createElement("button", {
      className: "btn-secondary",
      onClick: function onClick() {
        return onDone('menu');
      },
      disabled: saving
    }, "Esci"), /*#__PURE__*/React.createElement("button", {
      className: "btn-primary",
      onClick: apriControllo,
      disabled: saving || !fase.trim()
    }, saving ? 'Avvio…' : 'Inizia controllo'))));
  }
  var editorCard = /*#__PURE__*/React.createElement("div", {
    className: "blk is-editing".concat(editor.bloccoId ? ' is-reopened' : ''),
    key: "editor"
  }, /*#__PURE__*/React.createElement("div", {
    className: "blk-head"
  }, /*#__PURE__*/React.createElement("div", {
    className: "blk-num is-active"
  }, editor.bloccoId ? blocchi.findIndex(function (b) {
    return b.id === editor.bloccoId;
  }) + 1 : blocchi.length + 1), /*#__PURE__*/React.createElement("div", {
    className: "blk-head__main"
  }, /*#__PURE__*/React.createElement("div", {
    className: "blk-title"
  }, editor.bloccoId ? 'Modifica blocco' : editor.daClona ? "Blocco copiato da ".concat(clona ? clona.op.id : 'altro OP') : 'Nuovo blocco di seriali'), /*#__PURE__*/React.createElement("div", {
    className: "blk-meta"
  }, "Fase ", controllo.fase, bozzaAt ? " \xB7 salvato in automatico alle ".concat(new Date(bozzaAt).toLocaleTimeString('it-IT', {
    hour: '2-digit',
    minute: '2-digit'
  })) : ''))), /*#__PURE__*/React.createElement("div", {
    className: "field-group"
  }, /*#__PURE__*/React.createElement("label", {
    className: "field-label"
  }, "Seriali ", /*#__PURE__*/React.createElement("span", {
    className: "req"
  }, "*")), /*#__PURE__*/React.createElement(SerialInput, {
    voci: editor.voci,
    disabled: editor.bloccato,
    inputRef: snRef,
    onChange: function onChange(voci) {
      return setEditor(function (prev) {
        return _objectSpread(_objectSpread({}, prev), {}, {
          voci: voci
        });
      });
    }
  }), editor.bloccato ? /*#__PURE__*/React.createElement("div", {
    className: "field-hint"
  }, "Il capocommessa ha gi\xE0 deciso su almeno un\u2019anomalia: i seriali non si possono pi\xF9 cambiare. Puoi aggiungere nuove anomalie.") : /*#__PURE__*/React.createElement("div", {
    className: "field-hint"
  }, "Un seriale, un range (", /*#__PURE__*/React.createElement("code", null, "LCN00005-LCN00010"), ") o pi\xF9 seriali separati da virgola; Invio per confermare.", tokens.length > 1 && /*#__PURE__*/React.createElement(React.Fragment, null, " Totale: ", /*#__PURE__*/React.createElement("strong", null, tokens.length, " pezzi"), ".")), (fuoriFormato.length > 0 || prefissoDiverso.length > 0 || ripetutiEditor.length > 0 || giaDaAltri.length > 0) && /*#__PURE__*/React.createElement("div", {
    className: "sn-warn"
  }, giaDaAltri.length > 0 && /*#__PURE__*/React.createElement("div", null, "\u26A0 Li sta scrivendo adesso un collega: ", giaDaAltri.slice(0, 8).map(function (r) {
    return "".concat(r.token, " (").concat(r.chi, ")");
  }).join(', '), giaDaAltri.length > 8 ? '…' : '', ". Mettetevi d\u2019accordo prima di salvare."), fuoriFormato.length > 0 && /*#__PURE__*/React.createElement("div", null, "\u26A0 Formato atteso \xABAAA00000\xBB: ", fuoriFormato.slice(0, 8).join(', '), fuoriFormato.length > 8 ? '…' : ''), prefissoDiverso.length > 0 && /*#__PURE__*/React.createElement("div", null, "\u26A0 Prefisso diverso da \xAB", primo.slice(0, 3).toUpperCase(), "\xBB: ", prefissoDiverso.slice(0, 8).join(', ')), ripetutiEditor.length > 0 && /*#__PURE__*/React.createElement("div", null, "\u26A0 Gi\xE0 in un altro blocco di questo controllo: ", ripetutiEditor.slice(0, 8).map(function (r) {
    return "".concat(r.token, " (blocco ").concat(r.blocco, ")");
  }).join(', '), ripetutiEditor.length > 8 ? '…' : '', ".", editor.confermaRipetuti ? ' Confermato: è voluto.' : ' Se è voluto (altra fase o altro stato superficie) puoi salvare: ti chiederò conferma. Altrimenti usa «Modifica» sul blocco esistente.')), duplicati.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "sn-dup-pop",
    role: "status",
    "aria-live": "polite"
  }, /*#__PURE__*/React.createElement("div", {
    className: "sn-dup-pop__head"
  }, /*#__PURE__*/React.createElement("span", {
    className: "sn-dup-pop__icon"
  }, "!"), duplicati.length === 1 ? 'Questo S/N ha già un’anomalia aperta' : 'Questi S/N hanno già anomalie aperte'), duplicati.map(function (d) {
    return /*#__PURE__*/React.createElement("div", {
      className: "sn-dup-card",
      key: d.token
    }, /*#__PURE__*/React.createElement("div", {
      className: "sn-dup-card__top"
    }, /*#__PURE__*/React.createElement("span", {
      className: "sn-dup-card__sn"
    }, d.token), d.avanzamento && /*#__PURE__*/React.createElement("span", {
      className: "sn-dup-card__stato"
    }, d.avanzamento)), /*#__PURE__*/React.createElement("div", {
      className: "sn-dup-card__desc"
    }, d.descrizione || /*#__PURE__*/React.createElement("em", null, "(nessuna descrizione registrata)")), d.autore && /*#__PURE__*/React.createElement("div", {
      className: "sn-dup-card__meta"
    }, "Inserita da ", /*#__PURE__*/React.createElement("strong", null, d.autore)));
  }))), STATI_SUPERFICIE.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "field-group"
  }, /*#__PURE__*/React.createElement("div", {
    className: "field-label",
    id: "sup-label"
  }, "Stato superficie del blocco ", !editor.bloccato && /*#__PURE__*/React.createElement("span", {
    className: "req"
  }, "*")), /*#__PURE__*/React.createElement("div", {
    className: "sup-chips".concat(!editor.bloccato && !editor.stati.length && error === MSG_SUP ? ' is-missing' : ''),
    role: "group",
    "aria-labelledby": "sup-label"
  }, STATI_SUPERFICIE.map(function (s) {
    var on = editor.stati.includes(s);
    return /*#__PURE__*/React.createElement("button", {
      key: s,
      type: "button",
      className: "sup-chip".concat(on ? ' is-on' : ''),
      "aria-pressed": on,
      disabled: editor.bloccato,
      onClick: function onClick() {
        if (error === MSG_SUP) setError('');
        setEditor(function (prev) {
          return _objectSpread(_objectSpread({}, prev), {}, {
            stati: prev.stati.includes(s) ? prev.stati.filter(function (x) {
              return x !== s;
            }) : [].concat(_toConsumableArray(prev.stati), [s])
          });
        });
      }
    }, on ? '✓ ' : '', s);
  })), /*#__PURE__*/React.createElement("div", {
    className: "field-hint"
  }, editor.bloccato ? 'Il capocommessa ha già deciso: lo stato superficie non si può più cambiare.' : 'Vale per tutti i pezzi del blocco. Pezzi in stati diversi? Mettili in blocchi separati.')), campoVisibile('dove_pezzi', {
    fase: controllo && controllo.fase
  }) && /*#__PURE__*/React.createElement("div", {
    className: "field-group"
  }, /*#__PURE__*/React.createElement("label", {
    className: "field-label",
    htmlFor: "dove-pezzi"
  }, "Dove sono i pezzi?"), /*#__PURE__*/React.createElement("input", {
    id: "dove-pezzi",
    className: "text-input",
    maxLength: 200,
    spellCheck: true,
    lang: "it",
    value: editor.dovePezzi || '',
    placeholder: "Es. area pezzi non conformi, reparto rettifica, carrello del collaudo\u2026",
    onChange: function onChange(e) {
      var v = e.target.value;
      setEditor(function (prev) {
        return _objectSpread(_objectSpread({}, prev), {}, {
          dovePezzi: v
        });
      });
    }
  }), /*#__PURE__*/React.createElement("div", {
    className: "field-hint"
  }, "Vale per tutti i pezzi del blocco; il capocommessa lo trova nella mail e in Gestione anomalie.")), /*#__PURE__*/React.createElement("div", {
    className: "field-group"
  }, /*#__PURE__*/React.createElement("div", {
    className: "field-label"
  }, "Anomalie su questi seriali ", /*#__PURE__*/React.createElement("span", {
    className: "req"
  }, "*")), /*#__PURE__*/React.createElement("div", {
    className: "anom-list"
  }, editor.anomalie.map(function (a, i) {
    var attiva = editor.attiva === i;
    var nAll = a.files.length + a.existing.length;
    if (!attiva) {
      return /*#__PURE__*/React.createElement("button", {
        type: "button",
        key: a.key,
        className: "anom-card is-collapsed".concat(a.gestita ? ' is-gestita' : ''),
        onClick: function onClick() {
          return setEditor(function (prev) {
            return _objectSpread(_objectSpread({}, prev), {}, {
              attiva: i
            });
          });
        }
      }, /*#__PURE__*/React.createElement("span", {
        className: "anom-card__n"
      }, i + 1), /*#__PURE__*/React.createElement("span", {
        className: "anom-card__txt"
      }, testoAnomalia(a) || /*#__PURE__*/React.createElement("em", null, "Anomalia senza descrizione")), !a.tutti && tokens.length > 1 && /*#__PURE__*/React.createElement("span", {
        className: "pill pill-parz"
      }, "Su ", tokens.filter(function (t) {
        return a.sel.some(function (x) {
          return x.toLowerCase() === t.toLowerCase();
        });
      }).length, " di ", tokens.length, " S/N"), nAll > 0 && /*#__PURE__*/React.createElement("span", {
        className: "anom-card__att"
      }, "\uD83D\uDCCE ", nAll), a.origineId && /*#__PURE__*/React.createElement("span", {
        className: "pill pill-info"
      }, "da #", a.origineId, a.copiaAllegati && a.allegatiOrigine ? " \xB7 \uD83D\uDCCE ".concat(a.allegatiOrigine) : ''), a.gestita && /*#__PURE__*/React.createElement("span", {
        className: "pill pill-info"
      }, a.avanzamento || 'Gestita'), /*#__PURE__*/React.createElement("span", {
        className: "anom-card__edit"
      }, a.gestita ? 'Vedi' : 'Apri'));
    }
    return /*#__PURE__*/React.createElement("div", {
      key: a.key,
      className: "anom-card is-active".concat(a.gestita ? ' is-gestita' : '')
    }, /*#__PURE__*/React.createElement("div", {
      className: "anom-card__head"
    }, /*#__PURE__*/React.createElement("span", {
      className: "anom-card__n"
    }, i + 1), /*#__PURE__*/React.createElement("span", {
      className: "anom-card__title"
    }, "Anomalia ", i + 1, a.localId ? " \xB7 ".concat(codiceAnomalia(a.localId)) : ''), a.gestita && /*#__PURE__*/React.createElement("span", {
      className: "pill pill-info"
    }, "Gestita dal capocommessa: ", a.avanzamento || 'decisione presa'), a.origineId && /*#__PURE__*/React.createElement("span", {
      className: "pill pill-info"
    }, "Copiata da #", a.origineId), !a.localId && editor.anomalie.length > 1 && /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "link-btn link-btn--danger",
      onClick: function onClick() {
        return rimuoviAnomalia(i);
      }
    }, "Rimuovi"), puoAgireSu(a) && !azAnom && /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "link-btn",
      title: "Sposta su un altro S/N dello stesso OP o di un altro OP",
      onClick: function onClick() {
        return setAzAnom({
          key: a.key,
          tipo: 'taglia',
          busy: false,
          err: ''
        });
      }
    }, "\u2702 Taglia"), /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "link-btn link-btn--danger",
      onClick: function onClick() {
        return setAzAnom({
          key: a.key,
          tipo: 'elimina',
          busy: false,
          err: ''
        });
      }
    }, "Elimina")), /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "link-btn",
      onClick: function onClick() {
        return setEditor(function (prev) {
          return _objectSpread(_objectSpread({}, prev), {}, {
            attiva: -1
          });
        });
      }
    }, "Comprimi")), azAnom && azAnom.key === a.key && azAnom.tipo === 'elimina' && /*#__PURE__*/React.createElement("div", {
      className: "error-msg",
      role: "alert"
    }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("strong", null, "Eliminare l\u2019anomalia ", codiceAnomalia(a.localId), "?"), " Sparisce dall\u2019OP con i suoi dati; gli allegati restano recuperabili dall\u2019amministratore. Non si pu\xF2 annullare."), azAnom.err && /*#__PURE__*/React.createElement("div", {
      style: {
        marginTop: 6
      }
    }, azAnom.err), /*#__PURE__*/React.createElement("div", {
      className: "anom-taglia__foot",
      style: {
        marginTop: 8
      }
    }, /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "btn-secondary",
      disabled: azAnom.busy,
      onClick: function onClick() {
        return setAzAnom(null);
      }
    }, "Annulla"), /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "btn-primary",
      style: {
        background: 'var(--danger)'
      },
      disabled: azAnom.busy,
      onClick: function onClick() {
        return eliminaAnomalia(a);
      }
    }, azAnom.busy ? 'Elimino…' : 'Elimina'))), azAnom && azAnom.key === a.key && azAnom.tipo === 'taglia' && /*#__PURE__*/React.createElement(TagliaPanel, {
      anomalia: a,
      opCorrente: controllo ? controllo.op_id : '',
      onCancel: function onCancel() {
        return setAzAnom(null);
      },
      onDone: function onDone(j) {
        return tagliaFatta(a, j);
      }
    }), campoVisibile('simboli', {
      fase: controllo && controllo.fase,
      tipo: codiceTipoAnomalia(a.dett, a.testo)
    }) && /*#__PURE__*/React.createElement(BarraSimboli, {
      disabled: a.gestita,
      fallbackRef: testoRef
    }), /*#__PURE__*/React.createElement("textarea", {
      ref: testoRef,
      className: "textarea-input",
      rows: 4,
      autoFocus: !a.gestita,
      disabled: a.gestita,
      spellCheck: true,
      lang: "it",
      "aria-label": "Descrizione anomalia ".concat(i + 1),
      placeholder: misureReport(a).length ? 'Nota facoltativa su questa misura del report. Per un altro difetto usa «+ Nuova anomalia».' : 'Cosa hai rilevato, dove si trova sul pezzo, misura rilevata e tolleranza…',
      value: a.testo,
      onChange: function onChange(e) {
        return updAnomalia(i, {
          testo: e.target.value
        });
      }
    }), /*#__PURE__*/React.createElement(DettaglioAnomalia, {
      dett: a.dett,
      testo: a.testo,
      disabled: a.gestita,
      opId: controllo ? controllo.op_id : '',
      fase: controllo ? controllo.fase : '',
      onChange: function onChange(dett) {
        return updAnomalia(i, {
          dett: dett
        });
      },
      onCopiaNelTesto: function onCopiaNelTesto(righe) {
        return updAnomalia(i, {
          testo: [a.testo.trim()].concat(_toConsumableArray(righe)).filter(Boolean).join('\n')
        });
      }
    }), function () {
      var doppia = righeDoppie(editor.anomalie, tokens).find(function (d) {
        return d.i === i;
      });
      if (doppia) return /*#__PURE__*/React.createElement("div", {
        className: "sn-warn",
        role: "status"
      }, "\u26A0 Quota gi\xE0 inserita dal report CMM (", doppia.con.length === 1 ? 'anomalia' : 'anomalie', " ", doppia.con.slice(0, 8).map(function (j) {
        return j + 1;
      }).join(', '), doppia.con.length > 8 ? '…' : '', "): non serve riscriverla a mano.");
      var senza = serialiSenzaValore(a, tokens);
      return senza.length > 0 && /*#__PURE__*/React.createElement("div", {
        className: "sn-warn",
        role: "status"
      }, "\u26A0 Una sola misura per pi\xF9 pezzi: manca il valore di ", comprimiTokens(senza).slice(0, 6).join(', '), comprimiTokens(senza).length > 6 ? '…' : '', ".", ' ', /*#__PURE__*/React.createElement("button", {
        type: "button",
        className: "link-btn",
        onClick: function onClick() {
          return scriviPerPezzo(i);
        }
      }, "Scrivi il valore di ogni pezzo"));
    }(), tokens.length > 1 && function () {
      var selSet = new Set(a.sel.map(function (t) {
        return t.toLowerCase();
      }));
      var nSel = tokens.filter(function (t) {
        return selSet.has(t.toLowerCase());
      }).length;
      var missing = !a.tutti && !nSel && error.startsWith(MSG_SN_ANOM);
      return /*#__PURE__*/React.createElement("div", {
        className: "anom-sn".concat(a.tutti ? '' : ' is-parziale').concat(missing ? ' is-missing' : '')
      }, /*#__PURE__*/React.createElement("label", {
        className: "anom-sn__toggle".concat(a.gestita ? ' is-disabled' : '')
      }, /*#__PURE__*/React.createElement("input", {
        type: "checkbox",
        checked: a.tutti,
        disabled: a.gestita,
        onChange: function onChange(e) {
          if (error.startsWith(MSG_SN_ANOM)) setError('');
          updAnomalia(i, {
            tutti: e.target.checked
          });
        }
      }), /*#__PURE__*/React.createElement("span", null, "Presente su tutti i ", tokens.length, " seriali del blocco")), !a.tutti && /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("div", {
        className: "anom-sn__chips",
        role: "group",
        "aria-label": "Seriali con l\u2019anomalia ".concat(i + 1),
        onPointerMove: function onPointerMove(e) {
          var d = snDragRef.current;
          if (!d || d.anomalia !== i) return;
          var el = document.elementFromPoint(e.clientX, e.clientY);
          var chip = el && el.closest ? el.closest('[data-sn-idx]') : null;
          if (!chip || !e.currentTarget.contains(chip)) return;
          var idx = Number(chip.getAttribute('data-sn-idx'));
          if (idx === d.last) return;
          // Anche i chip saltati con un movimento veloce: tutto il tratto fra l'ultimo e questo.
          var _ref81 = idx > d.last ? [d.last, idx] : [idx, d.last],
            _ref82 = _slicedToArray(_ref81, 2),
            da = _ref82[0],
            a2 = _ref82[1];
          impostaSeriali(i, tokens.slice(da, a2 + 1), d.mode);
          d.last = idx;
        }
      }, tokens.map(function (t, ti) {
        var on = selSet.has(t.toLowerCase());
        return /*#__PURE__*/React.createElement("button", {
          key: t,
          type: "button",
          className: "anom-sn__chip".concat(on ? ' is-on' : ''),
          "aria-pressed": on,
          disabled: a.gestita,
          "data-sn-idx": ti,
          onPointerDown: function onPointerDown(e) {
            if (e.button !== 0 || a.gestita) return;
            e.preventDefault();
            // Il primo chip decide: spento → si accende tutto il tratto, acceso → si spegne.
            snDragRef.current = {
              anomalia: i,
              mode: !on,
              last: ti
            };
            if (error.startsWith(MSG_SN_ANOM)) setError('');
            impostaSeriali(i, [t], !on);
          },
          onClick: function onClick(e) {
            // Mouse e tocco passano da onPointerDown; qui solo la tastiera (Invio/Spazio).
            if (e.detail !== 0) return;
            if (error.startsWith(MSG_SN_ANOM)) setError('');
            impostaSeriali(i, [t], !on);
          }
        }, /*#__PURE__*/React.createElement("span", {
          className: "anom-sn__ck",
          "aria-hidden": "true"
        }, "\u2713"), t);
      })), /*#__PURE__*/React.createElement("div", {
        className: "anom-sn__foot"
      }, /*#__PURE__*/React.createElement("span", null, nSel ? /*#__PURE__*/React.createElement(React.Fragment, null, "Selezionati ", /*#__PURE__*/React.createElement("strong", null, nSel), " di ", tokens.length) : 'Tocca i seriali su cui hai trovato questa anomalia, oppure trascina per sceglierne più di fila.'), !a.gestita && nSel < tokens.length && /*#__PURE__*/React.createElement("button", {
        type: "button",
        className: "link-btn",
        onClick: function onClick() {
          return updAnomalia(i, {
            sel: _toConsumableArray(tokens)
          });
        }
      }, "Seleziona tutti"), !a.gestita && nSel > 0 && /*#__PURE__*/React.createElement("button", {
        type: "button",
        className: "link-btn",
        onClick: function onClick() {
          return updAnomalia(i, {
            sel: []
          });
        }
      }, "Nessuno"))));
    }(), a.origineId && a.allegatiOrigine > 0 && !a.localId && /*#__PURE__*/React.createElement("label", {
      className: "clona-att"
    }, /*#__PURE__*/React.createElement("input", {
      type: "checkbox",
      checked: !!a.copiaAllegati,
      onChange: function onChange(e) {
        return updAnomalia(i, {
          copiaAllegati: e.target.checked
        });
      }
    }), /*#__PURE__*/React.createElement("span", null, "Copia anche ", a.allegatiOrigine === 1 ? 'l’allegato' : "i ".concat(a.allegatiOrigine, " allegati"), " dell\u2019anomalia #", a.origineId)), /*#__PURE__*/React.createElement(AttachmentZone, {
      files: a.files,
      existing: a.existing,
      disabled: a.gestita,
      onAdd: function onAdd(files) {
        return addFiles(i, files, false);
      },
      onRemove: function onRemove(fi) {
        return updAnomalia(i, {
          files: a.files.filter(function (_, idx) {
            return idx !== fi;
          })
        });
      }
    }), !a.gestita && /*#__PURE__*/React.createElement("div", {
      className: "copilot-inline"
    }, /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "link-btn",
      onClick: function onClick() {
        return proponiCopilota(a);
      },
      disabled: copilot.loading
    }, copilot.loading && copilot.key === a.key ? 'Analisi…' : 'Suggerimento AI sul triage'), copilot.key === a.key && copilot.err && /*#__PURE__*/React.createElement("span", {
      className: "copilot-err"
    }, copilot.err), copilot.key === a.key && copilot.sug && /*#__PURE__*/React.createElement("div", {
      className: "copilot-sug"
    }, copilot.sug.stato_superficie && /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("strong", null, "Stato superficie:"), " ", copilot.sug.stato_superficie), copilot.sug.avanzamento && /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("strong", null, "Avanzamento:"), " ", copilot.sug.avanzamento), /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("strong", null, "Serve RDC/cliente:"), " ", copilot.sug.serve_rdc ? 'sì' : 'no'), copilot.sug.bozza_descrizione && /*#__PURE__*/React.createElement("div", {
      className: "copilot-sug__row"
    }, /*#__PURE__*/React.createElement("strong", null, "Bozza:"), " ", copilot.sug.bozza_descrizione), copilot.sug.motivazione && /*#__PURE__*/React.createElement("div", {
      className: "copilot-sug__row copilot-sug__why"
    }, /*#__PURE__*/React.createElement("em", null, copilot.sug.motivazione)))));
  })), /*#__PURE__*/React.createElement("div", {
    className: "anom-add-row"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "btn-outline anom-add",
    onClick: nuovaAnomalia,
    disabled: saving
  }, "+ Nuova anomalia su questi seriali"), campoVisibile('report_zeiss', {
    fase: controllo ? controllo.fase : ''
  }, true) && /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "btn-outline anom-add",
    onClick: function onClick() {
      return setReportPdfAperto(true);
    },
    disabled: saving
  }, "\uD83D\uDCC4 Dal report CMM (PDF)"), /*#__PURE__*/React.createElement(ApriReportDaUrl, {
    onApri: function onApri() {
      return setReportPdfAperto(true);
    }
  })), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "btn-outline anom-add",
    onClick: function onClick() {
      return setElencoAperto(true);
    },
    disabled: saving
  }, "\uD83D\uDCDD Da elenco"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "btn-outline anom-add",
    onClick: function onClick() {
      return setCopiaAperta(true);
    },
    disabled: saving
  }, "\uD83D\uDCCB Copia difetti da un S/N")), elencoAperto && /*#__PURE__*/React.createElement(ElencoPannello, {
    onInserisci: inserisciElenco,
    onChiudi: function onChiudi() {
      return setElencoAperto(false);
    }
  }), copiaAperta && /*#__PURE__*/React.createElement(CopiaDifettiPannello, {
    fonti: fontiCopia(),
    tokensBlocco: tokens,
    onCopia: copiaDifetti,
    onChiudi: function onChiudi() {
      return setCopiaAperta(false);
    }
  }), reportPdfAperto && /*#__PURE__*/React.createElement(ReportPdfPannello, {
    opId: controllo ? controllo.op_id : '',
    opPn: op && op.pn !== '—' ? op.pn : '',
    onInserisci: inserisciDaReport,
    onChiudi: function onChiudi() {
      return setReportPdfAperto(false);
    }
  }), scopertiEditor.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "sn-warn",
    role: "status"
  }, "\u26A0 ", scopertiEditor.length, " di ", tokens.length, " S/N senza nessuna anomalia: ", comprimiTokens(scopertiEditor).slice(0, 8).join(', '), comprimiTokens(scopertiEditor).length > 8 ? '…' : '', ".", ' ', "Assegnali a un\u2019anomalia", editor.bloccato ? '' : ' o toglili dal blocco', "."), attachErr && /*#__PURE__*/React.createElement("div", {
    className: "sn-warn"
  }, "\u26A0 ", attachErr)), confirmScoperti && /*#__PURE__*/React.createElement("div", {
    className: "confirm-box",
    role: "alertdialog",
    "aria-label": "Seriali senza anomalia"
  }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("strong", null, confirmScoperti.length === 1 ? 'Questo seriale del blocco non ha' : "Questi ".concat(confirmScoperti.length, " seriali del blocco non hanno"), " nessuna anomalia:"), " ", comprimiTokens(confirmScoperti).slice(0, 10).join(', '), comprimiTokens(confirmScoperti).length > 10 ? '…' : '', "."), /*#__PURE__*/React.createElement("div", null, "Ogni S/N del blocco dovrebbe avere almeno un\u2019anomalia. Hai dimenticato di selezionarli in un\u2019anomalia, oppure sono pezzi buoni da togliere dal blocco?"), /*#__PURE__*/React.createElement("div", {
    className: "action-bar"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "btn-secondary",
    onClick: function onClick() {
      return setConfirmScoperti(null);
    }
  }, "Annulla, correggo"), !editor.bloccato && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "btn-secondary",
    onClick: togliScopertiESalva,
    disabled: saving
  }, "Togli dal blocco e salva"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "btn-primary",
    onClick: confermaScopertiESalva,
    disabled: saving
  }, "Salva comunque"))), confirmDubbi && /*#__PURE__*/React.createElement("div", {
    className: "confirm-box",
    role: "alertdialog",
    "aria-label": "Righe da rivedere"
  }, confirmDubbi.doppie.length > 0 && /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("strong", null, confirmDubbi.doppie.length === 1 ? 'Una riga scritta a mano ripete' : "".concat(confirmDubbi.doppie.length, " righe scritte a mano ripetono"), " quote gi\xE0 inserite dal report CMM:")), confirmDubbi.doppie.slice(0, 8).map(function (d) {
    return /*#__PURE__*/React.createElement("div", {
      key: d.key
    }, "Anomalia ", d.i + 1, " \xAB", ((editor.anomalie[d.i] || {}).testo || '').trim().split('\n')[0].slice(0, 80), "\xBB \xE8 gi\xE0 nel", d.con.length === 1 ? 'l’anomalia' : 'le anomalie', " ", d.con.slice(0, 8).map(function (j) {
      return j + 1;
    }).join(', '), d.con.length > 8 ? '…' : '');
  }), /*#__PURE__*/React.createElement("div", null, "Se restano, il capocommessa deve decidere pi\xF9 volte sullo stesso difetto.", confirmDubbi.doppie.some(function (d) {
    return ((editor.anomalie[d.i] || {}).files || []).length;
  }) ? ' Le righe con allegati non si tolgono da sole: spostali prima sulla riga del report.' : '')), confirmDubbi.senzaValori.length > 0 && /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("strong", null, "Una sola misura per pi\xF9 pezzi:"), " chi decide non sa quanto misura ogni S/N."), confirmDubbi.senzaValori.slice(0, 8).map(function (x) {
    return /*#__PURE__*/React.createElement("div", {
      key: x.i
    }, "Anomalia ", x.i + 1, ": manca il valore di ", x.sn.length, " S/N. ", /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "link-btn",
      onClick: function onClick() {
        return scriviPerPezzo(x.i);
      }
    }, "Scrivi il valore di ogni pezzo"));
  })), /*#__PURE__*/React.createElement("div", {
    className: "action-bar"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "btn-secondary",
    onClick: function onClick() {
      return setConfirmDubbi(null);
    }
  }, "Annulla, correggo"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "btn-secondary",
    onClick: confermaDubbiESalva,
    disabled: saving
  }, "Va bene cos\xEC: salva"), confirmDubbi.doppie.some(function (d) {
    return !((editor.anomalie[d.i] || {}).files || []).length;
  }) && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "btn-primary",
    onClick: togliDoppieESalva,
    disabled: saving
  }, "Togli le righe doppie e salva"))), confirmRipetuti && /*#__PURE__*/React.createElement("div", {
    className: "confirm-box",
    role: "alertdialog",
    "aria-label": "Seriali gi\xE0 in un altro blocco"
  }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("strong", null, "Questi seriali sono gi\xE0 in un altro blocco del controllo:"), " ", confirmRipetuti.slice(0, 10).map(function (r) {
    return "".concat(r.seriale, " (blocco ").concat(r.blocco, ")");
  }).join(', '), confirmRipetuti.length > 10 ? '…' : '', "."), /*#__PURE__*/React.createElement("div", null, "\xC8 voluto? Per esempio lo stesso pezzo in un\u2019altra fase o con un altro stato superficie. Se invece vuoi aggiungere anomalie a quei pezzi, annulla e usa \xABModifica\xBB sul blocco esistente."), /*#__PURE__*/React.createElement("div", {
    className: "action-bar"
  }, /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "btn-secondary",
    onClick: function onClick() {
      return setConfirmRipetuti(null);
    }
  }, "Annulla, correggo"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "btn-primary",
    onClick: confermaESalva,
    disabled: saving
  }, "S\xEC, \xE8 voluto: salva"))), /*#__PURE__*/React.createElement("div", {
    className: "blk-actions"
  }, editor.bloccoId !== null && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "btn-secondary",
    onClick: function onClick() {
      setEditor(newEditor());
      setError('');
    },
    disabled: saving
  }, "Annulla modifiche"), editor.bloccoId === null && editor.daClona && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "btn-secondary",
    onClick: function onClick() {
      setEditor(editorDopo(coda));
      setError('');
      setNotice('');
    },
    disabled: saving
  }, "Salta questo blocco"), editor.bloccoId === null && dirty && !editor.daClona && /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "btn-secondary",
    onClick: function onClick() {
      setEditor(newEditor());
      setError('');
    },
    disabled: saving
  }, "Svuota"), /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "btn-primary",
    onClick: function onClick() {
      return salvaBlocco();
    },
    disabled: saving
  }, saving ? 'Salvataggio…' : editor.bloccoId ? 'Salva modifiche' : 'Salva blocco')));
  return /*#__PURE__*/React.createElement("div", {
    className: "step-card step-card--wide"
  }, opBar, /*#__PURE__*/React.createElement("div", {
    className: "ctl-head"
  }, /*#__PURE__*/React.createElement("div", {
    className: "ctl-head__fase"
  }, /*#__PURE__*/React.createElement("span", {
    className: "field-label"
  }, "Fase"), editingFase ? /*#__PURE__*/React.createElement("span", {
    className: "ctl-head__edit"
  }, /*#__PURE__*/React.createElement("input", {
    className: "text-input",
    type: "text",
    list: "fasi-op",
    maxLength: 100,
    value: fase,
    autoFocus: true,
    onChange: function onChange(e) {
      return setFase(e.target.value);
    },
    onKeyDown: function onKeyDown(e) {
      if (e.key === 'Enter') salvaImpostazioni({
        fase: faseNormale(fase)
      });
    }
  }), /*#__PURE__*/React.createElement("datalist", {
    id: "fasi-op"
  }, fasiNote.map(function (f) {
    return /*#__PURE__*/React.createElement("option", {
      key: f,
      value: f
    });
  })), /*#__PURE__*/React.createElement("button", {
    className: "btn-primary btn-sm",
    onClick: function onClick() {
      return salvaImpostazioni({
        fase: faseNormale(fase)
      });
    },
    disabled: !fase.trim()
  }, "OK"), /*#__PURE__*/React.createElement("button", {
    className: "btn-secondary btn-sm",
    onClick: function onClick() {
      setFase(controllo.fase);
      setEditingFase(false);
    }
  }, "Annulla")) : /*#__PURE__*/React.createElement("span", {
    className: "ctl-head__val"
  }, controllo.fase, " ", /*#__PURE__*/React.createElement("button", {
    type: "button",
    className: "link-btn",
    onClick: function onClick() {
      return setEditingFase(true);
    }
  }, "Cambia"))), !daCreare && /*#__PURE__*/React.createElement("div", {
    className: "ctl-head__fase"
  }, /*#__PURE__*/React.createElement("label", {
    className: "field-label",
    htmlFor: "ctl-car"
  }, "Caporeparto"), /*#__PURE__*/React.createElement(SceltaCar, {
    id: "ctl-car",
    carOp: op.car,
    value: controllo.car || '',
    disabled: saving,
    onChange: function onChange(v) {
      return salvaImpostazioni({
        car: v
      });
    }
  })), blocchi.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "ctl-stats",
    "aria-label": "Avanzamento del controllo"
  }, /*#__PURE__*/React.createElement("span", {
    className: "ctl-stat"
  }, /*#__PURE__*/React.createElement("strong", null, blocchi.length), " blocch", blocchi.length === 1 ? 'o' : 'i'), /*#__PURE__*/React.createElement("span", {
    className: "ctl-stat"
  }, /*#__PURE__*/React.createElement("strong", null, nPezzi), " pezz", nPezzi === 1 ? 'o' : 'i'), /*#__PURE__*/React.createElement("span", {
    className: "ctl-stat"
  }, /*#__PURE__*/React.createElement("strong", null, nAnomalie), " anomali", nAnomalie === 1 ? 'a' : 'e')), /*#__PURE__*/React.createElement(Sezione, {
    id: "mail-testata",
    className: "ctl-head__dest",
    titolo: "Mail al capocommessa ".concat(controllo.mail_mode === 'subito' ? 'a ogni blocco' : 'a fine controllo')
  }, /*#__PURE__*/React.createElement(DestinatariMail, {
    compact: true,
    destinatari: destinatari,
    extra: controllo.destinatari_extra || [],
    disabled: saving,
    onChange: function onChange(lista) {
      return salvaImpostazioni({
        destinatari_extra: lista
      });
    }
  }))), /*#__PURE__*/React.createElement(Partecipanti, {
    lista: controllo.partecipanti
  }), /*#__PURE__*/React.createElement("div", {
    className: "form-body"
  }, blocchi.map(function (b, i) {
    return editor.bloccoId === b.id ? /*#__PURE__*/React.createElement(React.Fragment, {
      key: b.id
    }, editorCard) : /*#__PURE__*/React.createElement(BloccoCongelato, {
      key: b.id,
      b: b,
      index: i,
      canEdit: !dirty && !saving,
      onEdit: function onEdit() {
        setEditor(editorFromBlocco(b));
        setError('');
        setNotice('');
      }
    });
  }), editor.bloccoId === null && editorCard, coda.length > 0 && /*#__PURE__*/React.createElement("div", {
    className: "clona-coda"
  }, /*#__PURE__*/React.createElement("div", {
    className: "field-label"
  }, "Da copiare ancora (", coda.length, ")"), coda.map(function (b, i) {
    return /*#__PURE__*/React.createElement("div", {
      key: i,
      className: "clona-coda__row"
    }, /*#__PURE__*/React.createElement("span", {
      className: "clona-coda__sn"
    }, labelVoci(b.seriali)), /*#__PURE__*/React.createElement("span", {
      className: "clona-coda__txt"
    }, b.anomalie.length, " anomali", b.anomalie.length === 1 ? 'a' : 'e', " \xB7 ", b.anomalie.map(function (a) {
      return a.testo;
    }).filter(Boolean).join(' · ')), /*#__PURE__*/React.createElement("button", {
      type: "button",
      className: "link-btn",
      disabled: saving || dirty && !editor.daClona || editor.bloccoId !== null,
      title: "Carica ora questo blocco (quello in scrittura torna in coda)",
      onClick: function onClick() {
        var resto = coda.filter(function (_, idx) {
          return idx !== i;
        });
        setCoda(editor.daClona && editorCorrenteBlocco(editor) ? [editorCorrenteBlocco(editor)].concat(_toConsumableArray(resto)) : resto);
        setEditor(editorDaClona(b));
        setError('');
      }
    }, "Carica ora"));
  })), notice && /*#__PURE__*/React.createElement("div", {
    className: "info-msg"
  }, notice), error && /*#__PURE__*/React.createElement("div", {
    className: "error-msg"
  }, error), confirmTermina && /*#__PURE__*/React.createElement("div", {
    className: "confirm-box"
  }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("strong", null, "Il blocco in corso non \xE8 salvato."), " Vuoi salvarlo prima di vedere il riepilogo?"), /*#__PURE__*/React.createElement("div", {
    className: "action-bar"
  }, /*#__PURE__*/React.createElement("button", {
    className: "btn-secondary",
    onClick: function onClick() {
      return setConfirmTermina(false);
    }
  }, "Annulla"), /*#__PURE__*/React.createElement("button", {
    className: "btn-outline",
    onClick: function onClick() {
      return apriRiepilogo(false);
    }
  }, "Scarta il blocco"), /*#__PURE__*/React.createElement("button", {
    className: "btn-primary",
    onClick: function onClick() {
      return apriRiepilogo(true);
    }
  }, "Salva e vai al riepilogo"))), /*#__PURE__*/React.createElement("div", {
    className: "ctl-footer"
  }, /*#__PURE__*/React.createElement("div", {
    className: "field-hint"
  }, controllo.mail_mode === 'fine' ? controllo.da_notificare ? "".concat(controllo.da_notificare === 1 ? '1 anomalia in attesa: partirà' : "".concat(controllo.da_notificare, " anomalie in attesa: partiranno"), " in un\u2019unica mail con \xABTermina controllo\xBB. Se ti fermi, fra ").concat(durata(TEMPI.promemoria), " ricevi un promemoria.") : 'La mail partirà con «Termina controllo».' : controllo.da_notificare ? "".concat(controllo.da_notificare, " anomalie in coda: la mail parte pochi minuti dopo l\u2019ultimo salvataggio.") : 'Ogni blocco salvato viene comunicato al capocommessa.', controllo.mail_errore && /*#__PURE__*/React.createElement("div", {
    className: "copilot-err"
  }, "Ultimo invio non riuscito: ", controllo.mail_errore)), /*#__PURE__*/React.createElement("button", {
    className: "btn-primary btn-termina",
    onClick: function onClick() {
      return dirty ? setConfirmTermina(true) : apriRiepilogo(false);
    },
    disabled: saving || !blocchi.length && !dirty
  }, "Termina controllo\u2026"))));
};

/* ── App Root ── */
var AperturaSegnalazione = function AperturaSegnalazione() {
  var _useState163 = useState(1),
    _useState164 = _slicedToArray(_useState163, 2),
    step = _useState164[0],
    setStep = _useState164[1];
  var _useState165 = useState(null),
    _useState166 = _slicedToArray(_useState165, 2),
    selectedOp = _useState166[0],
    setSelectedOp = _useState166[1];
  var _useState167 = useState(0),
    _useState168 = _slicedToArray(_useState167, 2),
    formKey = _useState168[0],
    setFormKey = _useState168[1];
  var _useState169 = useState(null),
    _useState170 = _slicedToArray(_useState169, 2),
    clona = _useState170[0],
    setClona = _useState170[1];
  var _useState171 = useState(CLONA_PARAMS ? 'loading' : ''),
    _useState172 = _slicedToArray(_useState171, 2),
    clonaStato = _useState172[0],
    setClonaStato = _useState172[1];
  useEffect(function () {
    if (!CLONA_PARAMS) return;
    getJson("".concat(API.clona, "?op_id=").concat(encodeURIComponent(CLONA_PARAMS.da), "&anomalie=").concat(CLONA_PARAMS.ids.join(',')), 'Anomalie da copiare').then(function (j) {
      if (!j.blocchi || !j.blocchi.length) {
        setClonaStato('Nessuna delle anomalie scelte è stata trovata su questo OP.');
        return;
      }
      setClona(j);
      setClonaStato('');
      // Un ricaricamento non deve ricopiare tutto da capo (OP e blocchi doppi).
      window.history.replaceState(null, '', window.location.pathname);
    })["catch"](function (e) {
      return setClonaStato(e.message || 'Errore nel caricare le anomalie da copiare');
    });
  }, []);
  var handleSelectOp = function handleSelectOp(op) {
    setSelectedOp(op);
    setStep(2);
    setFormKey(function (k) {
      return k + 1;
    });
  };
  // OP nuovo creato al primo salvataggio: da qui in poi si lavora sull'OP vero.
  var handleOpCreato = function handleOpCreato(op) {
    return setSelectedOp(op);
  };
  // Cambio OP dalla barra in alto: il controllo (se c'è) è già stato spostato dal server e si riapre.
  var handleCambiaOp = function handleCambiaOp(op, controlloId) {
    setSelectedOp(op);
    setRiprendiId(controlloId || null);
    setFormKey(function (k) {
      return k + 1;
    });
    if (window.location.search) window.history.replaceState(null, '', window.location.pathname);
  };
  var handleBack = function handleBack() {
    setStep(1);
    setSelectedOp(null);
    setRiprendiId(null);
  };

  // Link del promemoria (?controllo=<id>): riapre quel controllo; per un OP nuovo
  // non ancora creato l'OP si ricostruisce dai dati salvati nel controllo.
  var _useState173 = useState(null),
    _useState174 = _slicedToArray(_useState173, 2),
    riprendiId = _useState174[0],
    setRiprendiId = _useState174[1];
  useEffect(function () {
    var cid = new URLSearchParams(window.location.search).get('controllo');
    if (!cid || !/^\d+$/.test(cid)) return;
    getJson(urlFor(API.controllo_dettaglio, cid), 'Ripresa controllo').then(/*#__PURE__*/function () {
      var _ref83 = _asyncToGenerator(/*#__PURE__*/_regenerator().m(function _callee25(j) {
        var c, nuovo, opSel, list;
        return _regenerator().w(function (_context25) {
          while (1) switch (_context25.n) {
            case 0:
              c = j.controllo || {};
              nuovo = c.op_nuovo && Object.keys(c.op_nuovo).length ? c.op_nuovo : null;
              opSel = null;
              if (!nuovo) {
                _context25.n = 1;
                break;
              }
              opSel = {
                id: c.op_id,
                item_id: null,
                pn: nuovo.pn || '—',
                capo: nuovo.capocommessa || '—',
                car: nuovo.car || '—',
                stato: nuovo.collaudo_benestare ? 'Benestare' : 'Aperto',
                daCreare: nuovo
              };
              _context25.n = 3;
              break;
            case 1:
              _context25.n = 2;
              return getJson(API.db_ordini, 'Ordini')["catch"](function () {
                return [];
              });
            case 2:
              list = _context25.v;
              opSel = (Array.isArray(list) ? list : []).find(function (o) {
                return String(o.id) === String(c.op_id);
              }) || null;
            case 3:
              if (opSel) {
                _context25.n = 4;
                break;
              }
              return _context25.a(2);
            case 4:
              window.history.replaceState(null, '', window.location.pathname);
              setRiprendiId(Number(cid));
              setSelectedOp(opSel);
              setStep(2);
              setFormKey(function (k) {
                return k + 1;
              });
            case 5:
              return _context25.a(2);
          }
        }, _callee25);
      }));
      return function (_x27) {
        return _ref83.apply(this, arguments);
      };
    }())["catch"](function () {});
  }, []);

  // Preselezione OP da query string (?op_id=...): salta direttamente allo Step 2.
  useEffect(function () {
    var qs = new URLSearchParams(window.location.search);
    var preId = qs.get('op_id');
    if (!preId || qs.get('controllo')) return;
    var alive = true;
    fetch(API.db_ordini, {
      credentials: 'same-origin'
    }).then(function (r) {
      return r.ok ? r.json() : [];
    }).then(function (list) {
      if (!alive) return;
      var arr = Array.isArray(list) ? list : [];
      var found = arr.find(function (o) {
        return String(o.id) === String(preId);
      });
      if (found) {
        setSelectedOp(found);
        setStep(2);
      }
    })["catch"](function () {});
    return function () {
      alive = false;
    };
  }, []);
  var handleDone = function handleDone(action) {
    if (action === 'menu') {
      window.location.href = '/anomalie-menu';
      return;
    }
    setClona(null);
    if (action === 'altro_op') {
      handleBack();
      return;
    }
    setFormKey(function (k) {
      return k + 1;
    });
  };
  return /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("div", {
    className: "topbar"
  }, /*#__PURE__*/React.createElement(PercorsoHub, null), /*#__PURE__*/React.createElement("a", {
    href: "/anomalie-menu",
    className: "topbar-back",
    "data-hub-percorso-indietro": ""
  }, "\u2190 Menu Anomalie"), /*#__PURE__*/React.createElement("div", {
    className: "topbar-sep"
  }), /*#__PURE__*/React.createElement("div", {
    className: "topbar-title"
  }, "Controllo e segnalazione anomalie"), window._AP_CAN_MANAGE_CONFIG && /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("a", {
    href: "/gestione-anomalie/configurazione",
    className: "topbar-back"
  }, "Config Liste"), /*#__PURE__*/React.createElement("div", {
    className: "topbar-sep"
  })), /*#__PURE__*/React.createElement("div", {
    className: "topbar-user"
  }, window._AP_USERNAME)), /*#__PURE__*/React.createElement("div", {
    className: "content"
  }, clonaStato === 'loading' ? /*#__PURE__*/React.createElement("div", {
    className: "step-card"
  }, /*#__PURE__*/React.createElement("div", {
    style: {
      padding: '24px 28px'
    }
  }, "Caricamento delle anomalie da copiare\u2026")) : step === 1 ? /*#__PURE__*/React.createElement(React.Fragment, null, clonaStato && /*#__PURE__*/React.createElement("div", {
    className: "error-msg",
    style: {
      marginBottom: 16
    }
  }, clonaStato), !clona && /*#__PURE__*/React.createElement(ControlliSospesi, null), /*#__PURE__*/React.createElement(Step1SelectOP, {
    onSelect: handleSelectOp,
    clona: clona
  })) : /*#__PURE__*/React.createElement(Step2Controllo, {
    key: formKey,
    op: selectedOp,
    onBack: handleBack,
    onDone: handleDone,
    clona: clona,
    onOpCreato: handleOpCreato,
    riprendiId: riprendiId,
    onCambiaOp: clona ? null : handleCambiaOp
  })));
};
var root = ReactDOM.createRoot(document.getElementById('root'));
root.render(React.createElement(AperturaSegnalazione));
