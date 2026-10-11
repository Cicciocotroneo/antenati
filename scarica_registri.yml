import os
import re
import sys
import shutil
import subprocess
from pathlib import Path
from urllib.parse import quote
import requests
from PIL import Image
import img2pdf

def main():
    if len(sys.argv) < 3:
        print("Uso: python scarica.py <comune> <anno>")
        sys.exit(1)

    comune = sys.argv[1].strip()
    anno = sys.argv[2].strip()

    print(f"==================================================")
    print(f"[*] Ricerca registri: {comune} ({anno})")
    print(f"==================================================")

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    }

    # Interrogazione API/ricerca Antenati
    url_search = f"https://antenati.cultura.gov.it/search-registry/?descrizione={quote(comune)}&anno_da={anno}&anno_a={anno}"
    r = requests.get(url_search, headers=headers)

    # Individuazione dei manifest DAM
    cids = set(re.findall(r'https://dam-antenati\.cultura\.gov\.it/antenati/containers/([a-zA-Z0-9_-]+)/manifest', r.text))

    # Se non trova nel testo della pagina di ricerca, cerca gli ID ARK associati
    if not cids:
        arks = set(re.findall(r'/ark:/12657/([a-zA-Z0-9_/-]+)', r.text))
        for ark in arks:
            r_sub = requests.get(f"https://antenati.cultura.gov.it/ark:/12657/{ark}", headers=headers)
            found = re.findall(r'https://dam-antenati\.cultura\.gov\.it/antenati/containers/([a-zA-Z0-9_-]+)/manifest', r_sub.text)
            for f in found:
                cids.add(f)

    if not cids:
        print(f"[!] Nessun registro IIIF trovato per '{comune}' nell'anno {anno}.")
        sys.exit(1)

    print(f"[✓] Trovati {len(cids)} registri. Inizio download e compressione...\n")

    output_dir = Path("output_pdf")
    output_dir.mkdir(exist_ok=True)

    for idx, cid in enumerate(sorted(cids), 1):
        manifest_url = f"https://dam-antenati.cultura.gov.it/antenati/containers/{cid}/manifest"
        print(f"[{idx}/{len(cids)}] Elaborazione: {manifest_url}")

        for d in Path(".").iterdir():
            if d.is_dir() and d.name not in ["output_pdf", ".github"]:
                shutil.rmtree(d, ignore_errors=True)

        res = subprocess.run(["antenati", manifest_url])
        if res.returncode != 0:
            print(f"[!] Errore download per container {cid}")
            continue

        subdirs = [d for d in Path(".").iterdir() if d.is_dir() and d.name not in ["output_pdf", ".github", "temp_opt"]]
        if not subdirs:
            continue

        reg_dir = max(subdirs, key=lambda d: d.stat().st_mtime)
        immagini = sorted(list(reg_dir.glob("*.jpg")))
        if not immagini:
            continue

        temp_opt = Path("temp_opt")
        temp_opt.mkdir(exist_ok=True)
        opt_files = []
        MAX_WIDTH = 1600

        for i, img_path in enumerate(immagini, 1):
            with Image.open(img_path) as img:
                img_conv = img.convert("L")
                if img_conv.width > MAX_WIDTH:
                    w_pct = MAX_WIDTH / float(img_conv.width)
                    h_size = int(float(img_conv.height) * float(w_pct))
                    img_conv = img_conv.resize((MAX_WIDTH, h_size), Image.Resampling.LANCZOS)
                p_out = temp_opt / f"pag_{i:04d}.jpg"
                img_conv.save(p_out, "JPEG", quality=72, optimize=True, progressive=True)
                opt_files.append(str(p_out))

        nome_pdf = output_dir / f"{reg_dir.name}.pdf"
        with open(nome_pdf, "wb") as f:
            f.write(img2pdf.convert(opt_files))

        peso_mb = os.path.getsize(nome_pdf) / (1024 * 1024)
        print(f"[✓] Creato {nome_pdf.name} ({peso_mb:.2f} MB)")

        shutil.rmtree(temp_opt, ignore_errors=True)
        shutil.rmtree(reg_dir, ignore_errors=True)

if __name__ == "__main__":
    main()
