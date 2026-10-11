import os
import re
import sys
import shutil
import subprocess
from pathlib import Path
from urllib.parse import quote
from playwright.sync_api import sync_playwright
from PIL import Image
import img2pdf

def cerca_registri(comune: str, anno: str):
    print(f"[*] Ricerca archivistica per Località: '{comune}', Anno: '{anno}'...")
    manifests = set()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        # Emulazione browser desktop reale
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
        page = context.new_page()

        # Intercetta qualsiasi richiesta di rete diretta verso il DAM
        def catch_dam(url):
            found = re.findall(r'https://dam-antenati\.cultura\.gov\.it/antenati/containers/([a-zA-Z0-9_-]+)/manifest', url)
            for cid in found:
                manifests.add(f"https://dam-antenati.cultura.gov.it/antenati/containers/{cid}/manifest")

        page.on("request", lambda r: catch_dam(r.url))
        page.on("response", lambda r: catch_dam(r.url))

        # 1. Utilizzo del parametro corretto: localita (non descrizione) + filtro anno
        url_ricerca = f"https://antenati.cultura.gov.it/search-registry/?localita={quote(comune)}&anno_da={anno}&anno_a={anno}"
        print(f"[*] Navigazione su: {url_ricerca}")
        
        page.goto(url_ricerca, wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(3000)

        # 2. Estrazione di tutti gli URL ARK dei registri trovati
        html_search = page.content()
        ark_matches = re.findall(r'/ark:/12657/([a-zA-Z0-9_/-]+)', html_search)
        
        # Filtriamo gli ARK che puntano a unità archivistiche (registri: an_ua)
        registri_ark = set()
        for a in ark_matches:
            if "an_ua" in a:
                # Normalizza prendendo l'ID del registro (es. an_ua553564 o il percorso completo)
                clean_ark = a.split("?")[0].rstrip("/")
                registri_ark.add(f"https://antenati.cultura.gov.it/ark:/12657/{clean_ark}")

        print(f"[+] Individuati {len(registri_ark)} registri ARK per l'anno {anno}.")

        # 3. Visita ciascun registro per estrarre il relativo DAM manifest
        for ark_url in registri_ark:
            print(f"[*] Apertura scheda registro: {ark_url}")
            try:
                page.goto(ark_url, wait_until="networkidle", timeout=45000)
                page.wait_for_timeout(2000)
                
                content = page.content()
                # Cerca il pattern del manifest IIIF nel codice sorgente e negli script JSON
                dam_ids = re.findall(r'dam-antenati\.cultura\.gov\.it/antenati/containers/([a-zA-Z0-9_-]+)/manifest', content)
                for did in dam_ids:
                    manifests.add(f"https://dam-antenati.cultura.gov.it/antenati/containers/{did}/manifest")
            except Exception as e:
                print(f"[!] Errore apertura {ark_url}: {e}")

        browser.close()

    return sorted(list(manifests))

def main():
    if len(sys.argv) < 3:
        print("Uso: python scarica.py <comune> <anno>")
        sys.exit(1)

    comune = sys.argv[1].strip()
    anno = sys.argv[2].strip()

    manifest_list = cerca_registri(comune, anno)

    if not manifest_list:
        print(f"[!] Nessun registro IIIF trovato per '{comune}' nell'anno {anno}.")
        sys.exit(1)

    print(f"\n[✓] Recuperati {len(manifest_list)} Manifest IIIF. Avvio elaborazione...\n")

    output_dir = Path("output_pdf")
    output_dir.mkdir(exist_ok=True)

    for idx, manifest_url in enumerate(manifest_list, 1):
        print(f"==================================================")
        print(f"[{idx}/{len(manifest_list)}] Download: {manifest_url}")
        print(f"==================================================")

        # Pulizia workspace
        for d in Path(".").iterdir():
            if d.is_dir() and d.name not in ["output_pdf", ".github"]:
                shutil.rmtree(d, ignore_errors=True)

        res = subprocess.run(["antenati", manifest_url])
        if res.returncode != 0:
            print(f"[!] Errore durante il download del manifest: {manifest_url}")
            continue

        subdirs = [d for d in Path(".").iterdir() if d.is_dir() and d.name not in ["output_pdf", ".github", "temp_opt"]]
        if not subdirs:
            continue

        reg_dir = max(subdirs, key=lambda d: d.stat().st_mtime)
        immagini = sorted(list(reg_dir.glob("*.jpg")))
        if not immagini:
            continue

        print(f"[*] Ottimizzazione di {len(immagini)} scansioni (< 100 MB)...")
        temp_opt = Path("temp_opt")
        if temp_opt.exists():
            shutil.rmtree(temp_opt)
        temp_opt.mkdir()

        opt_files = []
        MAX_WIDTH = 1600

        for i, img_path in enumerate(immagini, 1):
            with Image.open(img_path) as img:
                img_conv = img.convert("L")  # Scala di grigi per dimezzare il peso
                if img_conv.width > MAX_WIDTH:
                    w_pct = MAX_WIDTH / float(img_conv.width)
                    h_size = int(float(img_conv.height) * float(w_pct))
                    img_conv = img_conv.resize((MAX_WIDTH, h_size), Image.Resampling.LANCZOS)
                
                p_out = temp_opt / f"pag_{i:04d}.jpg"
                img_conv.save(p_out, "JPEG", quality=72, optimize=True, progressive=True)
                opt_files.append(str(p_out))

        nome_pdf = output_dir / f"{reg_dir.name}.pdf"
        print(f"[*] Assemblaggio PDF: {nome_pdf.name}...")

        with open(nome_pdf, "wb") as f:
            f.write(img2pdf.convert(opt_files))

        peso_mb = os.path.getsize(nome_pdf) / (1024 * 1024)
        print(f"[✓] Concluso con successo: {nome_pdf.name} ({peso_mb:.2f} MB)")

        shutil.rmtree(temp_opt, ignore_errors=True)
        shutil.rmtree(reg_dir, ignore_errors=True)

    print("\n[✓] Tutti i PDF sono stati generati e salvati.")

if __name__ == "__main__":
    main()
