import os
import sys
import shutil
import subprocess
from pathlib import Path
from PIL import Image
import img2pdf

# Importa l'API client nativa già inclusa nel pacchetto antenati
from antenati.san.api import SanApiClient

def trova_registri_san(nome_comune: str, anno_target: str):
    print(f"[*] Navigazione gerarchica dell'archivio per: '{nome_comune}', Anno: {anno_target}...")
    client = SanApiClient()
    
    # 1. Recupera gli Archivi di Stato disponibili
    archivi = client.get_archives()
    
    # Cerchiamo nell'Archivio di Stato di pertinenza (es. Salerno o scansione generale)
    manifests = []
    
    # Normalizziamo la chiave di ricerca: prova sia il nome intero che il toponimo storico
    varianti = [nome_comune.lower(), nome_comune.split()[0].lower()]

    for arch in archivi:
        # Se stiamo cercando comuni campani/salernitani o limitrofi, velocizziamo filtrando
        # ma possiamo anche iterare su tutti se necessario
        arch_id = arch.get("id")
        arch_name = arch.get("name", "")

        try:
            fondi = client.get_series(arch_id)
        except Exception:
            continue

        for fondo in fondi:
            fondo_id = fondo.get("id")
            try:
                comuni = client.get_municipalities(fondo_id)
            except Exception:
                continue

            for c in comuni:
                c_nome = c.get("name", "").lower()
                # Verifica corrispondenza con Atena / Atena Lucana o il comune target
                if any(var == c_nome or var in c_nome for var in varianti):
                    c_id = c.get("id")
                    print(f"[+] Trovato comune nell'albero: '{c.get('name')}' in Archivio di '{arch_name}'")
                    
                    try:
                        registri = client.get_registries(c_id)
                    except Exception:
                        continue

                    for reg in registri:
                        reg_title = reg.get("title", "")
                        reg_year = str(reg.get("year", ""))
                        
                        # Controlla se l'anno corrisponde nel titolo o nel campo anno
                        if anno_target in reg_year or anno_target in reg_title:
                            manifest_url = reg.get("manifest") or reg.get("url")
                            if manifest_url:
                                print(f"  -> Registro individuato: {reg_title} | Manifest: {manifest_url}")
                                manifests.append((manifest_url, reg_title))

    return manifests

def main():
    if len(sys.argv) < 3:
        print("Uso: python scarica.py <comune> <anno>")
        sys.exit(1)

    comune = sys.argv[1].strip()
    anno = sys.argv[2].strip()

    registri = trova_registri_san(comune, anno)

    # Se non trova registri gerarchici, tentiamo la chiamata diretta via query URL
    if not registri:
        print(f"[!] Nessun registro trovato per '{comune}' nell'anno {anno}.")
        print("[*] Suggerimento: Se cerchi Atena Lucana nel 1809, prova a passare 'Atena' come parametro.")
        sys.exit(1)

    output_dir = Path("output_pdf")
    output_dir.mkdir(exist_ok=True)

    print(f"\n[✓] Inizio download e compressione di {len(registri)} registri...\n")

    for idx, (manifest_url, titolo) in enumerate(registri, 1):
        print(f"==================================================")
        print(f"[{idx}/{len(registri)}] Download: {titolo}")
        print(f"URL: {manifest_url}")
        print(f"==================================================")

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
                img_conv = img.convert("L")  # Scala di grigi (dimezza il peso)
                if img_conv.width > MAX_WIDTH:
                    w_pct = MAX_WIDTH / float(img_conv.width)
                    h_size = int(float(img_conv.height) * float(w_pct))
                    img_conv = img_conv.resize((MAX_WIDTH, h_size), Image.Resampling.LANCZOS)

                p_out = temp_opt / f"pag_{i:04d}.jpg"
                img_conv.save(p_out, "JPEG", quality=72, optimize=True, progressive=True)
                opt_files.append(str(p_out))

        nome_pulito = "".join(c if c.isalnum() or c in "-_" else "_" for c in reg_dir.name)
        nome_pdf = output_dir / f"{nome_pulito}.pdf"
        print(f"[*] Compilazione PDF: {nome_pdf.name}...")

        with open(nome_pdf, "wb") as f:
            f.write(img2pdf.convert(opt_files))

        peso_mb = os.path.getsize(nome_pdf) / (1024 * 1024)
        print(f"[✓] Registro completato: {nome_pdf.name} ({peso_mb:.2f} MB)")

        shutil.rmtree(temp_opt, ignore_errors=True)
        shutil.rmtree(reg_dir, ignore_errors=True)

    print("\n[✓] Operazione conclusa con successo!")

if __name__ == "__main__":
    main()
