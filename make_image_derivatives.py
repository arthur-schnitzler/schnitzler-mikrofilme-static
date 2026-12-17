"""Erzeugt aus den Originalbildern die Web-Fassungen für Cloudflare R2.

Liest image_concordance.csv und schreibt, benannt nach der Transkribus-page_id:
  <OUT>/view/<page_id>.jpg   Höhe höchstens VIEW_H (Breite höchstens VIEW_W),
                             damit Doppelseiten nicht zu klein werden
  <OUT>/thumb/<page_id>.jpg  Breite THUMB_PX
Briefe liegen als PDF mit genau einem JPEG vor; es wird verlustfrei mit
pdfimages (poppler) herausgezogen. Vorhandene Dateien werden übersprungen.

Aufruf: python make_image_derivatives.py <Bildordner> [Ausgabeordner] [--limit N]
"""

import argparse
import csv
import glob
import os
import subprocess
import tempfile
from concurrent.futures import ProcessPoolExecutor

from PIL import Image
from tqdm import tqdm

VIEW_H = 2400
VIEW_W = 4800
VIEW_QUALITY = 75
THUMB_PX = 300
THUMB_QUALITY = 75


def open_image(src, tmp):
    if not src.lower().endswith(".pdf"):
        return Image.open(src)
    prefix = os.path.join(tmp, "img")
    subprocess.run(["pdfimages", "-j", src, prefix], check=True)
    (extracted,) = glob.glob(prefix + "*")
    return Image.open(extracted)


def process(job):
    src, view, thumb = job
    if os.path.exists(view) and os.path.exists(thumb):
        return
    with tempfile.TemporaryDirectory() as tmp:
        with open_image(src, tmp) as im:
            im.load()
            if im.mode not in ("RGB", "L"):
                im = im.convert("RGB")
            v = im.copy()
            v.thumbnail((VIEW_W, VIEW_H), Image.LANCZOS)
            v.save(view + ".tmp", "JPEG", quality=VIEW_QUALITY, progressive=True, optimize=True)
            t = im.copy()
            t.thumbnail((THUMB_PX, THUMB_PX * 10), Image.LANCZOS)
            t.save(thumb + ".tmp", "JPEG", quality=THUMB_QUALITY, progressive=True, optimize=True)
    os.replace(view + ".tmp", view)
    os.replace(thumb + ".tmp", thumb)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("out", nargs="?", default="images_web")
    ap.add_argument("--concordance", default="image_concordance.csv")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    for sub in ("view", "thumb"):
        os.makedirs(os.path.join(args.out, sub), exist_ok=True)
    with open(args.concordance, encoding="utf-8") as fp:
        rows = list(csv.DictReader(fp))
    if args.limit:
        rows = rows[:: max(1, len(rows) // args.limit)][: args.limit]
    jobs = [
        (
            os.path.join(args.src, r["local_path"]),
            os.path.join(args.out, "view", f'{r["page_id"]}.jpg'),
            os.path.join(args.out, "thumb", f'{r["page_id"]}.jpg'),
        )
        for r in rows
    ]
    with ProcessPoolExecutor() as ex:
        list(tqdm(ex.map(process, jobs, chunksize=8), total=len(jobs)))


if __name__ == "__main__":
    main()
