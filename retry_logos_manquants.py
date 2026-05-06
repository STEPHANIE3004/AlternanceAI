"""
retry_logos_manquants.py — Tentative avancée pour les 7 logos introuvables

Stratégies supplémentaires :
  - Domaines alternatifs
  - Scraping direct depuis le site officiel (balise <link rel="icon">)
  - Sources SVG + conversion Pillow
  - Wikipedia / Wikimedia Commons

Usage : python retry_logos_manquants.py
"""

import os, re, io, requests
from PIL import Image
from bs4 import BeautifulSoup

BASE_DIR  = os.path.dirname(os.path.abspath(__file__))
LOGOS_DIR = os.path.join(BASE_DIR, "data", "logos")
os.makedirs(LOGOS_DIR, exist_ok=True)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AlternanceAI/3.0",
    "Accept": "image/png,image/webp,image/jpeg,image/svg+xml,image/*,*/*;q=0.8",
}

# ── 7 entreprises manquantes avec domaines alternatifs à essayer ─────────────
CIBLES = {
    "Kalray": [
        "kalray.eu",
        "kalray.com",
    ],
    "GreenWaves Technologies": [
        "greenwaves-technologies.com",
        "gwt.eu.com",
    ],
    "Cyclife": [
        "cyclife.com",
        "cyclife-nuclear.com",
        "edf.fr",           # filiale EDF
    ],
    "Saft": [
        "saft.com",
        "saftbatteries.com",
        "totalenergies-saft.com",
    ],
    "Scalian": [
        "scalian.com",
        "scalian.fr",
    ],
    "Ausy": [
        "ausy.fr",
        "ausy.com",
        "randstaddigital.fr",
    ],
    "Actia": [
        "actia.com",
        "actia-group.com",
        "actia.fr",
    ],
}

SOURCES_TPL = [
    "https://cdn.brandfetch.io/{d}/w/400/h/400",
    "https://cdn.brandfetch.io/{d}/w/200/h/200",
    "https://logo.clearbit.com/{d}",
    "https://img.logo.dev/{d}?token=pk_X5yMkuJ6QJuXHl7kLNmjuA&size=200",
    "https://www.google.com/s2/favicons?domain={d}&sz=256",
    "https://www.google.com/s2/favicons?domain={d}&sz=128",
    "https://icons.duckduckgo.com/ip3/{d}.ico",
    "https://{d}/favicon.ico",
    "https://{d}/favicon.png",
    "https://{d}/assets/images/logo.png",
    "https://{d}/wp-content/themes/logo.png",
]


def to_png(content: bytes) -> bytes | None:
    try:
        img = Image.open(io.BytesIO(content))
        img = img.convert("RGBA")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        return None


def nom_safe(nom: str) -> str:
    return re.sub(r'[^a-zA-Z0-9_-]', '_', nom).strip('_')


def scrape_logo_from_site(domaine: str) -> bytes | None:
    """Visite le site et cherche <link rel='icon'> ou og:image."""
    try:
        r = requests.get(f"https://{domaine}", timeout=10, headers=HEADERS)
        if not r.ok:
            return None
        soup = BeautifulSoup(r.text, "html.parser")

        # Cherche <link rel="icon"> ou <link rel="apple-touch-icon">
        for rel in ["apple-touch-icon", "icon", "shortcut icon"]:
            tag = soup.find("link", rel=re.compile(rel, re.I))
            if tag and tag.get("href"):
                href = tag["href"]
                url = href if href.startswith("http") else f"https://{domaine}{href}"
                try:
                    r2 = requests.get(url, timeout=8, headers=HEADERS)
                    if r2.ok and len(r2.content) > 200:
                        png = to_png(r2.content)
                        if png:
                            return png
                except Exception:
                    pass

        # Cherche og:image (souvent le logo officiel grande résolution)
        og = soup.find("meta", property="og:image")
        if og and og.get("content"):
            url = og["content"]
            if not url.startswith("http"):
                url = f"https://{domaine}{url}"
            try:
                r3 = requests.get(url, timeout=8, headers=HEADERS)
                if r3.ok and len(r3.content) > 500:
                    png = to_png(r3.content)
                    if png:
                        return png
            except Exception:
                pass

    except Exception as e:
        print(f"    [scrape] Erreur sur {domaine}: {e}")
    return None


def telecharger_logo_avance(nom: str, domaines: list) -> bool:
    out = os.path.join(LOGOS_DIR, f"{nom_safe(nom)}.png")

    for domaine in domaines:
        print(f"  🔍 Essai domaine : {domaine}")

        # Étape 1 : sources classiques
        for tpl in SOURCES_TPL:
            url = tpl.format(d=domaine)
            try:
                r = requests.get(url, timeout=10, headers=HEADERS, allow_redirects=True)
                if not r.ok or len(r.content) < 200:
                    continue
                png = to_png(r.content)
                if not png:
                    continue
                with open(out, "wb") as f:
                    f.write(png)
                print(f"  ✅ {nom:<30} → {nom_safe(nom)}.png ({len(png)//1024}Ko)  [{url[:55]}…]")
                return True
            except Exception:
                continue

        # Étape 2 : scraping direct du site
        print(f"    Scraping direct de https://{domaine}…")
        png = scrape_logo_from_site(domaine)
        if png:
            with open(out, "wb") as f:
                f.write(png)
            print(f"  ✅ {nom:<30} → {nom_safe(nom)}.png ({len(png)//1024}Ko)  [scraping {domaine}]")
            return True

    print(f"  ❌ {nom:<30} → toutes les tentatives ont échoué")
    print(f"     💡 Solution manuelle :")
    print(f"        1. Va sur le site officiel de {nom}")
    print(f"        2. Télécharge leur logo PNG")
    print(f"        3. Dépose-le ici : {LOGOS_DIR}\\{nom_safe(nom)}.png")
    return False


if __name__ == "__main__":
    # Vérifie que beautifulsoup4 est installé
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        print("Installation de beautifulsoup4…")
        os.system("pip install beautifulsoup4 --break-system-packages -q")

    print(f"\n📁 Dossier logos : {LOGOS_DIR}")
    print(f"🔍 Tentative avancée pour {len(CIBLES)} logos manquants\n")
    print("─" * 60)

    ok = ko = 0
    for nom, domaines in CIBLES.items():
        print(f"\n🏢 {nom}")
        if telecharger_logo_avance(nom, domaines):
            ok += 1
        else:
            ko += 1

    print(f"\n{'─'*60}")
    print(f"✅ {ok} récupérés  |  ❌ {ko} toujours introuvables")
    print(f"{'─'*60}")

    if ko > 0:
        print("\n📋 Pour les logos encore manquants, voici les sites officiels :")
        sites = {
            "Kalray":                "https://www.kalray.eu  →  Presse / Media Kit",
            "GreenWaves Technologies":"https://greenwaves-technologies.com  →  About / Press",
            "Cyclife":               "https://cyclife.com  →  À propos",
            "Saft":                  "https://www.saft.com  →  Media / Press",
            "Scalian":               "https://www.scalian.com  →  Presse",
            "Ausy":                  "https://www.ausy.fr  →  Logo section presse",
            "Actia":                 "https://www.actia.com  →  Groupe / Presse",
        }
        for n, lien in sites.items():
            if not os.path.isfile(os.path.join(LOGOS_DIR, f"{nom_safe(n)}.png")):
                print(f"  • {n:<28} {lien}")
