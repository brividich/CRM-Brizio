# Disegno tecnico INVENTATO (A3 orizzontale) per provare la ballonatura automatica.
# Scrive due file: con testo vero (come i PDF dei clienti) e "scansione" (solo immagine, per l'OCR).
import sys, os
import fitz

OUT = sys.argv[1]
SYM = "C:/Windows/Fonts/seguisym.ttf"
W, H = 1190, 842
doc = fitz.open(); pg = doc.new_page(width=W, height=H)
pg.insert_font(fontname="sym", fontfile=SYM)
NERO, GRIGIO = (0, 0, 0), (0.45, 0.45, 0.45)

def linea(a, b, w=0.8, c=NERO, tratt=None):
    pg.draw_line(a, b, color=c, width=w, dashes=tratt)
def testo(x, y, s, fs=9, font="helv", c=NERO):
    pg.insert_text((x, y), s, fontsize=fs, fontname=font, color=c)
def quota_h(x1, x2, y, ytesto, s):            # quota orizzontale con frecce stilizzate
    linea((x1, y), (x2, y), 0.5); linea((x1, y - 4), (x1, y + 4), 0.5); linea((x2, y - 4), (x2, y + 4), 0.5)
    testo((x1 + x2) / 2 - len(s) * 2.4, ytesto, s)
def riquadro(x, y, celle):                    # riquadro di tolleranza geometrica: [simbolo, valore, riferimenti...]
    cx = x
    for i, s in enumerate(celle):
        lw = 16 if i == 0 else max(16, len(s) * 5.2 + 8)
        pg.draw_rect(fitz.Rect(cx, y - 11, cx + lw, y + 4), color=NERO, width=0.6)
        testo(cx + 3, y, s, 10 if i == 0 else 8.5, "sym" if i == 0 else "helv")
        cx += lw
    return cx

# cornice e zone (8 colonne, 4 righe)
pg.draw_rect(fitz.Rect(20, 20, W - 20, H - 20), color=NERO, width=1.4)
pg.draw_rect(fitz.Rect(34, 34, W - 34, H - 34), color=NERO, width=0.8)
for i in range(8):
    x = 34 + (W - 68) / 8 * (i + 0.5)
    testo(x - 3, 30, str(8 - i), 8); testo(x - 3, H - 23, str(8 - i), 8)
    if i: linea((34 + (W - 68) / 8 * i, 20), (34 + (W - 68) / 8 * i, 34), 0.6); linea((34 + (W - 68) / 8 * i, H - 34), (34 + (W - 68) / 8 * i, H - 20), 0.6)
for j, L in enumerate("DCBA"):
    y = 34 + (H - 68) / 4 * (j + 0.5)
    testo(24, y + 3, L, 8); testo(W - 30, y + 3, L, 8)

# vista frontale: piastra con sede cuscinetto e due fori
P = fitz.Rect(150, 190, 530, 600)
pg.draw_rect(P, color=NERO, width=1.3, radius=0.03)
C = fitz.Point(340, 395)
pg.draw_circle(C, 95, color=NERO, width=1.3)
pg.draw_circle(C, 118, color=GRIGIO, width=0.5, dashes="[6 3] 0")
linea((C.x - 135, C.y), (C.x + 135, C.y), 0.4, GRIGIO, "[10 3 2 3] 0"); linea((C.x, C.y - 135), (C.x, C.y + 135), 0.4, GRIGIO, "[10 3 2 3] 0")
for yf in (250, 540):
    pg.draw_circle(fitz.Point(205, yf), 11, color=NERO, width=1.1)
    linea((185, yf), (225, yf), 0.4, GRIGIO, "[6 2 2 2] 0")
# testi della vista frontale
linea((C.x + 67, C.y - 67), (430, 250), 0.5); testo(432, 248, "Ø62 +0,019/0")
riquadro(432, 268, ["⌭", "0,01"])
linea((216, 242), (250, 215), 0.5); testo(252, 214, "Ø8 H8")
riquadro(252, 232, ["⌖", "Ø0,1", "A", "D"])
riquadro(252, 572, ["⌖", "Ø0,1", "A", "D"]); linea((216, 548), (250, 567), 0.5)
linea((120, 250), (195, 250), 0.4); linea((120, 540), (195, 540), 0.4); linea((128, 250), (128, 540), 0.5)
testo(80, 398, "96 ±0,03")
quota_h(150, 530, 640, 634, "142 ±0,1")
quota_h(150, 340, 170, 164, "(71)")
linea((520, 200), (560, 160), 0.5); testo(562, 158, "R3 ±0,2")
linea((150, 600), (120, 625), 0.5); testo(60, 628, "45° ±0,5°")
testo(560, 400, "80")
linea((545, 250), (545, 540), 0.5); linea((540, 250), (550, 250), 0.5); linea((540, 540), (550, 540), 0.5)
pg.draw_rect(fitz.Rect(560, 450, 574, 464), color=NERO, width=0.8); testo(564, 461, "D")

# vista laterale
S = fitz.Rect(760, 190, 860, 600)
pg.draw_polyline([(760, 190), (860, 190), (860, 300), (900, 300), (900, 490), (860, 490), (860, 600), (760, 600), (760, 190)], color=NERO, width=1.3)
testo(770, 180, "VISTA LATERALE", 8, c=GRIGIO)
quota_h(860, 900, 285, 275, "18,5 ±0,05")
riquadro(915, 330, ["⏥", "0,03"]); linea((900, 335), (915, 326), 0.5)
pg.draw_rect(fitz.Rect(915, 360, 929, 374), color=NERO, width=0.8); testo(919, 371, "A")
riquadro(915, 520, ["⊥", "0,05", "A"]); linea((900, 480), (915, 516), 0.5)
riquadro(650, 215, ["⌓", "0,2"]); linea((700, 220), (760, 240), 0.5); testo(652, 232, "SUP. C", 7, c=GRIGIO)
riquadro(650, 640, ["⌓", "0,15", "A"]); linea((720, 636), (760, 590), 0.5); testo(652, 657, "SUP. D", 7, c=GRIGIO)

# note
testo(60, 700, "NOTE:", 9)
testo(60, 714, "1. RUGOSITÀ Ra 1,6 SULLA SEDE A", 8)
testo(60, 726, "2. MARCARE P/N E S/N A INCHIOSTRO", 8)
testo(60, 738, "3. TOLLERANZE GENERALI ISO 2768-mK", 8)

# cartiglio
T = fitz.Rect(780, 690, W - 34, H - 34)
pg.draw_rect(T, color=NERO, width=1)
for y in (718, 746, 772): linea((T.x0, y), (T.x1, y), 0.6)
linea((990, 746), (990, T.y1), 0.6)
testo(790, 710, "SUPPORTO DI PROVA", 13)
testo(790, 737, "PN-DEMO-4471     DISEGNO SINTETICO - DATI INVENTATI", 8)
testo(790, 764, "MATERIALE 39NiCrMo3", 8); testo(1000, 764, "SCALA 1:2", 8)
testo(790, 790, "FOGLIO 1/1", 8); testo(1000, 790, "REV. A   ESP.A", 8)

doc.save(OUT + "_testo.pdf")
# "scansione": la stessa pagina solo come immagine a 200 dpi, leggermente ruotata come un foglio passato nello scanner
pix = pg.get_pixmap(dpi=200)
sc = fitz.open(); p2 = sc.new_page(width=W, height=H)
p2.insert_image(p2.rect, pixmap=pix, rotate=0)
sc.save(OUT + "_scansione.pdf")
print("ok", OUT)
