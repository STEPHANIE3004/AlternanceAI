"""
profil_module.py — Gestion du profil utilisateur AlternanceAI
Table SQLite profil + routes Flask + page interface
"""

from flask import Blueprint, request, jsonify, render_template
import sqlite3
import json
import os

profil_bp = Blueprint('profil', __name__)
_BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(_BASE, "data", "alternance.db")

# ─── Init DB ──────────────────────────────────────────────────────────────────

def init_profil_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute('''
        CREATE TABLE IF NOT EXISTS profil (
            id                  INTEGER PRIMARY KEY,
            nom                 TEXT DEFAULT "",
            email               TEXT DEFAULT "",
            telephone           TEXT DEFAULT "",
            linkedin            TEXT DEFAULT "",
            github              TEXT DEFAULT "",
            localisation        TEXT DEFAULT "",
            titre_poste         TEXT DEFAULT "",
            formation           TEXT DEFAULT "[]",
            competences_blocs   TEXT DEFAULT "[]",
            langues             TEXT DEFAULT "[]",
            secteurs_cibles     TEXT DEFAULT "[]",
            soft_skills         TEXT DEFAULT "[]",
            experiences_extra   TEXT DEFAULT "[]",
            centres_interet     TEXT DEFAULT "[]",
            bio                 TEXT DEFAULT "",
            updated_at          TEXT
        )
    ''')
    conn.execute('''
        CREATE TABLE IF NOT EXISTS competences_proposees (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            projet_titre TEXT,
            competences  TEXT,
            statut       TEXT DEFAULT "en_attente",
            created_at   TEXT
        )
    ''')

    existing = conn.execute("SELECT COUNT(*) FROM profil").fetchone()[0]
    if existing == 0:
        competences_blocs = json.dumps([
            {"titre": "Langages & outils", "items": ["C", "C++", "Python", "Java (POO)", "OpenCV"]},
            {"titre": "Systemes embarques", "items": ["Arduino", "Raspberry Pi", "PIC", "STM32", "FPGA", "UART", "I2C", "SPI", "ADC", "GPIO", "PWM"]},
            {"titre": "Reseaux & IoT", "items": ["Protocoles serie temps reel", "Module GSM", "RFID"]},
            {"titre": "IA & Vision", "items": ["CNN", "TensorFlow", "Keras", "Traitement image temps reel"]},
            {"titre": "Automatisation", "items": ["GRAFCET", "Ladder"]},
            {"titre": "Methodes & projet", "items": ["Agile", "Scrum", "Cycle en V", "Design Sprint"]},
            {"titre": "Simulation", "items": ["MATLAB", "Simulink", "SolidWorks", "3DEXPERIENCE"]},
            {"titre": "IDE & outils", "items": ["IntelliJ", "VS Code", "Git", "GitLab"]},
        ], ensure_ascii=False)

        formations = json.dumps([
            {"titre": "Diplome Ingenieur — Majeure Systemes Embarques et Autonomes", "ecole": "ESIEA Ivry-sur-Seine", "annee": "Depuis sept. 2025"},
            {"titre": "1re annee cycle ingenieur — Robotique & Cobotique", "ecole": "Universite Euromed de Fes, Maroc", "annee": "2024-2025"},
            {"titre": "Classes Preparatoires Scientifiques Integrees", "ecole": "Universite Euromed de Fes, Maroc", "annee": "2022-2024"},
        ], ensure_ascii=False)

        langues = json.dumps([
            {"langue": "Francais", "niveau": "Courant — langue d etudes"},
            {"langue": "Anglais", "niveau": "B1/B2 — lecture technique & communication ecrite"},
        ], ensure_ascii=False)

        secteurs = json.dumps(["Defense", "Aeronautique", "Automobile", "Energie", "Maritime", "Nucleaire"], ensure_ascii=False)

        soft_skills = json.dumps([
            "Analyse et resolution de problemes",
            "Travail en equipe",
            "Adaptabilite et apprentissage rapide",
            "Organisation et rigueur",
            "Creativite et innovation"
        ], ensure_ascii=False)

        experiences_extra = json.dumps([
            {"titre": "Cheffe du Club Projets & Innovation", "lieu": "Universite Euromed de Fes", "periode": "2022-2024", "description": "Animation et coordination du club, organisation de projets techniques collectifs, ateliers prototypage, suivi des membres."},
            {"titre": "Benevolat — Soutien scolaire & insertion numerique", "lieu": "Association etudiante, Fes, Maroc", "periode": "2023", "description": "Accompagnement d eleves en difficulte en mathematiques et informatique, initiation aux outils numeriques."},
        ], ensure_ascii=False)

        centres_interet = json.dumps(["Lecture et culture generale", "Voyages et decouvertes", "Musique (Gospel & R&B)"], ensure_ascii=False)

        bio = "Passionnee par la robotique, la vision par ordinateur et l IA appliquee aux systemes embarques, je concois des systemes qui collectent, traitent et transmettent des donnees en temps reel. Rigoureuse et motivee, je souhaite contribuer a des projets connectes innovants alliant embarque et intelligence artificielle."

        conn.execute('''INSERT INTO profil
            (id, nom, email, telephone, linkedin, github, localisation, titre_poste,
             formation, competences_blocs, langues, secteurs_cibles,
             soft_skills, experiences_extra, centres_interet, bio)
            VALUES (1,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (
            "",  # A configurer dans l'onglet Profil
            "",  # votre@email.com
            "",  # 0X XX XX XX XX
            "",  # linkedin.com/in/votre-profil
            "",  # github.com/votre-username
            "",  # Votre Ville (XX)
            "",  # Votre titre / formation
            formations, competences_blocs, langues, secteurs,
            soft_skills, experiences_extra, centres_interet, bio
        ))

    # Migration : ajouter colonnes manquantes si upgrade
    for col, default in [
        ("soft_skills", '"[]"'),
        ("experiences_extra", '"[]"'),
        ("centres_interet", '"[]"'),
        ("competences_blocs", '"[]"'),
    ]:
        try:
            conn.execute(f'ALTER TABLE profil ADD COLUMN {col} TEXT DEFAULT {default}')
        except:
            pass

    conn.commit()
    conn.close()

# ─── Helpers ──────────────────────────────────────────────────────────────────

def get_profil():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM profil WHERE id=1").fetchone()
    conn.close()
    if not row:
        return {}
    d = dict(row)
    for field in ["formation", "competences_blocs", "langues", "secteurs_cibles",
                  "soft_skills", "experiences_extra", "centres_interet"]:
        if d.get(field):
            try:
                d[field] = json.loads(d[field])
            except:
                d[field] = []
    return d

# ─── Routes API ───────────────────────────────────────────────────────────────

@profil_bp.route("/api/profil", methods=["GET"])
def api_get_profil():
    return jsonify(get_profil())

@profil_bp.route("/api/profil", methods=["PUT"])
def api_update_profil():
    data = request.json
    conn = sqlite3.connect(DB_PATH)
    fields = ["nom", "email", "telephone", "linkedin", "github",
              "localisation", "titre_poste", "bio"]
    json_fields = ["formation", "competences_blocs", "langues", "secteurs_cibles",
                   "soft_skills", "experiences_extra", "centres_interet"]
    updates = []
    values = []
    for f in fields:
        if f in data:
            updates.append(f"{f}=?")
            values.append(data[f])
    for f in json_fields:
        if f in data:
            updates.append(f"{f}=?")
            values.append(json.dumps(data[f], ensure_ascii=False))
    updates.append("updated_at=datetime('now')")
    values.append(1)
    conn.execute(f"UPDATE profil SET {', '.join(updates)} WHERE id=?", values)
    conn.commit()
    conn.close()
    return jsonify({"success": True})

@profil_bp.route("/api/profil/competences/proposer", methods=["POST"])
def api_proposer_competences():
    data = request.json
    projet_titre = data.get("projet_titre", "")
    competences = data.get("competences", [])
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM competences_proposees WHERE projet_titre=? AND statut='en_attente'", (projet_titre,))
    conn.execute("INSERT INTO competences_proposees (projet_titre, competences) VALUES (?, ?)",
                 (projet_titre, json.dumps(competences, ensure_ascii=False)))
    conn.commit()
    conn.close()
    return jsonify({"success": True})

@profil_bp.route("/api/profil/competences/proposees", methods=["GET"])
def api_get_proposees():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT * FROM competences_proposees WHERE statut='en_attente' ORDER BY created_at DESC").fetchall()
    conn.close()
    result = []
    for r in rows:
        d = dict(r)
        try:
            d["competences"] = json.loads(d["competences"])
        except:
            d["competences"] = []
        result.append(d)
    return jsonify(result)

@profil_bp.route("/api/profil/competences/valider/<int:prop_id>", methods=["POST"])
def api_valider_proposition(prop_id):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    prop = conn.execute("SELECT * FROM competences_proposees WHERE id=?", (prop_id,)).fetchone()
    if not prop:
        conn.close()
        return jsonify({"error": "Proposition introuvable"}), 404
    nouvelles = json.loads(prop["competences"])
    row = conn.execute("SELECT competences_blocs FROM profil WHERE id=1").fetchone()
    blocs = json.loads(row[0]) if row and row[0] else []
    # Ajouter dans le bloc "Autres" ou créer un bloc
    ajoutees = []
    existantes_flat = [item for b in blocs for item in b.get("items", [])]
    vraiment_nouvelles = [c for c in nouvelles if c not in existantes_flat]
    if vraiment_nouvelles:
        # Chercher bloc "Autres" existant
        bloc_autres = next((b for b in blocs if b["titre"] == "Autres"), None)
        if bloc_autres:
            bloc_autres["items"].extend(vraiment_nouvelles)
        else:
            blocs.append({"titre": "Autres", "items": vraiment_nouvelles})
        ajoutees = vraiment_nouvelles
    conn.execute("UPDATE profil SET competences_blocs=? WHERE id=1",
                 (json.dumps(blocs, ensure_ascii=False),))
    conn.execute("UPDATE competences_proposees SET statut='validee' WHERE id=?", (prop_id,))
    conn.commit()
    conn.close()
    return jsonify({"success": True, "ajoutees": ajoutees})

@profil_bp.route("/api/profil/competences/rejeter/<int:prop_id>", methods=["POST"])
def api_rejeter_proposition(prop_id):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("UPDATE competences_proposees SET statut='rejetee' WHERE id=?", (prop_id,))
    conn.commit()
    conn.close()
    return jsonify({"success": True})

# ─── Page Profil ──────────────────────────────────────────────────────────────

@profil_bp.route("/profil")
def page_profil():
    return render_template("profil.html")
