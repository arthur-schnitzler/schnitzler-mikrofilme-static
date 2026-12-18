"""Konkordanz Transkribus-Seite <-> Originalbild (Mikrofilme UCLA).

Die Transkribus-Exporte (exports/<docId>/page/*.xml) nennen die Bilder nur
<docId>_<Seite>.jpg. Zugeordnet wird daher über
  - Dokumenttitel == Ordnername, bei Briefen == "<Briefordner>_<Unterordner>"
    (verglichen ohne Satz- und Leerzeichen) und
  - die Reihenfolge der Seiten bzw. der sortierten Dateinamen.
Werke liegen als JPG vor, Briefe als PDF mit genau einem eingebetteten JPEG.
Jede Zuordnung wird über Breite/Höhe aus der PAGE-XML geprüft (PDF: ±2 px).
Passt die Reihenfolge nicht, wird über die Abfolge der Bildmaße ausgerichtet.

Aufruf: python make_image_concordance.py <Bildordner> [Ausgabe.csv]
Seiten ohne sichere Zuordnung landen in <Ausgabe>_fehler.csv.
"""

import csv
import glob
import json
import os
import re
import subprocess
import sys
import unicodedata
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from lxml import etree
from PIL import Image

SRC = sys.argv[1]
OUT = sys.argv[2] if len(sys.argv) > 2 else "image_concordance.csv"
TOLERANCE = 2


def nfc(s):
    return unicodedata.normalize("NFC", s)


def key(s):
    """Vergleichsschlüssel: nur Buchstaben und Ziffern, klein."""
    return re.sub(r"[\W_]+", "", nfc(s)).lower()


def image_files(folder):
    names = [
        f for f in os.listdir(folder)
        if not f.startswith("._") and f.lower().endswith((".jpg", ".jpeg", ".pdf"))
    ]
    return [os.path.join(folder, f) for f in sorted(names, key=nfc)]


def size_of(path):
    if path.lower().endswith(".pdf"):
        out = subprocess.run(["pdfimages", "-list", path], capture_output=True, text=True).stdout
        rows = [r.split() for r in out.splitlines()[2:] if r.strip()]
        if len(rows) != 1:
            return None  # kein oder mehr als ein Bild im PDF
        return int(rows[0][3]), int(rows[0][4])
    try:
        with Image.open(path) as im:
            return im.size
    except OSError:
        return None  # unlesbar/beschädigt


rotated = set()


def close(a, b):
    return a is not None and abs(a[0] - b[0]) <= TOLERANCE and abs(a[1] - b[1]) <= TOLERANCE


# Ordner mit Bildern einsammeln, Schlüssel: Ordnername und Elternordner+Ordnername
candidates = defaultdict(list)
for root, dirs, files in os.walk(SRC):
    if not any(not f.startswith("._") and f.lower().endswith((".jpg", ".jpeg", ".pdf")) for f in files):
        continue
    name = os.path.basename(root)
    parent = os.path.basename(os.path.dirname(root))
    candidates[key(name)].append(root)
    candidates[key(parent + name)].append(root)

docs = []
for meta in sorted(glob.glob("exports/*/metadata.xml")):
    tree = etree.parse(meta)
    pages = sorted(glob.glob(os.path.join(os.path.dirname(meta), "page", "*.xml")))
    expected = []
    for p in pages:
        pg = etree.parse(p).find(".//{*}Page")
        expected.append((int(pg.get("imageWidth")), int(pg.get("imageHeight"))))
    docs.append((tree.findtext(".//docId"), nfc(tree.findtext(".//title")), pages, expected))

# Bildmaße aller in Frage kommenden Dateien parallel lesen (externe Platte, PDFs)
needed = {f for _, t, _, _ in docs for c in candidates.get(key(t), []) for f in image_files(c)}
# Zwischenspeicher, damit nicht jeder Lauf alle Dateien neu liest
CACHE = ".image_sizes_cache.json"
cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
todo = sorted(f for f in needed if os.path.relpath(f, SRC) not in cache)
with ThreadPoolExecutor(16) as ex:
    for f, s in zip(todo, ex.map(size_of, todo)):
        cache[os.path.relpath(f, SRC)] = s
json.dump(cache, open(CACHE, "w"))
sizes = {f: (tuple(cache[os.path.relpath(f, SRC)]) if cache[os.path.relpath(f, SRC)] else None) for f in needed}
unreadable = sorted(f for f, s in sizes.items() if s is None)


def match(files, expected):
    """Gibt die zugeordneten Dateien zurück (None, wo keine sichere Zuordnung)."""
    if len(files) >= len(expected) and all(close(sizes[f], e) for f, e in zip(files, expected)):
        return files[: len(expected)], "order"
    # längste gemeinsame Teilfolge, Maße gelten mit Toleranz als gleich
    n, m = len(expected), len(files)
    L = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            if close(sizes[files[j]], expected[i]):
                L[i][j] = L[i + 1][j + 1] + 1
            else:
                L[i][j] = max(L[i + 1][j], L[i][j + 1])
    result = [None] * n
    i = j = 0
    while i < n and j < m:
        if close(sizes[files[j]], expected[i]) and L[i][j] == L[i + 1][j + 1] + 1:
            result[i] = files[j]
            i += 1
            j += 1
        elif L[i + 1][j] >= L[i][j + 1]:
            i += 1
        else:
            j += 1
    fill_rotated(result, files, expected)
    return result, "size-alignment"


def fill_rotated(result, files, expected):
    """Füllt Lücken mit in Transkribus gedrehten Bildern (Breite/Höhe vertauscht).

    Nur wenn zwischen zwei zugeordneten Nachbarn genau so viele ungenutzte
    Dateien liegen wie Seiten fehlen und alle gedreht passen.
    """
    pos = {f: j for j, f in enumerate(files)}
    i = 0
    while i < len(result):
        if result[i] is not None:
            i += 1
            continue
        k = i
        while k < len(result) and result[k] is None:
            k += 1
        lo = pos[result[i - 1]] + 1 if i > 0 else 0
        hi = pos[result[k]] if k < len(result) else len(files)
        gap = files[lo:hi]
        if len(gap) == k - i and all(
            sizes[f] is not None and close((sizes[f][1], sizes[f][0]), expected[n])
            for n, f in zip(range(i, k), gap)
        ):
            for n, f in zip(range(i, k), gap):
                result[n] = f
                rotated.add(f)
        i = k


rows, errors = [], []
for doc_id, title, pages, expected in docs:
    folders = sorted(set(candidates.get(key(title), [])), key=lambda f: f.count(os.sep))
    best = None
    for folder in folders:  # flachster passender Ordner zuerst
        files = image_files(folder)
        result, method = match(files, expected)
        ok = sum(1 for f, e in zip(result, expected) if f and close(sizes[f], e))
        if best is None or ok > best[0]:
            best = (ok, folder, result, method)
        if ok == len(expected):
            break
    if best is None:
        errors.append([doc_id, title, "", "kein Ordner"])
        continue
    _, folder, result, method = best
    for p, e, f in zip(pages, expected, result):
        page_id = os.path.basename(p)[:-4]
        if f is None or not (close(sizes[f], e) or f in rotated):
            errors.append([doc_id, title, page_id, f"keine passende Datei in {os.path.relpath(folder, SRC)}"])
            continue
        rows.append([doc_id, title, page_id, nfc(os.path.relpath(f, SRC)), e[0], e[1], "rotated" if f in rotated else method])

with open(OUT, "w", newline="", encoding="utf-8") as fp:
    w = csv.writer(fp)
    w.writerow(["doc_id", "title", "page_id", "local_path", "width", "height", "method"])
    w.writerows(rows)
err_out = OUT.replace(".csv", "_fehler.csv")
with open(err_out, "w", newline="", encoding="utf-8") as fp:
    w = csv.writer(fp)
    w.writerow(["doc_id", "title", "page_id", "problem"])
    w.writerows(errors)

total = sum(len(d[2]) for d in docs)
print(f"{len(rows)} von {total} Seiten zugeordnet -> {OUT}")
print(f"{len(errors)} Probleme -> {err_out}")
print(f"{len(unreadable)} unlesbare Dateien unter den Kandidaten, z. B.:", [os.path.relpath(f, SRC) for f in unreadable[:3]])
print("über Bildmaße ausgerichtet:", sorted({r[1] for r in rows if r[6] != "order"}))
