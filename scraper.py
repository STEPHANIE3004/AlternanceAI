"""
scraper.py — Recherche d'offres via APIs officielles
France Travail API + La Bonne Alternance + liens directs
"""

import requests
import os
import time
import threading

# ─── Chargement env dynamique ────────────────────────────────────────────────
_BASE = os.path.dirname(os.path.abspath(__file__))
_ENV  = os.path.join(_BASE, ".env")

def _load_env():
    if os.path.exists(_ENV):
        with open(_ENV, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if "=" in line and not line.startswith("#"):
                    k, v = line.split("=", 1)
                    os.environ[k.strip()] = v.strip().strip('"')

_load_env()

def _get_creds():
    """Relit les clés à chaque appel (gère save_config en direct)"""
    _load_env()
    return (
        os.environ.get("FT_CLIENT_ID", ""),
        os.environ.get("FT_CLIENT_SECRET", "")
    )

_ft_token = None
_ft_token_expiry = 0
_ft_lock = threading.Lock()

# ─── France Travail ──────────────────────────────────────────────────────────

def get_ft_token():
    global _ft_token, _ft_token_expiry
    now = time.time()
    # Fast path without lock
    if _ft_token and now < _ft_token_expiry:
        return _ft_token
    with _ft_lock:
        # Re-check inside lock (double-checked locking)
        now = time.time()
        if _ft_token and now < _ft_token_expiry:
            return _ft_token
        FT_CLIENT_ID, FT_CLIENT_SECRET = _get_creds()
        if not FT_CLIENT_ID or not FT_CLIENT_SECRET:
            return None
        try:
            r = requests.post(
                "https://entreprise.francetravail.fr/connexion/oauth2/access_token?realm=%2Fpartenaire",
                data={
                    "grant_type":    "client_credentials",
                    "client_id":     FT_CLIENT_ID,
                    "client_secret": FT_CLIENT_SECRET,
                    "scope":         "api_offresdemploiv2 o2dsoffre",
                },
                timeout=10
            )
            if r.ok:
                data = r.json()
                _ft_token = data.get("access_token")
                _ft_token_expiry = now + data.get("expires_in", 1200) - 60
                return _ft_token
            else:
                print(f"[FT Auth] HTTP {r.status_code} : {r.text[:200]}")
        except Exception as e:
            print(f"[FT Auth] Erreur token : {e}")
        return None

def scrape_france_travail(mots_cles, ville="", nb=50):
    offres = []
    token = get_ft_token()
    if not token:
        print("[FT] Pas de token — configure FT_CLIENT_ID / FT_CLIENT_SECRET dans /config")
        return offres
    try:
        params = {
            "motsCles":    mots_cles,
            "typeContrat": "EA",       # EA = Contrat d'apprentissage
            "nbrParPage":  min(nb, 100),
            "sort":        1,
        }
        r = requests.get(
            "https://api.francetravail.io/partenaire/offresdemploi/v2/offres/search",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            params=params,
            timeout=15
        )
        if r.ok:
            data = r.json()
            for o in data.get("resultats", []):
                lieu = o.get("lieuTravail", {})
                offres.append({
                    "titre":       o.get("intitule", "—"),
                    "entreprise":  o.get("entreprise", {}).get("nom", "—"),
                    "ville":       lieu.get("libelle", "—"),
                    "lien":        f"https://candidat.francetravail.fr/offres/recherche/detail/{o.get('id','')}",
                    "date":        o.get("dateCreation", "")[:10] if o.get("dateCreation") else "",
                    "source":      "France Travail",
                    "description": o.get("description", "")[:300],
                    "secteur":     o.get("secteurActiviteLibelle", ""),
                })
        else:
            print(f"[FT] Erreur API : {r.status_code} — {r.text[:200]}")
    except Exception as e:
        print(f"[FT] Exception : {e}")
    return offres

# ─── La Bonne Alternance ──────────────────────────────────────────────────────

# ROME codes pour systèmes embarqués et domaines connexes
ROME_CODES = "M1805,H1206,H1302,H2502,I1304,H1102,H2909"

def scrape_bonne_alternance(mots_cles, latitude=48.8534, longitude=2.3488, rayon=60, nb=50):
    """
    Utilise l'API officielle La Bonne Alternance (beta.gouv.fr).
    Endpoint v2 : /api/v2/jobs/min
    """
    offres = []

    # Essai endpoint v2 (plus récent)
    try:
        params = {
            "romes":     ROME_CODES,
            "longitude": longitude,
            "latitude":  latitude,
            "radius":    rayon,
            "caller":    "AlternanceAI",
            "sources":   "matcha,lba,offres",
        }
        r = requests.get(
            "https://labonnealternance.apprentissage.beta.gouv.fr/api/v2/jobs/min",
            params=params,
            timeout=15,
            headers={"Accept": "application/json"}
        )
        if r.ok:
            data = r.json()
            # Format v2
            for o in data.get("jobs", {}).get("results", [])[:nb]:
                offres.append({
                    "titre":       o.get("title") or o.get("intitule", "Alternance"),
                    "entreprise":  (o.get("company") or {}).get("name") or o.get("entreprise", {}).get("nom", "—"),
                    "ville":       (o.get("place") or {}).get("city") or (o.get("lieuTravail") or {}).get("libelle", "—"),
                    "lien":        o.get("url") or "https://labonnealternance.apprentissage.beta.gouv.fr",
                    "date":        (o.get("createdAt") or "")[:10],
                    "source":      "La Bonne Alternance",
                    "description": (o.get("description") or "")[:300],
                    "secteur":     "",
                })
            for c in data.get("companies", {}).get("results", [])[:20]:
                offres.append({
                    "titre":       "Entreprise susceptible de recruter",
                    "entreprise":  c.get("name", "—"),
                    "ville":       (c.get("place") or {}).get("city", "—"),
                    "lien":        c.get("url") or "https://labonnealternance.apprentissage.beta.gouv.fr",
                    "date":        "",
                    "source":      "La Bonne Alternance — Entreprise",
                    "description": "Entreprise identifiée comme susceptible de recruter en alternance dans ton domaine.",
                    "is_company":  True,
                })
            print(f"[LBA v2] {len(offres)} résultats")
            return offres
        else:
            print(f"[LBA v2] HTTP {r.status_code}, essai v1...")
    except Exception as e:
        print(f"[LBA v2] Exception : {e}, essai v1...")

    # Fallback endpoint v1
    try:
        params_v1 = {
            "romes":     ROME_CODES,
            "longitude": longitude,
            "latitude":  latitude,
            "radius":    rayon,
            "caller":    "AlternanceAI",
        }
        r = requests.get(
            "https://labonnealternance.apprentissage.beta.gouv.fr/api/v1/jobs",
            params=params_v1,
            timeout=15,
            headers={"Accept": "application/json"}
        )
        if r.ok:
            data = r.json()
            for o in data.get("jobs", {}).get("results", [])[:nb]:
                offres.append({
                    "titre":       o.get("title", "Alternance"),
                    "entreprise":  (o.get("company") or {}).get("name", "—"),
                    "ville":       (o.get("place") or {}).get("city", "—"),
                    "lien":        o.get("url") or "https://labonnealternance.apprentissage.beta.gouv.fr",
                    "date":        (o.get("createdAt") or "")[:10],
                    "source":      "La Bonne Alternance",
                    "description": (o.get("description") or "")[:300],
                    "secteur":     "",
                })
            for c in data.get("companies", {}).get("results", [])[:20]:
                offres.append({
                    "titre":       "Entreprise susceptible de recruter",
                    "entreprise":  c.get("name", "—"),
                    "ville":       (c.get("place") or {}).get("city", "—"),
                    "lien":        c.get("url") or "https://labonnealternance.apprentissage.beta.gouv.fr",
                    "date":        "",
                    "source":      "La Bonne Alternance — Entreprise",
                    "description": "Entreprise identifiée comme susceptible de recruter en alternance dans ton domaine.",
                    "is_company":  True,
                })
            print(f"[LBA v1] {len(offres)} résultats")
        else:
            print(f"[LBA v1] HTTP {r.status_code}")
    except Exception as e:
        print(f"[LBA v1] Exception : {e}")

    return offres

# ─── Liens directs plateformes ───────────────────────────────────────────────

def liens_directs(mots_cles):
    q = requests.utils.quote(mots_cles)
    plateformes = [
        ("LinkedIn",              f"https://www.linkedin.com/jobs/search/?keywords={q}&f_JT=I"),
        ("Indeed",                f"https://fr.indeed.com/jobs?q={q}&jt=internship"),
        ("Welcome to the Jungle", f"https://www.welcometothejungle.com/fr/jobs?query={q}&refinementList[contract_type_names][0]=Alternance"),
        ("Hellowork",             f"https://www.hellowork.com/fr-fr/emploi/recherche.html?k={q}&c=Alternance"),
        ("Handshake",             f"https://joinhandshake.com/stu/postings?query={q}"),
        ("Alternance.info",       f"https://www.alternance.info/offres-alternance/?q={q}"),
        ("APEC",                  f"https://www.apec.fr/candidat/recherche-emploi.html/emploi?motsCles={q}&typesContrat=215160"),
        ("Jobteaser",             f"https://www.jobteaser.com/fr/job-offers?search%5Bkeyword%5D={q}&search%5Bcontract_type%5D=apprenticeship"),
        ("La Bonne Alternance",   f"https://labonnealternance.apprentissage.beta.gouv.fr/recherche-emploi?romes={ROME_CODES}&caller=AlternanceAI"),
    ]
    offres = []
    for nom, lien in plateformes:
        offres.append({
            "titre":          f"Rechercher sur {nom}",
            "entreprise":     nom,
            "ville":          "France",
            "lien":           lien,
            "date":           "",
            "source":         f"Lien direct — {nom}",
            "description":    f"Voir toutes les offres '{mots_cles}' sur {nom}",
            "is_search_link": True,
        })
    return offres

# ─── Fonction principale ─────────────────────────────────────────────────────

def tout_scraper(mots_cles="systèmes embarqués alternance", ville="Île-de-France"):
    print(f"\n[Scraper] Recherche : '{mots_cles}' / '{ville}'")
    resultats = []

    print("[Scraper] France Travail API...")
    try:
        ft = scrape_france_travail(mots_cles, nb=50)
        resultats += ft
        print(f"[Scraper] France Travail : {len(ft)} offres")
    except Exception as e:
        print(f"[Scraper] France Travail échoué : {e}")

    print("[Scraper] La Bonne Alternance...")
    try:
        lba = scrape_bonne_alternance(mots_cles, nb=30)
        resultats += lba
        print(f"[Scraper] La Bonne Alternance : {len(lba)} résultats")
    except Exception as e:
        print(f"[Scraper] LBA échoué : {e}")

    print("[Scraper] Liens directs...")
    resultats += liens_directs(mots_cles)

    # Dédoublonnage par URL
    seen = set()
    uniques = []
    for o in resultats:
        key = o.get("lien", "")[:100]
        if key and key not in seen:
            seen.add(key)
            uniques.append(o)

    print(f"[Scraper] Total : {len(uniques)} résultats\n")
    return uniques
