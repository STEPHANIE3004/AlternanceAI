"""
AlternanceAI — Stéphanie Mangoua Djousseu
Zéro clé API obligatoire.
Mode 1 : prompt généré → tu colles dans Claude Desktop ou Gemini
Mode 2 : serveur MCP branché sur Claude Desktop (optionnel)
> python app.py → http://localhost:5000
"""

from flask import Flask, render_template, request, jsonify, send_file
import sqlite3, json, os, smtplib, datetime, re
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

# ─── Chemins dynamiques (aucun chemin en dur) ─────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR  = os.path.join(BASE_DIR, "data")
DB        = os.path.join(DATA_DIR, "alternance.db")
ENV_FILE  = os.path.join(BASE_DIR, ".env")

app = Flask(__name__)
app.config['JSON_AS_ASCII'] = False          # Flask <2.3 (compatibilité)
app.json.ensure_ascii = False                 # Flask 3.x — vrais UTF-8 dans les JSON
app.config['JSONIFY_MIMETYPE'] = 'application/json; charset=utf-8'
import sys; sys.stdout.reconfigure(encoding='utf-8') if hasattr(sys.stdout, 'reconfigure') else None
from projets_module import projets_bp, init_projets_db
from profil_module import profil_bp, init_profil_db
from cv_module import cv_module_bp, init_cv_db
app.register_blueprint(cv_module_bp)
app.register_blueprint(profil_bp)
app.register_blueprint(projets_bp)
from error_handler import init_error_handlers, gemini_safe, db_safe, scraper_safe
init_error_handlers(app)

# ─── Tentative de chargement des APIs (optionnel) ────────────────────────────
def _load_env():
    """Charge le .env dans os.environ (fonctionne avec ou sans python-dotenv)"""
    if os.path.exists(ENV_FILE):
        with open(ENV_FILE, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if "=" in line and not line.startswith("#"):
                    k, v = line.split("=", 1)
                    os.environ[k.strip()] = v.strip().strip('"')

try:
    from dotenv import load_dotenv
    load_dotenv(ENV_FILE)
except ImportError:
    _load_env()

# Note: _load_env() déjà appelé ci-dessus via load_dotenv ou fallback

CLAUDE_KEY = os.environ.get("CLAUDE_API_KEY", "")
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")
FT_CLIENT_ID     = os.environ.get("FT_CLIENT_ID", "")
FT_CLIENT_SECRET = os.environ.get("FT_CLIENT_SECRET", "")

def try_claude(prompt, system=None, max_tokens=2500):
    if not CLAUDE_KEY:
        return None
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=CLAUDE_KEY)
        kwargs = {"model": "claude-sonnet-4-6", "max_tokens": max_tokens,
                  "messages": [{"role": "user", "content": prompt}]}
        if system:
            kwargs["system"] = system
        resp = client.messages.create(**kwargs)
        return resp.content[0].text
    except Exception:
        return None

def try_gemini(prompt, max_tokens=2500):
    # Lecture dynamique pour prendre en compte les mises à jour via /api/save-config
    key = os.environ.get("GEMINI_API_KEY", "") or GEMINI_KEY
    if not key:
        return None
    try:
        from google import genai as google_genai
        client = google_genai.Client(api_key=key)
        resp = client.models.generate_content(
            model="gemini-2.0-flash",
            contents=prompt,
            config={"max_output_tokens": max_tokens}
        )
        return resp.text
    except Exception:
        return None

def _extract_json(text: str) -> dict | None:
    """
    Extrait le premier objet JSON valide d'un texte IA.
    Utilise json.JSONDecoder pour éviter le regex greedy qui capture trop.
    """
    decoder = json.JSONDecoder()
    text = text.strip()
    for i in range(len(text)):
        if text[i] == '{':
            try:
                obj, _ = decoder.raw_decode(text, i)
                return obj
            except json.JSONDecodeError:
                continue
    return None

def ai_or_prompt(prompt, prefer="claude"):
    """
    Tente l'appel IA si clé dispo.
    Priorité : clé disponible dans .env (Gemini pour Stéphanie).
    Si aucune clé → retourne le prompt pour copie manuelle.
    """
    # Lecture dynamique des clés (prend en compte les mises à jour via /api/save-config)
    claude_key = os.environ.get("CLAUDE_API_KEY", "") or CLAUDE_KEY
    gemini_key = os.environ.get("GEMINI_API_KEY", "") or GEMINI_KEY

    # Auto-adaptation : si Claude demandé mais absent, utiliser Gemini directement
    if prefer == "claude" and not claude_key and gemini_key:
        prefer = "gemini"
    # Inverse : si Gemini demandé mais absent, utiliser Claude directement
    if prefer == "gemini" and not gemini_key and claude_key:
        prefer = "claude"

    result = None
    provider = None

    if prefer == "claude":
        result = try_claude(prompt)
        if result:
            provider = "claude"
        else:
            result = try_gemini(prompt)
            if result:
                provider = "gemini"
    else:
        result = try_gemini(prompt)
        if result:
            provider = "gemini"
        else:
            result = try_claude(prompt)
            if result:
                provider = "claude"

    if result:
        return {"mode": "auto", "provider": provider, "text": result, "prompt": None}
    else:
        return {"mode": "manual", "provider": None, "text": None, "prompt": prompt}

# ─── Profil dynamique depuis la DB ───────────────────────────────────────────
_PROFIL_FALLBACK = """Profil non configuré.
Rendez-vous dans l'onglet Profil pour renseigner vos informations personnelles."""


def _get_profil_text() -> str:
    """Construit le texte PROFIL depuis la table profil (fallback sur constante)."""
    try:
        con = sqlite3.connect(DB)
        con.row_factory = sqlite3.Row
        row = con.execute("SELECT * FROM profil LIMIT 1").fetchone()
        con.close()
        if not row:
            return _PROFIL_FALLBACK

        lines = [f"Nom : {row['nom']}"]
        lines.append(f"Titre : {row['titre_poste']}")
        lines.append(f"Localisation : {row['localisation']}")
        lines.append(f"Contact : {row['email']} · {row['telephone']}")

        # Formations
        try:
            formations = json.loads(row["formation"] or "[]")
            if formations:
                lines.append(f"Formation : {formations[0].get('diplome', '')} — {formations[0].get('ecole', '')}")
        except (json.JSONDecodeError, IndexError):
            pass

        # Compétences
        try:
            blocs = json.loads(row["competences_blocs"] or "[]")
            if blocs:
                lines.append("\nCOMPÉTENCES :")
                for b in blocs:
                    lines.append(f"  {b.get('titre', '')} : {', '.join(b.get('items', []))}")
        except json.JSONDecodeError:
            pass

        # Secteurs cibles
        try:
            secteurs = json.loads(row["secteurs_cibles"] or "[]")
            if secteurs:
                lines.append(f"\nSecteurs : {', '.join(secteurs)}")
        except json.JSONDecodeError:
            pass

        return "\n".join(lines)
    except Exception:
        return _PROFIL_FALLBACK


# ─── DB ──────────────────────────────────────────────────────────────────────
def get_db():
    con = sqlite3.connect(DB, timeout=10)   # timeout pour éviter "database is locked" sous charge
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")   # WAL : lectures/écritures simultanées MCP + Flask
    return con

def init_db():
    os.makedirs(DATA_DIR, exist_ok=True)
    con = sqlite3.connect(DB)
    con.executescript("""
    CREATE TABLE IF NOT EXISTS candidatures (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        entreprise TEXT, secteur TEXT, poste TEXT, ville TEXT,
        source TEXT, lien TEXT, date_postule TEXT, statut TEXT DEFAULT 'Envoyée',
        contact_nom TEXT, contact_email TEXT,
        date_relance1 TEXT, reponse_r1 TEXT,
        date_relance2 TEXT, reponse_r2 TEXT,
        date_entretien TEXT, resultat TEXT, notes TEXT,
        cv_base_utilise TEXT,
        cv_personnalise_nom TEXT,
        lm_nom TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS contacts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nom TEXT, prenom TEXT, poste TEXT, entreprise TEXT,
        email TEXT, linkedin TEXT, source TEXT, date_contact TEXT, notes TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS documents (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        candidature_id INTEGER, type TEXT, contenu TEXT, version INTEGER DEFAULT 1,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS journal (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        date TEXT, type TEXT, titre TEXT, contenu TEXT, sentiment TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS objectifs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        semaine TEXT UNIQUE, objectif_candidatures INTEGER DEFAULT 5,
        candidatures_envoyees INTEGER DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS documents_versions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        candidature_id INTEGER, type TEXT,
        contenu TEXT, version INTEGER DEFAULT 1,
        note TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS checklist_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        candidature_id INTEGER NOT NULL,
        item TEXT NOT NULL,
        checked INTEGER DEFAULT 0,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS messages_contact (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        contact_id INTEGER NOT NULL,
        type TEXT DEFAULT 'premier_message',
        contenu TEXT,
        contexte TEXT,
        date_envoi TEXT,
        reponse TEXT,
        date_reponse TEXT,
        candidature_id INTEGER,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (contact_id) REFERENCES contacts(id),
        FOREIGN KEY (candidature_id) REFERENCES candidatures(id)
    );
    CREATE TABLE IF NOT EXISTS candidature_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        candidature_id INTEGER NOT NULL,
        action TEXT NOT NULL,
        ancien_statut TEXT,
        nouveau_statut TEXT,
        detail TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (candidature_id) REFERENCES candidatures(id)
    );
    CREATE INDEX IF NOT EXISTS idx_candidatures_statut ON candidatures(statut);
    CREATE INDEX IF NOT EXISTS idx_candidatures_date ON candidatures(date_postule);
    CREATE INDEX IF NOT EXISTS idx_candidatures_entreprise ON candidatures(entreprise);
    CREATE INDEX IF NOT EXISTS idx_contacts_entreprise ON contacts(entreprise);
    CREATE INDEX IF NOT EXISTS idx_messages_contact_id ON messages_contact(contact_id);
    CREATE INDEX IF NOT EXISTS idx_documents_candidature ON documents(candidature_id);
    CREATE INDEX IF NOT EXISTS idx_history_candidature ON candidature_history(candidature_id);
    """)
    con.commit()
    con.close()

# ─── PAGES ───────────────────────────────────────────────────────────────────
@app.route("/")
def index():
    con = get_db()
    stats = {
        "total": con.execute("SELECT COUNT(*) FROM candidatures").fetchone()[0],
        "entretiens": con.execute("SELECT COUNT(*) FROM candidatures WHERE statut='Entretien planifié'").fetchone()[0],
        "relances_dues": con.execute("""SELECT COUNT(*) FROM candidatures
            WHERE statut IN ('Envoyée','En attente')
            AND date(date_postule,'+14 days') <= date('now')
            AND (date_relance1 IS NULL OR date_relance1='')""").fetchone()[0],
        "acceptees": con.execute("SELECT COUNT(*) FROM candidatures WHERE statut='Acceptée'").fetchone()[0],
        "contacts": con.execute("SELECT COUNT(*) FROM contacts").fetchone()[0],
    }
    candidatures = con.execute("SELECT * FROM candidatures ORDER BY created_at DESC LIMIT 10").fetchall()
    objectif = con.execute("SELECT * FROM objectifs ORDER BY id DESC LIMIT 1").fetchone()
    con.close()
    return render_template("index.html", stats=stats, candidatures=candidatures, objectif=objectif,
                           claude_ok=bool(CLAUDE_KEY), gemini_ok=bool(GEMINI_KEY))

@app.route("/candidatures")
def candidatures():
    con = get_db()
    rows = con.execute("SELECT * FROM candidatures ORDER BY created_at DESC").fetchall()
    con.close()
    return render_template("candidatures.html", candidatures=rows)

@app.route("/offres")
def offres():
    return render_template("offres.html")

@app.route("/generateur")
def generateur():
    return render_template("generateur.html",
                           claude_ok=bool(CLAUDE_KEY), gemini_ok=bool(GEMINI_KEY))

@app.route("/simulateur")
def simulateur():
    return render_template("simulateur.html",
                           claude_ok=bool(CLAUDE_KEY), gemini_ok=bool(GEMINI_KEY))

@app.route("/relances")
def relances():
    con = get_db()
    dues = con.execute("""SELECT * FROM candidatures
        WHERE statut IN ('Envoyée','En attente','Relance 1')
        AND date(date_postule,'+14 days') <= date('now')
        ORDER BY date_postule ASC""").fetchall()
    con.close()
    return render_template("relances.html", relances=dues)

@app.route("/contacts")
def contacts():
    con = get_db()
    rows = con.execute("SELECT * FROM contacts ORDER BY created_at DESC").fetchall()
    con.close()
    return render_template("contacts.html", contacts=rows)

@app.route("/journal")
def journal():
    con = get_db()
    rows = con.execute("SELECT * FROM journal ORDER BY date DESC").fetchall()
    con.close()
    return render_template("journal.html", entrees=rows)

@app.route("/portfolio")
def portfolio():
    path = os.path.join(DATA_DIR, "portfolio.html")
    if os.path.exists(path):
        return send_file(path)
    return render_template("portfolio_vide.html"), 200

@app.route("/config")
def config():
    ft_ok = bool(os.environ.get("FT_CLIENT_ID",""))
    return render_template("config.html",
                           claude_ok=bool(CLAUDE_KEY), gemini_ok=bool(GEMINI_KEY),
                           ft_ok=ft_ok)

# ─── API STATUS ───────────────────────────────────────────────────────────────
@app.route("/api/status")
def api_status():
    return jsonify({"claude": bool(CLAUDE_KEY), "gemini": bool(GEMINI_KEY)})

# ─── CANDIDATURES ────────────────────────────────────────────────────────────
@app.route("/api/candidature", methods=["POST"])
def add_candidature():
    d = request.json
    con = get_db()
    con.execute("""INSERT INTO candidatures
        (entreprise,secteur,poste,ville,source,lien,date_postule,statut,contact_nom,contact_email,notes)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (d.get("entreprise"), d.get("secteur"), d.get("poste"), d.get("ville"),
         d.get("source"), d.get("lien"),
         d.get("date_postule", datetime.date.today().isoformat()),
         d.get("statut","Envoyée"), d.get("contact_nom"), d.get("contact_email"), d.get("notes")))
    con.commit()
    cid = con.execute("SELECT last_insert_rowid()").fetchone()[0]
    con.close()
    return jsonify({"success": True, "id": cid})

@app.route("/api/candidature/<int:cid>", methods=["PUT"])
def update_candidature(cid):
    d = request.json
    allowed = ["statut","contact_nom","contact_email","date_relance1","reponse_r1",
               "date_relance2","reponse_r2","date_entretien","resultat","notes"]
    fields, vals = [], []
    for k in allowed:
        if k in d:
            fields.append(f"{k}=?")
            vals.append(d[k])
    if not fields:
        return jsonify({"success": False})
    con = get_db()
    # Récupérer l'ancien statut pour l'historique
    old_row = con.execute("SELECT statut FROM candidatures WHERE id=?", (cid,)).fetchone()
    ancien_statut = old_row["statut"] if old_row else None
    vals.append(cid)
    con.execute(f"UPDATE candidatures SET {','.join(fields)} WHERE id=?", vals)
    # Enregistrer dans l'historique si le statut a changé
    if "statut" in d and d["statut"] != ancien_statut:
        con.execute("""INSERT INTO candidature_history
            (candidature_id, action, ancien_statut, nouveau_statut, created_at)
            VALUES (?, 'changement_statut', ?, ?, datetime('now'))""",
            (cid, ancien_statut, d["statut"]))
    con.commit()
    con.close()
    return jsonify({"success": True})

@app.route("/api/candidature/<int:cid>/historique", methods=["GET"])
def get_candidature_history(cid):
    con = get_db()
    rows = con.execute("""SELECT * FROM candidature_history
        WHERE candidature_id=? ORDER BY created_at DESC LIMIT 50""", (cid,)).fetchall()
    con.close()
    return jsonify({"historique": [dict(r) for r in rows]})

@app.route("/api/candidature/<int:cid>/preparer-entretien", methods=["POST"])
def preparer_entretien_web(cid):
    """Génère une fiche de préparation d'entretien via Gemini."""
    con = get_db()
    row = con.execute("SELECT * FROM candidatures WHERE id=?", (cid,)).fetchone()
    con.close()
    if not row:
        return jsonify({"error": "Candidature introuvable"}), 404
    entreprise = row["entreprise"]
    poste = row["poste"]
    secteur = row["secteur"] or ""
    notes = row["notes"] or ""
    prompt = f"""Tu es un coach d'entretien expert. Prépare une fiche complète pour un entretien d'alternance.

Candidature :
- Entreprise : {entreprise}
- Poste : {poste}
- Secteur : {secteur}
- Notes : {notes}

Profil candidat : Étudiante ESIEA en ingénierie systèmes embarqués, 3ème année, Montrouge 92.

Génère une fiche de préparation structurée avec :
1. **Questions probables** (5-7 questions techniques et comportementales avec suggestions de réponses)
2. **Infos clés sur {entreprise}** à connaître (domaines, culture, actualités)
3. **Questions à poser au recruteur** (3-5 questions intelligentes)
4. **Points forts à mettre en avant** pour ce poste spécifique
5. **Pièges à éviter** pour cet entretien
6. **Check-list J-1** (documents à préparer, tenue, logistique)

Sois précis, pratique et adapté au profil ingénieur systèmes embarqués."""
    result = ai_or_prompt(prompt, "gemini")
    return jsonify(result)

@app.route("/api/candidature/<int:cid>", methods=["DELETE"])
def delete_candidature(cid):
    con = get_db()
    con.execute("DELETE FROM candidatures WHERE id=?", (cid,))
    con.commit()
    con.close()
    return jsonify({"success": True})

# ─── GÉNÉRATEUR — mode auto ou prompt manuel ──────────────────────────────────

def build_prompt_cv(d):
    return f"""Tu es expert RH et ATS. Génère un CV optimisé ATS ultra-personnalisé.

PROFIL :
{_get_profil_text()}

OFFRE CIBLÉE :
Entreprise : {d.get('entreprise','—')}
Poste : {d.get('poste','—')}
Description : {d.get('description_offre','')}

Génère :
1. TITRE accrocheur adapté au poste
2. RÉSUMÉ PROFIL (3-4 lignes, mots-clés de l'offre intégrés)
3. COMPÉTENCES TECHNIQUES (triées par pertinence)
4. EXPÉRIENCES reformulées avec verbes d'action
5. 3 PROJETS les plus pertinents avec résultats chiffrés
6. FORMATION
7. SCORE ATS /100 + 5 mots-clés manquants
8. PROJET INNOVANT à proposer à {d.get('entreprise','l entreprise')} (3-4 lignes)"""

def build_prompt_lm(d):
    return f"""Génère une lettre de motivation percutante et personnalisée (max 350 mots).

PROFIL :
{_get_profil_text()}

OFFRE :
Entreprise : {d.get('entreprise','—')} | Secteur : {d.get('secteur','—')} | Poste : {d.get('poste','—')}
Description : {d.get('description_offre','')}
Ton : {d.get('ton','formel')}

RÈGLES :
- Accroche originale (jamais "Je me permets de vous contacter")
- §1 : Pourquoi CETTE entreprise spécifiquement
- §2 : 2 projets concrets en lien direct avec le poste
- §3 : Proposition de valeur + mini-projet à apporter
- Conclusion call-to-action · Mots-clés de l'offre intégrés naturellement"""

def build_prompt_analyse(d):
    return f"""Analyse cette offre pour Stéphanie. Réponds en JSON.

PROFIL :
{_get_profil_text()[:600]}

OFFRE : {d.get('entreprise','—')} — {d.get('poste','—')}
{d.get('description','')}

JSON :
{{
  "score": 85,
  "points_forts": ["..."],
  "lacunes": ["..."],
  "mots_cles": ["..."],
  "decodage": "Ils cherchent...",
  "conseil": "Mets en avant...",
  "questions_pieges": ["..."]
}}"""

def build_prompt_veille(entreprise):
    return f"""Fiche de veille stratégique sur {entreprise} pour une candidate en alternance systèmes embarqués.

1. PRÉSENTATION (secteur, taille, CA, implantations France)
2. ACTUALITÉS 2024-2026 (projets, contrats, innovations)
3. CULTURE & VALEURS recrutement
4. STACK TECHNIQUE (langages, OS, outils embarqués)
5. CONCURRENTS PRINCIPAUX
6. 3 ICEBREAKERS pour l'entretien
7. 5 QUESTIONS À POSER au recruteur
8. PIÈGES À ÉVITER
9. ARGUMENT CLÉ de Stéphanie pour cette entreprise"""

def build_prompt_linkedin(section, secteur):
    return f"""Optimise le profil LinkedIn de Stéphanie pour le secteur {secteur}.

PROFIL :
{_get_profil_text()[:500]}
Section : {section}

Fournis :
1. TITRE LinkedIn (120 chars, impactant, mots-clés SEO)
2. RÉSUMÉ/À PROPOS (storytelling, 2600 chars max)
3. TOP 10 COMPÉTENCES à ajouter
4. SCORE SSI estimé + 5 conseils
5. MESSAGE de connexion RH (300 chars, copyable)"""

def build_prompt_projet(entreprise, secteur, poste):
    return f"""Génère 2-3 propositions de projets innovants que Stéphanie peut proposer à {entreprise}.

PROFIL :
{_get_profil_text()[:500]}
Poste : {poste} | Secteur : {secteur}

Chaque projet : réaliste 24 mois, lié aux compétences (STM32/Python/CNN/RTOS), valeur concrète, présentable en 2 min.

Format :
PROJET N : [Titre]
Problème résolu : ...
Solution : ...
Technos : ...
Résultat attendu : ...
Pourquoi Stéphanie : ..."""

def build_prompt_memo(d):
    return f"""Fiche mémo A4 à lire 30 min avant l'entretien.

Entretien : {d.get('poste','—')} chez {d.get('entreprise','—')}
Date : {d.get('date_entretien','')} | Contact : {d.get('contact_nom','')}
Notes : {d.get('notes','')}
PROFIL : {_get_profil_text()[:400]}

Structure :
▸ RAPPEL ENTREPRISE (3 lignes)
▸ CE QU'ILS CHERCHENT (3 points)
▸ TES 3 ARGUMENTS BÉTON
▸ 2 PROJETS À CITER avec résultats
▸ PITCH 60 SECONDES (texte prêt)
▸ 5 QUESTIONS À POSER
▸ MOTS-CLÉS à glisser
▸ À NE PAS DIRE
▸ RAPPELS LOGISTIQUE"""

def build_prompt_relance(d):
    num = d.get('numero', 1)
    return f"""Génère un email de relance {num} professionnel.

Candidature : {d.get('poste','—')} chez {d.get('entreprise','—')}
Envoyé le : {d.get('date_postule','—')} | Contact : {d.get('contact_nom','Madame, Monsieur')}

{"Relance 1 : enthousiaste, rappel, valeur ajoutée." if num==1 else "Relance 2 : bref, compréhensif, laisse la porte ouverte."}

Format : OBJET: ...\n\nCorps du mail..."""

def build_prompt_question(d):
    return f"""Tu es recruteur chez {d.get('entreprise','une entreprise')} pour le poste {d.get('poste','ingénieur embarqué')}.
Tu interviewes Stéphanie (ESIEA, systèmes embarqués).
Type : {d.get('type','technique')} | Difficulté : {d.get('difficulte','moyen')}
Questions déjà posées : {d.get('historique',[])}
Pose UNE seule question naturelle. Juste la question."""

def build_prompt_feedback(d):
    return f"""Évalue cette réponse d'entretien. JSON uniquement.

Contexte : {d.get('poste','—')} chez {d.get('entreprise','—')}
Question : {d.get('question','')}
Réponse : {d.get('reponse','')}

JSON :
{{
  "note": 7,
  "verdict": "...",
  "points_positifs": ["..."],
  "axes_amelioration": ["..."],
  "reponse_ideale": "...",
  "mots_a_utiliser": ["..."]
}}"""

def build_prompt_message_contact(d):
    return f"""Message LinkedIn de prise de contact (150 mots max).
Contact : {d.get('prenom','')} {d.get('nom','')}, {d.get('poste','')} chez {d.get('entreprise','')}
Objectif : alternance SEA septembre 2026 — ESIEA Stéphanie
Message personnel, pas générique."""

# ─── ROUTES IA ───────────────────────────────────────────────────────────────

@app.route("/api/generer-lm", methods=["POST"])
def generer_lm():
    d = request.json
    prompt = build_prompt_lm(d)
    result = ai_or_prompt(prompt, "claude")
    if result["mode"] == "auto" and d.get("candidature_id"):
        con = get_db()
        con.execute("INSERT INTO documents (candidature_id,type,contenu) VALUES (?,?,?)",
                    (d["candidature_id"], "lm", result["text"]))
        con.commit(); con.close()
    return jsonify(result)

@app.route("/api/analyser-offre", methods=["POST"])
def analyser_offre():
    d = request.json
    prompt = build_prompt_analyse(d)
    result = ai_or_prompt(prompt, "gemini")
    if result["mode"] == "auto":
        try:
            data = _extract_json(result["text"])
            if data:
                data["provider"] = result["provider"]
                data["mode"] = "auto"
                return jsonify(data)
        except Exception: pass
    return jsonify(result)

@app.route("/api/veille-entreprise", methods=["POST"])
def veille_entreprise():
    d = request.json
    prompt = build_prompt_veille(d.get("entreprise",""))
    return jsonify(ai_or_prompt(prompt, "gemini"))

@app.route("/api/optimiser-linkedin", methods=["POST"])
def optimiser_linkedin():
    d = request.json
    prompt = build_prompt_linkedin(d.get("section","tout"), d.get("secteur","Défense"))
    return jsonify(ai_or_prompt(prompt, "gemini"))

@app.route("/api/proposition-projet", methods=["POST"])
def proposition_projet():
    d = request.json
    prompt = build_prompt_projet(d.get("entreprise",""), d.get("secteur",""), d.get("poste",""))
    return jsonify(ai_or_prompt(prompt, "gemini"))

@app.route("/api/fiche-memo", methods=["POST"])
def fiche_memo():
    d = request.json
    prompt = build_prompt_memo(d)
    return jsonify(ai_or_prompt(prompt, "claude"))

@app.route("/api/generer-relance", methods=["POST"])
def generer_relance():
    d = request.json
    prompt = build_prompt_relance(d)
    return jsonify(ai_or_prompt(prompt, "claude"))

@app.route("/api/question-entretien", methods=["POST"])
def question_entretien():
    d = request.json
    prompt = build_prompt_question(d)
    return jsonify(ai_or_prompt(prompt, "claude"))

@app.route("/api/evaluer-reponse", methods=["POST"])
def evaluer_reponse():
    d = request.json
    prompt = build_prompt_feedback(d)
    result = ai_or_prompt(prompt, "claude")
    if result["mode"] == "auto":
        try:
            data = _extract_json(result["text"])
            if data:
                data["provider"] = result["provider"]
                data["mode"] = "auto"
                return jsonify(data)
        except Exception: pass
    return jsonify(result)

@app.route("/api/generer-message-contact", methods=["POST"])
def generer_message_contact():
    d = request.json
    prompt = build_prompt_message_contact(d)
    return jsonify(ai_or_prompt(prompt, "claude"))

@app.route("/api/sauvegarder-resultat-ia", methods=["POST"])
def sauvegarder_resultat_ia():
    """Sauvegarde le résultat collé manuellement depuis Claude Desktop"""
    d = request.json
    cid = d.get("candidature_id")
    if cid:
        con = get_db()
        con.execute("INSERT INTO documents (candidature_id,type,contenu) VALUES (?,?,?)",
                    (cid, d.get("type","ia"), d.get("contenu","")))
        con.commit(); con.close()
    return jsonify({"success": True})

# ─── JOURNAL ─────────────────────────────────────────────────────────────────
@app.route("/api/journal", methods=["GET"])
def get_journal():
    con = get_db()
    rows = con.execute("SELECT * FROM journal ORDER BY date DESC").fetchall()
    con.close()
    return jsonify([dict(r) for r in rows])

@app.route("/api/journal", methods=["POST"])
def add_journal():
    d = request.json
    prompt = f'Analyse ce texte et retourne JSON uniquement : {{"sentiment":"positif|neutre|négatif","conseils":["..."]}}. Texte : {d.get("contenu","")}'
    result = ai_or_prompt(prompt, "gemini")
    sentiment = "neutre"
    if result["mode"] == "auto":
        try:
            data = _extract_json(result["text"])
            if data:
                sentiment = data.get("sentiment", "neutre")
        except Exception: pass
    con = get_db()
    con.execute("INSERT INTO journal (date,type,titre,contenu,sentiment) VALUES (?,?,?,?,?)",
                (d.get("date", datetime.date.today().isoformat()),
                 d.get("type","note"), d.get("titre"), d.get("contenu"), sentiment))
    con.commit(); con.close()
    return jsonify({"success": True, "sentiment": sentiment})

@app.route("/api/journal/<int:entry_id>", methods=["DELETE"])
def delete_journal(entry_id):
    con = get_db()
    con.execute("DELETE FROM journal WHERE id=?", (entry_id,))
    con.commit(); con.close()
    return jsonify({"success": True})

# ─── CONTACTS ────────────────────────────────────────────────────────────────
@app.route("/api/contact", methods=["POST"])
def add_contact():
    d = request.json
    con = get_db()
    con.execute("""INSERT INTO contacts (nom,prenom,poste,entreprise,email,linkedin,source,date_contact,notes)
        VALUES (?,?,?,?,?,?,?,?,?)""",
        (d.get("nom"),d.get("prenom"),d.get("poste"),d.get("entreprise"),
         d.get("email"),d.get("linkedin"),d.get("source"),d.get("date_contact"),d.get("notes")))
    con.commit(); con.close()
    return jsonify({"success": True})

@app.route("/api/contact/<int:contact_id>/messages")
def get_contact_messages(contact_id):
    """Récupère l'historique des messages LinkedIn d'un contact."""
    con = get_db()
    msgs = con.execute(
        "SELECT * FROM messages_contact WHERE contact_id=? ORDER BY created_at DESC",
        (contact_id,)
    ).fetchall()
    con.close()
    return jsonify([dict(m) for m in msgs])

# ─── OBJECTIF ────────────────────────────────────────────────────────────────
@app.route("/api/objectif", methods=["POST"])
def set_objectif():
    semaine = datetime.date.today().strftime("%Y-W%V")
    con = get_db()
    con.execute("""INSERT INTO objectifs (semaine,objectif_candidatures) VALUES (?,?)
        ON CONFLICT(semaine) DO UPDATE SET objectif_candidatures=excluded.objectif_candidatures""",
                (semaine, request.json.get("objectif", 5)))
    con.commit(); con.close()
    return jsonify({"success": True})

# ─── SCRAPING ────────────────────────────────────────────────────────────────
@app.route("/api/rechercher-offres", methods=["POST"])
@scraper_safe
def rechercher_offres():
    from scraper import tout_scraper
    d = request.json
    try:
        offres = tout_scraper(d.get("mots_cles","systèmes embarqués alternance"), d.get("ville","Île-de-France"))
        return jsonify({"offres": offres, "total": len(offres)})
    except Exception as e:
        return jsonify({"offres": [], "error": str(e)})

# ─── EMAIL ───────────────────────────────────────────────────────────────────
@app.route("/api/envoyer-email", methods=["POST"])
def envoyer_email():
    d = request.json
    try:
        msg = MIMEMultipart()
        msg['From'] = d.get("from_email")
        msg['To'] = d.get("to_email")
        msg['Subject'] = d.get("subject")
        msg.attach(MIMEText(d.get("body",""), 'plain', 'utf-8'))
        with smtplib.SMTP_SSL('smtp.gmail.com', 465) as s:
            s.login(d.get("from_email"), d.get("app_password"))
            s.sendmail(d.get("from_email"), d.get("to_email"), msg.as_string())
        cid = d.get("candidature_id")
        if cid:
            num = d.get("numero_relance", 1)
            field = "date_relance1" if num == 1 else "date_relance2"
            statut = "Relance 1" if num == 1 else "Relance 2"
            con = get_db()
            con.execute(f"UPDATE candidatures SET {field}=?,statut=? WHERE id=?",
                        (datetime.date.today().isoformat(), statut, cid))
            con.commit(); con.close()
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

# ─── EXPORT PDF CANDIDATURES ─────────────────────────────────────────────────
@app.route("/api/export-pdf-candidatures")
def export_pdf_candidatures():
    try:
        from fpdf import FPDF
        con = get_db()
        rows = con.execute(
            "SELECT * FROM candidatures ORDER BY created_at DESC"
        ).fetchall()
        con.close()

        pdf = FPDF(orientation="L", unit="mm", format="A4")
        pdf.add_page()
        pdf.set_auto_page_break(auto=True, margin=12)

        # Titre
        def pdf_str(s):
            return (str(s or "")
                .replace("—", "-").replace("–", "-").replace("\u2019", "'")
                .replace("\u201c", '"').replace("\u201d", '"')
                .encode("latin-1", "replace").decode("latin-1"))

        pdf.set_font("Helvetica", "B", 16)
        pdf.set_text_color(80, 70, 180)
        pdf.cell(0, 10, "AlternanceAI - Suivi des candidatures", ln=True, align="C")
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(120, 120, 140)
        pdf.cell(0, 6, f"Exporte le {datetime.date.today().strftime('%d/%m/%Y')} - {len(rows)} candidature(s)", ln=True, align="C")
        pdf.ln(4)

        # En-têtes
        headers   = ["Entreprise", "Poste", "Secteur", "Ville", "Date", "Statut", "Notes"]
        col_widths = [48, 60, 32, 32, 24, 38, 62]
        pdf.set_font("Helvetica", "B", 8)
        pdf.set_fill_color(30, 30, 60)
        pdf.set_text_color(220, 220, 240)
        for h, w in zip(headers, col_widths):
            pdf.cell(w, 7, h, border=0, align="L", fill=True)
        pdf.ln()

        # Lignes
        STATUT_COLORS = {
            "Acceptée":   (0, 100, 60),
            "Refusée":    (120, 30, 30),
            "Entretien planifié": (0, 80, 100),
            "Envoyée":    (60, 60, 120),
            "Relance 1":  (100, 80, 0),
            "Relance 2":  (120, 70, 0),
        }
        pdf.set_font("Helvetica", "", 7.5)
        for i, row in enumerate(rows):
            r = dict(row)
            fill = i % 2 == 0
            if fill:
                pdf.set_fill_color(240, 241, 252)
            else:
                pdf.set_fill_color(255, 255, 255)
            pdf.set_text_color(30, 30, 50)
            def cell(txt, w, f=fill):
                pdf.cell(w, 6, pdf_str(txt)[:40], border=0, align="L", fill=f)
            cell(r.get("entreprise"), 48)
            cell(r.get("poste"), 60)
            cell(r.get("secteur"), 32)
            cell(r.get("ville"), 32)
            cell(r.get("date_postule"), 24)
            statut = str(r.get("statut") or "-")
            sc = STATUT_COLORS.get(statut, (80, 80, 120))
            pdf.set_text_color(*sc)
            pdf.set_font("Helvetica", "B", 7.5)
            pdf.cell(38, 6, pdf_str(statut)[:22], border=0, align="L", fill=fill)
            pdf.set_font("Helvetica", "", 7.5)
            pdf.set_text_color(30, 30, 50)
            cell(r.get("notes"), 62)
            pdf.ln()

        # Résumé statuts
        pdf.ln(4)
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_text_color(80, 70, 180)
        pdf.cell(0, 6, "Resume par statut", ln=True)
        pdf.set_font("Helvetica", "", 8)
        pdf.set_text_color(60, 60, 80)
        statut_counts = {}
        for row in rows:
            s = dict(row).get("statut", "?")
            statut_counts[s] = statut_counts.get(s, 0) + 1
        for s, n in sorted(statut_counts.items(), key=lambda x: -x[1]):
            pdf.cell(0, 5, f"  {pdf_str(s)} : {n}", ln=True)

        import io
        buf = io.BytesIO()
        pdf.output(buf)
        buf.seek(0)
        from flask import Response
        return Response(
            buf.read(),
            mimetype="application/pdf",
            headers={"Content-Disposition": "attachment; filename=candidatures_alternanceai.pdf"}
        )
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# ─── EXPORT EXCEL ────────────────────────────────────────────────────────────
@app.route("/api/export-excel")
def export_excel():
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill
        con = get_db()
        rows = con.execute("SELECT * FROM candidatures ORDER BY created_at DESC").fetchall()
        con.close()
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Candidatures"
        headers = ["ID","Entreprise","Secteur","Poste","Ville","Source","Lien","Date","Statut",
                   "Contact","Email","Relance 1","Réponse R1","Relance 2","Réponse R2","Entretien","Résultat","Notes"]
        for ci, h in enumerate(headers, 1):
            c = ws.cell(1, ci, h)
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="1A237E")
            ws.column_dimensions[openpyxl.utils.get_column_letter(ci)].width = 18
        for ri, row in enumerate(rows, 2):
            for ci, val in enumerate(list(row), 1):
                ws.cell(ri, ci, val)
        path = os.path.join(DATA_DIR, "export.xlsx")
        os.makedirs(DATA_DIR, exist_ok=True)
        wb.save(path)
        return send_file(path, as_attachment=True, download_name="candidatures.xlsx")
    except ImportError:
        return "openpyxl non installé", 500

# ─── PORTFOLIO ───────────────────────────────────────────────────────────────
@app.route("/api/generer-portfolio", methods=["POST"])
def generer_portfolio():
    data = request.json or {}
    secteur = data.get("secteur", "Systèmes Embarqués")
    out_path = os.path.join(DATA_DIR, "portfolio.html")
    os.makedirs(DATA_DIR, exist_ok=True)
    html = _generer_portfolio_depuis_db(secteur)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)
    return jsonify({"success": True})

def _generer_portfolio_depuis_db(secteur="Systèmes Embarqués"):
    """Génère un portfolio HTML premium depuis les données de la DB."""
    import os as _os
    from portfolio_gen import build_portfolio
    db_path    = os.path.join(DATA_DIR, "alternance.db")
    static_dir = _os.path.join(_os.path.dirname(__file__), "static")
    # Priorité : image_pro_opt.jpg (optimisé) > image_pro.png > image_pro.jpg > photo_profil.jpg
    for fname in ["image_pro_opt.jpg", "image_pro.png", "image_pro.jpg", "photo_profil.jpg"]:
        candidate = _os.path.join(static_dir, fname)
        if _os.path.exists(candidate):
            photo_path = candidate
            break
    else:
        photo_path = ""
    return build_portfolio(db_path=db_path, photo_path=photo_path)


# ─── CONFIG — sauvegarde clés optionnelles ────────────────────────────────────
@app.route("/api/save-config", methods=["POST"])
def save_config():
    d = request.json
    lines = []
    if d.get("claude_key"):
        lines.append(f'CLAUDE_API_KEY="{d["claude_key"]}"')
    if d.get("gemini_key"):
        lines.append(f'GEMINI_API_KEY="{d["gemini_key"]}"')
    if d.get("ft_client_id"):
        lines.append(f'FT_CLIENT_ID="{d["ft_client_id"]}"')
    if d.get("ft_client_secret"):
        lines.append(f'FT_CLIENT_SECRET="{d["ft_client_secret"]}"')
    # Conserver les clés existantes non modifiées
    existing = {}
    if os.path.exists(ENV_FILE):
        with open(ENV_FILE, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if "=" in line and not line.startswith("#"):
                    k, v = line.split("=", 1)
                    existing[k.strip()] = v.strip().strip('"')
    # Mettre à jour avec les nouvelles valeurs
    for key_map in [("claude_key","CLAUDE_API_KEY"),("gemini_key","GEMINI_API_KEY"),
                    ("ft_client_id","FT_CLIENT_ID"),("ft_client_secret","FT_CLIENT_SECRET")]:
        if d.get(key_map[0]):
            existing[key_map[1]] = d[key_map[0]]
    with open(ENV_FILE, "w", encoding="utf-8") as f:
        for k, v in existing.items():
            f.write(f'{k}="{v}"\n')
    # Recharger immédiatement dans os.environ ET dans les variables globales
    _load_env()
    global CLAUDE_KEY, GEMINI_KEY, FT_CLIENT_ID, FT_CLIENT_SECRET
    CLAUDE_KEY       = os.environ.get("CLAUDE_API_KEY", "")
    GEMINI_KEY       = os.environ.get("GEMINI_API_KEY", "")
    FT_CLIENT_ID     = os.environ.get("FT_CLIENT_ID", "")
    FT_CLIENT_SECRET = os.environ.get("FT_CLIENT_SECRET", "")
    return jsonify({"success": True, "claude": bool(CLAUDE_KEY), "gemini": bool(GEMINI_KEY),
                    "ft": bool(FT_CLIENT_ID)})

# ─── SCORING OFFRES ──────────────────────────────────────────────────────────
KEYWORDS_PROFIL = [
    "embarqué","embedded","stm32","arduino","raspberry","fpga","rtos","temps-réel",
    "real-time","c++","python","uart","i2c","spi","gpio","linux","microcontrôleur",
    "microcontroller","cnn","tensorflow","opencv","can bus","autosar","iso 26262",
    "systèmes autonomes","robotique","capteur","sensor","driver","bsp","hal",
    "interrupt","adc","pwm","timer","défense","aéronautique","automobile","énergie",
    "maritime","nucléaire","matlab","simulink","solidworks","git","agile","scrum",
    "iot","protocole","firmware","baremetal","bare metal","freertos"
]

@app.route("/api/test-gemini", methods=["POST"])
def test_gemini_key():
    """Teste une clé Gemini fournie ou celle du .env en faisant un vrai appel API."""
    d = request.json or {}
    key = d.get("key", "").strip() or os.environ.get("GEMINI_API_KEY", "") or GEMINI_KEY
    if not key:
        return jsonify({"ok": False, "message": "Aucune clé Gemini renseignée."})
    try:
        from google import genai as google_genai
        client = google_genai.Client(api_key=key)
        resp = client.models.generate_content(
            model="gemini-2.0-flash",
            contents="Réponds uniquement avec le mot : OK",
            config={"max_output_tokens": 10}
        )
        text = (resp.text or "").strip()
        if text:
            return jsonify({"ok": True, "message": f"✓ Clé valide — Gemini répond : {text}"})
        return jsonify({"ok": False, "message": "Clé acceptée mais réponse vide."})
    except Exception as e:
        return jsonify({"ok": False, "message": f"✗ Clé invalide : {str(e)[:120]}"})

def scorer_offre(titre, description):
    texte = (titre + " " + description).lower()
    score = sum(1 for kw in KEYWORDS_PROFIL if kw in texte)
    return min(int(score / len(KEYWORDS_PROFIL) * 100) + 30, 99)

@app.route("/api/scorer-offre", methods=["POST"])
def scorer_offre_route():
    d = request.json
    score = scorer_offre(d.get("titre",""), d.get("description",""))
    return jsonify({"score": score})

@app.route("/api/scorer-offres-batch", methods=["POST"])
def scorer_offres_batch():
    offres = request.json.get("offres", [])
    for o in offres:
        o["score_match"] = scorer_offre(
            o.get("titre","") + " " + o.get("poste",""),
            o.get("description","")
        )
    offres.sort(key=lambda x: x["score_match"], reverse=True)
    return jsonify({"offres": offres})

# ─── HISTORIQUE VERSIONS DOCUMENTS ───────────────────────────────────────────
@app.route("/api/document/sauvegarder", methods=["POST"])
def sauvegarder_document():
    d = request.json
    cid = d.get("candidature_id")
    type_doc = d.get("type", "cv")
    contenu = d.get("contenu", "")
    note = d.get("note", "")
    con = get_db()
    # Numéro de version auto
    last = con.execute("""SELECT MAX(version) FROM documents_versions
        WHERE candidature_id=? AND type=?""", (cid, type_doc)).fetchone()[0]
    version = (last or 0) + 1
    con.execute("""INSERT INTO documents_versions (candidature_id,type,contenu,version,note)
        VALUES (?,?,?,?,?)""", (cid, type_doc, contenu, version, note))
    con.commit()
    con.close()
    return jsonify({"success": True, "version": version})

# ─── DÉTECTEUR DE DOUBLONS ────────────────────────────────────────────────────
@app.route("/api/verifier-doublon", methods=["POST"])
def verifier_doublon():
    d = request.json
    entreprise = d.get("entreprise","").lower().strip()
    poste = d.get("poste","").lower().strip()
    con = get_db()
    rows = con.execute("SELECT id,entreprise,poste,statut,date_postule FROM candidatures").fetchall()
    con.close()
    doublons = []
    for r in rows:
        e = (r["entreprise"] or "").lower()
        p = (r["poste"] or "").lower()
        # Correspondance exacte entreprise + similarité poste
        if entreprise and (entreprise in e or e in entreprise):
            if poste and (poste in p or p in poste or
                          any(w in p for w in poste.split() if len(w)>4)):
                doublons.append({
                    "id": r["id"],
                    "entreprise": r["entreprise"],
                    "poste": r["poste"],
                    "statut": r["statut"],
                    "date_postule": r["date_postule"]
                })
    return jsonify({"doublons": doublons, "has_doublon": len(doublons) > 0})

# ─── CHECKLIST PRÉ-ENVOI ─────────────────────────────────────────────────────
CHECKLIST_DEFAULT = [
    "CV personnalisé pour ce poste",
    "Lettre de motivation adaptée",
    "Lien de l'offre vérifié (accessible)",
    "Nom du contact / recruteur identifié",
    "Fautes d'orthographe relues",
    "Nom de l'entreprise correct dans les documents",
    "Objet de l'email rédigé",
    "Pièces jointes vérifiées (CV + LM en PDF)",
]

@app.route("/api/checklist/<int:cid>")
def get_checklist(cid):
    con = get_db()
    rows = con.execute("SELECT * FROM checklist_items WHERE candidature_id=?", (cid,)).fetchall()
    if not rows:
        # Créer checklist par défaut
        for item in CHECKLIST_DEFAULT:
            con.execute("INSERT INTO checklist_items (candidature_id,item) VALUES (?,?)", (cid, item))
        con.commit()
        rows = con.execute("SELECT * FROM checklist_items WHERE candidature_id=?", (cid,)).fetchall()
    con.close()
    items = [dict(r) for r in rows]
    total = len(items)
    checked = sum(1 for i in items if i["checked"])
    return jsonify({"items": items, "total": total, "checked": checked, "complete": checked == total})

@app.route("/api/checklist/<int:cid>/toggle/<int:item_id>", methods=["POST"])
def toggle_checklist(cid, item_id):
    con = get_db()
    current = con.execute("SELECT checked FROM checklist_items WHERE id=?", (item_id,)).fetchone()
    if current:
        new_val = 0 if current["checked"] else 1
        con.execute("UPDATE checklist_items SET checked=? WHERE id=?", (new_val, item_id))
        con.commit()
    con.close()
    return jsonify({"success": True})

@app.route("/api/checklist/<int:cid>/reset", methods=["POST"])
def reset_checklist(cid):
    con = get_db()
    con.execute("UPDATE checklist_items SET checked=0 WHERE candidature_id=?", (cid,))
    con.commit()
    con.close()
    return jsonify({"success": True})

# ─── SYNTHÈSE HEBDOMADAIRE ────────────────────────────────────────────────────
@app.route("/api/synthese-hebdo")
def synthese_hebdo():
    con = get_db()
    # Semaine en cours
    debut_semaine = (datetime.date.today() - datetime.timedelta(days=datetime.date.today().weekday())).isoformat()
    debut_semaine_prec = (datetime.date.today() - datetime.timedelta(days=datetime.date.today().weekday()+7)).isoformat()

    envoyees_semaine = con.execute("""SELECT COUNT(*) FROM candidatures
        WHERE date_postule >= ?""", (debut_semaine,)).fetchone()[0]

    envoyees_semaine_prec = con.execute("""SELECT COUNT(*) FROM candidatures
        WHERE date_postule >= ? AND date_postule < ?""",
        (debut_semaine_prec, debut_semaine)).fetchone()[0]

    reponses_semaine = con.execute("""SELECT COUNT(*) FROM candidatures
        WHERE statut NOT IN ('Envoyée','En cours de rédaction')
        AND date_postule >= ?""", (debut_semaine,)).fetchone()[0]

    entretiens_total = con.execute("""SELECT COUNT(*) FROM candidatures
        WHERE statut='Entretien planifié'""").fetchone()[0]

    relances_faites = con.execute("""SELECT COUNT(*) FROM candidatures
        WHERE date_relance1 >= ? OR date_relance2 >= ?""",
        (debut_semaine, debut_semaine)).fetchone()[0]

    total = con.execute("SELECT COUNT(*) FROM candidatures").fetchone()[0]
    taux = round(reponses_semaine / max(total, 1) * 100)

    # Top secteurs
    secteurs = con.execute("""SELECT secteur, COUNT(*) as n FROM candidatures
        WHERE secteur IS NOT NULL AND secteur != ''
        GROUP BY secteur ORDER BY n DESC LIMIT 3""").fetchall()

    # Top sources
    sources = con.execute("""SELECT source, COUNT(*) as n FROM candidatures
        WHERE source IS NOT NULL AND source != ''
        GROUP BY source ORDER BY n DESC LIMIT 3""").fetchall()

    con.close()
    return jsonify({
        "envoyees_cette_semaine": envoyees_semaine,
        "envoyees_semaine_precedente": envoyees_semaine_prec,
        "evolution": envoyees_semaine - envoyees_semaine_prec,
        "reponses_recues": reponses_semaine,
        "taux_reponse": taux,
        "entretiens_obtenus": entretiens_total,
        "relances_faites": relances_faites,
        "total_candidatures": total,
        "top_secteurs": [dict(r) for r in secteurs],
        "top_sources": [dict(r) for r in sources],
        "semaine": debut_semaine,
    })

# ─── KANBAN ──────────────────────────────────────────────────────────────────
@app.route("/kanban")
def kanban():
    return render_template("kanban.html")

@app.route("/api/kanban")
def api_kanban():
    con = get_db()
    rows = con.execute("SELECT * FROM candidatures ORDER BY created_at DESC").fetchall()
    con.close()
    colonnes = {
        "En cours de rédaction": [],
        "Envoyée": [],
        "En attente": [],
        "Relance 1": [],
        "Relance 2": [],
        "Entretien planifié": [],
        "Acceptée": [],
        "Refusée": [],
    }
    for r in rows:
        statut = r["statut"] or "Envoyée"
        if statut in colonnes:
            colonnes[statut].append(dict(r))
        else:
            colonnes["Envoyée"].append(dict(r))
    return jsonify(colonnes)

@app.route("/api/kanban/move", methods=["POST"])
def kanban_move():
    d = request.json
    con = get_db()
    con.execute("UPDATE candidatures SET statut=? WHERE id=?",
                (d.get("statut"), d.get("id")))
    con.commit()
    con.close()
    return jsonify({"success": True})

# ─── CV PERSONNALISÉ — Workflow 4 étapes ─────────────────────────────────────

@app.route("/api/cv/recommander", methods=["POST"])
def cv_recommander():
    """Étape 1 : Analyse l'offre et recommande le meilleur CV de base"""
    try:
        from cv_personalizer import recommander_cv, CV_BASE
        d = request.json
        raw = recommander_cv(
            d.get("entreprise", ""),
            d.get("poste", ""),
            d.get("description", ""),
            d.get("localisation", "")
        )

        # Formater pour le frontend
        cv_code = raw.get("cv_code") or raw.get("recommande", "CV1")
        cv_info = CV_BASE.get(cv_code, {})

        # Mots-clés communs (intersection offre/cv)
        texte_offre = (d.get("poste","") + " " + d.get("description","")).lower()
        mots_communs = [kw for kw in cv_info.get("mots_cles",[]) if kw in texte_offre][:8]

        recommande = {
            "code":             cv_code,
            "categorie":        raw.get("categorie", cv_info.get("categorie","")),
            "titre_base":       raw.get("titre_base", cv_info.get("titre_base","")),
            "score":            raw.get("score", 50),
            "justification":    raw.get("justification", ""),
            "mots_cles_communs": mots_communs,
            "modifications":    raw.get("modifications", []),
        }

        # Transformer tous_scores dict → liste pour le frontend
        scores_dict = raw.get("tous_scores", {})
        tous_scores = []
        for code, score in sorted(scores_dict.items(), key=lambda x: -x[1]):
            cv_data = CV_BASE.get(code, {})
            cat = cv_data.get("categorie", code)
            court = cat.split("&")[0].strip()[:15]
            tous_scores.append({
                "code": code,
                "score": score,
                "categorie": cat,
                "categorie_court": court,
                "titre_base": cv_data.get("titre_base",""),
            })

        return jsonify({"recommande": recommande, "tous_scores": tous_scores})
    except Exception as e:
        import traceback
        return jsonify({"error": str(e), "trace": traceback.format_exc()}), 500

@app.route("/api/cv/personnaliser", methods=["POST"])
def cv_personnaliser():
    """Étape 3 : Génère le CV personnalisé (PDF modifié + logo)"""
    try:
        from cv_personalizer import personaliser_cv, fetch_logo
        d = request.json
        cv_code      = d.get("cv_code")
        entreprise   = d.get("entreprise", "")
        poste        = d.get("poste", "")
        localisation = d.get("localisation", "France entière")
        nouveau_titre= d.get("nouveau_titre", "")
        logo_taille  = int(d.get("logo_taille", 55))

        # Récupérer le logo de l'entreprise
        logo_bytes = fetch_logo(entreprise)

        # Générer le PDF personnalisé
        pdf_path = personaliser_cv(
            cv_code, entreprise, poste, localisation,
            nouveau_titre, logo_bytes, logo_taille
        )
        filename = os.path.basename(pdf_path)
        return jsonify({"success": True, "filename": filename, "path": pdf_path})
    except Exception as e:
        import traceback
        return jsonify({"success": False, "error": str(e), "trace": traceback.format_exc()}), 500

@app.route("/api/cv/generer-lm", methods=["POST"])
def cv_generer_lm():
    """Génère le contenu de la LM via IA puis le PDF"""
    try:
        from cv_personalizer import generer_contenu_lm, generer_lm_pdf
        d = request.json
        entreprise   = d.get("entreprise", "")
        poste        = d.get("poste", "")
        localisation = d.get("localisation", "France entière")
        secteur      = d.get("secteur", "")
        description  = d.get("description", "")
        contenu_lm   = d.get("contenu_lm", "")  # Si fourni manuellement

        # Si pas de contenu, générer via IA
        if not contenu_lm:
            result_ia = generer_contenu_lm(entreprise, poste, secteur, description)
            if result_ia.get("mode") == "auto":
                contenu_lm = result_ia.get("contenu") or result_ia.get("text", "")
            else:
                # Mode manuel : retourner le prompt à copier
                return jsonify({"mode": "manual", "prompt": result_ia["prompt"]})

        # Récupérer le logo de l'entreprise (même coin que dans le CV)
        try:
            from cv_personalizer import fetch_logo as _fetch_logo
            _logo_bytes = _fetch_logo(entreprise)
        except Exception:
            _logo_bytes = None

        # Générer le PDF
        pdf_path = generer_lm_pdf(entreprise, poste, localisation, secteur, contenu_lm,
                                  logo_bytes=_logo_bytes)
        filename = os.path.basename(pdf_path)
        return jsonify({"success": True, "mode": "auto", "filename": filename, "path": pdf_path})
    except Exception as e:
        import traceback
        return jsonify({"success": False, "error": str(e), "trace": traceback.format_exc()}), 500

@app.route("/api/cv/lm-depuis-texte", methods=["POST"])
def cv_lm_depuis_texte():
    """Génère uniquement le PDF LM depuis un texte fourni"""
    try:
        from cv_personalizer import generer_lm_pdf, fetch_logo as _fetch_logo_lm
        d = request.json
        _entreprise_lm = d.get("entreprise", "")
        try:
            _logo_lm = _fetch_logo_lm(_entreprise_lm)
        except Exception:
            _logo_lm = None
        pdf_path = generer_lm_pdf(
            _entreprise_lm,
            d.get("poste", ""),
            d.get("localisation", "France entière"),
            d.get("secteur", ""),
            d.get("contenu_lm", ""),
            logo_bytes=_logo_lm,
        )
        filename = os.path.basename(pdf_path)
        return jsonify({"success": True, "filename": filename, "path": pdf_path})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route("/api/cv/telecharger/<path:filename>")
def cv_telecharger(filename):
    """Télécharge un CV ou LM personnalisé généré.
    Cherche d'abord dans data/generated_cvs/ (emplacement normal),
    puis dans data/ (compatibilité anciens fichiers).
    """
    safe_name     = os.path.basename(filename)   # anti path-traversal
    generated_dir = os.path.realpath(os.path.join(DATA_DIR, "generated_cvs"))
    os.makedirs(generated_dir, exist_ok=True)

    # 1. Chercher dans generated_cvs/ (emplacement standard)
    filepath = os.path.realpath(os.path.join(generated_dir, safe_name))
    if filepath.startswith(generated_dir + os.sep) and os.path.isfile(filepath):
        return send_file(filepath, as_attachment=True,
                         download_name=safe_name, mimetype="application/pdf")

    # 2. Fallback : chercher directement dans data/ (anciens fichiers)
    fallback = os.path.realpath(os.path.join(DATA_DIR, safe_name))
    if fallback.startswith(os.path.realpath(DATA_DIR) + os.sep) and os.path.isfile(fallback):
        return send_file(fallback, as_attachment=True,
                         download_name=safe_name, mimetype="application/pdf")

    # 3. Rien trouvé → erreur claire avec le nom cherché
    return jsonify({
        "error": "Fichier non trouvé",
        "fichier_cherche": safe_name,
        "dossier": generated_dir
    }), 404

@app.route("/api/cv/reformuler-titre", methods=["POST"])
def cv_reformuler_titre():
    """Reformule le titre du CV selon le poste visé"""
    d = request.json
    cv_code = d.get("cv_code", "CV1")
    entreprise = d.get("entreprise", "")
    poste = d.get("poste", "")
    secteur = d.get("secteur", "")

    from cv_personalizer import CV_BASE
    titre_base = CV_BASE.get(cv_code, {}).get("titre_base", "")

    prompt = f"""Reformule ce titre de CV pour correspondre au domaine du poste.

Titre actuel : {titre_base}
Poste ciblé : {poste}
Entreprise : {entreprise}
Secteur : {secteur}

Règles STRICTES :
- Format : "Domaine A, Domaine B & Domaine C"
- Maximum 90 caractères
- PAS de "Alternance", PAS de "ESIEA", PAS de rythme, PAS de "Stéphanie"
  → Ces informations sont déjà dans le CV comme texte fixe — ne pas les dupliquer dans le titre
- Uniquement la spécialité/domaine technique adapté au poste
- Garde l'esprit systèmes embarqués si pertinent au secteur

Retourne UNIQUEMENT le titre, sans guillemets ni commentaires."""

    result = ai_or_prompt(prompt, "gemini")
    if result["mode"] == "auto":
        titre = result["text"].strip().strip('"').strip("'")
        return jsonify({"mode": "auto", "titre": titre})
    else:
        return jsonify({"mode": "manual", "prompt": result["prompt"],
                       "titre_suggere": titre_base})

# ─── STATS GRAPHIQUES ─────────────────────────────────────────────────────────
@app.route("/api/stats")
def api_stats():
    """Données pour les graphiques dashboard."""
    con = get_db()
    # Répartition par statut
    statuts = con.execute("""SELECT statut, COUNT(*) as n FROM candidatures
        GROUP BY statut ORDER BY n DESC""").fetchall()
    # Candidatures par semaine (8 dernières semaines)
    semaines = con.execute("""
        SELECT strftime('%Y-W%W', date_postule) as semaine, COUNT(*) as n
        FROM candidatures
        WHERE date_postule >= date('now', '-56 days')
        GROUP BY semaine ORDER BY semaine
    """).fetchall()
    # Taux de réponse par secteur
    secteurs = con.execute("""
        SELECT secteur,
               COUNT(*) as total,
               SUM(CASE WHEN statut NOT IN ('Envoyée','En cours de rédaction','En attente') THEN 1 ELSE 0 END) as reponses
        FROM candidatures
        WHERE secteur IS NOT NULL AND secteur != ''
        GROUP BY secteur ORDER BY total DESC LIMIT 6
    """).fetchall()
    # Délai moyen entre envoi et première réponse (estimé via relances)
    delai_row = con.execute("""
        SELECT AVG(julianday(date_relance1) - julianday(date_postule)) as delai_moyen
        FROM candidatures
        WHERE date_relance1 IS NOT NULL AND date_relance1 != ''
        AND date_postule IS NOT NULL AND date_postule != ''
    """).fetchone()
    delai_moyen = round(delai_row["delai_moyen"]) if delai_row and delai_row["delai_moyen"] else None
    # Candidatures sans réponse depuis +30 jours
    sans_reponse_30j = con.execute("""
        SELECT COUNT(*) as n FROM candidatures
        WHERE statut IN ('Envoyée','En attente')
        AND date_postule <= date('now', '-30 days')
    """).fetchone()["n"]
    # Candidatures sans réponse depuis +30j (détail)
    alertes_30j = con.execute("""
        SELECT id, entreprise, poste, date_postule,
               CAST(julianday('now') - julianday(date_postule) AS INTEGER) as jours
        FROM candidatures
        WHERE statut IN ('Envoyée','En attente')
        AND date_postule <= date('now', '-30 days')
        ORDER BY date_postule ASC LIMIT 10
    """).fetchall()
    con.close()
    return jsonify({
        "statuts": [{"statut": r["statut"], "count": r["n"]} for r in statuts],
        "semaines": [{"semaine": r["semaine"], "count": r["n"]} for r in semaines],
        "secteurs": [{"secteur": r["secteur"], "total": r["total"], "reponses": r["reponses"]} for r in secteurs],
        "delai_moyen_jours": delai_moyen,
        "sans_reponse_30j": sans_reponse_30j,
        "alertes_30j": [{"id": r["id"], "entreprise": r["entreprise"], "poste": r["poste"],
                          "date_postule": r["date_postule"], "jours": r["jours"]} for r in alertes_30j],
    })

# ─── VEILLE ENTREPRISE (fiche stratégique) ────────────────────────────────────
@app.route("/api/candidature/<int:cid>/veille", methods=["GET"])
def get_veille(cid):
    con = get_db()
    row = con.execute("SELECT notes FROM candidatures WHERE id=?", (cid,)).fetchone()
    con.close()
    if not row:
        return jsonify({"error": "Introuvable"}), 404
    # Cherche la veille dans les documents
    con = get_db()
    doc = con.execute("SELECT contenu FROM documents WHERE candidature_id=? AND type='veille' ORDER BY id DESC LIMIT 1", (cid,)).fetchone()
    con.close()
    return jsonify({"veille": doc["contenu"] if doc else None})

@app.route("/api/candidature/<int:cid>/veille", methods=["POST"])
def generer_veille(cid):
    con = get_db()
    row = con.execute("SELECT entreprise, poste, secteur FROM candidatures WHERE id=?", (cid,)).fetchone()
    con.close()
    if not row:
        return jsonify({"error": "Candidature introuvable"}), 404
    entreprise = row["entreprise"]
    prompt = build_prompt_veille(entreprise)
    result = ai_or_prompt(prompt, "gemini")
    if result["mode"] == "auto":
        con = get_db()
        # Supprimer ancienne veille pour cette candidature
        con.execute("DELETE FROM documents WHERE candidature_id=? AND type='veille'", (cid,))
        con.execute("INSERT INTO documents (candidature_id,type,contenu) VALUES (?,?,?)",
                    (cid, "veille", result["text"]))
        con.commit()
        con.close()
    return jsonify(result)

# ─── SUIVI RÉPONSE MESSAGE LINKEDIN ───────────────────────────────────────────
@app.route("/api/contact/message/<int:msg_id>/reponse", methods=["POST"])
def marquer_reponse(msg_id):
    data = request.json or {}
    reponse = data.get("reponse", "")
    date_rep = data.get("date_reponse", "")
    con = get_db()
    # Migration: add date_reponse column if missing
    try:
        con.execute("ALTER TABLE messages_contact ADD COLUMN date_reponse TEXT")
        con.commit()
    except Exception:
        pass
    con.execute("UPDATE messages_contact SET reponse=?, date_reponse=? WHERE id=?",
                (reponse, date_rep, msg_id))
    con.commit()
    con.close()
    return jsonify({"success": True})

# ─── CALENDRIER / ÉVÉNEMENTS À VENIR ─────────────────────────────────────────
@app.route("/api/evenements")
def api_evenements():
    """Retourne la liste des événements à venir (relances dues + entretiens)."""
    con = get_db()
    today = datetime.date.today().isoformat()
    # Relances dues (J+14, pas encore faites)
    relances_r1 = con.execute("""
        SELECT id, entreprise, poste, date_postule,
               date(date_postule, '+14 days') as date_event,
               'Relance 1' as type_event, contact_email, contact_nom
        FROM candidatures
        WHERE statut IN ('Envoyée','En attente')
        AND (date_relance1 IS NULL OR date_relance1='')
        AND date(date_postule, '+14 days') >= date('now', '-7 days')
        ORDER BY date_event ASC LIMIT 20
    """).fetchall()
    # Relances 2 dues (J+28, relance1 faite)
    relances_r2 = con.execute("""
        SELECT id, entreprise, poste, date_postule,
               date(date_relance1, '+14 days') as date_event,
               'Relance 2' as type_event, contact_email, contact_nom
        FROM candidatures
        WHERE statut IN ('Envoyée','En attente','Relance 1')
        AND date_relance1 IS NOT NULL AND date_relance1 != ''
        AND (date_relance2 IS NULL OR date_relance2='')
        AND date(date_relance1, '+14 days') >= date('now', '-7 days')
        ORDER BY date_event ASC LIMIT 10
    """).fetchall()
    # Entretiens planifiés
    entretiens = con.execute("""
        SELECT id, entreprise, poste, date_entretien as date_event,
               'Entretien' as type_event, contact_email, contact_nom
        FROM candidatures
        WHERE statut='Entretien planifié'
        AND date_entretien IS NOT NULL AND date_entretien != ''
        ORDER BY date_event ASC LIMIT 10
    """).fetchall()
    con.close()
    events = []
    for r in list(relances_r1) + list(relances_r2) + list(entretiens):
        events.append({
            "id": r["id"], "entreprise": r["entreprise"], "poste": r["poste"],
            "date_event": r["date_event"], "type_event": r["type_event"],
            "contact_email": r["contact_email"], "contact_nom": r["contact_nom"],
            "is_past": r["date_event"] < today if r["date_event"] else False
        })
    events.sort(key=lambda x: x["date_event"] or "9999")
    return jsonify({"evenements": events})

# ─── NOTIFICATIONS WINDOWS ────────────────────────────────────────────────────
@app.route("/api/notifier-relances")
def notifier_relances():
    """Appelé depuis le script notifier.py qui tourne en arrière-plan"""
    con = get_db()
    relances = con.execute("""SELECT entreprise, poste FROM candidatures
        WHERE statut IN ('Envoyée','En attente')
        AND date(date_postule,'+14 days') <= date('now')
        AND (date_relance1 IS NULL OR date_relance1='')""").fetchall()
    con.close()
    return jsonify({
        "count": len(relances),
        "relances": [{"entreprise": r["entreprise"], "poste": r["poste"]} for r in relances]
    })

if __name__ == "__main__":
    init_db()
    init_projets_db()
    init_cv_db()
    init_profil_db()
    print("\n" + "="*55)
    print("  AlternanceAI — Stéphanie Mangoua Djousseu")
    print(f"  Claude API  : {'✓' if CLAUDE_KEY else '✗ non configuré (mode manuel)'}")
    print(f"  Gemini API  : {'✓' if GEMINI_KEY else '✗ non configuré (mode manuel)'}")
    print("  → http://localhost:5000")
    print("="*55 + "\n")
    app.run(debug=False, port=5000)
