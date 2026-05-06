"""
telecharger_logos.py — Télécharge et convertit les logos en vrais PNG

Usage :
    python telecharger_logos.py                      # tous les logos
    python telecharger_logos.py Airbus Thales MBDA   # entreprises spécifiques
    python telecharger_logos.py --force               # re-télécharge même si déjà présent

Logos sauvegardés dans : data/logos/
Valide chaque image avec Pillow (rejette HTML/JSON/erreurs)
"""

import os, sys, re, io, requests
from PIL import Image

BASE_DIR  = os.path.dirname(os.path.abspath(__file__))
LOGOS_DIR = os.path.join(BASE_DIR, "data", "logos")
os.makedirs(LOGOS_DIR, exist_ok=True)

# ─── Entreprises où tu peux postuler en alternance en France ─────────────────
# Domaines vérifiés — 110 entreprises, tous secteurs pertinents

ENTREPRISES = {

    # ── 1. Défense & Aéronautique (très présents en France) ─────────────────
    "Thales":                   "thalesgroup.com",
    "Safran":                   "safran.com",
    "Airbus":                   "airbus.com",
    "MBDA":                     "mbda-systems.com",
    "Naval Group":              "naval-group.com",
    "Dassault Aviation":        "dassault-aviation.com",
    "KNDS":                     "knds.com",
    "Arquus":                   "arquus-defense.com",
    "ArianeGroup":              "ariane.group",
    "CNES":                     "cnes.fr",
    "Nexter":                   "nexter-group.fr",
    "Thales Alenia Space":      "thalesaleniaspace.com",
    "CS Group":                 "csgroup.eu",

    # ── 2. Semiconducteurs avec présence FR ──────────────────────────────────
    "STMicroelectronics":       "st.com",
    "NXP":                      "nxp.com",
    "Infineon":                 "infineon.com",
    "Texas Instruments":        "ti.com",
    "Analog Devices":           "analog.com",
    "Renesas":                  "renesas.com",
    "Soitec":                   "soitec.com",
    "Kalray":                   "kalray.eu",
    "GreenWaves Technologies":  "greenwaves-technologies.com",
    "Dolphin Design":           "dolphin-design.fr",
    "Lynred":                   "lynred.com",

    # ── 3. Vision par Ordinateur & IA Embarquée ──────────────────────────────
    "Prophesee":                "prophesee.ai",
    "Stereolabs":               "stereolabs.com",
    "Outsight":                 "outsight.ai",
    "Deepomatic":               "deepomatic.com",
    "Datalogic":                "datalogic.com",
    "Basler":                   "baslerweb.com",
    "Teledyne FLIR":            "flir.com",
    "Cognex":                   "cognex.com",
    "Keyence":                  "keyence.fr",

    # ── 4. Robotique & Autonomie ──────────────────────────────────────────────
    "Exail":                    "exail.com",
    "Exotec":                   "exotec.com",
    "Wandercraft":              "wandercraft.eu",
    "SoftBank Robotics":        "softbankrobotics.com",
    "Humarobotics":             "humarobotics.com",
    "Niryo":                    "niryo.com",
    "Naïo Technologies":        "naio-technologies.com",
    "Balyo":                    "balyo.com",
    "Immersion":                "immersion.fr",
    "Stäubli":                  "staubli.com",
    "ABB":                      "abb.com",
    "KUKA":                     "kuka.com",
    "Comau":                    "comau.com",
    "Universal Robots":         "universal-robots.com",

    # ── 5. Véhicules Autonomes & ADAS ─────────────────────────────────────────
    "Valeo":                    "valeo.com",
    "Renault":                  "renault.com",
    "Stellantis":               "stellantis.com",
    "Forvia":                   "forvia.com",
    "Continental":              "continental.com",
    "Bosch":                    "bosch.com",
    "EasyMile":                 "easymile.com",
    "Aptiv":                    "aptiv.com",
    "OPmobility":               "opmobility.com",
    "SKF":                      "skf.com",
    "GE Healthcare":            "gehealthcare.com",

    # ── BTP & Infrastructures ──────────────────────────────────────────────────
    "Eiffage":                  "eiffage.com",

    # ── 6. Industrie & Automatisation ─────────────────────────────────────────
    "Schneider Electric":       "se.com",
    "Siemens":                  "siemens.com",
    "Emerson":                  "emerson.com",
    "Honeywell":                "honeywell.com",
    "Phoenix Contact":          "phoenixcontact.com",
    "Beckhoff":                 "beckhoff.com",

    # ── 7. Nucléaire & Énergie ────────────────────────────────────────────────
    "EDF":                      "edf.fr",
    "Framatome":                "framatome.com",
    "CEA":                      "cea.fr",
    "Orano":                    "orano.group",
    "TechnicAtome":             "technicatome.com",
    "Cyclife":                  "cyclife.com",
    "Engie":                    "engie.com",
    "TotalEnergies":            "totalenergies.com",
    "Saft":                     "saft.com",

    # ── 8. ESN & Bureaux d'études (alternance très courante) ─────────────────
    "Alten":                    "alten.fr",
    "Capgemini":                "capgemini.com",
    "Expleo":                   "expleogroup.com",
    "Assystem":                 "assystem.com",
    "Sopra Steria":             "soprasteria.com",
    "Scalian":                  "scalian.com",
    "SII":                      "groupe-sii.com",
    "Atos":                     "eviden.com",
    "Bertrandt":                "bertrandt.com",
    "Akkodis":                  "akkodis.com",
    "Serma Technologies":       "serma-technologies.com",
    "Segula Technologies":      "segulatechnologies.com",
    "Ausy":                     "ausy.fr",
    "Sogeti":                   "sogeti.com",
    "Systerel":                 "systerel.fr",
    "Devoteam":                 "devoteam.com",
    "Aubay":                    "aubay.com",
    "Inetum":                   "inetum.com",
    "Hardis Group":             "hardis-group.com",
    "Witekio":                  "witekio.com",

    # ── 9. Télécoms & Réseaux (avec bureaux FR) ───────────────────────────────
    "Nokia":                    "nokia.com",
    "Ericsson":                 "ericsson.com",
    "Orange":                   "orange.com",
    "Keysight":                 "keysight.com",
    "Rohde & Schwarz":          "rohde-schwarz.com",
    "Vector":                   "vector.com",
    "dSPACE":                   "dspace.com",
    "MathWorks":                "mathworks.com",
    "ANSYS":                    "ansys.com",

    # ── 10. IoT & Systèmes connectés (françaises) ─────────────────────────────
    "Withings":                 "withings.com",
    "Netatmo":                  "netatmo.com",
    "Kerlink":                  "kerlink.com",
    "Lacroix":                  "lacroix-group.com",
    "Actia":                    "actia.com",
    "Syrlinks":                 "syrlinks.com",
    "Anywaves":                 "anywaves.eu",

    # ── 11. IA & Data (startups françaises) ──────────────────────────────────
    "Dataiku":                  "dataiku.com",
    "Mistral AI":               "mistral.ai",
    "LightOn":                  "lighton.ai",
    "Craft AI":                 "craft.ai",
    "Idemia":                   "idemia.com",

    # ── 12. Spatial & Drones (France leader) ──────────────────────────────────
    "Parrot":                   "parrot.com",
    "Delair":                   "delair.aero",
    "Azur Drones":              "azurdrones.com",
}

# ─── Sources de téléchargement (ordre de priorité) ───────────────────────────

# Brandfetch mis EN DERNIER — il renvoie un placeholder vert uniforme
# pour les entreprises non enregistrées (257Ko, tous identiques)
SOURCES = [
    "https://logo.clearbit.com/{domaine}",
    "https://www.google.com/s2/favicons?domain={domaine}&sz=256",
    "https://www.google.com/s2/favicons?domain={domaine}&sz=128",
    "https://icons.duckduckgo.com/ip3/{domaine}.ico",
    "https://{domaine}/favicon.png",
    "https://{domaine}/favicon.ico",
    "https://cdn.brandfetch.io/{domaine}/w/200/h/200",   # en dernier (placeholder risqué)
]

# Taille du placeholder Brandfetch connu (à rejeter systématiquement)
TAILLE_PLACEHOLDER_BRANDFETCH = 257373

# ─── Fonctions ────────────────────────────────────────────────────────────────

def to_png(content: bytes) -> bytes | None:
    """Convertit en PNG et rejette : HTML, erreurs, placeholders monochromes."""
    # Rejeter immédiatement le placeholder Brandfetch connu
    if len(content) == TAILLE_PLACEHOLDER_BRANDFETCH:
        return None
    try:
        img = Image.open(io.BytesIO(content))
        img_rgba = img.convert("RGBA")

        # Détection placeholder : si >80% des pixels visibles sont la même couleur → faux logo
        pixels = list(img_rgba.getdata())
        visibles = [p[:3] for p in pixels if p[3] > 30]
        if visibles:
            from collections import Counter
            couleur_dom, nb_dom = Counter(visibles).most_common(1)[0]
            ratio = nb_dom / len(visibles)
            if ratio > 0.75 and len(visibles) > 100:
                return None   # image trop uniforme = placeholder

        buf = io.BytesIO()
        img_rgba.save(buf, format="PNG")
        result = buf.getvalue()
        # PNG résultant trop petit = probablement vide
        if len(result) < 200:
            return None
        return result
    except Exception:
        return None

def nom_safe(nom: str) -> str:
    return re.sub(r'[^a-zA-Z0-9_-]', '_', nom).strip('_')

def telecharger_logo(nom: str, domaine: str, force: bool = False) -> bool:
    out = os.path.join(LOGOS_DIR, f"{nom_safe(nom)}.png")

    # Déjà présent et valide ? (sauf si --force)
    if not force and os.path.isfile(out):
        with open(out, "rb") as f:
            data = f.read()
        if to_png(data):
            print(f"  ⏭  {nom:<32} → déjà présent ✅")
            return True
        else:
            print(f"  ⚠  {nom:<32} → corrompu, re-téléchargement…")
            os.remove(out)

    for tpl in SOURCES:
        url = tpl.format(domaine=domaine)
        try:
            r = requests.get(
                url, timeout=12,
                headers={
                    "User-Agent": "Mozilla/5.0 AlternanceAI/3.0",
                    "Accept": "image/png,image/webp,image/jpeg,image/*,*/*;q=0.8",
                },
                allow_redirects=True,
            )
            if not r.ok or len(r.content) < 200:
                continue

            png = to_png(r.content)
            if not png:
                continue

            with open(out, "wb") as f:
                f.write(png)
            print(f"  ✅ {nom:<32} → {nom_safe(nom)}.png ({len(png)//1024}Ko)  [{url[:50]}…]")
            return True

        except Exception:
            continue

    print(f"  ❌ {nom:<32} → introuvable")
    print(f"     💡 Dépose le PNG manuellement dans : {LOGOS_DIR}\\{nom_safe(nom)}.png")
    return False


# ─── Point d'entrée ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    force_mode = "--force" in sys.argv
    args_filtres = [a for a in sys.argv[1:] if a != "--force"]

    if args_filtres:
        cibles = {}
        for n in args_filtres:
            if n in ENTREPRISES:
                cibles[n] = ENTREPRISES[n]
            else:
                cibles[n] = re.sub(r'[^a-z0-9]', '', n.lower()) + ".com"
    else:
        cibles = ENTREPRISES

    print(f"\n📁 Dossier logos : {LOGOS_DIR}")
    print(f"🔍 {len(cibles)} entreprise(s) à traiter  {'[MODE FORCE]' if force_mode else ''}\n")

    ok = ko = 0
    for nom, domaine in cibles.items():
        if telecharger_logo(nom, domaine, force=force_mode):
            ok += 1
        else:
            ko += 1

    print(f"\n{'─'*60}")
    print(f"✅ {ok} logos OK  |  ❌ {ko} introuvables")
    print(f"{'─'*60}\n")

    fichiers = [f for f in os.listdir(LOGOS_DIR) if f.lower().endswith(('.png','.jpg','.jpeg'))]
    if fichiers:
        print(f"📂 {len(fichiers)} logos dans {LOGOS_DIR} :")
        for f in sorted(fichiers):
            sz = os.path.getsize(os.path.join(LOGOS_DIR, f))
            print(f"  • {f} ({sz//1024}Ko)")
    print("\n▶  Relance  python app.py  pour que les logos soient pris en compte.")
