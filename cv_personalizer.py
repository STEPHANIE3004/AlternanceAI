"""
cv_personalizer.py — Personnalisation intelligente des CVs de base
Workflow : Recommandation → Validation → Génération PDF personnalisé + LM PDF

Étapes :
1. Analyse l'offre → choisit le meilleur CV parmi les 7
2. Reformule le titre vert du CV selon le poste
3. Remplace "Montrouge (92)" par la ville de l'offre
4. Ajoute le logo de l'entreprise en haut à droite
5. Génère la lettre de motivation en PDF
"""

import os, json, re, requests, tempfile, io
import fitz  # PyMuPDF

_BASE       = os.path.dirname(os.path.abspath(__file__))
CV_DIR      = os.path.join(_BASE, "cvs total")
DATA_DIR    = os.path.join(_BASE, "data")
GEN_DIR     = os.path.join(DATA_DIR, "generated_cvs")   # dossier de sortie des PDFs générés
ENV_FILE    = os.path.join(_BASE, ".env")

# Créer le dossier generated_cvs s'il n'existe pas
os.makedirs(GEN_DIR, exist_ok=True)

# ─── Données des 7 CVs ───────────────────────────────────────────────────────

CV_BASE = {
    "CV1": {
        "fichier":   "CV1_Defense_Aeronautique.pdf",
        "categorie": "Défense & Aéronautique",
        "titre_base": "Systèmes Embarqués Critiques, Temps Réel & Protocoles Industriels",
        "mots_cles": ["défense","aéronautique","embarqué critique","temps réel","bare-metal",
                      "stm32","rtos","cycle en v","can","uart","i2c","firmware","sûreté",
                      "do-178","avionique","militaire","thales","safran","dassault","airbus",
                      "mbda","naval group","knds","arquus","nexter","spatial"],
        "secteurs":  ["Défense","Aéronautique"],
    },
    "CV2": {
        "fichier":   "CV2_ESN_Embarque.pdf",
        "categorie": "ESN Embarqué Généraliste",
        "titre_base": "Systèmes Embarqués, Firmware & Intégration IoT",
        "mots_cles": ["esn","bureau d'études","intégration","firmware","iot","bsp","hal",
                      "driver","linux embarqué","yocto","cmake","jenkins","alten","serma",
                      "expleo","akkodis","capgemini","sii","scalian","assystem","adentis"],
        "secteurs":  ["ESN","Bureau d'études"],
    },
    "CV3": {
        "fichier":   "CV3_IA_Vision_Embarquee.pdf",
        "categorie": "IA & Vision Embarquée",
        "titre_base": "IA Embarquée, Vision par Ordinateur & Edge Computing",
        "mots_cles": ["ia","intelligence artificielle","vision","cnn","tensorflow","opencv",
                      "edge computing","deep learning","tflite","onnx","détection","image",
                      "traitement image","embarqué ia","raspberry pi","jetson","neural",
                      "machine learning","computer vision","reconnaissance"],
        "secteurs":  ["IA","Vision","Robotique"],
    },
    "CV4": {
        "fichier":   "CV4_Robotique_Autonomie.pdf",
        "categorie": "Robotique & Autonomie",
        "titre_base": "Robotique Autonome, Systèmes Embarqués & Vision Industrielle",
        "mots_cles": ["robotique","autonome","robot","navigation","lidar","slam","ros",
                      "capteur","cobotique","actuateur","servo","cinématique","trajectoire",
                      "drones","uav","véhicule autonome","adas","perception","exail"],
        "secteurs":  ["Robotique","Autonome","Maritime"],
    },
    "CV5": {
        "fichier":   "CV5_Industrie_Automatisation.pdf",
        "categorie": "Industrie & Automatisation",
        "titre_base": "Systèmes Embarqués Industriels, Automatisation & Contrôle-Commande",
        "mots_cles": ["industrie","automatisation","automate","plc","grafcet","ladder",
                      "scada","supervision","variateur","schneider","siemens","rockwell",
                      "4.0","industrie 4","capteur industriel","iiot","valeo","stellantis",
                      "automobile","production","maintenance","contrôle-commande"],
        "secteurs":  ["Industrie","Automobile","Énergie"],
    },
    "CV6": {
        "fichier":   "CV6_Logiciel_Dev.pdf",
        "categorie": "Développement Logiciel Embarqué",
        "titre_base": "Développement Logiciel Embarqué, Applications & IA",
        "mots_cles": ["logiciel","software","développement","java","python","c++","agile",
                      "scrum","git","gitlab","ci/cd","docker","tests","junit","mockito",
                      "jacoco","maven","api","backend","fullstack","application"],
        "secteurs":  ["Logiciel","Dev","ESN"],
    },
    "CV7": {
        "fichier":   "CV7_Nucleaire_Energie.pdf",
        "categorie": "Nucléaire & Énergie",
        "titre_base": "Systèmes Embarqués Critiques, Sûreté & Contrôle-Commande",
        "mots_cles": ["nucléaire","énergie","framatome","edf","cea","orano","sûreté",
                      "sûreté nucléaire","iec 61508","iso 26262","contrôle","commande",
                      "instrumentation","mesure","capteur","haute disponibilité","critique",
                      "schneider electric","areva","renouvelable","éolien","solaire"],
        "secteurs":  ["Nucléaire","Énergie"],
    },
}

# Domaines web des entreprises cibles — 110 entreprises, alternance France uniquement
# Clé = nom en minuscules (ou variante), valeur = domaine web officiel
DOMAINES_ENTREPRISES = {

    # ── Défense & Aéronautique ─────────────────────────────────────────────
    "thales":                   "thalesgroup.com",
    "safran":                   "safran.com",
    "airbus":                   "airbus.com",
    "mbda":                     "mbda-systems.com",
    "naval group":              "naval-group.com",
    "dassault":                 "dassault-aviation.com",
    "dassault aviation":        "dassault-aviation.com",
    "knds":                     "knds.com",
    "arquus":                   "arquus-defense.com",
    "arianegroup":              "ariane.group",
    "ariane group":             "ariane.group",
    "cnes":                     "cnes.fr",
    "nexter":                   "nexter-group.fr",
    "thales alenia space":      "thalesaleniaspace.com",
    "cs group":                 "csgroup.eu",

    # ── Semiconducteurs (présence FR) ──────────────────────────────────────
    "stmicroelectronics":       "st.com",
    "st":                       "st.com",
    "stm":                      "st.com",
    "nxp":                      "nxp.com",
    "infineon":                 "infineon.com",
    "texas instruments":        "ti.com",
    "analog devices":           "analog.com",
    "renesas":                  "renesas.com",
    "soitec":                   "soitec.com",
    "kalray":                   "kalray.eu",
    "greenwaves":               "greenwaves-technologies.com",
    "greenwaves technologies":  "greenwaves-technologies.com",
    "dolphin design":           "dolphin-design.fr",
    "lynred":                   "lynred.com",

    # ── Vision & IA Embarquée ──────────────────────────────────────────────
    "prophesee":                "prophesee.ai",
    "stereolabs":               "stereolabs.com",
    "outsight":                 "outsight.ai",
    "deepomatic":               "deepomatic.com",
    "datalogic":                "datalogic.com",
    "basler":                   "baslerweb.com",
    "teledyne flir":            "flir.com",
    "flir":                     "flir.com",
    "cognex":                   "cognex.com",
    "keyence":                  "keyence.fr",

    # ── Robotique & Autonomie ──────────────────────────────────────────────
    "exail":                    "exail.com",
    "exotec":                   "exotec.com",
    "wandercraft":              "wandercraft.eu",
    "softbank robotics":        "softbankrobotics.com",
    "aldebaran":                "softbankrobotics.com",
    "humarobotics":             "humarobotics.com",
    "niryo":                    "niryo.com",
    "naio":                     "naio-technologies.com",
    "naio technologies":        "naio-technologies.com",
    "balyo":                    "balyo.com",
    "immersion":                "immersion.fr",
    "staubli":                  "staubli.com",
    "stäubli":                  "staubli.com",
    "abb":                      "abb.com",
    "kuka":                     "kuka.com",
    "comau":                    "comau.com",
    "universal robots":         "universal-robots.com",

    # ── Véhicules Autonomes & ADAS ─────────────────────────────────────────
    "valeo":                    "valeo.com",
    "renault":                  "renault.com",
    "stellantis":               "stellantis.com",
    "peugeot":                  "stellantis.com",
    "citroen":                  "stellantis.com",
    "forvia":                   "forvia.com",
    "faurecia":                 "forvia.com",
    "continental":              "continental.com",
    "bosch":                    "bosch.com",
    "easymile":                 "easymile.com",
    "easy mile":                "easymile.com",
    "aptiv":                    "aptiv.com",
    "opmobility":               "opmobility.com",
    "op mobility":              "opmobility.com",
    "skf":                      "skf.com",
    "ge healthcare":            "gehealthcare.com",
    "gehealthcare":             "gehealthcare.com",
    "ge_healthcare":            "gehealthcare.com",

    # ── BTP & Infrastructures ──────────────────────────────────────────────
    "eiffage":                  "eiffage.com",

    # ── Industrie & Automatisation ─────────────────────────────────────────
    "schneider":                "se.com",
    "schneider electric":       "se.com",
    "siemens":                  "siemens.com",
    "emerson":                  "emerson.com",
    "honeywell":                "honeywell.com",
    "phoenix contact":          "phoenixcontact.com",
    "beckhoff":                 "beckhoff.com",

    # ── Nucléaire & Énergie ────────────────────────────────────────────────
    "edf":                      "edf.fr",
    "framatome":                "framatome.com",
    "cea":                      "cea.fr",
    "orano":                    "orano.group",
    "technicatome":             "technicatome.com",
    "cyclife":                  "cyclife.com",
    "engie":                    "engie.com",
    "totalenergies":            "totalenergies.com",
    "total energies":           "totalenergies.com",
    "saft":                     "saft.com",

    # ── ESN & Bureaux d'études ─────────────────────────────────────────────
    "alten":                    "alten.fr",
    "capgemini":                "capgemini.com",
    "expleo":                   "expleogroup.com",
    "assystem":                 "assystem.com",
    "sopra steria":             "soprasteria.com",
    "soprasteria":              "soprasteria.com",
    "scalian":                  "scalian.com",
    "sii":                      "groupe-sii.com",
    "groupe sii":               "groupe-sii.com",
    "atos":                     "eviden.com",
    "eviden":                   "eviden.com",
    "bertrandt":                "bertrandt.com",
    "akkodis":                  "akkodis.com",
    "akka":                     "akkodis.com",
    "serma":                    "serma-technologies.com",
    "serma technologies":       "serma-technologies.com",
    "segula":                   "segulatechnologies.com",
    "segula technologies":      "segulatechnologies.com",
    "ausy":                     "ausy.fr",
    "sogeti":                   "sogeti.com",
    "systerel":                 "systerel.fr",
    "devoteam":                 "devoteam.com",
    "aubay":                    "aubay.com",
    "inetum":                   "inetum.com",
    "hardis":                   "hardis-group.com",
    "hardis group":             "hardis-group.com",
    "witekio":                  "witekio.com",

    # ── Télécoms & Outils ──────────────────────────────────────────────────
    "nokia":                    "nokia.com",
    "ericsson":                 "ericsson.com",
    "orange":                   "orange.com",
    "keysight":                 "keysight.com",
    "rohde schwarz":            "rohde-schwarz.com",
    "rohde & schwarz":          "rohde-schwarz.com",
    "vector":                   "vector.com",
    "dspace":                   "dspace.com",
    "mathworks":                "mathworks.com",
    "matlab":                   "mathworks.com",
    "ansys":                    "ansys.com",

    # ── IoT & Systèmes connectés ───────────────────────────────────────────
    "withings":                 "withings.com",
    "netatmo":                  "netatmo.com",
    "kerlink":                  "kerlink.com",
    "lacroix":                  "lacroix-group.com",
    "actia":                    "actia.com",
    "syrlinks":                 "syrlinks.com",
    "anywaves":                 "anywaves.eu",

    # ── IA & Data ──────────────────────────────────────────────────────────
    "dataiku":                  "dataiku.com",
    "mistral":                  "mistral.ai",
    "mistral ai":               "mistral.ai",
    "lighton":                  "lighton.ai",
    "craft ai":                 "craft.ai",
    "idemia":                   "idemia.com",

    # ── Spatial & Drones ──────────────────────────────────────────────────
    "parrot":                   "parrot.com",
    "delair":                   "delair.aero",
    "azur drones":              "azurdrones.com",
}

# ─── Cache PDF base en mémoire (évite les lectures disque répétées) ──────────
# Chaque CV de base est lu UNE SEULE FOIS et gardé en mémoire comme bytes.
# Gain : ~200-300ms par génération (évite 2× fitz.open depuis disque).
_CV_BYTES_CACHE: dict[str, bytes] = {}

def _get_cv_bytes(cv_path: str) -> bytes:
    """Retourne les bytes du CV de base depuis le cache (lecture disque une seule fois)."""
    if cv_path not in _CV_BYTES_CACHE:
        with open(cv_path, "rb") as f:
            _CV_BYTES_CACHE[cv_path] = f.read()
    return _CV_BYTES_CACHE[cv_path]

# ─── Lecture du .env (clé API, coordonnées) ───────────────────────────────────

def _lire_env(nom):
    """Valeur de `nom` dans le fichier .env, sinon dans l'environnement, sinon ""."""
    if os.path.exists(ENV_FILE):
        with open(ENV_FILE, encoding="utf-8") as f:
            for line in f:
                cle, sep, valeur = line.partition("=")
                if sep and cle.strip() == nom:
                    return valeur.strip().strip('"')
    return os.environ.get(nom, "")

def _get_key():
    return _lire_env("GEMINI_API_KEY")

def _coordonnees():
    """Coordonnées de l'en-tête de la LM, lues dans le .env.
    Lève une erreur si l'une manque : une lettre sans contact ne doit pas partir.
    """
    noms = ("CONTACT_EMAIL", "CONTACT_TELEPHONE", "CONTACT_LINKEDIN", "CONTACT_GITHUB")
    valeurs = [_lire_env(n) for n in noms]
    manquantes = [n for n, v in zip(noms, valeurs) if not v]
    if manquantes:
        raise ValueError(f"Coordonnées absentes du fichier .env : {', '.join(manquantes)} (voir .env.example)")
    return valeurs

# ─── 1. RECOMMANDATION CV ─────────────────────────────────────────────────────

def scorer_cv(cv_code, texte_offre):
    """Score de matching d'un CV avec une offre (0-100)."""
    cv = CV_BASE[cv_code]
    texte = texte_offre.lower()
    hits = sum(1 for kw in cv["mots_cles"] if kw in texte)
    score = min(int(hits / max(len(cv["mots_cles"]), 1) * 200), 95)
    return max(score, 10)

def recommander_cv(entreprise: str, poste: str, description: str, localisation: str = "") -> dict:
    """
    Analyse l'offre et retourne le meilleur CV avec score et justification.
    Retourne:
      cv_code, fichier, categorie, score, justification, modifications_prevues, tous_scores
    """
    texte = f"{entreprise} {poste} {description}".lower()

    # Calcul des scores pour tous les CVs
    scores = {code: scorer_cv(code, texte) for code in CV_BASE}

    # Trouver le meilleur
    meilleur = max(scores, key=lambda k: scores[k])
    cv = CV_BASE[meilleur]

    # Générer justification via IA ou règles
    justification = _generer_justification(meilleur, entreprise, poste, scores[meilleur])

    # Reformuler le nouveau titre
    nouveau_titre = _reformuler_titre(cv["titre_base"], poste, entreprise)

    # Localisation de l'offre
    loc_finale = localisation.strip() if localisation.strip() else "France entière"

    modifications = [
        f"Titre reformulé : \"{nouveau_titre}\"",
        f"Localisation : \"Montrouge (92)\" → \"{loc_finale}\"",
        f"Logo {entreprise} ajouté en haut à droite du CV",
        f"Nom du fichier : Vanelle_Stephanie_{_safe_name(entreprise)}_{_safe_name(poste)}.pdf",
    ]

    return {
        "cv_code":           meilleur,
        "fichier":           cv["fichier"],
        "categorie":         cv["categorie"],
        "titre_base":        cv["titre_base"],
        "nouveau_titre":     nouveau_titre,
        "score":             scores[meilleur],
        "justification":     justification,
        "modifications":     modifications,
        "localisation":      loc_finale,
        "tous_scores":       {k: scores[k] for k in sorted(scores, key=lambda x: scores[x], reverse=True)},
    }

def _generer_justification(cv_code, entreprise, poste, score):
    cv = CV_BASE[cv_code]
    raisons = {
        "CV1": f"Ce CV met en avant tes compétences en systèmes bare-metal et temps réel avec Cycle en V — exactement ce que {entreprise} recherche pour un profil {poste} dans le secteur Défense/Aéro.",
        "CV2": f"Ce CV generaliste embarqué avec firmware, BSP et intégration IoT correspond parfaitement au profil ESN/bureau d'études visé par {entreprise} pour le poste {poste}.",
        "CV3": f"Ce CV valorise ton CNN de détection d'émotions et tes compétences TensorFlow/OpenCV — très aligné avec les besoins IA et vision embarquée de {entreprise} pour {poste}.",
        "CV4": f"Ce CV met en avant ton robot autonome Raspberry Pi+Arduino et tes compétences vision industrielle — parfait pour un poste robotique/autonomie comme {poste} chez {entreprise}.",
        "CV5": f"Ce CV valorise tes compétences automatisation industrielle (GRAFCET, PLC, contrôle-commande) — bien adapté au profil industriel de {entreprise} pour le poste {poste}.",
        "CV6": f"Ce CV met en avant ton stack logiciel (Java, Python, Git, Agile) et développement applicatif — correspond au profil software embarqué de {entreprise} pour {poste}.",
        "CV7": f"Ce CV axé sur la sûreté et le contrôle-commande en environnement critique correspond au secteur nucléaire/énergie de {entreprise} pour le poste {poste}.",
    }
    return raisons.get(cv_code, f"Ce CV ({CV_BASE[cv_code]['categorie']}) obtient {score}% de compatibilité avec cette offre.")

def _reformuler_titre(titre_base, poste, entreprise):
    """
    Reformule UNIQUEMENT la spécialité/domaine du titre vert.
    Le titre ne contient QUE le domaine technique — jamais "alternance",
    "ESIEA", "Stéphanie" ou le rythme, car ces infos sont déjà dans le CV
    comme texte fixe en dessous du titre.
    Format : "Domaine A, Domaine B & Domaine C"
    """
    import re as _re
    texte = f"{poste} {entreprise}".lower()

    def _mot(w):
        """Vérifie que w est présent comme mot entier (évite 'ia' dans 'scalian')."""
        return bool(_re.search(r'\b' + _re.escape(w) + r'\b', texte))

    def _any_mot(*mots):
        return any(_mot(w) for w in mots)

    # ── Électronique embarquée (EN PREMIER — très spécifique) ────────────────
    if _any_mot("électronique","electronique","electronic","fpga","vhdl","hdl","pcb",
                "schéma électronique","carte électronique","altium","cadence",
                "microprocesseur","ddr","high speed","interface rapide"):
        return "Électronique Embarquée, FPGA & Systèmes Critiques"

    # ── Cybersécurité & Cryptographie ─────────────────────────────────────────
    elif _any_mot("cybersécurité","cybersecurite","cyber","cryptographie",
                  "chiffrement","cryptography","hsm","pki","mission critical systems"):
        return "Systèmes Embarqués Critiques & Cybersécurité"

    # ── Nucléaire & Énergie (EN SECOND — très spécifique) ────────────────────
    elif _any_mot("nucléaire","nucleaire","framatome","orano","edf","reactor",
                  "sûreté nucléaire","instrumentation nucléaire","cea","areva"):
        return "Systèmes Embarqués Critiques & Sûreté Nucléaire"

    # ── Défense & Aéronautique (AVANT firmware — Thales/Airbus/RTOS → défense) ─
    elif _any_mot("défense","defense","avionique","aéronautique","aero","spatial",
                  "militaire","do-178","mbda","arquus","knds","nexter","dassault",
                  "thales","safran","naval group","airbus defense","arianegroup"):
        return "Systèmes Embarqués Critiques, Temps Réel & Défense"

    # ── Robotique & Autonomie (AVANT IA — lidar/slam sont d'abord robotique) ─
    elif _any_mot("robotique","robot","autonome","adas","navigation","drone","uav",
                  "cobot","cobotique","ros","véhicule autonome","lidar","slam",
                  "exail","eca group","softbank robotics","boston dynamics"):
        return "Robotique Autonome & Systèmes Embarqués"

    # ── IA & Vision (APRÈS robotique) ─────────────────────────────────────────
    elif _any_mot("intelligence artificielle","vision","deep learning","cnn",
                  "machine learning","computer vision","neural","détection",
                  "edge computing","tflite","onnx","tensorflow","keras") \
         or _mot("ia ") or texte.startswith("ia ") or " ia " in f" {texte} ":
        return "IA Embarquée & Vision par Ordinateur"

    # ── Industrie & Automatisation ────────────────────────────────────────────
    elif _any_mot("automatisation","plc","automate","grafcet","scada",
                  "supervision","variateur","iiot","contrôle-commande","worldgrid",
                  "iec 61508","iso 26262","controle-commande","industrie 4"):
        return "Systèmes Embarqués Industriels & Contrôle-Commande"

    # ── Firmware / BSP / IoT / RTOS ──────────────────────────────────────────
    elif _any_mot("firmware","bsp","driver","iot","linux embarqué",
                  "yocto","buildroot","rtos","zephyr","freertos"):
        return "Systèmes Embarqués, Firmware & Intégration IoT"

    # ── Logiciel / Software ───────────────────────────────────────────────────
    elif _any_mot("logiciel","software","développement","fullstack",
                  "backend","java","application","agile","api"):
        return "Développement Logiciel Embarqué & Applications"

    # ── Maritime & Naval ──────────────────────────────────────────────────────
    elif _any_mot("maritime","naval","sous-marin","sonar","torpille"):
        return "Systèmes Embarqués Critiques & Protocoles Industriels"

    else:
        # Fallback : partie gauche du titre de base
        partie_base = titre_base.split(" — ")[0] if " — " in titre_base else titre_base
        return partie_base

def _safe_name(s):
    """Convertit en nom de fichier safe."""
    s = re.sub(r'[^\w\s-]', '', s.strip())
    s = re.sub(r'\s+', '_', s)
    return s[:30]

# ─── 2. LOGO ENTREPRISE ──────────────────────────────────────────────────────

LOGOS_DIR = os.path.join(DATA_DIR, "logos")  # dossier pour logos manuels

def fetch_logo(entreprise: str) -> bytes | None:
    """Récupère le logo de l'entreprise.

    Priorité :
      1. Fichier local dans data/logos/  (ex: thales.png, thales.jpg, THALES.png…)
      2. Téléchargement internet (plusieurs sources)
      3. None → le CV est généré sans logo (pas de crash)

    Pour ajouter un logo manuellement :
      → Dépose le fichier PNG/JPG dans data/logos/
      → Nomme-le avec le nom de l'entreprise (ex: "Airbus.png", "MBDA.jpg")
    """
    os.makedirs(LOGOS_DIR, exist_ok=True)

    # Normalisation Unicode : "Systèmes" → "Systemes", "L'Oréal" → "LOreal"
    import unicodedata as _ud
    def _ascii(s):
        return _ud.normalize('NFKD', s).encode('ascii', 'ignore').decode('ascii')

    entreprise_ascii = _ascii(entreprise).strip()
    entreprise_lower = entreprise_ascii.lower().strip()

    # Variantes de noms "safe" pour la recherche locale
    nom_alpha      = re.sub(r'[^a-z0-9]', '', entreprise_lower)              # "navalgroup"
    nom_underscore = re.sub(r'[^a-z0-9]', '_', entreprise_lower).strip('_')  # "naval_group"
    nom_title_us   = re.sub(r'[^a-zA-Z0-9]', '_', entreprise_ascii).strip('_')  # "Naval_Group" ← format telecharger_logos.py

    # ── NIVEAU 1 : logo local dans data/logos/ ────────────────────────────────
    # Cherche TOUTES les variantes possibles (téléchargement auto + dépôt manuel)
    candidats_noms = [
        entreprise,                  # "Naval Group"       (dépôt manuel tel quel)
        entreprise_lower,            # "naval group"
        nom_alpha,                   # "navalgroup"        (cache fetch_logo)
        nom_underscore,              # "naval_group"
        nom_title_us,                # "Naval_Group"       ← format de telecharger_logos.py ✅
        entreprise.upper(),          # "NAVAL GROUP"
        entreprise.title(),          # "Naval Group"
        f"{nom_alpha}_auto",         # "navalgroup_auto"   (ancien cache)
        f"{nom_title_us}_auto",      # "Naval_Group_auto"
    ]
    nom_safe = nom_alpha  # utilisé pour la mise en cache niveau 3

    # Recherche exacte sur tous les candidats
    _PLACEHOLDER_SZ = 257373   # placeholder Brandfetch connu

    for ext in ("png", "jpg", "jpeg", "PNG", "JPG", "JPEG"):
        for nom_candidat in candidats_noms:
            path = os.path.join(LOGOS_DIR, f"{nom_candidat}.{ext}")
            if os.path.isfile(path):
                with open(path, "rb") as f:
                    data = f.read()
                if len(data) > 100 and len(data) != _PLACEHOLDER_SZ:
                    print(f"[Logo] ✅ Logo local trouvé (exact) : {os.path.basename(path)}")
                    return data
                elif len(data) == _PLACEHOLDER_SZ:
                    print(f"[Logo] ⚠ Placeholder détecté ({os.path.basename(path)}) → ignoré")

    # Recherche fuzzy : parcourt tous les fichiers PNG/JPG du dossier
    # → trouve "Alten.png" même si l'offre dit "ALTEN SA" ou "Worldgrid (ALTEN)"
    try:
        for fname in os.listdir(LOGOS_DIR):
            if not fname.lower().endswith((".png", ".jpg", ".jpeg")):
                continue
            fname_core = re.sub(r'[^a-z0-9]', '', fname.lower().rsplit(".", 1)[0])
            # Match si le nom du fichier contient le nom de l'entreprise OU inversement
            if (fname_core and nom_alpha and
                    (fname_core in nom_alpha or nom_alpha in fname_core)
                    and len(nom_alpha) >= 4):   # évite les faux positifs sur noms trop courts
                path = os.path.join(LOGOS_DIR, fname)
                with open(path, "rb") as f:
                    data = f.read()
                if len(data) > 100:
                    print(f"[Logo] ✅ Logo local trouvé (fuzzy) : {fname}  ← '{entreprise}'")
                    return data
    except Exception as _fe:
        print(f"[Logo] ⚠ Erreur recherche fuzzy : {_fe}")

    # ── NIVEAU 2 : détection intelligente du domaine ─────────────────────────
    # 1. Cherche dans le dictionnaire connu
    domaine = None
    for k, v in DOMAINES_ENTREPRISES.items():
        if k in entreprise_lower or entreprise_lower in k:
            domaine = v
            break

    # 2. Si pas trouvé → génère plusieurs variantes de domaine à tester
    if not domaine:
        # Essaie .com ET .fr ET .eu ET le nom complet avec tirets
        nom_tirets = re.sub(r'\s+', '-', entreprise_lower)
        domaines_a_tester = [
            f"{nom_safe}.com",
            f"{nom_safe}.fr",
            f"{nom_tirets}.com",
            f"{nom_tirets}.fr",
            f"{nom_safe}-group.com",
            f"{nom_safe}group.com",
        ]
        # On testera toutes ces variantes dans les sources
        print(f"[Logo] Entreprise inconnue '{entreprise}' — essai de {len(domaines_a_tester)} domaines")
    else:
        domaines_a_tester = [domaine]

    # ── NIVEAU 3 : téléchargement internet + mise en cache automatique ────────
    def _build_sources(dom):
        return [
            f"https://img.logo.dev/{dom}?token=pk_X5yMkuJ6QJuXHl7kLNmjuA",
            f"https://cdn.brandfetch.io/{dom}/w/200/h/200",
            f"https://logo.clearbit.com/{dom}",
            f"https://www.google.com/s2/favicons?domain={dom}&sz=128",
            f"https://icons.duckduckgo.com/ip3/{dom}.ico",
        ]

    _PLACEHOLDER_SZ = 257373   # taille connue du placeholder Brandfetch (à rejeter)

    def _to_png(content: bytes) -> bytes | None:
        """Convertit en PNG propre. Rejette : HTML, erreurs, placeholders monochromes."""
        if len(content) == _PLACEHOLDER_SZ:
            return None
        try:
            from PIL import Image as _Img
            from collections import Counter as _Counter
            img = _Img.open(io.BytesIO(content)).convert("RGBA")
            # Rejette les images uniformes (placeholders colorés)
            pixels = list(img.getdata())
            visibles = [p[:3] for p in pixels if p[3] > 30]
            if visibles:
                _, nb = _Counter(visibles).most_common(1)[0]
                if nb / len(visibles) > 0.75 and len(visibles) > 100:
                    return None
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            result = buf.getvalue()
            return result if len(result) >= 200 else None
        except Exception:
            return None

    for dom in domaines_a_tester:
        for url in _build_sources(dom):
            try:
                r = requests.get(url, timeout=8,
                                 headers={"User-Agent": "Mozilla/5.0 AlternanceAI/2.0"})
                if not r.ok or len(r.content) < 200:
                    continue

                # Convertir en vrai PNG (rejette automatiquement HTML/JSON/erreurs)
                png_bytes = _to_png(r.content)
                if not png_bytes:
                    continue

                # ✅ PNG valide → mise en cache
                cache_path = os.path.join(LOGOS_DIR, f"{nom_safe}.png")
                with open(cache_path, "wb") as f:
                    f.write(png_bytes)
                print(f"[Logo] ✅ Logo '{entreprise}' → {os.path.basename(cache_path)} ({len(png_bytes)//1024}Ko)  [domaine: {dom}]")
                return png_bytes

            except Exception as e:
                print(f"[Logo] ⚠ {url[:50]}... → {type(e).__name__}")
                continue

    # ── NIVEAU 4 : rien trouvé → guide l'utilisateur ─────────────────────────
    print(f"[Logo] ❌ Aucun logo automatique pour '{entreprise}'")
    print(f"[Logo] 💡 Solution : dépose manuellement le logo ici :")
    print(f"[Logo]    {LOGOS_DIR}\\{nom_safe}.png")
    print(f"[Logo]    ou dis à Claude Desktop : 'Utilise ce logo : [URL de l image]'")
    return None

# ─── 3. PERSONNALISATION PDF ──────────────────────────────────────────────────

COULEUR_VERT  = (45/255, 122/255, 58/255)   # #2d7a3a  — titre vert
COULEUR_TEXTE = (26/255, 26/255, 26/255)    # #1a1a1a  — texte principal

# Polices TTF avec support Unicode complet (em-dash, accents, etc.)
# Liberation Sans = métriquement compatible avec Helvetica
# Détection cross-platform : Linux → /usr/share, macOS → /Library, Windows → C:/Windows/Fonts
def _find_font(name_linux: str, name_mac: str, name_win: str) -> str | None:
    import sys, os
    candidates = []
    if sys.platform == "linux":
        candidates = [
            f"/usr/share/fonts/truetype/liberation/{name_linux}",
            f"/usr/share/fonts/liberation/{name_linux}",
            f"/usr/local/share/fonts/{name_linux}",
        ]
    elif sys.platform == "darwin":
        candidates = [
            f"/Library/Fonts/{name_mac}",
            f"/System/Library/Fonts/{name_mac}",
            os.path.expanduser(f"~/Library/Fonts/{name_mac}"),
        ]
    elif sys.platform == "win32":
        candidates = [
            f"C:/Windows/Fonts/{name_win}",
            f"C:/Windows/Fonts/liberation/{name_linux}",
        ]
    for path in candidates:
        if os.path.exists(path):
            return path
    return None  # PyMuPDF utilisera sa police builtin helv/hebo comme fallback

_FONT_BOLD    = _find_font("LiberationSans-Bold.ttf",    "Arial Bold.ttf",    "arialbd.ttf")
_FONT_REGULAR = _find_font("LiberationSans-Regular.ttf", "Arial.ttf",         "arial.ttf")

def _insert_font(page, fontname_alias: str, fontfile: str) -> str:
    """
    Enregistre une police TTF dans la page si elle n'y est pas déjà.
    Retourne le nom d'alias à utiliser pour insert_text.
    """
    try:
        page.insert_font(fontname=fontname_alias, fontfile=fontfile)
    except Exception:
        pass  # déjà enregistrée ou erreur non bloquante
    return fontname_alias

def analyser_zones_cv(cv_path: str) -> dict:
    """
    Analyse dynamiquement les zones importantes d'un CV AVANT toute modification.
    Appelée automatiquement par personaliser_cv() pour un diagnostic complet.

    Retourne un dict avec :
      - "titre"   : texte complet, coordonnées, police, taille
      - "contact" : texte complet, coordonnées, police, taille
      - "page"    : largeur et hauteur de la page
    """
    doc    = fitz.open(stream=_get_cv_bytes(cv_path), filetype="pdf")
    page   = doc[0]
    blocks = page.get_text("dict")["blocks"]
    pw, ph = page.rect.width, page.rect.height

    def _is_vert_titre(color_int: int) -> bool:
        r = (color_int >> 16) & 0xFF
        g = (color_int >>  8) & 0xFF
        b =  color_int        & 0xFF
        return (abs(r - 0x2d) <= 20 and abs(g - 0x7a) <= 20 and abs(b - 0x3a) <= 20
                and g > r and g > b)

    # Trouver le Y du premier span vert → seuil dynamique
    y_premier_vert = None
    for b in blocks:
        if b["type"] != 0:
            continue
        for line in b["lines"]:
            for span in line["spans"]:
                if _is_vert_titre(span["color"]) and span["size"] < 14:
                    y_premier_vert = span["bbox"][1]
                    break
            if y_premier_vert is not None:
                break
        if y_premier_vert is not None:
            break

    y_limite_titre = (y_premier_vert + 40) if y_premier_vert is not None else 80

    titre_spans    = []
    contact_span   = None
    contact_origin = None

    for b in blocks:
        if b["type"] != 0:
            continue
        for line in b["lines"]:
            for span in line["spans"]:
                text = span["text"]
                if not text.strip():
                    continue

                # Spans verts dans la zone titre uniquement (seuil dynamique)
                if (_is_vert_titre(span["color"])
                        and y_premier_vert is not None
                        and y_premier_vert <= span["bbox"][1] <= y_limite_titre
                        and span["size"] < 14):
                    titre_spans.append({
                        "text"  : text,
                        "bbox"  : span["bbox"],
                        "size"  : span["size"],
                        "font"  : span["font"],
                        "origin": span.get("origin"),
                    })

                # Span contenant "Montrouge" = ligne de contact
                if "Montrouge" in text and contact_span is None:
                    color_int = span["color"]
                    contact_span = {
                        "text"     : text,
                        "bbox"     : span["bbox"],
                        "size"     : span["size"],
                        "font"     : span["font"],
                        "origin"   : span.get("origin"),
                        "color_hex": f"#{color_int:06x}",
                    }

    doc.close()

    titre_spans.sort(key=lambda s: (round(s["bbox"][1], 0), s["bbox"][0]))

    result = {"page": {"width": pw, "height": ph}}

    if titre_spans:
        parts = []
        for s in titre_spans:
            t = s["text"]
            if parts and parts[-1] and not parts[-1][-1].isspace() and t and not t[0].isspace():
                parts.append(" ")
            parts.append(t)
        texte_complet = re.sub(r"\s+", " ", "".join(parts)).strip()
        result["titre"] = {
            "texte_complet": texte_complet,
            "nb_spans"     : len(titre_spans),
            "x_min"        : min(s["bbox"][0] for s in titre_spans),
            "y_min"        : min(s["bbox"][1] for s in titre_spans),
            "y_max"        : max(s["bbox"][3] for s in titre_spans),
            "fontsize"     : titre_spans[0]["size"],
            "font"         : titre_spans[0]["font"],
        }

    if contact_span:
        result["contact"] = contact_span

    # Log de synthèse
    print(f"[Analyse CV] {cv_path.split('/')[-1]} — page {pw:.0f}×{ph:.0f}pt")
    if "titre" in result:
        t = result["titre"]
        print(f"  Titre   : {t['nb_spans']} span(s), y={t['y_min']:.0f}→{t['y_max']:.0f}, "
              f"size={t['fontsize']:.1f}")
        print(f"  Texte   : '{t['texte_complet'][:80]}...'")
    if "contact" in result:
        c = result["contact"]
        print(f"  Contact : y={c['bbox'][1]:.0f}, size={c['size']:.1f}, "
              f"color={c['color_hex']}")
        print(f"  Texte   : '{c['text'].strip()}'")

    return result


def personaliser_cv(
    cv_code: str,
    entreprise: str,
    poste: str,
    localisation: str,
    nouveau_titre: str,
    logo_bytes: bytes | None,
    logo_taille: int = 28,           # hauteur max logo en points PDF — finit à y=28, titre à y=30.3 → pas de chevauchement
) -> str:
    """
    Génère un CV personnalisé en modifiant le PDF de base.
    Retourne le chemin du nouveau fichier PDF.
    """
    import tempfile as _tempfile, shutil as _shutil   # imports locaux en tête de fonction
    cv = CV_BASE[cv_code]
    src_path = os.path.join(CV_DIR, cv["fichier"])
    if not os.path.exists(src_path):
        raise FileNotFoundError(f"CV de base introuvable : {src_path}")

    os.makedirs(GEN_DIR, exist_ok=True)
    out_name = f"Vanelle_Stephanie_{_safe_name(entreprise)}_{_safe_name(poste)}.pdf"
    out_path = os.path.join(GEN_DIR, out_name)   # ← sauvegarde dans generated_cvs/

    # ── Pré-analyse dynamique du CV ─────────────────────────────────────────
    # Scanne chaque CV AVANT toute modification pour connaître les coordonnées
    # exactes de chaque zone (titre, contact) — aucune donnée en dur.
    print(f"\n{'─'*60}")
    print(f"[CV] Pré-analyse de {cv['fichier']}")
    zones = analyser_zones_cv(src_path)
    print(f"{'─'*60}\n")

    doc  = fitz.open(stream=_get_cv_bytes(src_path), filetype="pdf")
    page = doc[0]
    pw   = page.rect.width   # 595 pt

    # ── A. Remplacer le titre vert (redaction en premier, avant le logo) ───
    # Important : le logo est inséré APRÈS toutes les redactions pour ne jamais
    # être effacé par apply_redactions, même partiellement.
    _remplacer_titre_vert(page, nouveau_titre)

    # ── B. Remplacer "Montrouge (92)" par la localisation ─────────────────
    _remplacer_localisation(page, localisation)

    # ── C. Ajouter le logo en haut à droite (APRÈS toutes les redactions) ─
    # Logo inséré en dernier → jamais affecté par apply_redactions
    logo_status = "❌ non ajouté (aucun logo trouvé)"
    if logo_bytes:
        try:
            from PIL import Image as _PILImage, ImageFile as _PILImageFile
            _PILImageFile.LOAD_TRUNCATED_IMAGES = True

            _img = _PILImage.open(io.BytesIO(logo_bytes))
            _img.load()
            iw, ih = _img.size

            # Calcul proportionnel : fit dans MAX_W × MAX_H sans distorsion
            # MAX_H=28pt, y0=0 → logo finit à y≤28, titre commence à y=30.3 → zéro chevauchement
            MAX_W = 65
            MAX_H = logo_taille  # 28pt par défaut
            _scale = min(MAX_W / iw, MAX_H / ih)
            display_w = iw * _scale
            display_h = ih * _scale

            x1 = pw - 6
            x0 = x1 - display_w
            y0 = 0               # bord haut → utilise tout MAX_H
            y1 = y0 + display_h  # ≤ 28pt < 30.3pt (titre) → pas de chevauchement

            logo_rect = fitz.Rect(x0, y0, x1, y1)

            _img_rgba = _img.convert("RGBA")
            _buf = io.BytesIO()
            _img_rgba.save(_buf, format="PNG")
            clean_png = _buf.getvalue()

            inserted = False
            with _tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                tmp.write(clean_png)
                tmp_path = tmp.name
            try:
                page.insert_image(logo_rect, filename=tmp_path, overlay=True)
                inserted = True
            except Exception as _e:
                print(f"[CV] Insertion PNG échouée : {_e} — essai JPEG")
                try:
                    _img2 = _img.convert("RGB")
                    _buf2 = io.BytesIO()
                    _img2.save(_buf2, format="JPEG", quality=95)
                    with _tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp2:
                        tmp2.write(_buf2.getvalue())
                        tmp2_path = tmp2.name
                    page.insert_image(logo_rect, filename=tmp2_path, overlay=True)
                    os.unlink(tmp2_path)
                    inserted = True
                except Exception as _e2:
                    print(f"[CV] Insertion JPEG aussi échouée : {_e2}")
            finally:
                try: os.unlink(tmp_path)
                except: pass

            if inserted:
                logo_status = f"✅ ajouté ({display_w:.0f}×{display_h:.0f}pt)"
                print(f"[CV] Logo ajouté : {logo_rect} ({iw}x{ih}px → {display_w:.0f}x{display_h:.0f}pt)")
            else:
                logo_status = "⚠ logo téléchargé mais insertion échouée"
        except Exception as e:
            logo_status = f"⚠ erreur insertion : {e}"
            print(f"[CV] Erreur ajout logo : {e}")
    else:
        print(f"[CV] Pas de logo — voir data/logos/ pour en ajouter un manuellement")

    # Stratégie de sauvegarde : écrire d'abord dans un fichier temporaire
    # en dehors du dossier monté pour éviter les problèmes de permissions,
    # puis copier vers la destination finale.
    with _tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp_path = tmp.name

    doc.save(tmp_path, garbage=4, deflate=True)
    doc.close()

    # Copier le fichier temp vers la destination finale (overwrite si nécessaire)
    try:
        if os.path.exists(out_path):
            os.remove(out_path)
    except OSError:
        pass
    _shutil.copy2(tmp_path, out_path)
    os.unlink(tmp_path)

    print(f"[CV] Nouveau CV sauvegardé : {out_path}")
    print(f"[CV] Logo : {logo_status}")
    return out_path

def _get_image_ratio(img_bytes: bytes) -> float:
    """Retourne le ratio largeur/hauteur de l'image."""
    try:
        img = fitz.open(stream=img_bytes, filetype="png")
        pix = img[0].get_pixmap()
        return pix.width / max(pix.height, 1)
    except:
        try:
            img = fitz.open(stream=img_bytes, filetype="jpeg")
            pix = img[0].get_pixmap()
            return pix.width / max(pix.height, 1)
        except:
            return 1.5  # ratio par défaut

def _remplacer_titre_vert(page, nouveau_titre: str):
    """
    Remplace DYNAMIQUEMENT la spécialité dans le titre vert du CV.

    Structure originale : "Spécialité — Étudiante ingénieure ESIEA — Alternance..."
    Résultat            : "nouveau_titre — Étudiante ingénieure ESIEA — Alternance..."

    Algorithme :
      1. Scanner TOUS les spans verts dans la zone haute (y < 80pt) — aucune coordonnée en dur
      2. Reconstruire le texte complet du titre
      3. Extraire le suffixe ESIEA (tout après le PREMIER " — ")
      4. Redacter la zone et réinsérer : nouveau_titre + " — " + esiea_suffix
      5. Police et taille récupérées dynamiquement depuis le span original
    """
    # Couleur verte cible : #2d7a3a  (avec tolérance ±20 par canal)
    def _is_vert_titre(color_int: int) -> bool:
        r = (color_int >> 16) & 0xFF
        g = (color_int >>  8) & 0xFF
        b =  color_int        & 0xFF
        return (abs(r - 0x2d) <= 20 and abs(g - 0x7a) <= 20 and abs(b - 0x3a) <= 20
                and g > r and g > b)

    blocks = page.get_text("dict")["blocks"]

    # ── Passe 1 : trouver le Y du premier span vert (= début du titre) ────────
    # Le titre est TOUJOURS le premier bloc vert de la page (juste sous le nom).
    # On détermine ensuite dynamiquement la hauteur maximale de la zone titre
    # en n'incluant que les spans dans les 40pt qui suivent le premier span vert.
    # Cela évite d'avaler les headers de section (ex: "Expérience professionnelle")
    # qui sont aussi verts mais beaucoup plus bas.
    y_premier_vert = None
    for b in blocks:
        if b["type"] != 0:
            continue
        for line in b["lines"]:
            for span in line["spans"]:
                if _is_vert_titre(span["color"]) and span["size"] < 14:
                    y_premier_vert = span["bbox"][1]
                    break
            if y_premier_vert is not None:
                break
        if y_premier_vert is not None:
            break

    if y_premier_vert is None:
        print("[CV] ⚠ Aucun span vert trouvé sur cette page")
        return

    # Zone titre = du premier span vert jusqu'à +40pt max
    # (couvre 3-4 lignes de texte à 8-9pt, suffisant pour tous les CVs)
    y_limite_titre = y_premier_vert + 40
    print(f"[CV] Zone titre détectée : y={y_premier_vert:.0f} → y≤{y_limite_titre:.0f}pt (dynamique)")

    # ── Passe 2 : collecter les spans réellement dans la zone titre ───────────
    titre_spans = []
    for b in blocks:
        if b["type"] != 0:
            continue
        for line in b["lines"]:
            for span in line["spans"]:
                if (_is_vert_titre(span["color"])
                        and y_premier_vert <= span["bbox"][1] <= y_limite_titre
                        and span["size"] < 14):
                    titre_spans.append(span)

    if not titre_spans:
        print("[CV] ⚠ Titre vert non trouvé — pas de modification du titre")
        return

    # Trier par y puis x (ordre de lecture)
    titre_spans.sort(key=lambda s: (round(s["bbox"][1], 0), s["bbox"][0]))

    # Reconstruire le texte complet du titre en gérant les cassures de spans.
    # PyMuPDF peut couper un mot en deux spans différents sans espace entre eux
    # (ex: "...Étudiante" + "ingénieure..." → il faut insérer l'espace manquant).
    parts = []
    for s in titre_spans:
        text = s["text"]
        if parts and parts[-1] and not parts[-1][-1].isspace() and text and not text[0].isspace():
            parts.append(" ")    # espace manquant entre spans
        parts.append(text)
    texte_complet = re.sub(r"\s+", " ", "".join(parts)).strip()
    print(f"[CV] Texte titre original  : '{texte_complet}'")

    # Le suffixe est TOUJOURS forcé au format court et lisible :
    # "[Titre offre] — ESIEA — Alternance Sept. 2026 · 2 sem. école / 2 sem. entreprise"
    # "Étudiante ingénieure" retiré car trop long → le titre débordait sur 3 lignes
    esiea_suffix = "ESIEA — Alternance Sept. 2026 · 2 sem. école / 2 sem. entreprise"

    # Nouveau texte = titre exact de l'offre + séparateur + suffixe standardisé
    nouveau_texte = f"{nouveau_titre} — {esiea_suffix}"
    print(f"[CV] Nouveau texte titre   : '{nouveau_texte}'")

    # ── Zone à redacter : efface TOUT le texte original (pleine largeur) ────
    x0_zone    = min(s["bbox"][0] for s in titre_spans) - 1
    y0_zone    = min(s["bbox"][1] for s in titre_spans) - 1
    x1_redact  = page.rect.width - 5          # redaction pleine largeur → pas de résidu
    x1_text    = page.rect.width - 65 - 12   # nouveau texte s'arrête avant la zone logo (≈518pt)
    y1_zone    = max(s["bbox"][3] for s in titre_spans) + 2

    page.add_redact_annot(fitz.Rect(x0_zone, y0_zone, x1_redact, y1_zone), fill=(1, 1, 1))
    page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE)

    # ── Paramètres typographiques récupérés dynamiquement ─────────────────
    fontsize = titre_spans[0]["size"]           # ~8.8 — jamais codé en dur
    origin   = titre_spans[0].get("origin")     # (x, y) baseline du 1er span
    if origin:
        x_start    = origin[0]
        y_baseline = origin[1]
    else:
        # Fallback si "origin" absent (versions fitz < 1.24)
        x_start    = titre_spans[0]["bbox"][0]
        y_baseline = titre_spans[0]["bbox"][3] - 1

    max_width = x1_text - x_start - 5  # texte limité à 518pt → pas de chevauchement logo

    # ── Enregistrer la police TTF (support Unicode : em-dash, accents...) ──
    fname = _insert_font(page, "LibSansBold", _FONT_BOLD)

    # ── Réinsertion avec retour à la ligne précis ──────────────────────────
    _insert_wrapped_text(
        page,
        text      = nouveau_texte,
        x         = x_start,
        y         = y_baseline,
        max_width = max_width,
        fontsize  = fontsize,
        color     = COULEUR_VERT,
        fontname  = fname,
        fontfile  = _FONT_BOLD,
    )
    print(f"[CV] ✓ Titre remplacé (zone y={y0_zone:.0f}→{y1_zone:.0f}, "
          f"x={x_start:.0f}, size={fontsize:.1f})")

def _remplacer_localisation(page, nouvelle_loc: str):
    """
    Remplace dynamiquement la ville dans la ligne de contact du CV.

    La ligne de contact est un seul span :
        " email  ·  Montrouge (92)  ·  téléphone"

    Approche :
      1. Trouver le span contenant "Montrouge" par scan des blocs (dynamique)
      2. Remplacer "Montrouge (XX)" par `nouvelle_loc` dans le texte complet du span
      3. Redacter TOUT le span (y compris email + téléphone)
      4. Réinsérer le span complet modifié avec les propriétés typographiques exactes
         → couleur, taille et position récupérées depuis le span original
    """
    blocks = page.get_text("dict")["blocks"]

    contact_span   = None
    contact_origin = None

    for b in blocks:
        if b["type"] != 0:
            continue
        for line in b["lines"]:
            for span in line["spans"]:
                if "Montrouge" in span["text"]:
                    contact_span   = span
                    contact_origin = span.get("origin")
                    break
            if contact_span:
                break
        if contact_span:
            break

    if not contact_span:
        print("[CV] ⚠ 'Montrouge' introuvable — pas de modification de localisation")
        return

    texte_original = contact_span["text"]
    print(f"[CV] Span contact trouvé   : '{texte_original.strip()}'")

    # Remplacer "Montrouge (92)" ou toute variante "Montrouge (XX)"
    nouveau_texte = re.sub(r"Montrouge\s*(?:\(\d+\))?", nouvelle_loc, texte_original)
    if nouveau_texte == texte_original:
        # Fallback : remplacement simple sans regex
        nouveau_texte = texte_original.replace("Montrouge", nouvelle_loc)
    print(f"[CV] Nouveau texte contact : '{nouveau_texte.strip()}'")

    # ── Propriétés typographiques récupérées dynamiquement ────────────────
    color_int = contact_span["color"]
    color_rgb = (
        ((color_int >> 16) & 0xFF) / 255,
        ((color_int >> 8)  & 0xFF) / 255,
        ( color_int        & 0xFF) / 255,
    )
    fontsize = contact_span["size"]
    bbox     = contact_span["bbox"]  # (x0, y0, x1, y1)

    # Baseline : préférer "origin" (précis), sinon approximer depuis bbox
    if contact_origin:
        x_ins = contact_origin[0]
        y_ins = contact_origin[1]
    else:
        x_ins = bbox[0]
        y_ins = bbox[3] - 1   # approximation baseline

    # ── Redacter toute la zone du span ────────────────────────────────────
    # On étend légèrement vers la droite au cas où le nouveau texte est un peu
    # plus long que l'original (ex: "Paris (75)" → "Bordeaux (33)")
    page.add_redact_annot(
        fitz.Rect(bbox[0] - 1, bbox[1] - 1, page.rect.width - 5, bbox[3] + 1),
        fill=(1, 1, 1)
    )
    page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE)

    # ── Réinsérer avec les propriétés exactes du span original ────────────
    fname = _insert_font(page, "LibSansReg", _FONT_REGULAR)
    page.insert_text(
        (x_ins, y_ins),
        nouveau_texte,
        fontsize = fontsize,
        color    = color_rgb,
        fontname = fname,
    )
    print(f"[CV] ✓ Localisation remplacée : '{nouvelle_loc}' "
          f"(y={bbox[1]:.0f}, size={fontsize:.1f}, color=#{color_int:06x})")

def _text_width(text: str, fontname: str, fontfile: str | None, fontsize: float) -> float:
    """
    Calcule la largeur d'un texte en points PDF.
    Supporte les polices intégrées PyMuPDF ET les polices TTF externes.
    """
    if fontfile and os.path.exists(fontfile):
        try:
            font = fitz.Font(fontfile=fontfile)
            return font.text_length(text, fontsize=fontsize)
        except Exception:
            pass
    # Fallback : polices intégrées (hebo/helv) — fitz.get_text_length supporte ces noms
    builtin = "hebo" if "bold" in fontname.lower() or fontname in ("hebo", "LibSansBold") else "helv"
    try:
        return fitz.get_text_length(text, fontname=builtin, fontsize=fontsize)
    except Exception:
        # Dernière chance : estimation
        return len(text) * fontsize * 0.52


def _insert_wrapped_text(page, text, x, y, max_width, fontsize, color, fontname,
                         fontfile: str | None = None):
    """
    Insère du texte avec retour à la ligne automatique.
    Mesure précise via fitz.Font (TTF) ou fitz.get_text_length (polices intégrées).

    Paramètres:
        x, y      : position de la BASELINE du premier caractère de la 1ère ligne
        max_width : largeur max disponible en points PDF
        fontfile  : chemin TTF optionnel — utilisé pour la mesure si fourni
    """
    words = text.split()
    lines = []
    current_words = []

    for word in words:
        candidate = current_words + [word]
        width = _text_width(" ".join(candidate), fontname, fontfile, fontsize)
        if width > max_width and current_words:
            lines.append(" ".join(current_words))
            current_words = [word]
        else:
            current_words = candidate

    if current_words:
        lines.append(" ".join(current_words))

    line_height = fontsize * 1.35
    y_cur = y
    for line in lines:
        page.insert_text((x, y_cur), line, fontsize=fontsize, color=color, fontname=fontname)
        y_cur += line_height

# ─── 4. GÉNÉRATION LM EN PDF ──────────────────────────────────────────────────

def generer_lm_pdf(
    entreprise: str,
    poste: str,
    localisation: str,
    secteur: str,
    contenu_lm: str,
    out_name: str | None = None,
    logo_bytes: bytes | None = None,   # logo de l'entreprise (même coin que le CV)
) -> str:
    """Génère la lettre de motivation en PDF propre avec ReportLab.
    Si logo_bytes est fourni, le logo est dessiné en coin supérieur droit
    (même position et même taille que dans le CV personnalisé).
    """
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, HRFlowable
    from reportlab.lib.enums import TA_LEFT, TA_RIGHT, TA_JUSTIFY

    email, telephone, linkedin, github = _coordonnees()

    os.makedirs(GEN_DIR, exist_ok=True)
    if not out_name:
        out_name = f"LM_Vanelle_{_safe_name(entreprise)}_{_safe_name(poste)}.pdf"
    out_path = os.path.join(GEN_DIR, out_name)   # ← sauvegarde dans generated_cvs/

    doc = SimpleDocTemplate(
        out_path,
        pagesize=A4,
        leftMargin=2.5*cm, rightMargin=2.5*cm,
        topMargin=2.5*cm, bottomMargin=2.5*cm,
    )

    # ── Callback logo : dessiné sur chaque page (coin sup. droit, comme le CV) ─
    _logo_tmp_path = None   # chemin du fichier tmp PNG pour le logo
    if logo_bytes:
        try:
            from PIL import Image as _PILImg
            _pil = _PILImg.open(io.BytesIO(logo_bytes)).convert("RGBA")
            _iw, _ih = _pil.size
            # Même contrainte de taille que dans personaliser_cv
            _MAX_W, _MAX_H = 65, 28   # points PDF (même contrainte que CV)
            _scale = min(_MAX_W / _iw, _MAX_H / _ih)
            _dw, _dh = _iw * _scale, _ih * _scale
            # Écrire dans un fichier tmp (ReportLab drawImage attend un chemin)
            import tempfile as _tf
            _tmp = _tf.NamedTemporaryFile(suffix=".png", delete=False)
            _pil.save(_tmp.name, format="PNG")
            _tmp.close()
            _logo_tmp_path = _tmp.name
            _logo_dw, _logo_dh = _dw, _dh
            print(f"[LM] Logo préparé pour la LM : {_iw}x{_ih}px → {_dw:.0f}x{_dh:.0f}pt")
        except Exception as _le:
            print(f"[LM] ⚠ Impossible de préparer le logo LM : {_le}")
            _logo_tmp_path = None

    def _on_page(canvas, doc):
        """Callback ReportLab : dessine le logo en coin supérieur droit."""
        if not _logo_tmp_path:
            return
        try:
            from reportlab.lib.pagesizes import A4 as _A4
            _pw, _ph = _A4
            _margin_right = 2.5 * cm
            _margin_top   = 2.5 * cm
            # Position : coin supérieur droit, à l'intérieur de la marge
            _x = _pw - _margin_right - _logo_dw
            _y = _ph - _margin_top - _logo_dh  # y=bas du logo (ReportLab = bas en haut)
            canvas.saveState()
            canvas.drawImage(_logo_tmp_path, _x, _y,
                             width=_logo_dw, height=_logo_dh,
                             mask="auto", preserveAspectRatio=True)
            canvas.restoreState()
        except Exception as _ce:
            print(f"[LM] ⚠ Erreur dessin logo sur canvas : {_ce}")

    VERT = colors.HexColor("#2d7a3a")

    styles = getSampleStyleSheet()
    st_normal = ParagraphStyle("normal", parent=styles["Normal"],
                               fontSize=10, leading=16, spaceAfter=6,
                               alignment=TA_JUSTIFY, fontName="Helvetica")
    st_entete = ParagraphStyle("entete", parent=styles["Normal"],
                               fontSize=9, leading=13, alignment=TA_LEFT,
                               fontName="Helvetica", textColor=colors.HexColor("#555555"))
    st_titre  = ParagraphStyle("titre", parent=styles["Normal"],
                               fontSize=12, leading=16, spaceBefore=4, spaceAfter=2,
                               fontName="Helvetica-Bold", textColor=VERT)
    st_right  = ParagraphStyle("right", parent=styles["Normal"],
                               fontSize=9, leading=13, alignment=TA_RIGHT,
                               fontName="Helvetica", textColor=colors.HexColor("#555555"))

    story = []

    # ── En-tête expéditeur ─────────────────────────────────────────────────
    story.append(Paragraph("<b>Vanelle Stéphanie MANGOUA DJOUSSEU</b>", st_titre))
    story.append(Paragraph(
        "Étudiante ingénieure ESIEA — Systèmes Embarqués et Autonomes<br/>"
        f"{email} · {telephone}<br/>"
        f"{linkedin} · {github}",
        st_entete
    ))
    story.append(Spacer(1, 0.4*cm))
    story.append(HRFlowable(width="100%", thickness=1, color=VERT))
    story.append(Spacer(1, 0.4*cm))

    # ── Destinataire + lieu/date ───────────────────────────────────────────
    import datetime
    mois_fr = ["","janvier","février","mars","avril","mai","juin",
               "juillet","août","septembre","octobre","novembre","décembre"]
    today = datetime.date.today()
    # Ville de l'offre si précise, sinon ta ville (Montrouge) — format lettre française
    _ville_date = localisation.strip() if localisation and localisation.strip() not in ("", "France entière", "France") else "Montrouge"
    date_str = f"{_ville_date}, le {today.day} {mois_fr[today.month]} {today.year}"
    story.append(Paragraph(date_str, st_right))
    story.append(Spacer(1, 0.3*cm))
    story.append(Paragraph(f"<b>{entreprise}</b><br/>Service Recrutement", st_entete))
    story.append(Spacer(1, 0.5*cm))

    # ── Objet ──────────────────────────────────────────────────────────────
    story.append(Paragraph(
        f"<b>Objet :</b> Candidature — {poste} | Alternance 24 mois · Sept. 2026",
        ParagraphStyle("objet", parent=st_normal, fontName="Helvetica-Bold",
                       textColor=VERT, spaceAfter=12)
    ))

    # ── Corps de la lettre ─────────────────────────────────────────────────
    # Diviser le contenu en paragraphes
    paragraphes = [p.strip() for p in contenu_lm.split("\n\n") if p.strip()]
    # Supprimer une éventuelle ligne "Objet:" déjà présente dans le texte IA
    paragraphes = [p for p in paragraphes if not p.lower().startswith("objet")]

    for p in paragraphes:
        # Enlever les "\n" intra-paragraphe
        p_clean = p.replace("\n", " ").strip()
        if p_clean:
            story.append(Paragraph(p_clean, st_normal))

    # ── Formule de politesse ───────────────────────────────────────────────
    story.append(Spacer(1, 0.6*cm))
    story.append(Paragraph(
        "Dans l'attente de votre retour, je me tiens disponible pour un entretien "
        "à votre convenance et vous adresse mes sincères salutations.",
        st_normal
    ))
    story.append(Spacer(1, 0.8*cm))
    story.append(Paragraph("<b>Vanelle Stéphanie MANGOUA DJOUSSEU</b>", st_normal))

    doc.build(story, onFirstPage=_on_page, onLaterPages=_on_page)

    # Nettoyer le fichier PNG temporaire du logo
    if _logo_tmp_path and os.path.exists(_logo_tmp_path):
        try:
            os.unlink(_logo_tmp_path)
        except Exception:
            pass

    print(f"[LM] Lettre générée : {out_path}")
    return out_path

# ─── 5. GÉNÉRATION LM VIA IA ─────────────────────────────────────────────────

def generer_contenu_lm(entreprise, poste, secteur, description_offre=""):
    """Appelle Gemini ou retourne le prompt pour mode manuel."""
    PROFIL = """Vanelle Stéphanie MANGOUA DJOUSSEU — ESIEA 3e année SEA
Alternance 24 mois · Sept. 2026 · 2 sem. école / 2 sem. entreprise
Compétences : C/C++, Python, STM32, Arduino, Raspberry Pi, FPGA, RTOS, TensorFlow, OpenCV, UART/I2C/SPI
Stage InnovLab Technology Casablanca — firmwares C/Python, prototypes Arduino
Projets : CNN détection émotions (68%), Robot autonome, EsieaBot STM32, Surveillance UART/I2C"""

    prompt = f"""Génère une lettre de motivation professionnelle et percutante (max 350 mots).

PROFIL CANDIDAT :
{PROFIL}

OFFRE :
Entreprise : {entreprise}
Poste : {poste}
Secteur : {secteur}
Description : {description_offre[:400] if description_offre else 'N/A'}

RÈGLES ABSOLUES :
- Accroche originale (JAMAIS "Je me permets de vous contacter" ou "C'est avec intérêt")
- §1 : Pourquoi CETTE entreprise spécifiquement (culture, projets, valeurs)
- §2 : 2 projets concrets de Stéphanie directement liés au poste
- §3 : Proposition de valeur — ce qu'elle peut apporter + mini-projet innovant
- Conclusion call-to-action
- Ton : professionnel, enthousiaste, concis
- 350 mots maximum
- NE PAS inclure l'en-tête, la date, l'objet ou la signature — juste les paragraphes"""

    key = _get_key()
    if key:
        try:
            import urllib.request
            import urllib.parse
            payload = json.dumps({
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"maxOutputTokens": 1000, "temperature": 0.7}
            }).encode("utf-8")
            req = urllib.request.Request(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-pro:generateContent?key={key}",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST"
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                return {"mode": "auto", "contenu": text, "prompt": None}
        except Exception as e:
            print(f"[LM IA] Erreur Gemini : {e}")

    return {"mode": "manual", "contenu": None, "prompt": prompt}
