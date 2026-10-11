import os
import re
import sys
import shutil
import subprocess
from pathlib import Path
from urllib.parse import quote
from playwright.sync_api import sync_playwright
import requests
from PIL import Image
import img2pdf

def cerca_registri_playwright(comune: str, anno: str):
    """Esegue la ricerca tramite browser headless per superare le protezioni JS/WAF."""
    manifest_urls = set()
    
    print(f"[*] Avvio browser headless per ricerca: {comune} ({anno})...")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
        page = context.new_page()

        # Intercetta chiamate al DAM in background
        def on_response(response):
            m = re.findall(r'https://dam-antenati\.cultura\.gov\.it/antenati/containers/([a-zA-Z0-9_-]+)/manifest', response.url)
            for cid in m:
                manifest_urls.add(f"https://dam-antenati.cultura.gov.it/antenati/containers/{cid}/manifest")

        page.on("response", on_response)

        # Costruisce URL con filtro descrizione e intervallo anni
        url = f"https://antenati.cultura.gov.it/search-registry/?descrizione={quote(comune)}&anno_da={anno}&anno_a={anno}"
        print(f"[*] Apertura pagina: {url}")
        
        try:
            page.goto(url, wait_until="networkidle", timeout=45000)
            page.wait_for_timeout(3000)
        except Exception as e:
            print(f"[!] Timeout o errore navigazione: {e}")

        # Se non trova con il nome esteso (es. Atena Lucana), prova il toponimo storico breve (es. Atena)
        cards = page.locator("a[href*='/ark:/']").all()
        if len(cards) == 0 and " " in comune:
            comune_breve = comune.split()[0]
            print(f"[*] Nessun risultato. Tentativo con denominazione storica: '{comune_breve}'...")
            url_alt = f"https://antenati.cultura.gov.it/search-registry/?descrizione={quote(comune_breve)}&anno_da={anno}&anno_a={anno}"
            page.goto(url_alt, wait_until="networkidle", timeout=45000)
            page.wait_for_timeout(3000)
            cards = page.locator("a[href*='/ark:/']").all()

        print(f"[+] Trovati {len(cards)} registri a video.")

        # Clicca o raccoglie i link ARK per forzare il caricamento dei manifest
        ark_links = set()
        for c in cards:
            href = c.get_attribute("href")
            if href and "/ark:/12657/" in href:
                ark_links.add(href if href.startswith("http") else f"https://antenati.cultura.gov.it{href}")

        # Cattura manifest DAM direttamente dal codice della pagina
        html_content = page.content()
        cids = re.findall(r'https://dam-antenati\.cultura\.gov\.it/antenati/containers/([a-zA-Z0-9_-]+)/manifest', html_content)
        for cid in cids:
            manifest_urls.add(f"https://dam-antenati.cultura.gov.it/antenati/containers/{cid}/manifest")

        # Visita ciascuna scheda registro per ricavare il manifest se non ancora presente
        for ark_url in ark_links:
            try:
                page.goto(ark_url, wait_until="networkidle", timeout=30000)
                page.wait_for_timeout(2000)
                cids_sub = re.findall(r'https://dam-antenati\.cultura\.gov\.it/antenati/containers/([a-zA-Z0-9_-]+)/manifest', page.content())
                for cid in cids_sub:
                    manifest_urls.add(f"https://dam-antenati.cultura.gov.it/antenati/containers/{cid}/manifest")
            except Exception:
                continue

        browser.close()

    return sorted(list(manifest_urls))


def main():
    if len(sys.argv) < 3:
        print("Uso: python scarica.py <comune> <anno>")
        sys.exit(1)

    comune = sys.argv[1].strip()
    anno = sys.argv[2].strip()

    manifest_list = cerca_registri_playwright(comune, anno)

    if not manifest_list:
        print(f"[!] Nessun registro IIIF trovato per '{comune}' nell'anno {anno}.")
        sys.exit(1)

    print(f"\n[✓] Individuati {len(manifest_list)} manifest. Inizio elaborazione...\n")

    output_dir = Path("output_pdf")
    output_dir.mkdir(exist_ok=True)

    for idx, manifest_url in enumerate(manifest_list, 1):
        print(f"--------------------------------------------------")
        print(f"[{idx}/{len(manifest_list)}] Download: {manifest_url}")

        # Pulisce cartelle temporanee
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

        print(f"[*] Ottimizzazione di {len(immagini)} pagine per garantire peso < 100 MB...")
        temp_opt = Path("temp_opt")
        if temp_opt.exists():
            shutil.rmtree(temp_opt)
        temp_opt.mkdir()

        opt_files = []
        MAX_WIDTH = 1600

        for i, img_path in enumerate(immagini, 1):
            with Image.open(img_path) as img:
                img_conv = img.convert("L")  # Scala di grigi ad alto contrasto
                if img_conv.width > MAX_WIDTH:
                    w_pct = MAX_WIDTH / float(img_conv.width)
                    h_size = int(float(img_conv.height) * float(w_pct))
                    img_conv = img_conv.resize((MAX_WIDTH, h_size), Image.Resampling.LANCZOS)
                
                p_out = temp_opt / f"pag_{i:04d}.jpg"
                img_conv.save(p_out, "JPEG", quality=72, optimize=True, progressive=True)
                opt_files.append(str(p_out))

        nome_pdf = output_dir / f"{reg_dir.name}.pdf"
        print(f"[*] Compilazione PDF: {nome_pdf.name}...")

        with open(nome_pdf, "wb") as f:
            f.write(img2pdf.convert(opt_files))

        peso_mb = os.path.getsize(nome_pdf) / (1024 * 1024)
        print(f"[✓] Concluso: {nome_pdf.name} ({peso_mb:.2f} MB)")

        shutil.rmtree(temp_opt, ignore_errors=True)
        shutil.rmtree(reg_dir, ignore_errors=True)

    print("\n[✓] Operazione completata. Tutti i PDF sono pronti.")

if __name__ == "__main__":
    main()
