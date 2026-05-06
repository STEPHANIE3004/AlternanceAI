#!/usr/bin/env python3
"""
telecharger_logos_campagne.py
Script à lancer UNE FOIS sur ton Mac pour télécharger les vrais logos
de la Campagne Alternance 2026 dans data/logos/.

Usage :
    cd /chemin/vers/AlternanceAI
    python3 telecharger_logos_campagne.py
"""

import requests, os, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import io

BASE = Path(__file__).parent
LOGOS_DIR = BASE / "data" / "logos"
LOGOS_DIR.mkdir(parents=True, exist_ok=True)

# Timeout pour chaque téléchargement
TIMEOUT = 10

# ─── Sources des logos ───────────────────────────────────────────────────────
# Stratégie 1 : Clearbit (logo.clearbit.com/{domaine}) — qualité pro, fond blanc
# Stratégie 2 : URL directe connue
# Stratégie 3 : Brandfetch (brandfetch.com)

LOGOS = [
    # (nom_fichier, domaine_clearbit, url_fallback)
    ("Kilaly.png",                    "kilaly.fr",              None),
    ("Veolia.png",                    "veolia.com",             "https://upload.wikimedia.org/wikipedia/commons/thumb/4/45/Veolia_logo.svg/320px-Veolia_logo.svg.png"),
    ("Groupe_ADP.png",                "groupeadp.fr",           "https://upload.wikimedia.org/wikipedia/commons/thumb/8/89/Logo_ADP_2019.svg/320px-Logo_ADP_2019.svg.png"),
    ("Alcatel_Lucent.png",            "al-enterprise.com",      "https://upload.wikimedia.org/wikipedia/commons/thumb/3/38/Alcatel-Lucent_logo.svg/320px-Alcatel-Lucent_logo.svg.png"),
    ("ALDI.png",                      "aldi.fr",                "https://upload.wikimedia.org/wikipedia/commons/thumb/d/d0/ALDI_Nord_201x_logo.svg/320px-ALDI_Nord_201x_logo.svg.png"),
    ("Anvolia.png",                   "anvolia.com",            None),
    ("Groupe_BPCE.png",               "bpce.fr",                "https://upload.wikimedia.org/wikipedia/commons/thumb/4/4c/Groupe_BPCE_logo.svg/320px-Groupe_BPCE_logo.svg.png"),
    ("Brico_Depot.png",               "bricodepot.fr",          "https://upload.wikimedia.org/wikipedia/commons/thumb/3/3f/Brico-D%C3%A9p%C3%B4t-Logo.svg/320px-Brico-D%C3%A9p%C3%B4t-Logo.svg.png"),
    ("CEVA_Logistics.png",            "ceva.com",               "https://upload.wikimedia.org/wikipedia/commons/thumb/c/c9/CEVA_Logistics_logo.svg/320px-CEVA_Logistics_logo.svg.png"),
    ("CGI_Finance.png",               "cgifinance.fr",          None),
    ("Credit_Agricole_Immobilier.png","credit-agricole-immobilier.fr", "https://upload.wikimedia.org/wikipedia/commons/thumb/a/a1/Logo_Cr%C3%A9dit_Agricole.svg/320px-Logo_Cr%C3%A9dit_Agricole.svg.png"),
    ("Edelman.png",                   "edelman.com",            "https://upload.wikimedia.org/wikipedia/commons/thumb/2/2c/Edelman_logo.svg/320px-Edelman_logo.svg.png"),
    ("GAN_Eurocourtage.png",          "gan.fr",                 None),
    ("Geodis.png",                    "geodis.com",             "https://upload.wikimedia.org/wikipedia/commons/thumb/7/7f/Geodis_logo_2015.svg/320px-Geodis_logo_2015.svg.png"),
    ("Gaille_Groupe.png",             "gaille-groupe.fr",       None),
    ("Mecachrome.png",                "mecachrome.com",         None),
    ("Horiba.png",                    "horiba.com",             "https://upload.wikimedia.org/wikipedia/commons/thumb/8/8c/Horiba_logo.svg/320px-Horiba_logo.svg.png"),
    ("Norauto.png",                   "norauto.fr",             "https://upload.wikimedia.org/wikipedia/commons/thumb/4/49/Logo_norauto.svg/320px-Logo_norauto.svg.png"),
    ("ONERA.png",                     "onera.fr",               "https://upload.wikimedia.org/wikipedia/commons/thumb/5/5e/ONERA_logo.svg/320px-ONERA_logo.svg.png"),
    ("SPIE.png",                      "spie.com",               "https://upload.wikimedia.org/wikipedia/commons/thumb/2/2c/SPIE_logo.svg/320px-SPIE_logo.svg.png"),
]

# Couleurs de fallback si tout échoue
FALLBACK_COLORS = {
    "Kilaly.png":                    ("#1a3a6b", "#FFFFFF", ["kilaly"]),
    "Veolia.png":                    ("#009fda", "#FFFFFF", ["VEOLIA"]),
    "Groupe_ADP.png":                ("#003087", "#FFFFFF", ["GROUPE", "ADP"]),
    "Alcatel_Lucent.png":            ("#e4002b", "#FFFFFF", ["Alcatel", "Lucent"]),
    "ALDI.png":                      ("#003082", "#FFFFFF", ["ALDI"]),
    "Anvolia.png":                   ("#0078b4", "#FFFFFF", ["Anvolia"]),
    "Groupe_BPCE.png":               ("#6b2d8b", "#FFFFFF", ["GROUPE", "BPCE"]),
    "Brico_Depot.png":               ("#c8102e", "#FFFFFF", ["BRICO", "DÉPÔT"]),
    "CEVA_Logistics.png":            ("#00843d", "#FFFFFF", ["CEVA"]),
    "CGI_Finance.png":               ("#e30614", "#FFFFFF", ["CGI", "FINANCE"]),
    "Credit_Agricole_Immobilier.png":("#008a00", "#FFFFFF", ["Crédit", "Agricole"]),
    "Edelman.png":                   ("#003087", "#FFFFFF", ["edelman"]),
    "GAN_Eurocourtage.png":          ("#003087", "#FFFFFF", ["GAN"]),
    "Geodis.png":                    ("#c8102e", "#FFFFFF", ["GEODIS"]),
    "Gaille_Groupe.png":             ("#e4007c", "#FFFFFF", ["Gaillé", "Groupe"]),
    "Mecachrome.png":                ("#003366", "#FFFFFF", ["MECA", "CHROME"]),
    "Horiba.png":                    ("#003087", "#FFFFFF", ["HORIBA"]),
    "Norauto.png":                   ("#003082", "#FFFFFF", ["Norauto"]),
    "ONERA.png":                     ("#003087", "#FFFFFF", ["ONERA"]),
    "SPIE.png":                      ("#e84e0f", "#FFFFFF", ["SPIE"]),
}


def make_fallback_logo(filename, bg, fg, lines):
    """Génère un logo texte propre si le téléchargement échoue."""
    size = (225, 225)
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    W, H = size
    draw.rounded_rectangle([4, 4, W-4, H-4], radius=18, fill=bg)
    fs = 32 if len(lines) == 1 else 26
    font = None
    # Priorité Windows → Mac → Linux → défaut
    for path in [
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\calibrib.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]:
        try:
            font = ImageFont.truetype(path, fs)
            break
        except:
            continue
    if font is None:
        font = ImageFont.load_default()
    total_h = len(lines) * 38
    y = (H - total_h) // 2
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        tw = bbox[2] - bbox[0]
        draw.text(((W - tw) // 2, y), line, fill=fg, font=font)
        y += 42
    path = LOGOS_DIR / filename
    img.save(str(path), "PNG")


def try_download(url, dest_path, min_size=1000):
    """Télécharge une image et vérifie qu'elle est valide."""
    try:
        headers = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"}
        r = requests.get(url, timeout=TIMEOUT, headers=headers)
        if r.status_code == 200 and len(r.content) > min_size:
            # Valider l'image
            img = Image.open(io.BytesIO(r.content))
            img.load()
            # Convertir en PNG RGBA 225x225
            img = img.convert("RGBA")
            img.thumbnail((225, 225), Image.LANCZOS)
            # Fond blanc si transparent
            bg = Image.new("RGBA", (225, 225), (255, 255, 255, 0))
            offset = ((225 - img.width) // 2, (225 - img.height) // 2)
            bg.paste(img, offset, img)
            bg.save(str(dest_path), "PNG")
            return True
    except Exception as e:
        pass
    return False


def main():
    print(f"📂 Dossier logos : {LOGOS_DIR}\n")
    print("=" * 55)

    ok_count = 0
    fallback_count = 0

    for filename, domain, fallback_url in LOGOS:
        dest = LOGOS_DIR / filename
        print(f"  {filename}...", end=" ", flush=True)

        # Stratégie 1 : Clearbit
        clearbit_url = f"https://logo.clearbit.com/{domain}?size=225"
        if try_download(clearbit_url, dest):
            print("✅ Clearbit")
            ok_count += 1
            continue

        # Stratégie 2 : URL directe (Wikipedia/officielle)
        if fallback_url and try_download(fallback_url, dest):
            print("✅ URL directe")
            ok_count += 1
            continue

        # Stratégie 3 : Logo texte programmatique
        fb = FALLBACK_COLORS.get(filename)
        if fb:
            make_fallback_logo(filename, fb[0], fb[1], fb[2])
            print("⚠️  logo texte (réseau indisponible)")
            fallback_count += 1

    print("\n" + "=" * 55)
    print(f"✅ Vrais logos téléchargés : {ok_count}/20")
    print(f"⚠️  Logos texte (fallback)  : {fallback_count}/20")
    total = len(list(LOGOS_DIR.glob("*.png")))
    print(f"📁 Total logos dans data/logos/ : {total}")
    print("\nRedémarre Claude Desktop pour que les changements soient pris en compte.")


if __name__ == "__main__":
    main()
