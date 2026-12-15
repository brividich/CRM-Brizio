# Costruisce l'anteprima cliccabile «Ballonatura» dentro la cornice vera del portale (copia statica di Analisi quote).
import sys, json, base64, re, os
import fitz
B = os.path.dirname(os.path.abspath(__file__))
GUSCIO = os.path.join(B, "..", "artefatto", "index.html")
OUT = os.path.join(B, "artefatto", "index.html"); os.makedirs(os.path.dirname(OUT), exist_ok=True)

def png(pdf):
    return "data:image/png;base64," + base64.b64encode(fitz.open(pdf)[0].get_pixmap(dpi=130, colorspace=fitz.csGRAY).tobytes("png")).decode()
dati = {"testo": json.load(open(os.path.join(B, "esito_testo.json"), encoding="utf-8")),
        "ocr": json.load(open(os.path.join(B, "esito_ocr.json"), encoding="utf-8")),
        "img": {"testo": png(os.path.join(B, "disegno_testo.pdf")), "ocr": png(os.path.join(B, "disegno_scansione.pdf"))}}
pdf64 = base64.b64encode(open(os.path.join(B, "esito_testo_ballonato.pdf"), "rb").read()).decode()

g = open(GUSCIO, encoding="utf-8").read()
testa, resto = g.split('<div class="content">', 1)
piede = resto[resto.index('<footer class="bw-piede"'):]
testa = re.sub(r'<meta name="claude:search" content="[^"]*">', '<meta name="claude:search" content="Anteprima della ballonatura automatica di un disegno tecnico nel portale interno: uno script Python legge il PDF (testo o OCR), trova quote e tolleranze geometriche, propone i ballon numerati per zona e li abbina alle quote del programma CMM. Disegno e dati inventati; ballon trascinabili, modificabili, aggiungibili.">', testa)
testa = re.sub(r"<title>[^<]*</title>", "<title>Ballonatura - anteprima</title>", testa)
# via gli script dell'analisi quote (servono solo alla pagina di origine)
piede = re.sub(r"<script>\ndocument.addEventListener\('DOMContentLoaded'.*?</script>", "", piede, flags=re.S)

corpo = f'''<div class="content">
<style>{open(os.path.join(B, "bal.css"), encoding="utf-8").read()}</style>
<div class="prod bal">
  <div class="prod-head">
    <div>
      <span class="prod-eyebrow"><a href="#">Controllo dimensionale</a> › <a href="#">PN-DEMO-4471</a></span>
      <h1>Ballonatura</h1>
    </div>
    <div class="prod-filtri">
      <button type="button" class="prod-btn" disabled title="Nella versione vera scarica il disegno con i ballon + l'elenco">PDF ballonato</button>
      <button type="button" class="prod-btn" disabled title="Nella versione vera: elenco per il Form 3 del FAI">Elenco per il Form 3</button>
      <button type="button" class="prod-btn" disabled title="Nella versione vera: salva ballon e abbinamenti per questa revisione">Salva</button>
      <a class="prod-btn" href="#">? Guida</a>
    </div>
  </div>
  <div class="bal-banner"><b>Anteprima con disegno e dati inventati.</b> I ballon li ha proposti davvero lo script Python che leggerebbe i PDF della cartella BALLONATO / CARTELLA DISEGNI del P/N; le quote CMM sono quelle sintetiche del P/N di prova. Qui le modifiche non si salvano.</div>
  <div class="bal-barra">
    <div class="bal-campo"><span class="bal-et">Disegno</span><div class="bal-file">PN-DEMO-4471 REV. A ESP.A.pdf<small>\\\\novisrv\\Area Produzione\\DISEGNI\\PN-DEMO-4471\\CARTELLA DISEGNI</small></div></div>
    <div class="bal-campo"><span class="bal-et">Prova con</span><div class="bal-seg"><button type="button" data-fonte="testo">PDF con testo</button><button type="button" data-fonte="ocr">Scansione (OCR)</button></div></div>
    <div class="bal-conti" id="bal-conti"></div>
  </div>
  <p class="bal-letto" id="bal-letto"></p>
  <div class="bal-avviso" id="bal-avviso" hidden><b>Con la scansione</b> l'OCR legge le quote (± e Ø corretti in automatico) ma non i riquadri di tolleranza geometrica e una tolleranza (142 ±0,1 letta come 142): si aggiungono con «Aggiungi ballon» o da «Mostra testi scartati».</div>
  <div class="bal-layout">
    <div class="bal-tela">
      <div class="bal-strum">
        <button type="button" class="prod-btn" id="bal-aggiungi">+ Aggiungi ballon</button>
        <button type="button" class="prod-btn" id="bal-rinumera" title="Numera di nuovo per zona del foglio, dall'alto a sinistra">Rinumera per zona</button>
        <label class="bal-chk"><input type="checkbox" id="bal-scartati"> Mostra testi scartati</label>
        <span class="bal-sp"></span>
        <button type="button" class="prod-btn" id="bal-piu">+</button><button type="button" class="prod-btn" id="bal-meno">−</button><button type="button" class="prod-btn" id="bal-tutto">Tutto</button>
      </div>
      <svg class="bal-svg" id="bal-svg" xmlns="http://www.w3.org/2000/svg"></svg>
      <div class="bal-leg"><span><i style="border-color:var(--ok)"></i>abbinato a una quota CMM</span><span><i style="border-color:var(--warn)"></i>da scegliere</span><span><i style="border-color:var(--crit)"></i>la CMM non lo misura</span><span><i style="border-color:var(--man)"></i>controllo a mano / nota</span><span>rotella = zoom · trascina = sposta</span></div>
    </div>
    <div class="bal-lato" id="bal-lato"></div>
  </div>
</div>
<script id="bal-dati" type="application/json">{json.dumps(dati, ensure_ascii=False).replace("</", "<\\/")}</script>
<script>{open(os.path.join(B, "bal.js"), encoding="utf-8").read()}</script>
</div>
'''
open(OUT, "w", encoding="utf-8").write(testa + corpo + piede)
print("ok", os.path.getsize(OUT) // 1024, "KB")
