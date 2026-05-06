"""
mcp_server.py — Serveur MCP pour AlternanceAI (Claude Desktop)
Workflow CV : traiter_offre → generer_cv_pour_offre → generer_lm_pour_offre
"""
import sys, json, sqlite3, datetime, os

_BASE = os.path.dirname(os.path.abspath(__file__))
DB    = os.path.join(_BASE, "data", "alternance.db")

# ─── Chargement du .env ──────────────────────────────────────────────────────
def _load_env():
    env_file = os.path.join(_BASE, ".env")
    if os.path.exists(env_file):
        with open(env_file, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if "=" in line and not line.startswith("#"):
                    k, v = line.split("=", 1)
                    os.environ[k.strip()] = v.strip().strip('"')

_load_env()
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")
CLAUDE_KEY = os.environ.get("CLAUDE_API_KEY", "")

# ─── DB ──────────────────────────────────────────────────────────────────────
# WAL mode est persistant dans le fichier SQLite — on le set une seule fois au démarrage
_WAL_SET = False

def get_db():
    global _WAL_SET
    con = sqlite3.connect(DB, timeout=10)
    con.row_factory = sqlite3.Row
    if not _WAL_SET:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")  # plus rapide, toujours safe
        _WAL_SET = True
    return con

def get_profil_str():
    try:
        con = get_db()
        row = con.execute("SELECT * FROM profil WHERE id=1").fetchone()
        con.close()
        if row:
            d = dict(row)
            comps = json.loads(d.get("competences","[]"))
            return (f"{d.get('nom','Stephanie')} — {d.get('titre_poste','')} — "
                    f"{d.get('localisation','')}\nCompetences : {', '.join(comps)}")
    except:
        pass
    return ("Vanelle Stephanie Mangoua Djousseu — ESIEA SEA 3e annee\n"
            "Alternance 24 mois · Septembre 2026 · Montrouge (92)\n"
            "Competences : C/C++, Python, STM32, Arduino, Raspberry Pi, FPGA, RTOS, CNN/TensorFlow, OpenCV\n"
            "Stage : InnovLab Technology Casablanca")

# ─── Helpers IA ──────────────────────────────────────────────────────────────
def _try_gemini(prompt, max_tokens=1500):
    if not GEMINI_KEY:
        return None
    try:
        from google import genai as google_genai
        client = google_genai.Client(api_key=GEMINI_KEY)
        resp = client.models.generate_content(
            model="gemini-2.0-flash",
            contents=prompt,
            config={"max_output_tokens": max_tokens}
        )
        return resp.text
    except:
        return None

def _try_claude(prompt, max_tokens=1500):
    if not CLAUDE_KEY:
        return None
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=CLAUDE_KEY)
        resp = client.messages.create(
            model="claude-sonnet-4-6", max_tokens=max_tokens,
            messages=[{"role":"user","content":prompt}])
        return resp.content[0].text
    except:
        return None

def _ia(prompt, max_tokens=1500, timeout=25):
    """Appel IA avec timeout explicite pour éviter les blocages MCP.
    Essaie Gemini d'abord, puis Claude, chacun avec un timeout de `timeout` secondes.
    shutdown(wait=False) évite de bloquer le thread MCP si l'API rame."""
    from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout

    def _run_gemini():
        return _try_gemini(prompt, max_tokens)

    def _run_claude():
        return _try_claude(prompt, max_tokens)

    for fn in (_run_gemini, _run_claude):
        ex = ThreadPoolExecutor(max_workers=1)
        try:
            future = ex.submit(fn)
            result = future.result(timeout=timeout)
            ex.shutdown(wait=False)
            if result:
                return result
        except (FuturesTimeout, Exception):
            ex.shutdown(wait=False)   # on n'attend PAS la fin du thread
            continue
    return None

# ─── Extraction infos depuis texte brut d'offre (REGEX UNIQUEMENT — pas d'appel IA) ──
def _extraire_infos_offre(texte):
    """Extrait entreprise, poste, localisation, secteur par regex pur — INSTANTANÉ, sans API."""
    import re
    lines = [l.strip() for l in texte.splitlines() if l.strip()]
    t = texte[:4000]
    tl = t.lower()

    # ── Entreprise ────────────────────────────────────────────────────────────
    entreprise = "—"
    MOT_EXCLUS_ENT = ['alternance','stage','cdi','cdd','ingénieur','développeur','alternant',
                      'technicien','analyste','offre','poste','lieu','localisation','contrat',
                      'secteur','missions','profil','basé','situé','rejoignez','intégrez',
                      'recherche','recrute','h/f','h/f/x']
    for pat in [
        r'(?i)(?:entreprise|société|employeur|recruteur|organisme|groupe)\s*[:\-–]\s*(.{3,60}?)(?:\n|$)',
        r'(?i)(?:chez|rejoignez|intégrez)\s+([A-ZÀ-Ö][A-Za-zÀ-öà-ú&\s\-\.]{2,40}?)(?:\s*[,\n]|$)',
        r'(?im)^([A-ZÀ-Ö][A-Za-zÀ-öà-ú&\s\-\.]{2,40}?)\s+(?:recrute|recherche|propose)\b',
    ]:
        m = re.search(pat, t, re.MULTILINE)
        if m:
            candidate = m.group(1).strip().rstrip('.,;:')
            cl = candidate.lower()
            if 3 < len(candidate) < 70 and not any(w in cl for w in MOT_EXCLUS_ENT):
                entreprise = candidate
                break
    if entreprise == "—" and lines:
        # Heuristique : première ligne courte, sans mots-clés parasites, sans virgule/slash
        for l in lines[:6]:
            lw = l.lower()
            if (3 < len(l) < 55 and
                    ',' not in l and '/' not in l and
                    re.match(r'^[A-ZÀ-Ö]', l) and
                    not any(w in lw for w in MOT_EXCLUS_ENT) and
                    not re.match(r'(?i)^(lieu|poste|contrat|secteur|site|basé|localis|missions|profil)', l)):
                entreprise = l
                break

    # ── Poste ─────────────────────────────────────────────────────────────────
    poste = "—"
    for pat in [
        r'(?i)(?:poste|intitulé du poste|offre d\'emploi|titre du poste)\s*[:\-–]\s*(.{5,120}?)(?:\n|$)',
        r'(?i)^(?:alternance|stage|apprentissage)\s*[-–:]\s*(.{5,120}?)(?:\n|$)',
        r'(?i)(?:recrute|recherche)\s+(?:un[·e]?\s+)?(.{5,100}?)(?:\s*[-–(]|$|\n)',
    ]:
        m = re.search(pat, t)
        if m:
            candidate = m.group(1).strip().rstrip('.,;:(')
            if len(candidate) > 5:
                poste = candidate[:120]
                break
    if poste == "—":
        for l in lines[1:8]:
            lw = l.lower()
            if (10 < len(l) < 130 and
                    any(w in lw for w in ['ingénieur','développeur','alternant','alternance','technicien',
                                          'analyste','data','ia','systèmes','logiciel','informatique',
                                          'embarqué','software','engineer','apprenti'])):
                poste = l
                break

    # ── Localisation ──────────────────────────────────────────────────────────
    localisation = "France entière"
    # Cherche "Ville (XX)" en priorité — ex: "Lyon (69)", "Paris (75)"
    m = re.search(r'\b([A-ZÀ-Ö][a-zà-öA-ZÀ-Ö\-]{2,25}(?:\s+[A-ZÀ-Ö][a-zà-öA-ZÀ-Ö\-]{2,15})?)\s*[\(\[]\s*(\d{2,3})\s*[\)\]]', t)
    if m:
        # Nettoyage : prendre seulement le dernier mot si la ville est précédée d'autre texte
        ville_raw = m.group(1).strip()
        # Supprimer les préfixes parasites (ex: "Innovation à", "basé à", "site de")
        ville_clean = re.sub(r'^.+\bà\s+', '', ville_raw, flags=re.I).strip()
        ville_clean = re.sub(r'^.+\ben\s+', '', ville_clean, flags=re.I).strip()
        localisation = f"{ville_clean} ({m.group(2)})"
    else:
        for pat in [
            r'(?i)(?:lieu|localisation|ville|site|lieu de travail|localisé)\s*[:\-–]\s*(.{3,60}?)(?:\n|$)',
            r'(?i)(?:basé|situé)\s+(?:à|en|au)\s+([A-ZÀ-Ö][a-zà-ö\-\s]{2,40})',
        ]:
            m = re.search(pat, t)
            if m:
                localisation = m.group(1).strip()[:60]
                break
        # Villes connues en fallback
        if localisation == "France entière":
            VILLES = ['Paris','Lyon','Marseille','Toulouse','Bordeaux','Nantes','Lille',
                      'Strasbourg','Grenoble','Montrouge','Versailles','Vélizy','Massy',
                      'Saclay','Suresnes','Issy-les-Moulineaux','Boulogne-Billancourt',
                      'Courbevoie','Puteaux','Levallois','Rennes','Rouen','Aix-en-Provence']
            for v in VILLES:
                if v.lower() in tl:
                    localisation = v
                    break

    # ── Secteur ───────────────────────────────────────────────────────────────
    secteur = "Systèmes Embarqués"
    SECTEURS = [
        (["défense","aéronautique","aérospatial","naval","armement","dga","mbda","airbus defense","safran defense"],
         "Défense & Aéronautique"),
        (["nucléaire","framatome","orano","réacteur","sûreté nucléaire"], "Énergie & Nucléaire"),
        (["automobile","automotive","adas","stellantis","renault group","valeo","bosch","continental"],
         "Automobile"),
        (["intelligence artificielle","machine learning","deep learning","computer vision","data science","llm"],
         "IA & Data"),
        (["robotique","robot autonome","drone","uav","ros ","cobotique"], "Robotique & Autonomie"),
        (["industrie","automatisation","automate","plc","scada","grafcet","siemens","schneider electric"],
         "Industrie & Automatisation"),
        (["esn","ssii","conseil numérique","capgemini","sopra","alten","atos","consulting it"],
         "ESN / Numérique"),
        (["logiciel","software","java","cloud","devops","web","agile","fullstack"], "Développement Logiciel"),
        (["télécommunication","telecom","réseau","5g","radio","signal processing"], "Télécommunications"),
        (["santé","médical","dispositif médical","healthcare","biomedical"], "Santé & MedTech"),
    ]
    for keywords, nom_secteur in SECTEURS:
        if any(kw in tl for kw in keywords):
            secteur = nom_secteur
            break

    # ── Résumé ────────────────────────────────────────────────────────────────
    resume = " ".join(texte[:600].split())[:300]

    return {
        "entreprise":   entreprise,
        "poste":        poste,
        "localisation": localisation,
        "secteur":      secteur,
        "contrat":      "Alternance",
        "resume":       resume,
    }

# ─── Vérification doublon ─────────────────────────────────────────────────────
def _verifier_doublon(entreprise, poste):
    con = get_db()
    rows = con.execute(
        "SELECT id, entreprise, poste, statut, date_postule FROM candidatures"
    ).fetchall()
    con.close()
    e = entreprise.lower().strip()
    p = poste.lower().strip()
    doublons = []
    for r in rows:
        re_ = (r["entreprise"] or "").lower()
        rp  = (r["poste"] or "").lower()
        if (e and (e in re_ or re_ in e)) and (p and (p[:20] in rp or rp[:20] in p)):
            doublons.append(dict(r))
    return doublons

# ─── MCP protocol ────────────────────────────────────────────────────────────
def handle(req):
    method = req.get("method", "")
    rid    = req.get("id")

    if method == "initialize":
        return {"jsonrpc":"2.0","id":rid,"result":{
            "protocolVersion": "2024-11-05",
            "capabilities":    {"tools": {}},
            "serverInfo":      {"name": "alternanceai", "version": "3.0"}
        }}

    if method == "notifications/initialized":
        return None

    if method == "tools/list":
        return {"jsonrpc":"2.0","id":rid,"result":{"tools": _tools_list()}}

    if method == "tools/call":
        name   = req.get("params",{}).get("name","")
        args   = req.get("params",{}).get("arguments",{})
        try:
            result = execute(name, args)
        except Exception as _exec_err:
            import traceback
            result = (f"❌ Erreur inattendue dans '{name}' — le serveur MCP reste actif.\n\n"
                      f"Détails : {str(_exec_err)}\n\n"
                      f"Trace :\n{traceback.format_exc()}")
        return {"jsonrpc":"2.0","id":rid,
                "result":{"content":[{"type":"text","text":str(result)}]}}

    return {"jsonrpc":"2.0","id":rid,"result":{}}

# ─── Déclaration des outils ───────────────────────────────────────────────────
def _tools_list():
    return [
        # ── WORKFLOW CV ───────────────────────────────────────────────────────
        {
            "name": "traiter_offre",
            "description": (
                "ÉTAPE 1 — À utiliser SYSTÉMATIQUEMENT dès que Stéphanie colle une offre d'alternance. "
                "L'outil extrait INSTANTANÉMENT les infos clés (regex, aucun appel IA), "
                "enregistre l'offre dans le tracker, et recommande le meilleur CV parmi ses 7 CVs. "
                "APRÈS avoir appelé cet outil, Claude doit IMMÉDIATEMENT : "
                "1) Afficher le résumé de l'offre et le CV recommandé avec son score, "
                "2) Rédiger lui-même le texte complet de la lettre de motivation (sans appel externe), "
                "3) Demander la confirmation de Stéphanie pour lancer la génération. "
                "Quand Stéphanie dit 'oui' ou 'confirme', appeler generer_cv_pour_offre ET "
                "generer_lm_pour_offre en passant le texte de la LM déjà rédigé en paramètre contenu_lm."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "texte_offre":  {"type":"string","description":"Texte complet de l'offre collé"},
                    "entreprise":   {"type":"string","description":"Nom de l'entreprise (si connu)"},
                    "poste":        {"type":"string","description":"Intitulé du poste (si connu)"},
                    "localisation": {"type":"string","description":"Ville/région de l'offre (si connue)"},
                    "secteur":      {"type":"string","description":"Secteur d'activité (si connu)"},
                },
                "required": ["texte_offre"]
            }
        },
        {
            "name": "generer_cv_pour_offre",
            "description": (
                "ÉTAPE 2 — Génère le PDF du CV personnalisé après confirmation de Stéphanie. "
                "Le CV de base n'est JAMAIS modifié — un nouveau fichier PDF est créé. "
                "Modifications appliquées : logo entreprise (coin haut droite), titre exact du poste, "
                "localisation de l'offre remplacée, nom du fichier = Vanelle_Stephanie_Entreprise_Poste.pdf. "
                "Retourne un lien computer:// pour téléchargement direct dans la conversation. "
                "Appeler EN MÊME TEMPS que generer_lm_pour_offre pour tout générer d'un coup."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "candidature_id": {"type":"integer","description":"ID retourné par traiter_offre"},
                    "cv_code":        {"type":"string","description":"CV à utiliser — CV1 à CV7 (défaut: celui recommandé)"},
                    "nouveau_titre":  {"type":"string","description":"Titre reformulé (laisser vide pour reformulation automatique)"},
                    "logo_taille":    {"type":"integer","description":"Taille du logo en pixels (30-80, défaut 55)"},
                    "logo_url":       {"type":"string","description":"URL directe du logo de l'entreprise (PNG/JPG). Utilise si le logo n'est pas trouvé automatiquement. Ex: 'https://exemple.com/logo.png'"},
                },
                "required": ["candidature_id"]
            }
        },
        {
            "name": "generer_lm_pour_offre",
            "description": (
                "ÉTAPE 2b — Génère le PDF de la lettre de motivation. "
                "Claude DOIT toujours fournir contenu_lm (texte rédigé par Claude lui-même, "
                "pas d'appel IA externe). "
                "Retourne un lien computer:// pour téléchargement direct dans la conversation. "
                "Appeler EN MÊME TEMPS que generer_cv_pour_offre."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "candidature_id": {"type":"integer","description":"ID retourné par traiter_offre"},
                    "contenu_lm":     {"type":"string","description":"Texte complet de la LM rédigé par Claude (OBLIGATOIRE — 3 paragraphes, max 350 mots)"},
                },
                "required": ["candidature_id", "contenu_lm"]
            }
        },
        {
            "name": "voir_documents_candidature",
            "description": (
                "Affiche les documents générés pour une candidature : "
                "CV personnalisé PDF, lettre de motivation PDF, avec leurs noms de fichiers. "
                "Permet de retrouver avec quel CV et quelle LM tu as postulé à une offre."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "candidature_id": {"type":"integer","description":"ID de la candidature"},
                    "entreprise":     {"type":"string","description":"Ou chercher par nom d'entreprise"},
                },
                "required": []
            }
        },
        # ── TRACKER ──────────────────────────────────────────────────────────
        {
            "name": "lister_candidatures",
            "description": "Liste toutes les candidatures avec leur statut",
            "inputSchema": {
                "type": "object",
                "properties": {"statut":{"type":"string","description":"Filtrer par statut (optionnel)"}},
                "required": []
            }
        },
        {
            "name": "relances_dues",
            "description": "Liste les candidatures dont une relance est due J+14 ou J+28",
            "inputSchema": {"type":"object","properties":{},"required":[]}
        },
        {
            "name": "ajouter_candidature",
            "description": "Ajoute manuellement une candidature dans le tracker",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "entreprise": {"type":"string"}, "poste": {"type":"string"},
                    "ville": {"type":"string"},     "lien":  {"type":"string"},
                    "source": {"type":"string"},
                },
                "required": ["entreprise","poste"]
            }
        },
        {
            "name": "stats_candidatures",
            "description": "Statistiques globales de la recherche d'alternance",
            "inputSchema": {"type":"object","properties":{},"required":[]}
        },
        # ── PROFIL & PROJETS ──────────────────────────────────────────────────
        {
            "name": "mon_profil",
            "description": "Affiche le profil complet de Stéphanie avec ses compétences",
            "inputSchema": {"type":"object","properties":{},"required":[]}
        },
        {
            "name": "ajouter_projet",
            "description": "Ajoute un projet dans AlternanceAI et propose de nouvelles compétences",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "titre":               {"type":"string"},
                    "description":         {"type":"string"},
                    "role":                {"type":"string"},
                    "technologies":        {"type":"string","description":"séparées par virgules"},
                    "competences":         {"type":"string","description":"séparées par virgules"},
                    "secteurs":            {"type":"string","description":"séparés par virgules"},
                    "impact":              {"type":"string"},
                    "contexte":            {"type":"string","enum":["academique","stage","perso","competition"]},
                    "lien":                {"type":"string"},
                    "date":                {"type":"string"},
                    "nouvelles_competences":{"type":"string","description":"Nouvelles compétences apportées"},
                },
                "required": ["titre","description"]
            }
        },
        {
            "name": "valider_competences",
            "description": "Valide ou rejette des compétences proposées après un projet",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "proposition_id": {"type":"integer"},
                    "valider":        {"type":"boolean"},
                },
                "required": ["proposition_id","valider"]
            }
        },
        {
            "name": "propositions_en_attente",
            "description": "Liste les compétences en attente de validation",
            "inputSchema": {"type":"object","properties":{},"required":[]}
        },
        # ── PROMPTS IA ────────────────────────────────────────────────────────
        {
            "name": "generer_prompt_veille",
            "description": "Génère un prompt de veille stratégique sur une entreprise",
            "inputSchema": {
                "type": "object",
                "properties": {"entreprise":{"type":"string"}},
                "required": ["entreprise"]
            }
        },
        {
            "name": "generer_prompt_relance",
            "description": "Génère un prompt d'email de relance (1ère ou 2ème relance)",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "entreprise": {"type":"string"}, "poste": {"type":"string"},
                    "numero":     {"type":"integer","description":"1 ou 2"},
                },
                "required": ["entreprise","poste"]
            }
        },
        {
            "name": "generer_prompt_entretien",
            "description": "Génère une question d'entraînement à l'entretien",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "entreprise":     {"type":"string"}, "poste": {"type":"string"},
                    "type_question":  {"type":"string","description":"technique / RH / motivation / cas pratique"},
                },
                "required": ["entreprise","poste"]
            }
        },
        {
            "name": "lister_cv",
            "description": "Liste les 7 CVs de base disponibles avec leurs catégories",
            "inputSchema": {"type":"object","properties":{},"required":[]}
        },
        {
            "name": "lister_logos",
            "description": (
                "Liste tous les logos disponibles dans data/logos/. "
                "Utilise pour savoir si le logo d'une entreprise est déjà présent avant de générer un CV. "
                "Peut aussi chercher un logo spécifique par nom d'entreprise."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "recherche": {
                        "type": "string",
                        "description": "Optionnel : nom d'entreprise à chercher parmi les logos disponibles"
                    }
                },
                "required": []
            }
        },
        # ── CONTACTS LINKEDIN ────────────────────────────────────────────────
        {
            "name": "traiter_contact_linkedin",
            "description": (
                "WORKFLOW SCREENSHOT LINKEDIN — À appeler dès que Stéphanie partage une capture d'écran d'un profil LinkedIn. "
                "ÉTAPES QUE CLAUDE DOIT SUIVRE AVANT D'APPELER CET OUTIL : "
                "1) Lire attentivement la/les capture(s) d'écran. Extraire : nom complet, poste actuel, entreprise, résumé, expériences passées, formations, compétences listées, posts ou activités récentes visibles. "
                "2) Réfléchir à CE QUI EST VRAIMENT INTÉRESSANT dans ce profil pour Stéphanie — trouver un angle spécifique et authentique lié à ses systèmes embarqués, IA embarquée, ou sa recherche d'alternance. "
                "3) Identifier les valeurs ou la mission de l'entreprise si connues (ex: Thales = défense et souveraineté numérique). "
                "4) Appeler cet outil. "
                "APRÈS que l'outil a répondu : Claude DOIT afficher le message généré de façon très visible dans la conversation avec une section '📋 MESSAGE À ENVOYER SUR LINKEDIN :' suivi du message en entier sur fond séparé, "
                "puis confirmer que le contact est sauvegardé et proposer de générer une relance dans 7-10 jours si pas de réponse. "
                "L'outil génère un message ultra-personnalisé : détail SPÉCIFIQUE du profil + ce que Stéphanie apporte + valeurs entreprise + demande claire. Max 180 mots. Tout sauvegardé en DB."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "nom":           {"type":"string","description":"Nom complet de la personne"},
                    "poste":         {"type":"string","description":"Poste/titre actuel de la personne"},
                    "entreprise":    {"type":"string","description":"Entreprise actuelle de la personne"},
                    "description_profil": {"type":"string","description":"Tout ce que tu as pu lire sur le profil : expérience, formations, compétences, résumé, centres d'intérêt"},
                    "linkedin_url":  {"type":"string","description":"URL du profil LinkedIn (si visible sur le screenshot)"},
                    "ce_qui_attire": {"type":"string","description":"Ce qui a VRAIMENT attiré Stéphanie sur ce profil — sois précis et spécifique (ex: 'son parcours de ing. embarqué chez Renault puis passage à l'IA edge', pas 'son expérience intéressante')"},
                    "activite_recente": {"type":"string","description":"Posts récents, articles partagés, ou activités visibles sur le profil — pour personnaliser le message"},
                    "valeurs_entreprise": {"type":"string","description":"Valeurs / mission / domaines de l'entreprise de la personne — pour aligner le message (ex: 'Thales : souveraineté, défense, IA critique')"},
                    "objectif":      {"type":"string","description":"Ce que Stéphanie demande à cette personne : conseil | transfert_cv | mise_en_relation | info_entreprise | entretien_informatif"},
                },
                "required": ["nom","poste","entreprise","description_profil"]
            }
        },
        {
            "name": "relancer_contact",
            "description": (
                "Génère un message de relance LinkedIn pour un contact existant. "
                "Se base sur le premier message envoyé et le contexte de la relation. "
                "Recherche par nom ou par ID de contact."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "contact_id":   {"type":"integer","description":"ID du contact"},
                    "nom":          {"type":"string","description":"Ou chercher par nom"},
                    "contexte_relance": {"type":"string","description":"Infos supplémentaires pour la relance (ex: 'il m'a dit de revenir dans 2 semaines')"},
                },
                "required": []
            }
        },
        {
            "name": "voir_contacts",
            "description": (
                "Liste les contacts LinkedIn enregistrés avec leurs messages envoyés. "
                "Permet de retrouver l'historique d'échange avec chaque personne contactée."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "entreprise": {"type":"string","description":"Filtrer par entreprise"},
                    "nom":        {"type":"string","description":"Filtrer par nom"},
                },
                "required": []
            }
        },
        # ══ NOUVEAUX OUTILS ══════════════════════════════════════════════════════
        {
            "name": "ajouter_journal",
            "description": (
                "Enregistre une entrée dans le journal de recherche de Stéphanie. "
                "Utilise cet outil quand Stéphanie raconte : un retour d'entretien, "
                "un bilan de semaine, un apprentissage, un ressenti, un objectif. "
                "L'outil analyse automatiquement le sentiment (positif/neutre/négatif) via IA "
                "et sauvegarde tout en base — visible immédiatement dans l'interface web. "
                "Exemples : 'L'entretien Thales s'est bien passé', 'Semaine difficile, 0 réponse', "
                "'J'ai appris à utiliser FreeRTOS ce weekend'."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "contenu":  {"type":"string","description":"Ce que Stéphanie veut noter (texte libre, tel quel)"},
                    "titre":    {"type":"string","description":"Titre court (ex: 'Entretien Thales', 'Bilan semaine 15')"},
                    "type":     {"type":"string","description":"retour entretien | bilan semaine | apprentissage | ressenti | objectif","enum":["retour entretien","bilan semaine","apprentissage","ressenti","objectif"]},
                    "date":     {"type":"string","description":"Date au format YYYY-MM-DD (aujourd'hui si non précisé)"},
                },
                "required": ["contenu"]
            }
        },
        {
            "name": "voir_journal",
            "description": (
                "Affiche les entrées du journal de recherche. "
                "Permet de voir l'historique, les ressentis, les bilans de semaine. "
                "Peut filtrer par sentiment ou par type."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "sentiment": {"type":"string","description":"Filtrer par sentiment : positif | neutre | négatif"},
                    "type":      {"type":"string","description":"Filtrer par type : retour entretien | bilan semaine | apprentissage | ressenti | objectif"},
                    "limite":    {"type":"integer","description":"Nombre d'entrées à afficher (défaut 10)"},
                },
                "required": []
            }
        },
        {
            "name": "changer_statut",
            "description": (
                "Change le statut d'une candidature. "
                "Utilise cet outil quand Stéphanie dit : 'Thales m'a refusée', "
                "'J'ai un entretien chez Safran la semaine prochaine', "
                "'Airbus m'a acceptée !', 'Je retire ma candidature chez X'. "
                "Le changement est immédiatement visible dans le Kanban et le tableau."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "candidature_id": {"type":"integer","description":"ID de la candidature (utilise lister_candidatures si tu ne l'as pas)"},
                    "entreprise":     {"type":"string","description":"Ou chercher par nom d'entreprise si pas d'ID"},
                    "statut":         {"type":"string","description":"Nouveau statut","enum":["En cours de rédaction","Envoyée","En attente","Relance 1","Relance 2","Entretien planifié","Acceptée","Refusée","Abandonnée"]},
                    "notes":          {"type":"string","description":"Notes optionnelles à ajouter (ex: 'RH a dit manque d expérience RTOS')"},
                    "date_entretien": {"type":"string","description":"Si statut = Entretien planifié, date au format YYYY-MM-DD"},
                },
                "required": ["statut"]
            }
        },
        {
            "name": "supprimer_candidature",
            "description": (
                "Supprime définitivement une candidature du tracker. "
                "Utilise quand Stéphanie dit : 'Retire X de mon tracker', "
                "'L'offre Airbus est expirée', 'Enlève cette candidature'. "
                "Demande confirmation avant de supprimer."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "candidature_id": {"type":"integer","description":"ID de la candidature à supprimer"},
                    "entreprise":     {"type":"string","description":"Ou chercher par nom d'entreprise"},
                    "confirme":       {"type":"boolean","description":"Doit être true pour confirmer la suppression"},
                },
                "required": ["confirme"]
            }
        },
        {
            "name": "mettre_a_jour_profil",
            "description": (
                "Met à jour le profil de Stéphanie. "
                "Utilise quand elle dit : 'Ajoute Docker à mes compétences', "
                "'Change mon titre en ...', 'Ajoute cette expérience', "
                "'Mets à jour ma bio'. "
                "Toutes les modifications sont sauvegardées en DB et visibles dans l'interface web."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "champ":   {"type":"string","description":"Champ à modifier : titre_poste | bio | localisation | email | telephone | linkedin | github","enum":["titre_poste","bio","localisation","email","telephone","linkedin","github"]},
                    "valeur":  {"type":"string","description":"Nouvelle valeur du champ"},
                    "action_competence": {"type":"string","description":"Pour les compétences : ajouter | supprimer"},
                    "competence":        {"type":"string","description":"Nom de la compétence à ajouter ou supprimer"},
                    "action_soft_skill": {"type":"string","description":"Pour les soft skills : ajouter | supprimer"},
                    "soft_skill":        {"type":"string","description":"Soft skill à ajouter ou supprimer"},
                },
                "required": []
            }
        },
        {
            "name": "veille_entreprise",
            "description": (
                "Génère une fiche de veille stratégique complète sur une entreprise via IA "
                "et la sauvegarde en base de données liée à la candidature. "
                "Utilise quand Stéphanie dit : 'Fais-moi une fiche sur Dassault', "
                "'Prépare-moi sur Thales avant l'entretien', 'C'est quoi Safran ?'. "
                "La fiche est visible dans l'interface web sur la candidature correspondante."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "entreprise":     {"type":"string","description":"Nom de l'entreprise"},
                    "candidature_id": {"type":"integer","description":"ID candidature pour sauvegarde (optionnel)"},
                },
                "required": ["entreprise"]
            }
        },
        {
            "name": "marquer_reponse_contact",
            "description": (
                "Enregistre la réponse d'un contact LinkedIn à un message de Stéphanie. "
                "Utilise quand elle dit : 'Jean Dupont m'a répondu', "
                "'Le recruteur Airbus a accepté de transmettre mon CV', "
                "'Il m'a dit de recontacter dans un mois'. "
                "La réponse est sauvegardée en DB et visible dans l'onglet Contacts."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "contact_id":  {"type":"integer","description":"ID du contact (utilise voir_contacts si tu ne l'as pas)"},
                    "nom_contact": {"type":"string","description":"Ou chercher par nom"},
                    "reponse":     {"type":"string","description":"Ce que le contact a répondu ou fait"},
                    "action_suivante": {"type":"string","description":"Ce que Stéphanie doit faire maintenant (optionnel)"},
                },
                "required": ["reponse"]
            }
        },
        # ══ 7 NOUVEAUX OUTILS ════════════════════════════════════════════════════
        {
            "name": "preparer_entretien",
            "description": (
                "Génère une fiche de préparation complète pour un entretien : "
                "10 questions probables avec réponses, 5 points forts, 5 questions à poser, résumé entreprise. "
                "Recherche la candidature et les fiches de veille en DB, puis appelle l'IA pour générer la fiche structurée."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "candidature_id": {"type":"integer","description":"ID de la candidature"},
                    "entreprise":     {"type":"string","description":"Ou chercher par nom d'entreprise"},
                },
                "required": []
            }
        },
        {
            "name": "noter_entretien",
            "description": (
                "Enregistre les notes après un entretien : "
                "met à jour le statut, ajoute au journal, sauvegarde les notes structurées."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "candidature_id":   {"type":"integer","description":"ID de la candidature"},
                    "entreprise":       {"type":"string","description":"Ou chercher par nom d'entreprise"},
                    "impression":       {"type":"string","description":"positif | neutre | negatif","enum":["positif","neutre","negatif"]},
                    "notes":            {"type":"string","description":"Ce qui s'est dit lors de l'entretien"},
                    "prochaine_etape":  {"type":"string","description":"Prochaines étapes (optionnel)"},
                    "date_entretien":   {"type":"string","description":"YYYY-MM-DD (défaut: aujourd'hui)"},
                    "resultat":         {"type":"string","description":"En attente retour | Deuxième entretien | Refusé | Accepté"},
                },
                "required": ["impression","notes","resultat"]
            }
        },
        {
            "name": "bilan_semaine",
            "description": (
                "Génère un bilan hebdomadaire complet avec stats, candidatures chaudes, "
                "relances dues, top secteurs, et recommandations IA pour la semaine suivante."
            ),
            "inputSchema": {"type":"object","properties":{},"required":[]}
        },
        {
            "name": "suggerer_entreprises",
            "description": (
                "Suggère des entreprises pertinentes où candidater en alternance, "
                "basé sur le profil, avec secteur/localisation optionnels, en excluant les déjà contactées."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "secteur":      {"type":"string","description":"Secteur d'activité (optionnel)"},
                    "localisation": {"type":"string","description":"Région ou ville (défaut: Île-de-France)"},
                    "nb":           {"type":"integer","description":"Nombre à suggérer (défaut: 8)"},
                },
                "required": []
            }
        },
        {
            "name": "generer_email_relance",
            "description": (
                "Génère un email de relance professionnel pour candidature en attente depuis +7j, "
                "peut l'envoyer via Gmail si configuré."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "candidature_id":   {"type":"integer","description":"ID de la candidature"},
                    "entreprise":       {"type":"string","description":"Ou chercher par nom"},
                    "envoyer":          {"type":"boolean","description":"Envoyer via Gmail (défaut: False)"},
                    "email_destinataire":{"type":"string","description":"Email du recruteur"},
                },
                "required": []
            }
        },
        {
            "name": "generer_message_linkedin",
            "description": (
                "Génère un message LinkedIn très personnalisé pour un contact recruteur ou professionnel, "
                "mentionnant des détails spécifiques de son profil, avec variantes par objectif."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "nom_contact":       {"type":"string","description":"Prénom Nom du contact"},
                    "entreprise_contact":{"type":"string","description":"Entreprise du contact"},
                    "poste_contact":     {"type":"string","description":"Poste du contact"},
                    "description_profil":{"type":"string","description":"Ce que tu as observé sur son profil"},
                    "objectif":          {"type":"string","description":"connexion | candidature | informationnel","enum":["connexion","candidature","informationnel"]},
                    "secteur_cible":     {"type":"string","description":"Secteur où tu postules (optionnel)"},
                },
                "required": ["nom_contact","entreprise_contact","poste_contact","description_profil"]
            }
        },
        {
            "name": "relancer_contact_linkedin",
            "description": (
                "Génère un message de relance LinkedIn pour un contact. "
                "Utilise quand Stéphanie dit 'relance X', 'j'ai pas eu de réponse de X', ou quand contacts_a_relancer remonte un contact. "
                "Regarde automatiquement le 1er message envoyé, la réponse éventuelle, et adapte : "
                "- Pas de réponse depuis +7j → relance polie, curiosité, proposition d'échange. "
                "- Réponse positive (ex: 'je vais transmettre') → suivi chaleureux, demande si CV bien transmis. "
                "Affiche le message généré clairement dans la conversation pour copier-coller sur LinkedIn."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "contact_id":          {"type":"integer","description":"ID du contact (voir contacts_a_relancer ou voir_contacts)"},
                    "nom_contact":         {"type":"string","description":"Ou chercher par nom du contact"},
                    "message_personnalise":{"type":"string","description":"Contexte additionnel (ex: 'elle m'a dit de revenir dans 2 semaines', 'il a liké mon profil')"},
                },
                "required": []
            }
        },
        {
            "name": "contacts_a_relancer",
            "description": (
                "Liste les contacts LinkedIn qui ont besoin d'une relance. "
                "Appelle automatiquement quand Stéphanie dit 'qui je dois relancer ?', 'mes contacts en attente', 'relances LinkedIn du jour'. "
                "Retourne : contacts sans réponse depuis +7j, contacts avec réponse positive mais sans suite, contacts à relancer selon note d'action. "
                "Pour chaque contact : nom, entreprise, jours écoulés, dernier message, réponse reçue si existante."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "jours_min": {"type":"integer","description":"Nombre minimum de jours sans réponse (défaut: 7)"},
                },
                "required": []
            }
        },
    ]

# ─── Exécution des outils ─────────────────────────────────────────────────────
def execute(name, args):
    """Point d'entrée sécurisé pour tous les outils MCP.
    Toute exception non catchée dans un outil est rattrapée ici
    et renvoyée comme message d'erreur lisible — le serveur MCP ne crashe jamais."""
    try:
        return _execute_inner(name, args)
    except Exception as _global_err:
        import traceback
        return (f"❌ Erreur inattendue dans l'outil '{name}' :\n"
                f"{str(_global_err)}\n\n"
                f"Détails techniques :\n{traceback.format_exc()}\n\n"
                f"Le serveur MCP reste actif — tu peux réessayer.")

def _execute_inner(name, args):
    PROFIL = get_profil_str()

    # ══════════════════════════════════════════════════════════════════════════
    # ÉTAPE 1 — TRAITER OFFRE
    # ══════════════════════════════════════════════════════════════════════════
    if name == "traiter_offre":
        texte = args.get("texte_offre","").strip()
        if not texte:
            return "Merci de coller le texte complet de l'offre."

        # 1. Extraire les infos
        infos = _extraire_infos_offre(texte)
        entreprise   = args.get("entreprise")   or infos.get("entreprise","—")
        poste        = args.get("poste")        or infos.get("poste","—")
        localisation = args.get("localisation") or infos.get("localisation","France entière")
        secteur      = args.get("secteur")      or infos.get("secteur","Systèmes Embarqués")
        resume_offre = infos.get("resume","")

        # 2. Vérifier les doublons
        doublons = _verifier_doublon(entreprise, poste)
        doublon_msg = ""
        if doublons:
            d = doublons[0]
            doublon_msg = (
                f"\n⚠️ **Attention — doublon détecté !**\n"
                f"Tu as déjà une candidature chez **{d['entreprise']}** pour **{d['poste']}**\n"
                f"Statut actuel : {d['statut']} | Date : {d['date_postule']}\n"
                f"(ID #{d['id']})\n\n"
                f"Je continue quand même avec l'analyse du CV.\n\n"
            )

        # 3. Recommander le CV
        try:
            from cv_personalizer import recommander_cv, CV_BASE, scorer_cv
            reco = recommander_cv(entreprise, poste, texte, localisation)
            cv_code   = reco.get("cv_code","CV1")
            cv_info   = CV_BASE.get(cv_code, {})
            score     = reco.get("score", 50)
            justif    = reco.get("justification","")
            titre_base = cv_info.get("titre_base","")

            # Tous les scores pour comparaison
            tous_scores = reco.get("tous_scores", {})
            classement  = sorted(tous_scores.items(), key=lambda x: -x[1])
        except Exception as e:
            return f"Erreur lors de l'analyse CV : {e}"

        # 4. Titre : titre EXACT de l'offre (pas de reformulation IA)
        # Le titre vert du CV = exactement l'intitulé du poste dans l'offre,
        # suivi de "— Étudiante ingénieure ESIEA — Alternance Sept. 2026 · ..."
        import re as _re_titre
        nouveau_titre = poste.strip()
        # Nettoyage minimal : supprimer seulement les mentions de genre (H/F, H/F/X, etc.)
        nouveau_titre = _re_titre.sub(r'(?i)\s*[-–]?\s*\(?[hfxHFX]/[hfxHFX](?:/[hfxHFX])?\)?\s*$', '', nouveau_titre).strip()
        # Tronquer si trop long pour le PDF (max ~90 chars lisibles)
        if len(nouveau_titre) > 90:
            nouveau_titre = nouveau_titre[:87].rstrip() + "..."

        # 5. Enregistrer la candidature dans la DB (migrations déjà faites au démarrage)
        con = get_db()
        con.execute("""INSERT INTO candidatures
            (entreprise, poste, ville, source, lien, date_postule, statut, secteur, notes, cv_base_utilise)
            VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (entreprise, poste, localisation, "Claude Desktop", "",
             datetime.date.today().isoformat(),
             "En cours de rédaction",
             secteur,
             f"Offre traitée via Claude Desktop\n{resume_offre[:300]}",
             cv_code))
        con.commit()
        cid = con.execute("SELECT last_insert_rowid()").fetchone()[0]

        # Sauvegarder le texte de l'offre comme document lié
        con.execute("INSERT INTO documents (candidature_id,type,contenu) VALUES (?,?,?)",
                    (cid, "texte_offre", texte[:5000]))
        con.commit()
        con.close()

        # 5b. Pré-télécharger le logo en arrière-plan dès maintenant
        # → quand generer_cv_pour_offre s'exécutera, le logo sera déjà en cache local
        def _prefetch_logo(nom_entreprise):
            try:
                from cv_personalizer import fetch_logo
                result = fetch_logo(nom_entreprise)
                if result:
                    print(f"[Logo] ✅ Pré-chargé pour '{nom_entreprise}' ({len(result)} octets)")
                else:
                    print(f"[Logo] ⚠ Aucun logo trouvé pour '{nom_entreprise}'")
            except Exception as e:
                print(f"[Logo] Erreur pré-chargement : {e}")

        import threading
        threading.Thread(target=_prefetch_logo, args=(entreprise,), daemon=True).start()

        # 6. Construire le classement des CVs
        classement_txt = ""
        for i, (code, sc) in enumerate(classement[:7]):
            marker = "👉" if code == cv_code else "  "
            cat_c  = CV_BASE.get(code,{}).get("categorie","")[:25]
            classement_txt += f"  {marker} {code} — {cat_c} : {sc}%\n"

        # 7. Construire la réponse naturelle
        out = doublon_msg
        out += f"📋 **Offre analysée — {entreprise} / {poste}**\n"
        out += f"📍 {localisation} | 🏭 {secteur}\n\n"
        out += "─" * 50 + "\n\n"

        out += f"## 🎯 CV recommandé : **{cv_code}** — {cv_info.get('categorie','')}\n\n"
        out += f"**Score de correspondance : {score}%**\n\n"
        out += f"**Pourquoi ce CV ?**\n{justif}\n\n"

        out += f"**Classement de tous tes CVs :**\n{classement_txt}\n"

        out += "─" * 50 + "\n\n"
        out += "## ✏️ Modifications qui seront apportées\n\n"
        out += f"1. **🏢 Logo {entreprise}** — téléchargement en cours en arrière-plan, placé coin haut droite\n"
        out += f"2. **📝 Titre du CV** — le titre vert deviendra :\n   *\"{nouveau_titre}\"*\n"
        out += f"   ↳ Titre exact de l'offre, suivi de : *\"— Étudiante ingénieure ESIEA — Alternance Sept. 2026 · 2 sem. école / 2 sem. entreprise\"*\n"
        out += f"   (ancien titre de base : *\"{titre_base}\"*)\n"
        out += f"3. **📍 Localisation** — \"Montrouge (92)\" → **\"{localisation}\"**\n"
        out += f"4. **📄 Nom du fichier** — `Vanelle_Stephanie_{entreprise.replace(' ','_')}_{poste.split()[0]}.pdf`\n\n"

        out += "─" * 50 + "\n\n"
        out += f"**ID candidature enregistrée : #{cid}** (à utiliser pour la suite)\n\n"
        out += "✅ **Tu valides ce choix ?** Réponds 'oui' pour que je génère le CV personnalisé.\n"
        out += "↩️ Ou dis-moi quel CV tu préfères (CV1 à CV7) si tu veux en changer."

        return out

    # ══════════════════════════════════════════════════════════════════════════
    # ÉTAPE 3 — GÉNÉRER LE CV PERSONNALISÉ
    # ══════════════════════════════════════════════════════════════════════════
    if name == "generer_cv_pour_offre":
        cid        = args.get("candidature_id")
        logo_taille = int(args.get("logo_taille", 28))  # 28pt max → logo finit à y=28, titre à y=30.3 → pas de chevauchement

        if not cid:
            return "candidature_id requis. Utilise l'ID retourné par traiter_offre."

        # Récupérer la candidature
        con = get_db()
        row = con.execute("SELECT * FROM candidatures WHERE id=?", (cid,)).fetchone()
        con.close()
        if not row:
            return f"Candidature #{cid} introuvable."

        cand = dict(row)
        entreprise   = cand.get("entreprise","")
        poste        = cand.get("poste","")
        localisation = cand.get("ville","France entière")
        secteur      = cand.get("secteur","")

        # CV à utiliser (override possible)
        cv_code = args.get("cv_code") or cand.get("cv_base_utilise","CV1")

        # Récupérer le texte de l'offre pour reformuler le titre
        con = get_db()
        doc_offre = con.execute(
            "SELECT contenu FROM documents WHERE candidature_id=? AND type='texte_offre'",
            (cid,)).fetchone()
        con.close()
        texte_offre = doc_offre["contenu"] if doc_offre else ""

        # Titre : priorité à l'argument manuel, sinon = titre exact de l'offre (poste)
        nouveau_titre = args.get("nouveau_titre","").strip()

        if not nouveau_titre:
            import re as _re_titre
            # Titre = exactement l'intitulé du poste dans l'offre
            # On conserve "Alternance" si présent dans le titre — c'est volontaire
            # Nettoyage minimal : seulement les mentions de genre H/F
            titre_offre = poste.strip()
            titre_offre = _re_titre.sub(r'(?i)\s*[-–]?\s*\(?[hfxHFX]/[hfxHFX](?:/[hfxHFX])?\)?\s*$', '', titre_offre).strip()
            # Tronquer si trop long pour le PDF (max ~90 chars lisibles)
            if len(titre_offre) > 90:
                titre_offre = titre_offre[:87].rstrip() + "..."
            nouveau_titre = titre_offre if titre_offre else poste

        # Récupérer le logo
        # Priorité : logo_url fourni manuellement > téléchargement auto
        logo_url_param = args.get("logo_url", "").strip()
        try:
            from cv_personalizer import fetch_logo, personaliser_cv, LOGOS_DIR
            import re as _re

            if logo_url_param:
                # L'utilisateur a fourni une URL directe → télécharger et mettre en cache
                try:
                    import requests as _req
                    r = _req.get(logo_url_param, timeout=10,
                                 headers={"User-Agent": "Mozilla/5.0 AlternanceAI"})
                    if r.ok and len(r.content) > 200:
                        nom_safe = _re.sub(r'[^a-z0-9]', '', entreprise.lower())
                        cache_path = os.path.join(LOGOS_DIR, f"{nom_safe}.png")
                        with open(cache_path, "wb") as f:
                            f.write(r.content)
                        logo_bytes = r.content
                        print(f"[Logo] ✅ Logo fourni par URL → mis en cache : {cache_path}")
                    else:
                        print(f"[Logo] ⚠ URL fournie inaccessible ({r.status_code}) → tentative auto")
                        logo_bytes = fetch_logo(entreprise)
                except Exception as e:
                    print(f"[Logo] ⚠ Erreur URL fournie : {e} → tentative auto")
                    logo_bytes = fetch_logo(entreprise)
            else:
                logo_bytes = fetch_logo(entreprise)

        except Exception as e:
            return f"Erreur import cv_personalizer : {e}"

        # Générer le CV personnalisé
        try:
            pdf_path = personaliser_cv(
                cv_code, entreprise, poste, localisation,
                nouveau_titre, logo_bytes, logo_taille
            )
            pdf_nom = os.path.basename(pdf_path)
        except Exception as e:
            import traceback
            return f"Erreur génération CV : {e}\n{traceback.format_exc()}"

        # Sauvegarder dans la DB
        con = get_db()
        try:
            con.execute("UPDATE candidatures SET cv_base_utilise=?, cv_personnalise_nom=? WHERE id=?",
                        (cv_code, pdf_nom, cid))
        except:
            pass
        con.execute("INSERT INTO documents (candidature_id,type,contenu) VALUES (?,?,?)",
                    (cid, "cv_personnalise", pdf_path))
        con.commit()
        con.close()

        # Lien computer:// pour téléchargement direct dans la conversation (sans ouvrir localhost)
        computer_url = f"computer://{pdf_path}"

        out  = f"✅ **CV personnalisé prêt !**\n\n"
        out += f"[📄 Télécharger le CV — {pdf_nom}]({computer_url})\n\n"
        out += f"**Modifications appliquées ({cv_code}) :**\n"
        out += f"• Logo {entreprise} — {'✓' if logo_bytes else '⚠ non trouvé'}\n"
        out += f"• Titre → *\"{nouveau_titre}\"*\n"
        out += f"• Localisation → \"{localisation}\"\n\n"
        out += f"_(candidature #{cid} enregistrée)_"

        return out

    # ══════════════════════════════════════════════════════════════════════════
    # ÉTAPE 4 — GÉNÉRER LA LETTRE DE MOTIVATION
    # ══════════════════════════════════════════════════════════════════════════
    if name == "generer_lm_pour_offre":
        cid = args.get("candidature_id")
        if not cid:
            return "candidature_id requis."

        # Récupérer la candidature
        con = get_db()
        row = con.execute("SELECT * FROM candidatures WHERE id=?", (cid,)).fetchone()
        if not row:
            con.close()
            return f"Candidature #{cid} introuvable."

        cand = dict(row)
        entreprise   = cand.get("entreprise","")
        poste        = cand.get("poste","")
        localisation = cand.get("ville","France entière")
        secteur      = cand.get("secteur","")
        cv_code      = cand.get("cv_base_utilise","CV1")

        # Récupérer le texte de l'offre
        doc_offre = con.execute(
            "SELECT contenu FROM documents WHERE candidature_id=? AND type='texte_offre'",
            (cid,)).fetchone()
        con.close()
        texte_offre = doc_offre["contenu"] if doc_offre else ""

        # Contenu LM : fourni par Claude dans la conversation (OBLIGATOIRE — pas d'appel IA externe)
        contenu_lm = args.get("contenu_lm","").strip()
        if not contenu_lm:
            # Fallback template minimal si Claude n'a pas fourni de contenu
            try:
                from cv_personalizer import CV_BASE
                cv_info   = CV_BASE.get(cv_code, {})
                categorie = cv_info.get("categorie","")
            except:
                categorie = ""
            contenu_lm = (
                f"Actuellement en 3e année à l'ESIEA dans la filière Systèmes Embarqués et Automatique, "
                f"je recherche une alternance de 24 mois à partir de septembre 2026. "
                f"Le poste de {poste} chez {entreprise} correspond parfaitement à mon parcours.\n\n"
                f"Mes projets en {categorie or 'systèmes embarqués'} — notamment mon CNN de détection "
                f"d'émotions développé en Python/TensorFlow et mon robot autonome Raspberry Pi+Arduino — "
                f"m'ont permis de maîtriser les compétences techniques requises pour ce poste. "
                f"Mon stage chez InnovLab Technology à Casablanca m'a également apporté une expérience "
                f"concrète en développement embarqué sur STM32 et en travail d'équipe agile.\n\n"
                f"Rejoindre {entreprise} à {localisation} représente pour moi l'opportunité idéale "
                f"d'approfondir mes compétences dans un environnement industriel exigeant, "
                f"tout en contribuant activement à vos projets dès la rentrée de septembre 2026. "
                f"Je reste disponible pour un entretien à votre convenance."
            )

        # Récupérer le logo de l'entreprise (même coin haut-droite que dans le CV)
        try:
            from cv_personalizer import generer_lm_pdf, fetch_logo as _fetch_logo_lm
            _logo_lm = _fetch_logo_lm(entreprise)
        except Exception:
            from cv_personalizer import generer_lm_pdf
            _logo_lm = None

        # Générer le PDF avec logo
        try:
            pdf_path = generer_lm_pdf(entreprise, poste, localisation, secteur, contenu_lm,
                                      logo_bytes=_logo_lm)
            pdf_nom  = os.path.basename(pdf_path)
        except Exception as e:
            return f"Erreur génération PDF LM : {e}"

        # Sauvegarder dans la DB
        con = get_db()
        try:
            con.execute("UPDATE candidatures SET lm_nom=? WHERE id=?", (pdf_nom, cid))
        except:
            pass
        con.execute("INSERT INTO documents (candidature_id,type,contenu) VALUES (?,?,?)",
                    (cid, "lm_pdf", pdf_path))
        # Sauvegarder aussi le texte de la LM
        con.execute("INSERT INTO documents (candidature_id,type,contenu) VALUES (?,?,?)",
                    (cid, "lm", contenu_lm))
        con.commit()
        con.close()

        computer_url_lm = f"computer://{pdf_path}"

        out  = f"✅ **Lettre de motivation prête !**\n\n"
        out += f"[✉️ Télécharger la LM — {pdf_nom}]({computer_url_lm})\n\n"

        # Récupérer aussi le nom du CV
        out += f"**Candidature #{cid} — {entreprise} / {poste}**\n"
        out += f"📍 {localisation} | CV de base : {cv_code}\n"
        out += f"_(Tous les documents sont sauvegardés dans l'app)_"

        return out

    # ══════════════════════════════════════════════════════════════════════════
    # VOIR DOCUMENTS D'UNE CANDIDATURE
    # ══════════════════════════════════════════════════════════════════════════
    if name == "voir_documents_candidature":
        cid        = args.get("candidature_id")
        entreprise = args.get("entreprise","")

        con = get_db()
        if cid:
            row = con.execute("SELECT * FROM candidatures WHERE id=?", (cid,)).fetchone()
        elif entreprise:
            row = con.execute(
                "SELECT * FROM candidatures WHERE LOWER(entreprise) LIKE ? ORDER BY created_at DESC LIMIT 1",
                (f"%{entreprise.lower()}%",)).fetchone()
        else:
            con.close()
            return "Fournis candidature_id ou entreprise."

        if not row:
            con.close()
            return f"Candidature introuvable."

        cand = dict(row)
        docs = con.execute(
            "SELECT type, contenu, created_at FROM documents WHERE candidature_id=? ORDER BY created_at DESC",
            (cand["id"],)).fetchall()
        con.close()

        out  = f"📂 **Documents — Candidature #{cand['id']}**\n"
        out += f"🏢 {cand.get('entreprise')} — {cand.get('poste')}\n"
        out += f"📅 Postulé le : {cand.get('date_postule','?')} | Statut : {cand.get('statut','?')}\n"
        out += f"📊 CV de base utilisé : {cand.get('cv_base_utilise','Non renseigné')}\n\n"

        cv_docs  = [d for d in docs if d["type"] == "cv_personnalise"]
        lm_docs  = [d for d in docs if d["type"] == "lm_pdf"]
        lm_texte = [d for d in docs if d["type"] == "lm"]

        if cv_docs:
            out += f"📄 **CV personnalisé :** `{os.path.basename(cv_docs[0]['contenu'])}`\n"
        else:
            out += f"📄 CV personnalisé : Non généré\n"

        if lm_docs:
            out += f"✉️ **LM PDF :** `{os.path.basename(lm_docs[0]['contenu'])}`\n"
        else:
            out += f"✉️ LM PDF : Non générée\n"

        if lm_texte:
            out += f"\n**Texte de la LM :**\n{lm_texte[0]['contenu'][:500]}...\n"

        return out

    # ══════════════════════════════════════════════════════════════════════════
    # OUTILS TRACKER (inchangés)
    # ══════════════════════════════════════════════════════════════════════════
    if name == "lister_candidatures":
        con = get_db()
        q, params = "SELECT * FROM candidatures", []
        if args.get("statut"):
            q += " WHERE statut=?"
            params.append(args["statut"])
        rows = con.execute(q + " ORDER BY created_at DESC", params).fetchall()
        con.close()
        if not rows: return "Aucune candidature."
        out = f"{len(rows)} candidature(s) :\n\n"
        for r in rows:
            cv_info = f" | CV utilisé : {r['cv_base_utilise']}" if r.get('cv_base_utilise') else ""
            out += (f"#{r['id']} — {r['entreprise']} — {r['poste']} ({r['ville'] or '?'})\n"
                    f"  Statut : {r['statut']} | Date : {r['date_postule'] or '?'}{cv_info}\n\n")
        return out

    if name == "relances_dues":
        con = get_db()
        rows = con.execute("""SELECT entreprise,poste,date_postule,contact_nom,contact_email
            FROM candidatures
            WHERE statut IN ('Envoyée','En attente','Envoyee')
            AND date(date_postule,'+14 days') <= date('now')
            AND (date_relance1 IS NULL OR date_relance1='')""").fetchall()
        con.close()
        if not rows: return "Aucune relance due !"
        out = f"{len(rows)} relance(s) due(s) :\n\n"
        for r in rows:
            out += f"- {r['entreprise']} — {r['poste']}\n  Postulé le {r['date_postule']}\n"
            if r['contact_email']: out += f"  Contact : {r['contact_nom']} ({r['contact_email']})\n"
            out += "\n"
        return out

    if name == "ajouter_candidature":
        con = get_db()
        con.execute("""INSERT INTO candidatures
            (entreprise,poste,ville,lien,source,date_postule,statut)
            VALUES (?,?,?,?,?,?,?)""",
            (args.get("entreprise"), args.get("poste"), args.get("ville",""),
             args.get("lien",""), args.get("source","Claude Desktop"),
             datetime.date.today().isoformat(), "Envoyée"))
        con.commit(); con.close()
        return f"✅ Candidature ajoutée : {args['entreprise']} — {args['poste']}"

    if name == "stats_candidatures":
        con = get_db()
        total      = con.execute("SELECT COUNT(*) FROM candidatures").fetchone()[0]
        entretiens = con.execute("SELECT COUNT(*) FROM candidatures WHERE statut='Entretien planifié'").fetchone()[0]
        acceptees  = con.execute("SELECT COUNT(*) FROM candidatures WHERE statut='Acceptée'").fetchone()[0]
        relances   = con.execute("""SELECT COUNT(*) FROM candidatures
            WHERE statut IN ('Envoyée','En attente')
            AND date(date_postule,'+14 days') <= date('now')
            AND (date_relance1 IS NULL OR date_relance1='')""").fetchone()[0]
        cv_generes = con.execute("SELECT COUNT(*) FROM candidatures WHERE cv_personnalise_nom IS NOT NULL AND cv_personnalise_nom != ''").fetchone()[0]
        con.close()
        return (f"📊 Stats AlternanceAI :\n"
                f"  Total candidatures : {total}\n"
                f"  Entretiens : {entretiens}\n"
                f"  Acceptées : {acceptees}\n"
                f"  Relances dues : {relances}\n"
                f"  CVs personnalisés générés : {cv_generes}")

    # ══════════════════════════════════════════════════════════════════════════
    # PROFIL & PROJETS
    # ══════════════════════════════════════════════════════════════════════════
    if name == "mon_profil":
        try:
            con = get_db()
            row = con.execute("SELECT * FROM profil WHERE id=1").fetchone()
            con.close()
            if row:
                d = dict(row)
                try:
                    comps = json.loads(d.get("competences") or "[]")
                except Exception:
                    comps = []
                try:
                    secteurs = json.loads(d.get("secteurs_cibles") or "[]")
                except Exception:
                    secteurs = []
                try:
                    softs = json.loads(d.get("soft_skills") or "[]")
                except Exception:
                    softs = []
                out  = f"👤 **{d.get('nom','Stephanie')}**\n"
                out += f"Titre : {d.get('titre_poste','')}\n"
                out += f"Email : {d.get('email','')} | Tél : {d.get('telephone','')}\n"
                out += f"Localisation : {d.get('localisation','')}\n"
                if d.get("linkedin"): out += f"LinkedIn : {d.get('linkedin','')}\n"
                if d.get("github"):   out += f"GitHub : {d.get('github','')}\n"
                out += f"\n🔧 Compétences ({len(comps)}) : {', '.join(comps)}\n"
                if softs: out += f"💡 Soft skills : {', '.join(softs)}\n"
                if secteurs: out += f"🎯 Secteurs cibles : {', '.join(secteurs)}\n"
                if d.get("bio"): out += f"\nBio : {d.get('bio','')}\n"
                return out
        except Exception as e:
            pass
        return get_profil_str()

    if name == "ajouter_projet":
        titre       = args.get("titre","").strip()
        description = args.get("description","").strip()
        role        = args.get("role","Développeuse principale").strip()
        technologies= [t.strip() for t in args.get("technologies","").split(",") if t.strip()]
        competences = [c.strip() for c in args.get("competences","").split(",") if c.strip()]
        secteurs    = [s.strip() for s in args.get("secteurs","").split(",") if s.strip()]
        impact      = args.get("impact","").strip()
        contexte    = args.get("contexte","academique").strip()
        lien        = args.get("lien","").strip()
        date        = args.get("date","").strip() or datetime.date.today().isoformat()
        nouvelles   = args.get("nouvelles_competences","")

        if not titre:
            return "❌ Le titre du projet est obligatoire."

        try:
            con = get_db()
            # Insérer le projet
            con.execute(
                """INSERT INTO projets
                   (titre, description, role, technologies, competences, secteurs,
                    impact, contexte, lien, date, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (titre, description, role,
                 json.dumps(technologies, ensure_ascii=False),
                 json.dumps(competences,  ensure_ascii=False),
                 json.dumps(secteurs,     ensure_ascii=False),
                 impact, contexte, lien, date,
                 datetime.datetime.now().isoformat())
            )
            con.commit()

            # Proposer les nouvelles compétences si fournies
            if nouvelles:
                nv_list = [c.strip() for c in nouvelles.split(",") if c.strip()]
                con.execute(
                    """INSERT INTO propositions_competences
                       (projet_titre, competences, statut, created_at)
                       VALUES (?,?,?,?)""",
                    (titre, json.dumps(nv_list, ensure_ascii=False),
                     "en_attente", datetime.datetime.now().isoformat())
                )
                con.commit()
                con.close()
                return (f"✅ Projet **'{titre}'** ajouté !\n\n"
                        f"Nouvelles compétences proposées ({len(nv_list)}) :\n"
                        + "\n".join(f"- {c}" for c in nv_list)
                        + "\n\nDis 'valide les compétences' pour les ajouter à ton profil.")
            con.close()
            return f"✅ Projet **'{titre}'** ajouté dans AlternanceAI !"
        except Exception as e:
            return f"❌ Erreur ajout projet : {e}"

    if name == "valider_competences":
        pid     = args.get("proposition_id")
        valider = args.get("valider", True)

        if not pid:
            return "❌ Précise proposition_id (utilise 'propositions en attente' pour voir les IDs)."

        try:
            con = get_db()
            row = con.execute(
                "SELECT * FROM propositions_competences WHERE id=?", (pid,)
            ).fetchone()
            if not row:
                con.close()
                return f"❌ Proposition {pid} introuvable."

            if not valider:
                con.execute("UPDATE propositions_competences SET statut='rejetee' WHERE id=?", (pid,))
                con.commit()
                con.close()
                return "Compétences rejetées."

            # Valider : ajouter au profil
            try:
                nv_comps = json.loads(row["competences"] or "[]")
            except Exception:
                nv_comps = []

            profil = con.execute("SELECT competences FROM profil WHERE id=1").fetchone()
            try:
                existing = json.loads(profil["competences"] or "[]")
            except Exception:
                existing = []

            ajoutees = [c for c in nv_comps if c not in existing]
            existing.extend(ajoutees)
            con.execute("UPDATE profil SET competences=? WHERE id=1",
                        (json.dumps(existing, ensure_ascii=False),))
            con.execute("UPDATE propositions_competences SET statut='validee' WHERE id=?", (pid,))
            con.commit()
            con.close()
            return (f"✅ Compétences ajoutées au profil : {', '.join(ajoutees)}"
                    if ajoutees else "✅ Ces compétences étaient déjà dans le profil.")
        except Exception as e:
            return f"❌ Erreur : {e}"

    if name == "propositions_en_attente":
        try:
            con = get_db()
            # S'assurer que la table existe
            con.execute("""CREATE TABLE IF NOT EXISTS propositions_competences
                           (id INTEGER PRIMARY KEY AUTOINCREMENT,
                            projet_titre TEXT, competences TEXT,
                            statut TEXT DEFAULT 'en_attente',
                            created_at TEXT)""")
            props = con.execute(
                "SELECT * FROM propositions_competences WHERE statut='en_attente' ORDER BY id DESC"
            ).fetchall()
            con.close()
            if not props:
                return "✅ Aucune compétence en attente de validation."
            out = f"📋 **{len(props)} proposition(s) en attente :**\n\n"
            for p in props:
                try:
                    comps_list = json.loads(p["competences"] or "[]")
                except Exception:
                    comps_list = []
                out += f"**ID {p['id']}** — Projet : {p['projet_titre']}\n"
                out += f"Compétences : {', '.join(comps_list)}\n\n"
            out += "Dis 'valide la proposition X' ou 'rejette la proposition X'."
            return out
        except Exception as e:
            return f"❌ Erreur : {e}"

    # ══════════════════════════════════════════════════════════════════════════
    # PROMPTS IA
    # ══════════════════════════════════════════════════════════════════════════
    if name == "generer_prompt_veille":
        e = args.get("entreprise","")
        return (f"Fiche de veille stratégique sur **{e}** pour alternance systèmes embarqués :\n\n"
                f"1. Présentation (secteur, taille, CA, implantations)\n"
                f"2. Actualités 2024-2026 (projets, contrats, innovations)\n"
                f"3. Culture & valeurs recrutement\n"
                f"4. Stack technique (langages, OS, outils embarqués)\n"
                f"5. Concurrents principaux\n"
                f"6. 3 icebreakers pour l'entretien\n"
                f"7. 5 questions à poser au recruteur\n"
                f"8. Pièges à éviter\n"
                f"9. Argument clé de Stéphanie pour {e}")

    if name == "generer_prompt_relance":
        num = args.get("numero", 1)
        e, p = args.get("entreprise",""), args.get("poste","")
        return (f"Génère un email de relance {num} pour {e} — {p}.\n\n"
                f"{'Relance 1 : enthousiaste, rappel candidature, valeur ajoutée.' if num==1 else 'Relance 2 : bref, compréhensif, laisse la porte ouverte.'}\n"
                f"Format : OBJET: ...\n\nCorps du mail...")

    if name == "generer_prompt_entretien":
        return (f"Tu es recruteur chez {args.get('entreprise','')} pour {args.get('poste','')}.\n"
                f"Tu interviewes Stéphanie (ESIEA, systèmes embarqués, STM32, Python, CNN).\n"
                f"Type : {args.get('type_question','technique')}\n"
                f"Pose UNE question naturelle. Juste la question.")

    if name == "lister_cv":
        try:
            from cv_personalizer import CV_BASE
            out = "7 CVs de base disponibles :\n\n"
            for code, info in CV_BASE.items():
                out += f"**{code}** — {info['categorie']}\n"
                out += f"  Titre : {info['titre_base']}\n"
                out += f"  Secteurs : {', '.join(info.get('secteurs',[]))}\n\n"
            return out
        except:
            return "Erreur lecture CVs."

    if name == "lister_logos":
        logos_dir = os.path.join(_BASE, "data", "logos")
        os.makedirs(logos_dir, exist_ok=True)
        recherche = args.get("recherche", "").strip().lower()

        try:
            fichiers = sorted([
                f for f in os.listdir(logos_dir)
                if f.lower().endswith((".png", ".jpg", ".jpeg", ".svg"))
            ])
        except Exception as e:
            return f"Erreur lecture dossier logos : {e}"

        if not fichiers:
            return (
                "Aucun logo dans data/logos/ pour l'instant.\n\n"
                "**Comment ajouter un logo manuellement :**\n"
                "1. Télécharge le logo de l'entreprise en PNG ou JPG depuis Google Images\n"
                "2. Renomme le fichier avec le nom de l'entreprise (ex: `Aero_Contact.png`)\n"
                "3. Dépose-le dans le dossier `data/logos/`\n"
                "4. Le système le trouvera automatiquement lors de la prochaine génération de CV"
            )

        if recherche:
            # Chercher parmi les logos existants
            import re as _re_logo
            def _norm(s):
                return _re_logo.sub(r'[^a-z0-9]', '', s.lower())
            rech_norm = _norm(recherche)
            matches = [f for f in fichiers if rech_norm in _norm(f)]
            if matches:
                out = f"🔍 Logos trouvés pour « {recherche} » :\n\n"
                for f in matches:
                    taille = os.path.getsize(os.path.join(logos_dir, f))
                    out += f"✅ `{f}` ({taille//1024}Ko)\n"
                out += f"\n→ Ce logo sera utilisé automatiquement lors de la génération du CV."
            else:
                out = f"❌ Aucun logo trouvé pour « {recherche} ».\n\n"
                out += "**Pour l'ajouter manuellement :**\n"
                out += f"1. Télécharge le logo depuis Google Images (recherche: `{recherche} logo PNG`)\n"
                rech_safe = _re_logo.sub(r'[^a-zA-Z0-9]', '_', recherche.strip()).strip('_')
                out += f"2. Renomme-le `{rech_safe.title()}.png`\n"
                out += f"3. Dépose-le dans `data/logos/`\n"
                out += f"4. Relance la génération du CV → le logo sera pris automatiquement ✅"
            return out

        # Liste complète
        out = f"📁 **{len(fichiers)} logos disponibles dans data/logos/ :**\n\n"
        for f in fichiers:
            nom_sans_ext = os.path.splitext(f)[0].replace("_", " ")
            out += f"• {nom_sans_ext} (`{f}`)\n"
        out += f"\n---\n"
        out += "**Pour ajouter un logo manquant :**\n"
        out += "1. Télécharge le logo PNG/JPG depuis Google Images\n"
        out += "2. Renomme-le avec le nom de l'entreprise : `Nom_Entreprise.png`\n"
        out += "3. Dépose-le dans le dossier `data/logos/`\n"
        out += "→ Il sera trouvé automatiquement lors de la prochaine génération ✅"
        return out

    # ══════════════════════════════════════════════════════════════════════════
    # CONTACTS LINKEDIN
    # ══════════════════════════════════════════════════════════════════════════
    if name == "traiter_contact_linkedin":
        nom         = args.get("nom","").strip()
        poste_c     = args.get("poste","").strip()
        entreprise  = args.get("entreprise","").strip()
        description = args.get("description_profil","").strip()
        linkedin    = args.get("linkedin_url","").strip()
        ce_attire   = args.get("ce_qui_attire","").strip()
        objectif    = args.get("objectif","conseil ou transfert de CV").strip()

        activite_recente  = args.get("activite_recente","").strip()
        valeurs_entreprise= args.get("valeurs_entreprise","").strip()

        if not nom or not entreprise:
            return "Le nom et l'entreprise sont requis."

        # 1. Séparer nom / prénom (heuristique)
        parts    = nom.split()
        prenom_c = parts[0] if parts else ""
        nom_c    = " ".join(parts[1:]) if len(parts) > 1 else ""

        # 2. Vérifier si contact existe déjà
        con = get_db()
        # Créer la table messages_contact si elle n'existe pas (migration douce)
        try:
            con.execute("""CREATE TABLE IF NOT EXISTS messages_contact (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                contact_id INTEGER NOT NULL,
                type TEXT DEFAULT 'premier_message',
                contenu TEXT,
                contexte TEXT,
                date_envoi TEXT,
                reponse TEXT,
                candidature_id INTEGER,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )""")
            con.commit()
        except:
            pass

        existing = con.execute(
            "SELECT id FROM contacts WHERE LOWER(nom)=? AND LOWER(entreprise)=?",
            (nom_c.lower(), entreprise.lower())).fetchone()

        if existing:
            contact_id = existing["id"]
            con.execute("""UPDATE contacts SET poste=?, linkedin=?, notes=?
                           WHERE id=?""",
                        (poste_c, linkedin, description[:500], contact_id))
        else:
            con.execute("""INSERT INTO contacts
                (nom, prenom, poste, entreprise, linkedin, source, date_contact, notes)
                VALUES (?,?,?,?,?,?,?,?)""",
                (nom_c, prenom_c, poste_c, entreprise, linkedin,
                 "LinkedIn", datetime.date.today().isoformat(), description[:500]))
            contact_id = con.execute("SELECT last_insert_rowid()").fetchone()[0]
        con.commit()

        # 3. Chercher une candidature existante chez cette entreprise
        cand_row = con.execute(
            "SELECT id, poste, statut FROM candidatures WHERE LOWER(entreprise) LIKE ? ORDER BY created_at DESC LIMIT 1",
            (f"%{entreprise.lower()}%",)).fetchone()
        cand_id  = cand_row["id"] if cand_row else None
        cand_info = f"{cand_row['poste']} (statut: {cand_row['statut']})" if cand_row else None
        con.close()

        # 4. Générer le message LinkedIn via IA
        objectif_map = {
            "conseil": "demander un conseil sur comment intégrer leur équipe ou leur secteur",
            "transfert_cv": "demander à transmettre le CV à l'équipe recrutement ou RH",
            "mise_en_relation": "demander à être mise en relation avec quelqu'un dans l'équipe recrutement",
            "info_entreprise": "obtenir des informations sur la culture et les projets de l'entreprise",
            "entretien_informatif": "demander un entretien informatif de 15-20 min pour en apprendre plus sur leur parcours",
        }
        objectif_phrase = objectif_map.get(objectif, objectif or "demander un conseil ou un transfert de CV")

        # Pré-calculer les blocs optionnels (évite les backslash dans f-string)
        bloc_profil     = ("Profil / parcours : " + description[:400]) if description else ""
        bloc_attire     = ("Ce qui attire Stéphanie : " + ce_attire) if ce_attire else ""
        bloc_activite   = ("Activité récente visible : " + activite_recente) if activite_recente else ""
        bloc_valeurs    = ("Valeurs / mission de " + entreprise + " : " + valeurs_entreprise) if valeurs_entreprise else ""
        bloc_cand       = ("━━━ CONTEXTE CANDIDATURE ━━━\nStéphanie a DÉJÀ postulé chez " + entreprise
                           + " pour le poste : " + str(cand_info)
                           + ". Mentionne-le naturellement, pas comme argument de vente.") if cand_info else ""
        bloc_valeurs_4  = ("4. [1 phrase] Alignement avec les valeurs/mission de " + entreprise
                           + " (" + valeurs_entreprise + ")") if valeurs_entreprise else "4. [1 phrase] Ce que m'inspire leur entreprise ou leur domaine"
        prenom_affiche  = prenom_c or nom

        prompt_msg = (
            "Tu es un expert en networking LinkedIn. Génère un message de connexion/remerciement que Stéphanie va envoyer à cette personne. "
            "Le message doit sembler ÉCRIT PAR UN HUMAIN, pas par une IA.\n\n"
            "━━━ PERSONNE CONTACTÉE ━━━\n"
            f"Nom : {nom}\n"
            f"Poste : {poste_c}\n"
            f"Entreprise : {entreprise}\n"
            + (bloc_profil + "\n" if bloc_profil else "")
            + (bloc_attire + "\n" if bloc_attire else "")
            + (bloc_activite + "\n" if bloc_activite else "")
            + (bloc_valeurs + "\n" if bloc_valeurs else "")
            + "\n━━━ PROFIL DE STÉPHANIE ━━━\n"
            + get_profil_str() + "\n\n"
            + (bloc_cand + "\n\n" if bloc_cand else "")
            + "━━━ STRUCTURE OBLIGATOIRE ━━━\n"
            f"1. Accroche directe — PAS 'Je me permets de vous contacter' (trop robotique)\n"
            f"2. [1-2 phrases] Ce qui m'a attiré sur TON profil — sois TRÈS spécifique, cite un détail réel\n"
            f"3. [2 phrases] Qui je suis : ingénieure ESIEA systèmes embarqués, alternance 24 mois sept. 2026 + ce que j'apporte à leur domaine\n"
            + bloc_valeurs_4 + "\n"
            f"5. [1 phrase] Demande directe : {objectif_phrase}\n"
            f"6. [1 phrase] Ouverture chaleureuse\n\n"
            "━━━ RÈGLES ABSOLUES ━━━\n"
            "- MAXIMUM 180 mots (compte chaque mot)\n"
            "- Vouvoiement\n"
            "- PAS de formules robotiques ('Suite à votre profil', 'Je me permets'...)\n"
            "- Ton : direct, humain, enthousiaste mais pas sur-vendu\n"
            f"- Commence par : Bonjour {prenom_affiche},\n"
            "- Mentionne CV joint en pièce jointe\n\n"
            "Génère UNIQUEMENT le message final, sans introduction ni commentaire."
        )

        message = _ia(prompt_msg, 700)
        if not message:
            # Fallback : message template riche basé sur les paramètres fournis
            attire_str = f"notamment {ce_attire}" if ce_attire else f"votre parcours en tant que {poste_c}"
            activite_str = f" J'ai d'ailleurs apprécié {activite_recente}." if activite_recente else ""
            valeurs_str = (f" Les valeurs de {entreprise} — {valeurs_entreprise} — résonnent avec mes propres convictions."
                           if valeurs_entreprise else "")
            message = (
                f"Bonjour {prenom_c or nom},\n\n"
                f"Merci d'avoir accepté ma demande de connexion ! "
                f"Votre profil m'a interpellée, {attire_str}.{activite_str}\n\n"
                f"Je me présente : je suis étudiante ingénieure à l'ESIEA en Systèmes Embarqués et Autonomes, "
                f"en recherche d'alternance 24 mois à partir de septembre 2026. "
                f"Mon profil (STM32, Python, OpenCV, RTOS) me permettrait de contribuer concrètement à vos projets chez {entreprise}."
                f"{valeurs_str}\n\n"
                f"Seriez-vous disponible pour {objectif_phrase} ? "
                f"Je joins mon CV à ce message.\n\n"
                f"Très belle journée,\nStéphanie"
            )

        # 5. Sauvegarder le message dans la DB
        con = get_db()
        con.execute("""INSERT INTO messages_contact
            (contact_id, type, contenu, contexte, date_envoi, candidature_id)
            VALUES (?,?,?,?,?,?)""",
            (contact_id, "premier_message", message,
             f"Objectif: {objectif}\nProfil: {description[:300]}",
             datetime.date.today().isoformat(),
             cand_id))
        con.commit()
        con.close()

        # 6. Construire la réponse
        out  = f"✅ **Contact LinkedIn enregistré !**\n\n"
        out += f"👤 **{nom}** — {poste_c}\n"
        out += f"🏢 {entreprise}\n"
        if linkedin:
            out += f"🔗 {linkedin}\n"
        out += f"📇 Contact ID : #{contact_id}\n"
        if cand_info:
            out += f"📋 Candidature existante : {cand_info} (#{cand_id})\n"
        out += "\n" + "─" * 50 + "\n\n"
        out += f"## 💬 Message LinkedIn à envoyer :\n\n"
        out += f"{message}\n\n"
        out += "─" * 50 + "\n\n"
        out += "📎 **N'oublie pas de joindre ton CV en pièce jointe !**\n"
        if cand_info:
            out += f"→ Utilise le CV personnalisé de ta candidature #{cand_id}\n"
        out += "\n💾 Ce message est sauvegardé — je pourrai générer une relance plus tard."

        return out

    if name == "relancer_contact":
        contact_id = args.get("contact_id")
        nom_search = args.get("nom","").strip()
        contexte_r = args.get("contexte_relance","").strip()

        con = get_db()

        # Trouver le contact
        if contact_id:
            row = con.execute("SELECT * FROM contacts WHERE id=?", (contact_id,)).fetchone()
        elif nom_search:
            row = con.execute(
                "SELECT * FROM contacts WHERE LOWER(nom || ' ' || prenom) LIKE ? OR LOWER(prenom || ' ' || nom) LIKE ? ORDER BY created_at DESC LIMIT 1",
                (f"%{nom_search.lower()}%", f"%{nom_search.lower()}%")).fetchone()
        else:
            con.close()
            return "Fournis contact_id ou nom pour identifier le contact."

        if not row:
            con.close()
            return f"Contact introuvable."

        contact = dict(row)
        contact_id = contact["id"]

        # Récupérer le dernier message envoyé
        dernier_msg = con.execute(
            "SELECT * FROM messages_contact WHERE contact_id=? ORDER BY created_at DESC LIMIT 1",
            (contact_id,)).fetchone()
        con.close()

        if not dernier_msg:
            return (f"Aucun message précédent trouvé pour {contact.get('prenom','')} {contact.get('nom','')}.\n"
                    f"Utilise d'abord `traiter_contact_linkedin` pour enregistrer le premier message.")

        msg_precedent = dict(dernier_msg)
        nb_messages = 1  # on pourrait compter

        # Déterminer le type de relance
        if msg_precedent["type"] == "premier_message":
            type_relance = "relance_1"
        else:
            type_relance = "relance_2"

        prompt_relance = f"""Génère un message de relance LinkedIn pour Stéphanie.

PERSONNE :
- {contact.get('prenom','')} {contact.get('nom','')} — {contact.get('poste','')} chez {contact.get('entreprise','')}

PREMIER MESSAGE ENVOYÉ :
{msg_precedent['contenu'][:500]}

DATE DU PREMIER MESSAGE : {msg_precedent.get('date_envoi','inconnue')}
{f"CONTEXTE SUPPLÉMENTAIRE : {contexte_r}" if contexte_r else ""}
{f"RÉPONSE REÇUE : {msg_precedent.get('reponse','Aucune réponse')}" if msg_precedent.get('reponse') else "AUCUNE RÉPONSE reçue."}

TYPE : {'Première relance — polie et compréhensive' if type_relance == 'relance_1' else 'Deuxième relance — très brève, laisse la porte ouverte'}

RÈGLES :
- Maximum 120 mots
- Rappeler brièvement le premier message sans répéter
- Si relance 1 : enthousiaste mais pas insistante, proposer un échange rapide
- Si relance 2 : très bref, compréhensif, laisser la porte ouverte
- Ton naturel (LinkedIn, pas email formel)
- Vouvoiement
- En français

Message uniquement, sans commentaire."""

        relance = _ia(prompt_relance, 400)
        if not relance:
            relance = (
                f"Bonjour {contact.get('prenom','')},\n\n"
                f"Je me permets de revenir vers vous suite à mon message précédent. "
                f"Je suis toujours à la recherche d'une alternance en systèmes embarqués "
                f"et votre profil chez {contact.get('entreprise','')} m'inspire beaucoup.\n\n"
                f"Seriez-vous disponible pour un court échange ?\n\n"
                f"Merci et belle journée !\nStéphanie"
            )

        # Sauvegarder la relance
        con = get_db()
        con.execute("""INSERT INTO messages_contact
            (contact_id, type, contenu, contexte, date_envoi, candidature_id)
            VALUES (?,?,?,?,?,?)""",
            (contact_id, type_relance, relance, contexte_r or "",
             datetime.date.today().isoformat(), msg_precedent.get("candidature_id")))
        con.commit()
        con.close()

        out  = f"📨 **Relance générée pour {contact.get('prenom','')} {contact.get('nom','')}**\n"
        out += f"🏢 {contact.get('entreprise','')} — {contact.get('poste','')}\n"
        out += f"📝 Type : {type_relance.replace('_',' ').title()}\n\n"
        out += "─" * 50 + "\n\n"
        out += f"## 💬 Message de relance :\n\n{relance}\n\n"
        out += "─" * 50 + "\n\n"
        out += "💾 Relance sauvegardée dans l'historique du contact."

        return out

    if name == "voir_contacts":
        entreprise_f = args.get("entreprise","").strip()
        nom_f        = args.get("nom","").strip()

        con = get_db()
        q      = "SELECT * FROM contacts"
        params = []
        clauses = []
        if entreprise_f:
            clauses.append("LOWER(entreprise) LIKE ?")
            params.append(f"%{entreprise_f.lower()}%")
        if nom_f:
            clauses.append("(LOWER(nom) LIKE ? OR LOWER(prenom) LIKE ?)")
            params.extend([f"%{nom_f.lower()}%", f"%{nom_f.lower()}%"])
        if clauses:
            q += " WHERE " + " AND ".join(clauses)
        q += " ORDER BY created_at DESC"

        rows = con.execute(q, params).fetchall()
        if not rows:
            con.close()
            return "Aucun contact trouvé."

        out = f"📇 **{len(rows)} contact(s) LinkedIn :**\n\n"
        for r in rows:
            c   = dict(r)
            cid = c["id"]
            out += f"**#{cid} — {c.get('prenom','')} {c.get('nom','')}**\n"
            out += f"  💼 {c.get('poste','')} chez {c.get('entreprise','')}\n"
            if c.get("linkedin"):
                out += f"  🔗 {c['linkedin']}\n"
            out += f"  📅 Contacté le : {c.get('date_contact','?')}\n"

            # Messages liés
            try:
                msgs = con.execute(
                    "SELECT type, date_envoi, contenu FROM messages_contact WHERE contact_id=? ORDER BY created_at",
                    (cid,)).fetchall()
                if msgs:
                    out += f"  📨 {len(msgs)} message(s) :\n"
                    for m in msgs:
                        label = m["type"].replace("_"," ").title()
                        extrait = (m["contenu"] or "")[:80].replace("\n"," ")
                        out += f"    • {label} ({m['date_envoi'] or '?'}) : \"{extrait}...\"\n"
            except:
                pass  # Table messages_contact n'existe peut-être pas encore

            out += "\n"

        con.close()
        return out

    # ══════════════════════════════════════════════════════════════════════════
    # OUTIL : ajouter_journal
    # ══════════════════════════════════════════════════════════════════════════
    if name == "ajouter_journal":
        contenu = args.get("contenu", "").strip()
        if not contenu:
            return "❌ Le contenu est obligatoire pour ajouter une entrée journal."

        titre  = args.get("titre", "")
        type_  = args.get("type", "ressenti")
        date_  = args.get("date", datetime.date.today().isoformat())

        # Analyse sentiment via IA
        sentiment = "neutre"
        prompt_sent = (
            f'Analyse ce texte et retourne JSON uniquement : '
            f'{{"sentiment":"positif|neutre|négatif"}}. '
            f'Texte : {contenu[:500]}'
        )
        result_sent = _ia(prompt_sent, 100)
        if result_sent:
            try:
                import re as _re
                m = _re.search(r'\{.*?\}', result_sent, _re.DOTALL)
                if m:
                    sentiment = json.loads(m.group()).get("sentiment", "neutre")
            except Exception:
                pass

        # Sauvegarde en DB (visible dans l'interface web)
        con = get_db()
        con.execute(
            "INSERT INTO journal (date, type, titre, contenu, sentiment) VALUES (?,?,?,?,?)",
            (date_, type_, titre, contenu, sentiment)
        )
        con.commit()
        con.close()

        icone = {"positif": "😊", "neutre": "😐", "négatif": "😔"}.get(sentiment, "😐")
        return (
            f"✅ Entrée journal enregistrée !\n\n"
            f"📅 Date : {date_}\n"
            f"📌 Type : {type_}\n"
            f"📝 Titre : {titre or '(sans titre)'}\n"
            f"{icone} Sentiment détecté : **{sentiment}**\n\n"
            f"Visible dans l'onglet Journal de l'interface web."
        )

    # ══════════════════════════════════════════════════════════════════════════
    # OUTIL : voir_journal
    # ══════════════════════════════════════════════════════════════════════════
    if name == "voir_journal":
        sentiment_f = args.get("sentiment", "").strip()
        type_f      = args.get("type", "").strip()
        limite      = int(args.get("limite", 10))

        con = get_db()
        clauses, params = [], []
        if sentiment_f:
            clauses.append("sentiment=?"); params.append(sentiment_f)
        if type_f:
            clauses.append("type=?"); params.append(type_f)
        q = "SELECT * FROM journal"
        if clauses:
            q += " WHERE " + " AND ".join(clauses)
        q += f" ORDER BY date DESC, id DESC LIMIT {limite}"
        rows = con.execute(q, params).fetchall()
        con.close()

        if not rows:
            return "Aucune entrée dans le journal pour ces critères."

        icones = {"positif": "😊", "neutre": "😐", "négatif": "😔"}
        out = f"📓 **{len(rows)} entrée(s) du journal :**\n\n"
        for r in rows:
            icone = icones.get(r["sentiment"] or "neutre", "😐")
            out += f"**{r['date']} — {r['titre'] or r['type']}** {icone}\n"
            out += f"_{r['type']}_ | Sentiment : {r['sentiment'] or 'neutre'}\n"
            out += f"{(r['contenu'] or '')[:200]}{'...' if len(r['contenu'] or '') > 200 else ''}\n\n"
        return out

    # ══════════════════════════════════════════════════════════════════════════
    # OUTIL : changer_statut
    # ══════════════════════════════════════════════════════════════════════════
    if name == "changer_statut":
        nouveau_statut = args.get("statut", "")
        if not nouveau_statut:
            return "❌ Le nouveau statut est obligatoire."

        con = get_db()
        cid = args.get("candidature_id")

        # Recherche par entreprise si pas d'ID
        if not cid:
            entreprise_s = args.get("entreprise", "").strip().lower()
            if not entreprise_s:
                con.close()
                return "❌ Précise l'ID ou le nom de l'entreprise."
            rows = con.execute(
                "SELECT id, entreprise, poste, statut FROM candidatures WHERE LOWER(entreprise) LIKE ? ORDER BY created_at DESC",
                (f"%{entreprise_s}%",)
            ).fetchall()
            if not rows:
                con.close()
                return f"❌ Aucune candidature trouvée pour '{args.get('entreprise')}'."
            if len(rows) > 1:
                con.close()
                liste = "\n".join(f"  #{r['id']} — {r['entreprise']} — {r['poste']} (statut: {r['statut']})" for r in rows)
                return f"Plusieurs candidatures trouvées, précise l'ID :\n{liste}"
            cid = rows[0]["id"]

        # Lecture ancienne valeur pour confirmation
        old = con.execute("SELECT entreprise, poste, statut FROM candidatures WHERE id=?", (cid,)).fetchone()
        if not old:
            con.close()
            return f"❌ Candidature #{cid} introuvable."

        # Mise à jour statut + notes + date entretien éventuellement
        updates = ["statut=?"]
        params  = [nouveau_statut]
        if args.get("notes"):
            updates.append("notes = COALESCE(notes,'') || char(10) || ?")
            params.append(f"[{datetime.date.today()}] {args['notes']}")
        if nouveau_statut == "Entretien planifié" and args.get("date_entretien"):
            updates.append("date_entretien=?")
            params.append(args["date_entretien"])
        params.append(cid)

        con.execute(f"UPDATE candidatures SET {', '.join(updates)} WHERE id=?", params)
        con.commit()
        con.close()

        emoji = {"Acceptée":"🎉","Refusée":"😔","Entretien planifié":"📅","Abandonnée":"🗑️"}.get(nouveau_statut, "✅")
        return (
            f"{emoji} Statut mis à jour !\n\n"
            f"**{old['entreprise']} — {old['poste']}**\n"
            f"  Avant : {old['statut']}\n"
            f"  Maintenant : **{nouveau_statut}**\n\n"
            f"Visible immédiatement dans le Kanban et le tableau Candidatures."
        )

    # ══════════════════════════════════════════════════════════════════════════
    # OUTIL : supprimer_candidature
    # ══════════════════════════════════════════════════════════════════════════
    if name == "supprimer_candidature":
        if not args.get("confirme"):
            return (
                "⚠️ Suppression non confirmée. Réponds avec `confirme: true` pour valider. "
                "Cette action est irréversible."
            )
        con = get_db()
        cid = args.get("candidature_id")
        if not cid:
            entreprise_s = args.get("entreprise", "").strip().lower()
            rows = con.execute(
                "SELECT id, entreprise, poste FROM candidatures WHERE LOWER(entreprise) LIKE ?",
                (f"%{entreprise_s}%",)
            ).fetchall()
            if not rows:
                con.close()
                return f"❌ Aucune candidature trouvée."
            if len(rows) > 1:
                con.close()
                return "Plusieurs candidatures trouvées, précise l'ID :\n" + "\n".join(
                    f"  #{r['id']} — {r['entreprise']} — {r['poste']}" for r in rows)
            cid = rows[0]["id"]

        row = con.execute("SELECT entreprise, poste FROM candidatures WHERE id=?", (cid,)).fetchone()
        if not row:
            con.close()
            return f"❌ Candidature #{cid} introuvable."
        nom = f"{row['entreprise']} — {row['poste']}"

        con.execute("DELETE FROM candidatures WHERE id=?", (cid,))
        con.execute("DELETE FROM documents WHERE candidature_id=?", (cid,))
        con.execute("DELETE FROM documents_versions WHERE candidature_id=?", (cid,))
        con.execute("DELETE FROM checklist_items WHERE candidature_id=?", (cid,))
        con.commit()
        con.close()
        return f"🗑️ Candidature supprimée : **{nom}** (et tous ses documents associés)."

    # ══════════════════════════════════════════════════════════════════════════
    # OUTIL : mettre_a_jour_profil
    # ══════════════════════════════════════════════════════════════════════════
    if name == "mettre_a_jour_profil":
        con = get_db()
        mises_a_jour = []

        # Champ simple (titre, bio, localisation, email, etc.)
        champ = args.get("champ", "")
        valeur = args.get("valeur", "")
        if champ and valeur:
            champs_autorises = ["titre_poste","bio","localisation","email","telephone","linkedin","github"]
            if champ in champs_autorises:
                con.execute(f"UPDATE profil SET {champ}=? WHERE id=1", (valeur,))
                mises_a_jour.append(f"**{champ}** → {valeur}")

        # Compétence à ajouter / supprimer
        action_comp = args.get("action_competence", "")
        competence  = args.get("competence", "").strip()
        if action_comp and competence:
            row = con.execute("SELECT competences, competences_blocs FROM profil WHERE id=1").fetchone()
            # competences (liste plate)
            try:
                comps = json.loads(row["competences"] or "[]")
            except Exception:
                comps = []
            if action_comp == "ajouter" and competence not in comps:
                comps.append(competence)
                con.execute("UPDATE profil SET competences=? WHERE id=1", (json.dumps(comps, ensure_ascii=False),))
                mises_a_jour.append(f"Compétence ajoutée : **{competence}**")
            elif action_comp == "supprimer" and competence in comps:
                comps.remove(competence)
                con.execute("UPDATE profil SET competences=? WHERE id=1", (json.dumps(comps, ensure_ascii=False),))
                mises_a_jour.append(f"Compétence supprimée : **{competence}**")

        # Soft skill à ajouter / supprimer
        action_ss = args.get("action_soft_skill", "")
        soft_skill = args.get("soft_skill", "").strip()
        if action_ss and soft_skill:
            row_ss = con.execute("SELECT soft_skills FROM profil WHERE id=1").fetchone()
            try:
                softs = json.loads(row_ss["soft_skills"] or "[]")
            except Exception:
                softs = []
            if action_ss == "ajouter" and soft_skill not in softs:
                softs.append(soft_skill)
                con.execute("UPDATE profil SET soft_skills=? WHERE id=1", (json.dumps(softs, ensure_ascii=False),))
                mises_a_jour.append(f"Soft skill ajouté : **{soft_skill}**")
            elif action_ss == "supprimer" and soft_skill in softs:
                softs.remove(soft_skill)
                con.execute("UPDATE profil SET soft_skills=? WHERE id=1", (json.dumps(softs, ensure_ascii=False),))
                mises_a_jour.append(f"Soft skill supprimé : **{soft_skill}**")

        con.commit()
        con.close()

        if not mises_a_jour:
            return "❌ Aucune mise à jour effectuée. Précise le champ et la valeur."
        return (
            f"✅ Profil mis à jour !\n\n" +
            "\n".join(f"  • {m}" for m in mises_a_jour) +
            "\n\nVisible immédiatement dans Mon Profil sur l'interface web."
        )

    # ══════════════════════════════════════════════════════════════════════════
    # OUTIL : veille_entreprise
    # ══════════════════════════════════════════════════════════════════════════
    if name == "veille_entreprise":
        entreprise = args.get("entreprise", "").strip()
        if not entreprise:
            return "❌ Le nom de l'entreprise est obligatoire."

        cid = args.get("candidature_id")

        prompt_veille = f"""Fiche de veille stratégique sur {entreprise} pour une candidate en alternance systèmes embarqués (ESIEA, SEA).

1. PRÉSENTATION (secteur, taille, CA, implantations France)
2. ACTUALITÉS 2024-2026 (projets, contrats, innovations, recrutements)
3. CULTURE & VALEURS (ambiance, engagements, ce qu'ils valorisent chez les candidats)
4. STACK TECHNIQUE (langages, OS, outils embarqués, protocoles)
5. CONCURRENTS PRINCIPAUX (3 noms)
6. 3 ICEBREAKERS pour l'entretien (basés sur leur actu)
7. 5 QUESTIONS INTELLIGENTES à poser au recruteur
8. PIÈGES À ÉVITER lors de l'entretien
9. ARGUMENT CLÉ de Stéphanie pour cette entreprise (lié à son profil STM32/Python/CNN)"""

        result = _ia(prompt_veille, 2000)
        if not result:
            return f"❌ IA non disponible. Configure ta clé Gemini dans l'interface web (Config)."

        # Sauvegarde en DB liée à la candidature si ID fourni
        if cid:
            con = get_db()
            con.execute("DELETE FROM documents WHERE candidature_id=? AND type='veille'", (cid,))
            con.execute(
                "INSERT INTO documents (candidature_id, type, contenu) VALUES (?,?,?)",
                (cid, "veille", result)
            )
            con.commit()
            con.close()
            sauvegarde_msg = f"\n\n📎 Fiche sauvegardée pour la candidature #{cid} (bouton 🏢 dans Candidatures)."
        else:
            # Chercher automatiquement une candidature existante
            con = get_db()
            cand = con.execute(
                "SELECT id FROM candidatures WHERE LOWER(entreprise) LIKE ? ORDER BY created_at DESC LIMIT 1",
                (f"%{entreprise.lower()}%",)
            ).fetchone()
            con.close()
            if cand:
                con = get_db()
                con.execute("DELETE FROM documents WHERE candidature_id=? AND type='veille'", (cand["id"],))
                con.execute(
                    "INSERT INTO documents (candidature_id, type, contenu) VALUES (?,?,?)",
                    (cand["id"], "veille", result)
                )
                con.commit()
                con.close()
                sauvegarde_msg = f"\n\n📎 Fiche sauvegardée automatiquement sur ta candidature #{cand['id']} chez {entreprise}."
            else:
                sauvegarde_msg = "\n\n💡 Aucune candidature trouvée pour cette entreprise — fiche non liée."

        return f"🏢 **Fiche entreprise — {entreprise}**\n\n{result}{sauvegarde_msg}"

    # ══════════════════════════════════════════════════════════════════════════
    # OUTIL : marquer_reponse_contact
    # ══════════════════════════════════════════════════════════════════════════
    if name == "marquer_reponse_contact":
        reponse = args.get("reponse", "").strip()
        if not reponse:
            return "❌ La réponse du contact est obligatoire."

        con = get_db()
        contact_id = args.get("contact_id")

        # Cherche par nom si pas d'ID
        if not contact_id:
            nom_s = args.get("nom_contact", "").strip().lower()
            if not nom_s:
                con.close()
                return "❌ Précise l'ID ou le nom du contact."
            rows = con.execute(
                "SELECT id, prenom, nom, entreprise FROM contacts WHERE LOWER(nom) LIKE ? OR LOWER(prenom) LIKE ?",
                (f"%{nom_s}%", f"%{nom_s}%")
            ).fetchall()
            if not rows:
                con.close()
                return f"❌ Aucun contact trouvé pour '{args.get('nom_contact')}'."
            if len(rows) > 1:
                con.close()
                return "Plusieurs contacts trouvés, précise l'ID :\n" + "\n".join(
                    f"  #{r['id']} — {r['prenom']} {r['nom']} ({r['entreprise']})" for r in rows)
            contact_id = rows[0]["id"]

        # Trouver le dernier message du contact sans réponse
        msg = con.execute(
            "SELECT id, type FROM messages_contact WHERE contact_id=? AND (reponse IS NULL OR reponse='') ORDER BY created_at DESC LIMIT 1",
            (contact_id,)
        ).fetchone()

        today = datetime.date.today().isoformat()

        if msg:
            # Marquer ce message comme répondu
            con.execute(
                "UPDATE messages_contact SET reponse=?, date_reponse=? WHERE id=?",
                (reponse, today, msg["id"])
            )
        else:
            # Aucun message en attente — créer une note de réponse directement
            con.execute(
                "INSERT INTO messages_contact (contact_id, type, contenu, reponse, date_reponse, date_envoi) VALUES (?,?,?,?,?,?)",
                (contact_id, "note_reponse", "(Réponse directe enregistrée)", reponse, today, today)
            )

        # Note optionnelle sur action suivante
        action = args.get("action_suivante", "")
        if action:
            con.execute(
                "UPDATE contacts SET notes = COALESCE(notes,'') || char(10) || ? WHERE id=?",
                (f"[{today}] Action suivante : {action}", contact_id)
            )

        con.commit()

        # Récupérer les infos du contact pour la confirmation
        contact_row = con.execute("SELECT prenom, nom, entreprise FROM contacts WHERE id=?", (contact_id,)).fetchone()
        con.close()

        nom_contact = f"{contact_row['prenom']} {contact_row['nom']}" if contact_row else f"Contact #{contact_id}"
        out = (
            f"✅ Réponse enregistrée !\n\n"
            f"👤 **{nom_contact}** ({contact_row['entreprise'] if contact_row else ''})\n"
            f"💬 Réponse : {reponse}\n"
            f"📅 Date : {today}\n"
        )
        if action:
            out += f"➡️ Action suivante : {action}\n"
        out += "\nVisible dans l'onglet Contacts → historique messages."
        return out

    # ══════════════════════════════════════════════════════════════════════════
    # OUTIL 1 : preparer_entretien
    # ══════════════════════════════════════════════════════════════════════════
    if name == "preparer_entretien":
        try:
            candidature_id = args.get("candidature_id")
            entreprise = args.get("entreprise", "").strip()

            con = get_db()

            # Trouver la candidature
            if candidature_id:
                row = con.execute(
                    "SELECT entreprise, poste, secteur, notes FROM candidatures WHERE id=?",
                    (candidature_id,)
                ).fetchone()
            elif entreprise:
                row = con.execute(
                    "SELECT id, entreprise, poste, secteur, notes FROM candidatures WHERE LOWER(entreprise) LIKE ?",
                    (f"%{entreprise.lower()}%",)
                ).fetchone()
                if row:
                    candidature_id = row["id"]
            else:
                con.close()
                return "❌ Précise candidature_id ou nom d'entreprise."

            if not row:
                con.close()
                return f"❌ Candidature non trouvée pour '{entreprise}'."

            entreprise = row["entreprise"]
            poste = row["poste"]
            secteur = row["secteur"]

            # Chercher fiche veille existante
            veille = con.execute(
                "SELECT contenu FROM documents WHERE candidature_id=? AND type='veille' LIMIT 1",
                (candidature_id,)
            ).fetchone()
            veille_text = veille["contenu"] if veille else ""

            con.close()

            # Prompt pour IA
            prompt = f"""Génère une fiche de préparation à l'entretien COMPLÈTE et STRUCTURÉE.

Profil candidat :
{PROFIL}

Entreprise : {entreprise}
Poste : {poste}
Secteur : {secteur}

Infos veille disponibles :
{veille_text}

La fiche doit contenir EXACTEMENT ces 4 sections :

1. **10 QUESTIONS PROBABLES** (avec réponses suggérées adaptées au profil)
2. **5 POINTS FORTS À METTRE EN AVANT** (basés sur le profil et le poste)
3. **5 QUESTIONS À POSER AU RECRUTEUR** (montrant ton intérêt, intelligentes)
4. **RÉSUMÉ DE L'ENTREPRISE** (2-3 lignes sur qui ils sont, ce qu'ils font)

Format : Clair, professionnel, facile à lire. Utilise du Markdown."""

            result = _ia(prompt, 2000)
            if result:
                out = result
            else:
                out = f"[PROMPT À COPIER]\n{prompt}"

            # Sauvegarder en DB si candidature trouvée
            if candidature_id:
                con = get_db()
                con.execute(
                    "INSERT INTO documents (candidature_id, type, contenu, created_at) VALUES (?,?,?,?)",
                    (candidature_id, "prep_entretien", out, datetime.datetime.now().isoformat())
                )
                con.commit()
                con.close()
                out = f"✅ Fiche de préparation générée et sauvegardée !\n\n{out}"

            return out

        except Exception as e:
            return f"❌ Erreur preparer_entretien : {str(e)}"

    # ══════════════════════════════════════════════════════════════════════════
    # OUTIL 2 : noter_entretien
    # ══════════════════════════════════════════════════════════════════════════
    if name == "noter_entretien":
        try:
            candidature_id = args.get("candidature_id")
            entreprise = args.get("entreprise", "").strip()
            impression = args.get("impression", "").strip().lower()
            notes = args.get("notes", "").strip()
            prochaine_etape = args.get("prochaine_etape", "").strip()
            date_entretien = args.get("date_entretien", datetime.date.today().isoformat())
            resultat = args.get("resultat", "").strip()

            if not notes:
                return "❌ Les notes de l'entretien sont obligatoires."
            if impression not in ["positif", "neutre", "negatif"]:
                return "❌ L'impression doit être: positif | neutre | negatif"
            if resultat not in ["En attente retour", "Deuxième entretien", "Refusé", "Accepté"]:
                return "❌ Le résultat doit être : En attente retour | Deuxième entretien | Refusé | Accepté"

            con = get_db()
            # ── Migrations douces (colonnes qui peuvent manquer selon la version DB) ──
            for migration in [
                "ALTER TABLE candidatures ADD COLUMN resultat TEXT",
                "ALTER TABLE candidatures ADD COLUMN date_entretien TEXT",
                "ALTER TABLE journal ADD COLUMN candidature_id INTEGER",
                "ALTER TABLE journal ADD COLUMN created_at TEXT",
            ]:
                try: con.execute(migration); con.commit()
                except: pass

            # Trouver la candidature
            if candidature_id:
                row = con.execute(
                    "SELECT id, entreprise FROM candidatures WHERE id=?",
                    (candidature_id,)
                ).fetchone()
            elif entreprise:
                row = con.execute(
                    "SELECT id, entreprise FROM candidatures WHERE LOWER(entreprise) LIKE ?",
                    (f"%{entreprise.lower()}%",)
                ).fetchone()
            else:
                con.close()
                return "❌ Précise candidature_id ou nom d'entreprise."

            if not row:
                con.close()
                return f"❌ Candidature non trouvée."

            candidature_id = row["id"]
            entreprise = row["entreprise"]

            # Mettre à jour la candidature
            statut_map = {
                "En attente retour": "En attente",
                "Deuxième entretien": "Entretien planifié",
                "Refusé": "Refusée",
                "Accepté": "Acceptée",
            }
            nouveau_statut = statut_map.get(resultat, "En attente")

            con.execute(
                "UPDATE candidatures SET date_entretien=?, resultat=?, statut=? WHERE id=?",
                (date_entretien, resultat, nouveau_statut, candidature_id)
            )

            # Ajouter au journal
            titre_journal = f"Entretien chez {entreprise}"
            con.execute(
                "INSERT INTO journal (candidature_id, type, titre, contenu, sentiment, created_at) VALUES (?,?,?,?,?,?)",
                (candidature_id, "entretien", titre_journal, notes, impression, datetime.datetime.now().isoformat())
            )

            # Sauvegarder les notes structurées
            con.execute(
                "INSERT INTO documents (candidature_id, type, contenu, created_at) VALUES (?,?,?,?)",
                (candidature_id, "notes_entretien", notes, datetime.datetime.now().isoformat())
            )

            con.commit()
            con.close()

            emoji_sent = {"positif": "✅", "neutre": "⚠️", "negatif": "❌"}[impression]

            out = (
                f"{emoji_sent} Notes d'entretien enregistrées !\n\n"
                f"📌 Entreprise : {entreprise}\n"
                f"😊 Impression : {impression.upper()}\n"
                f"📅 Date : {date_entretien}\n"
                f"📊 Résultat : {resultat}\n"
            )
            if prochaine_etape:
                out += f"➡️ Prochaine étape : {prochaine_etape}\n"
            out += f"\n✅ Statut candidature : {nouveau_statut}"
            return out

        except Exception as e:
            return f"❌ Erreur noter_entretien : {str(e)}"

    # ══════════════════════════════════════════════════════════════════════════
    # OUTIL 3 : bilan_semaine
    # ══════════════════════════════════════════════════════════════════════════
    if name == "bilan_semaine":
        try:
            today = datetime.date.today()
            lundi_semaine = today - datetime.timedelta(days=today.weekday())
            lundi_semaine_precedente = lundi_semaine - datetime.timedelta(days=7)

            con = get_db()

            # Stats semaine courante
            cand_semaine = con.execute(
                "SELECT COUNT(*) as cnt FROM candidatures WHERE DATE(date_postule) >= ?",
                (lundi_semaine.isoformat(),)
            ).fetchone()
            relances_semaine = con.execute(
                "SELECT COUNT(*) as cnt FROM candidatures WHERE (date_relance1 >= ? OR date_relance2 >= ?)",
                (lundi_semaine.isoformat(), lundi_semaine.isoformat())
            ).fetchone()
            entretiens_semaine = con.execute(
                "SELECT COUNT(*) as cnt FROM candidatures WHERE statut='Entretien planifié' AND DATE(date_entretien) >= ?",
                (lundi_semaine.isoformat(),)
            ).fetchone()
            reponses_semaine = con.execute(
                "SELECT COUNT(*) as cnt FROM journal WHERE DATE(created_at) >= ? AND sentiment IN ('positif','negatif')",
                (lundi_semaine.isoformat(),)
            ).fetchone()

            # Stats semaine précédente
            cand_prev = con.execute(
                "SELECT COUNT(*) as cnt FROM candidatures WHERE DATE(date_postule) >= ? AND DATE(date_postule) < ?",
                (lundi_semaine_precedente.isoformat(), lundi_semaine.isoformat())
            ).fetchone()

            # Candidatures chaudes
            chaudes = con.execute(
                "SELECT id, entreprise, poste, statut, DATE(date_postule) as date_p FROM candidatures WHERE statut IN ('Entretien planifié', 'En attente') AND date_postule >= DATE('now', '-14 days') ORDER BY date_postule DESC LIMIT 5"
            ).fetchall()

            # Relances dues (envoyées il y a +14j sans relance)
            urgentes = con.execute(
                "SELECT id, entreprise, poste, DATE(date_postule) as date_p FROM candidatures WHERE statut='En attente' AND date_postule <= DATE('now', '-14 days') AND date_relance1 IS NULL LIMIT 5"
            ).fetchall()

            # Top secteurs actifs
            secteurs = con.execute(
                "SELECT secteur, COUNT(*) as cnt FROM candidatures WHERE date_postule >= ? GROUP BY secteur ORDER BY cnt DESC LIMIT 5",
                (lundi_semaine.isoformat(),)
            ).fetchall()

            con.close()

            # Appeler IA pour analyse et recommandations
            prompt = f"""Analyse et recommande basé sur ces STATS DE RECHERCHE D'ALTERNANCE :

SEMAINE COURANTE ({lundi_semaine}):
- {cand_semaine['cnt']} candidatures envoyées
- {reponses_semaine['cnt']} réponses reçues
- {relances_semaine['cnt']} relances faites
- {entretiens_semaine['cnt']} entretiens prévus

SEMAINE PRÉCÉDENTE :
- {cand_prev['cnt']} candidatures envoyées

TOP SECTEURS ACTIFS :
{chr(10).join(f"  • {s['secteur']}: {s['cnt']} candidatures" for s in secteurs) if secteurs else "  Aucune donnée"}

Profil :
{PROFIL}

Fournis :
1. **BILAN COURT** (2-3 lignes sur la semaine, comparaison semaine précédente)
2. **CANDIDATURES CHAUDES** (5 en attente/entretien proche à suivre)
3. **RELANCES DUES** (celles urgentes à faire)
4. **RECOMMANDATIONS** (3-5 actions précises pour la semaine prochaine)
5. **EMOJIS** pour chaque section

Sois motivant mais réaliste."""

            result = _ia(prompt, 1500)
            if result:
                out = result
            else:
                out = f"[PROMPT À COPIER]\n{prompt}"

            # Format et retour
            out = (
                f"📊 **BILAN SEMAINE {lundi_semaine.strftime('%d/%m/%Y')}**\n\n"
                f"📈 Stats rapides :\n"
                f"  • {cand_semaine['cnt']} candidatures | "
                f"{reponses_semaine['cnt']} réponses | "
                f"{entretiens_semaine['cnt']} entretiens\n\n"
                + out
            )
            return out

        except Exception as e:
            return f"❌ Erreur bilan_semaine : {str(e)}"

    # ══════════════════════════════════════════════════════════════════════════
    # OUTIL 4 : suggerer_entreprises
    # ══════════════════════════════════════════════════════════════════════════
    if name == "suggerer_entreprises":
        try:
            secteur = args.get("secteur", "").strip()
            localisation = args.get("localisation", "Île-de-France").strip()
            nb = args.get("nb", 8)

            con = get_db()
            # Récupérer les entreprises déjà contactées
            deja_contactees = set(
                r["entreprise"].lower() for r in con.execute(
                    "SELECT DISTINCT LOWER(entreprise) as entreprise FROM candidatures"
                ).fetchall()
            )
            con.close()

            # Prompt pour IA
            prompt = f"""Génère une liste de {nb} entreprises pertinentes pour une alternance.

Profil candidat :
{PROFIL}

Critères recherche :
- Domaines : Systèmes Embarqués, Électronique, Informatique embarquée
- Localisation : {localisation}
{f"- Secteur spécifique : {secteur}" if secteur else ""}
- Qui recrutent des alternants

À EXCLURE (déjà contactées):
{chr(10).join(f"  • {e.title()}" for e in list(deja_contactees)[:20])}

Fournis un JSON array [{{"name": "...", "secteur": "...", "taille": "...", "pertinence": "...", "conseil": "..."}}].
Pour chaque entreprise, explique brièvement pourquoi elle est pertinente et comment la candidater.

IMPORTANT : Retourne UNIQUEMENT le JSON, sans markdown ni explications."""

            result = _ia(prompt, 1500)
            if result:
                try:
                    import re
                    m = re.search(r'\[.*\]', result, re.DOTALL)
                    if m:
                        enterprises = json.loads(m.group())
                        out = f"💼 **{nb} ENTREPRISES À CIBLER**\n\n"
                        for i, ent in enumerate(enterprises, 1):
                            out += (
                                f"{i}. **{ent.get('name', '?')}**\n"
                                f"   Secteur : {ent.get('secteur', '?')} | "
                                f"Taille : {ent.get('taille', '?')}\n"
                                f"   → {ent.get('pertinence', 'Pertinente pour ton profil')}\n"
                                f"   📌 Conseil : {ent.get('conseil', 'À étudier')}\n\n"
                            )
                        return out
                except:
                    pass
                return result
            else:
                return f"[PROMPT À COPIER]\n{prompt}"

        except Exception as e:
            return f"❌ Erreur suggerer_entreprises : {str(e)}"

    # ══════════════════════════════════════════════════════════════════════════
    # OUTIL 5 : generer_email_relance
    # ══════════════════════════════════════════════════════════════════════════
    if name == "generer_email_relance":
        try:
            candidature_id = args.get("candidature_id")
            entreprise = args.get("entreprise", "").strip()
            envoyer = args.get("envoyer", False)
            email_destinataire = args.get("email_destinataire", "").strip()

            con = get_db()

            # Trouver la candidature
            if candidature_id:
                row = con.execute(
                    "SELECT id, entreprise, poste, date_postule, date_relance1, date_relance2 FROM candidatures WHERE id=?",
                    (candidature_id,)
                ).fetchone()
            elif entreprise:
                row = con.execute(
                    "SELECT id, entreprise, poste, date_postule, date_relance1, date_relance2 FROM candidatures WHERE LOWER(entreprise) LIKE ?",
                    (f"%{entreprise.lower()}%",)
                ).fetchone()
            else:
                con.close()
                return "❌ Précise candidature_id ou nom d'entreprise."

            if not row:
                con.close()
                return f"❌ Candidature non trouvée."

            candidature_id = row["id"]
            entreprise = row["entreprise"]
            poste = row["poste"]
            date_postule = row["date_postule"]

            # Vérifier que statut est compatible
            statut = con.execute("SELECT statut FROM candidatures WHERE id=?", (candidature_id,)).fetchone()
            if statut and statut["statut"] not in ["Envoyée", "En attente", "Relance 1"]:
                con.close()
                return f"⚠️ Statut incompatible pour relance : {statut['statut']}"

            con.close()

            # Prompt pour génération
            prompt = f"""Génère un email de RELANCE professionnel et enthousiaste.

Contexte :
- Candidature postulée le {date_postule}
- Entreprise : {entreprise}
- Poste : {poste}
- C'est une relance polie (1-2 semaines après l'envoi initial)

Profil candidat :
{PROFIL}

L'email doit :
1. Rappeler la candidature et la date d'envoi
2. Exprimer l'intérêt toujours très présent
3. Demander poliment un retour ou un statut
4. Être court (max 200 mots), professionnel, enthousiaste
5. Inclure : Objet: [ligne] et Corps: [texte]

Format :
Objet: ...
Corps: ..."""

            result = _ia(prompt, 800)
            if result:
                email_text = result
            else:
                email_text = f"[PROMPT À COPIER]\n{prompt}"

            # Sauvegarder en DB
            con = get_db()
            con.execute(
                "INSERT INTO documents (candidature_id, type, contenu, created_at) VALUES (?,?,?,?)",
                (candidature_id, "email_relance", email_text, datetime.datetime.now().isoformat())
            )

            # Mettre à jour date_relance
            if not row["date_relance1"]:
                con.execute("UPDATE candidatures SET date_relance1=? WHERE id=?", (datetime.date.today().isoformat(), candidature_id))
            elif not row["date_relance2"]:
                con.execute("UPDATE candidatures SET date_relance2=? WHERE id=?", (datetime.date.today().isoformat(), candidature_id))

            con.commit()
            con.close()

            # Si envoyer=True ET email fourni : essayer d'envoyer via SMTP
            envoi_status = ""
            if envoyer and email_destinataire:
                try:
                    import smtplib
                    from email.mime.text import MIMEText
                    gmail_user = os.environ.get("GMAIL_USER", "")
                    gmail_pass = os.environ.get("GMAIL_PASS", "")
                    if gmail_user and gmail_pass:
                        msg = MIMEText(email_text)
                        msg["Subject"] = "Relance candidature"
                        msg["From"] = gmail_user
                        msg["To"] = email_destinataire
                        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
                            server.login(gmail_user, gmail_pass)
                            server.send_message(msg)
                        envoi_status = "✅ Email envoyé !"
                    else:
                        envoi_status = "⚠️ Config Gmail manquante (GMAIL_USER/GMAIL_PASS)"
                except Exception as e:
                    envoi_status = f"⚠️ Envoi échoué : {str(e)}"

            out = f"✅ Email de relance généré !\n\n{email_text}\n"
            if envoi_status:
                out += f"\n{envoi_status}"
            return out

        except Exception as e:
            return f"❌ Erreur generer_email_relance : {str(e)}"

    # ══════════════════════════════════════════════════════════════════════════
    # OUTIL 6 : generer_message_linkedin
    # ══════════════════════════════════════════════════════════════════════════
    if name == "generer_message_linkedin":
        try:
            nom_contact = args.get("nom_contact", "").strip()
            entreprise_contact = args.get("entreprise_contact", "").strip()
            poste_contact = args.get("poste_contact", "").strip()
            description_profil = args.get("description_profil", "").strip()
            objectif = args.get("objectif", "connexion").strip().lower()
            secteur_cible = args.get("secteur_cible", "").strip()

            if not all([nom_contact, entreprise_contact, poste_contact, description_profil]):
                return "❌ nom_contact, entreprise_contact, poste_contact et description_profil sont obligatoires."

            # Prompt pour IA
            prompt = f"""Génère un message LinkedIn TRÈS PERSONNALISÉ et court.

Contact cible :
- Nom : {nom_contact}
- Poste : {poste_contact}
- Entreprise : {entreprise_contact}
- Profil : {description_profil}

Objectif : {objectif}

Profil de Stéphanie :
{PROFIL}

{f"Secteur d'intérêt : {secteur_cible}" if secteur_cible else ""}

Instructions STRICTES :
1. Le message doit mentionner un détail SPÉCIFIQUE du profil du contact (issu de la description fournie)
2. Doit être COURT : max 300 caractères pour connexion, max 500 pour candidature
3. Pas de copier-coller générique
4. Ton : chaleureux, professionnel, authentique
5. Termine par une question ou appel à action
6. Format : Retourne UNIQUEMENT le message, sans guillemets ni explications

Génère le message maintenant :"""

            result = _ia(prompt, 600)
            if result:
                message = result.strip().strip('"').strip("'")
            else:
                message = f"[PROMPT À COPIER]\n{prompt}"

            # Sauvegarder en DB si possible
            try:
                con = get_db()
                # Chercher ou créer le contact
                contact = con.execute(
                    "SELECT id FROM contacts WHERE LOWER(nom) LIKE ? AND LOWER(entreprise) LIKE ?",
                    (f"%{nom_contact.split()[-1].lower()}%", f"%{entreprise_contact.lower()}%")
                ).fetchone()

                if not contact:
                    # Créer un nouveau contact
                    prenom, nom = (nom_contact.split()[0], nom_contact.split()[-1]) if " " in nom_contact else (nom_contact, "")
                    con.execute(
                        "INSERT INTO contacts (prenom, nom, entreprise, poste) VALUES (?,?,?,?)",
                        (prenom, nom, entreprise_contact, poste_contact)
                    )
                    contact_id = con.lastrowid
                else:
                    contact_id = contact["id"]

                # Sauvegarder le message
                con.execute(
                    "INSERT INTO messages_contact (contact_id, type, contenu, date_envoi) VALUES (?,?,?,?)",
                    (contact_id, "connexion", message, datetime.date.today().isoformat())
                )
                con.commit()
                con.close()

                out = f"✅ Message LinkedIn généré et sauvegardé !\n\n💬 **{message}**\n\n📋 Prêt à copier-coller dans LinkedIn."
            except:
                out = f"✅ Message LinkedIn généré :\n\n💬 **{message}**"

            return out

        except Exception as e:
            return f"❌ Erreur generer_message_linkedin : {str(e)}"

    # ══════════════════════════════════════════════════════════════════════════
    # OUTIL 7 : relancer_contact_linkedin
    # ══════════════════════════════════════════════════════════════════════════
    if name == "relancer_contact_linkedin":
        try:
            contact_id = args.get("contact_id")
            nom_contact = args.get("nom_contact", "").strip()
            message_personnalise = args.get("message_personnalise", "").strip()

            con = get_db()

            # Trouver le contact
            if contact_id:
                contact = con.execute(
                    "SELECT id, prenom, nom, poste, entreprise FROM contacts WHERE id=?",
                    (contact_id,)
                ).fetchone()
            elif nom_contact:
                contact = con.execute(
                    "SELECT id, prenom, nom, poste, entreprise FROM contacts WHERE LOWER(nom) LIKE ? OR LOWER(prenom) LIKE ?",
                    (f"%{nom_contact.lower()}%", f"%{nom_contact.lower()}%")
                ).fetchone()
            else:
                con.close()
                return "❌ Précise contact_id ou nom_contact."

            if not contact:
                con.close()
                return f"❌ Contact non trouvé."

            contact_id = contact["id"]
            nom_full = f"{contact['prenom']} {contact['nom']}"
            poste = contact["poste"]
            entreprise = contact["entreprise"]

            # BUG FIX : chercher le premier message quel que soit le type (connexion OU premier_message)
            premier_msg = con.execute(
                "SELECT contenu, date_envoi FROM messages_contact WHERE contact_id=? AND type IN ('premier_message','connexion') ORDER BY created_at ASC LIMIT 1",
                (contact_id,)
            ).fetchone()

            if not premier_msg:
                # Fallback : prendre n'importe quel message
                premier_msg = con.execute(
                    "SELECT contenu, date_envoi FROM messages_contact WHERE contact_id=? ORDER BY created_at ASC LIMIT 1",
                    (contact_id,)
                ).fetchone()

            if not premier_msg:
                con.close()
                return (f"⚠️ Aucun message trouvé pour {nom_full}.\n"
                        f"Utilise d'abord traiter_contact_linkedin pour enregistrer le premier message.")

            # Chercher une réponse reçue
            reponse_msg = con.execute(
                "SELECT reponse, type FROM messages_contact WHERE contact_id=? AND reponse IS NOT NULL AND reponse != '' ORDER BY created_at DESC LIMIT 1",
                (contact_id,)
            ).fetchone()
            reponse_recue = reponse_msg["reponse"] if reponse_msg else None

            con.close()

            date_envoi = premier_msg["date_envoi"]
            try:
                jours_ecoules = (datetime.date.today() - datetime.datetime.strptime(date_envoi, "%Y-%m-%d").date()).days
            except Exception:
                jours_ecoules = 10  # fallback si date mal formée

            if jours_ecoules < 7 and not reponse_recue:
                return f"⚠️ Trop tôt pour relancer ({jours_ecoules} jours depuis le 1er message). Attends au moins 7 jours."

            # Adapter le type de relance selon le contexte
            if reponse_recue:
                type_relance = "suivi_reponse"
                contexte_relance = f"La personne a répondu : \"{reponse_recue}\". Fais un suivi chaleureux pour savoir où en est sa promesse."
            else:
                type_relance = "relance_sans_reponse"
                contexte_relance = f"Aucune réponse depuis {jours_ecoules} jours. Relance polie et humaine."

            prompt = (
                "Génère un message de relance LinkedIn COURT et HUMAIN pour Stéphanie.\n\n"
                f"Contact : {nom_full} — {poste} chez {entreprise}\n"
                f"Premier message envoyé ({date_envoi}) :\n\"{premier_msg['contenu'][:400]}\"\n\n"
                f"Situation : {contexte_relance}\n"
                + (f"Contexte additionnel : {message_personnalise}\n" if message_personnalise else "")
                + f"\nProfil de Stéphanie :\n{PROFIL}\n\n"
                + ("Instructions selon situation :\n"
                   + ("- Suivi réponse positive : remercie d'avoir pris le temps, demande si CV bien transmis/lu, propose de répondre à des questions → MAX 120 mots\n"
                      if type_relance == "suivi_reponse" else
                      f"- Relance sans réponse ({jours_ecoules}j) : rappelle brièvement le premier échange, renouvelle l'intérêt, propose un format d'échange très court (5 min), laisse la porte ouverte → MAX 120 mots\n")
                   + "- Vouvoiement, ton humain (pas robotique)\n"
                   + "- PAS de 'Je me permets de relancer'\n"
                   + "- Retourne UNIQUEMENT le message, sans guillemets")
            )

            result = _ia(prompt, 400)
            if result:
                relance = result.strip().strip('"').strip("'")
            else:
                if reponse_recue:
                    relance = (f"Bonjour {nom_full.split()[0]},\n\n"
                               f"Merci encore pour votre réponse ! Je voulais savoir si vous avez eu l'occasion "
                               f"de {reponse_recue.lower() if len(reponse_recue) < 60 else 'donner suite'}. "
                               f"N'hésitez pas si vous avez des questions sur mon profil.\n\nBelle journée,\nStéphanie")
                else:
                    relance = (f"Bonjour {nom_full.split()[0]},\n\n"
                               f"Je me permets de revenir vers vous suite à mon message il y a {jours_ecoules} jours. "
                               f"Je suis toujours enthousiaste à l'idée d'échanger avec vous sur les possibilités chez {entreprise}. "
                               f"Même 5 minutes seraient précieuses !\n\nBelle journée,\nStéphanie")

            # Sauvegarder la relance
            con = get_db()
            con.execute(
                "INSERT INTO messages_contact (contact_id, type, contenu, date_envoi) VALUES (?,?,?,?)",
                (contact_id, type_relance, relance, datetime.date.today().isoformat())
            )
            con.commit()
            con.close()

            out  = f"✅ **Relance générée pour {nom_full}** ({entreprise})\n"
            out += f"📅 {jours_ecoules} jours depuis le premier message\n"
            out += (f"💬 Contexte : suivi d'une réponse positive\n" if reponse_recue else f"💬 Contexte : pas de réponse reçue\n")
            out += "\n" + "─" * 50 + "\n\n"
            out += "📋 **MESSAGE À ENVOYER SUR LINKEDIN :**\n\n"
            out += f"{relance}\n\n"
            out += "─" * 50 + "\n\n"
            out += "💾 Relance sauvegardée dans l'historique."
            return out

        except Exception as e:
            return f"❌ Erreur relancer_contact_linkedin : {str(e)}"

    # ══════════════════════════════════════════════════════════════════════════
    # OUTIL : contacts_a_relancer
    # ══════════════════════════════════════════════════════════════════════════
    if name == "contacts_a_relancer":
        jours_min = int(args.get("jours_min", 7))
        today = datetime.date.today()

        try:
            con = get_db()
            # Créer table si elle n'existe pas encore
            con.execute("""CREATE TABLE IF NOT EXISTS messages_contact (
                id INTEGER PRIMARY KEY AUTOINCREMENT, contact_id INTEGER,
                type TEXT, contenu TEXT, contexte TEXT,
                date_envoi TEXT, reponse TEXT, date_reponse TEXT,
                candidature_id INTEGER,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")

            contacts = con.execute("SELECT * FROM contacts ORDER BY created_at DESC").fetchall()
            if not contacts:
                con.close()
                return "Aucun contact LinkedIn enregistré. Commence par partager un screenshot de profil !"

            a_relancer = []
            for c in contacts:
                cid = c["id"]
                nom_full = f"{c['prenom']} {c['nom']}".strip()

                # Dernier message envoyé
                dernier = con.execute(
                    "SELECT type, contenu, date_envoi, reponse FROM messages_contact WHERE contact_id=? ORDER BY created_at DESC LIMIT 1",
                    (cid,)
                ).fetchone()

                if not dernier:
                    continue  # pas encore de message → pas de relance à faire

                # Si le dernier message EST une relance, skip (on ne relance pas une relance)
                if dernier["type"] in ("relance", "relance_1", "relance_2", "relance_sans_reponse", "suivi_reponse"):
                    # Vérifier si cette relance elle-même date de +10j
                    try:
                        date_rel = datetime.datetime.strptime(dernier["date_envoi"], "%Y-%m-%d").date()
                        jours_rel = (today - date_rel).days
                        if jours_rel < 10:
                            continue
                    except Exception:
                        continue

                # Calculer jours depuis le dernier envoi
                try:
                    date_msg = datetime.datetime.strptime(dernier["date_envoi"], "%Y-%m-%d").date()
                    jours = (today - date_msg).days
                except Exception:
                    jours = 0

                # Réponse positive reçue sans suivi ?
                reponse_positive = None
                if dernier["reponse"]:
                    # Y a-t-il déjà eu un suivi_reponse après ?
                    suivi = con.execute(
                        "SELECT id FROM messages_contact WHERE contact_id=? AND type='suivi_reponse' AND date_envoi > ?",
                        (cid, dernier["date_envoi"] or "")
                    ).fetchone()
                    if not suivi:
                        reponse_positive = dernier["reponse"]
                        jours_depuis_reponse = jours
                        if jours_depuis_reponse >= 7:
                            a_relancer.append({
                                "id": cid, "nom": nom_full,
                                "entreprise": c["entreprise"], "poste": c["poste"],
                                "jours": jours_depuis_reponse,
                                "raison": f"✅ Réponse positive reçue il y a {jours_depuis_reponse}j : \"{reponse_positive[:80]}\"",
                                "priorite": 1
                            })
                        continue

                # Pas de réponse depuis jours_min jours
                if jours >= jours_min:
                    a_relancer.append({
                        "id": cid, "nom": nom_full,
                        "entreprise": c["entreprise"], "poste": c["poste"],
                        "jours": jours,
                        "raison": f"⏳ Aucune réponse depuis {jours} jours",
                        "priorite": 2 if jours > 14 else 3
                    })

            con.close()

            if not a_relancer:
                return (f"✅ Aucun contact à relancer pour l'instant.\n"
                        f"(Critère : pas de réponse depuis +{jours_min} jours)\n\n"
                        f"Consulte tous tes contacts avec 'voir mes contacts LinkedIn'.")

            # Trier par priorité puis jours décroissant
            a_relancer.sort(key=lambda x: (x["priorite"], -x["jours"]))

            out  = f"📬 **{len(a_relancer)} contact(s) à relancer :**\n\n"
            for c in a_relancer:
                out += f"**#{c['id']} — {c['nom']}** · {c['poste']} chez {c['entreprise']}\n"
                out += f"  {c['raison']}\n"
                out += f"  → Dis 'relance {c['nom'].split()[0]}' ou 'relance contact #{c['id']}'\n\n"

            out += "─" * 40 + "\n"
            out += "💡 Pour relancer : dis 'relance [prénom]' et je génère le message à copier sur LinkedIn."
            return out

        except Exception as e:
            return f"❌ Erreur contacts_a_relancer : {e}"

    return f"Outil '{name}' non reconnu."

# ─── Main loop ────────────────────────────────────────────────────────────────
def _init_db():
    """Migrations DB exécutées UNE SEULE FOIS au démarrage du serveur MCP."""
    con = get_db()
    migrations = [
        "ALTER TABLE candidatures ADD COLUMN cv_base_utilise TEXT",
        "ALTER TABLE candidatures ADD COLUMN cv_personnalise_nom TEXT",
        "ALTER TABLE candidatures ADD COLUMN lm_nom TEXT",
        "ALTER TABLE candidatures ADD COLUMN secteur TEXT",
        """CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            candidature_id INTEGER,
            type TEXT,
            contenu TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""",
        """CREATE TABLE IF NOT EXISTS projets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            titre TEXT,
            description TEXT,
            role TEXT,
            technologies TEXT DEFAULT '[]',
            competences TEXT DEFAULT '[]',
            secteurs TEXT DEFAULT '[]',
            impact TEXT,
            contexte TEXT DEFAULT 'academique',
            lien TEXT,
            date TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""",
        """CREATE TABLE IF NOT EXISTS propositions_competences (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            projet_titre TEXT,
            competences TEXT DEFAULT '[]',
            statut TEXT DEFAULT 'en_attente',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""",
    ]
    for m in migrations:
        try: con.execute(m); con.commit()
        except: pass

    # Nettoyage : supprimer les tables dupliquées ou obsolètes
    cleanups = [
        "DROP TABLE IF EXISTS competences_proposees",  # doublon de propositions_competences
    ]
    for c in cleanups:
        try: con.execute(c); con.commit()
        except: pass

    con.close()

def main():
    _init_db()   # migrations une seule fois au démarrage
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        req_id = None
        try:
            req = json.loads(line)
            req_id = req.get("id")          # récupérer l'id AVANT handle()
            resp = handle(req)
            if resp is not None:
                print(json.dumps(resp, ensure_ascii=False), flush=True)
        except Exception as e:
            # id ne doit JAMAIS être null (cause invalid_union dans Claude Desktop)
            err_resp = {
                "jsonrpc": "2.0",
                "id": req_id if req_id is not None else 0,
                "error": {"code": -32603, "message": str(e)}
            }
            print(json.dumps(err_resp, ensure_ascii=False), flush=True)

if __name__ == "__main__":
    main()
