"""
Module Projets — AlternanceAI
À placer dans C:/Users/Stephanie/Alternance_app/
Importer dans app.py : from projets_module import projets_bp, init_projets_db
"""

from flask import Blueprint, request, jsonify, render_template
import sqlite3
import json
from datetime import datetime
import os

projets_bp = Blueprint('projets', __name__)
_BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(_BASE, "data", "alternance.db")


# ─── Init DB ─────────────────────────────────────────────────────────────────

def init_projets_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''
        CREATE TABLE IF NOT EXISTS projets (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            titre       TEXT NOT NULL,
            date        TEXT,
            contexte    TEXT,          -- académique / perso / stage / compétition
            description TEXT NOT NULL, -- ce que le projet fait concrètement
            role        TEXT,          -- ton rôle précis dans le projet
            technologies TEXT,         -- JSON array : ["Python", "OpenCV", ...]
            competences  TEXT,         -- JSON array : ["Vision par ordinateur", "Embarqué", ...]
            secteurs    TEXT,          -- JSON array : ["Défense", "Automobile", ...]
            impact      TEXT,          -- résultat mesurable / chiffre clé
            lien        TEXT,          -- GitHub, demo, rapport PDF...
            created_at  TEXT DEFAULT (datetime('now'))
        )
    ''')
    conn.commit()
    conn.close()


# ─── Helpers ─────────────────────────────────────────────────────────────────

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def row_to_dict(row):
    d = dict(row)
    for field in ['technologies', 'competences', 'secteurs']:
        if d.get(field):
            try:
                d[field] = json.loads(d[field])
            except Exception:
                d[field] = [d[field]]
    return d


# ─── Routes API ──────────────────────────────────────────────────────────────

@projets_bp.route('/api/projets', methods=['GET'])
def lister_projets():
    """Lister tous les projets, avec filtre optionnel par secteur ou technologie."""
    secteur = request.args.get('secteur')
    tech    = request.args.get('tech')

    conn = get_db()
    rows = conn.execute('SELECT * FROM projets ORDER BY date DESC').fetchall()
    conn.close()

    projets = [row_to_dict(r) for r in rows]

    if secteur:
        projets = [p for p in projets if secteur.lower() in
                   ' '.join(p.get('secteurs', [])).lower()]
    if tech:
        projets = [p for p in projets if tech.lower() in
                   ' '.join(p.get('technologies', [])).lower()]

    return jsonify(projets)


@projets_bp.route('/api/projets', methods=['POST'])
def ajouter_projet():
    """Ajouter un nouveau projet."""
    data = request.json
    if not data or not data.get('titre') or not data.get('description'):
        return jsonify({'error': 'titre et description requis'}), 400

    conn = get_db()
    conn.execute('''
        INSERT INTO projets (titre, date, contexte, description, role,
                             technologies, competences, secteurs, impact, lien)
        VALUES (?,?,?,?,?,?,?,?,?,?)
    ''', (
        data.get('titre'),
        data.get('date', datetime.now().strftime('%Y-%m')),
        data.get('contexte', 'académique'),
        data.get('description'),
        data.get('role', ''),
        json.dumps(data.get('technologies', []), ensure_ascii=False),
        json.dumps(data.get('competences', []),  ensure_ascii=False),
        json.dumps(data.get('secteurs', []),      ensure_ascii=False),
        data.get('impact', ''),
        data.get('lien', ''),
    ))
    conn.commit()
    conn.close()
    return jsonify({'message': 'Projet ajoute avec succes'}), 201


@projets_bp.route('/api/projets/<int:projet_id>', methods=['GET'])
def get_projet(projet_id):
    conn = get_db()
    row = conn.execute('SELECT * FROM projets WHERE id=?', (projet_id,)).fetchone()
    conn.close()
    if not row:
        return jsonify({'error': 'Projet introuvable'}), 404
    return jsonify(row_to_dict(row))


@projets_bp.route('/api/projets/<int:projet_id>', methods=['PUT'])
def modifier_projet(projet_id):
    data = request.json
    conn = get_db()
    conn.execute('''
        UPDATE projets SET titre=?, date=?, contexte=?, description=?, role=?,
            technologies=?, competences=?, secteurs=?, impact=?, lien=?
        WHERE id=?
    ''', (
        data.get('titre'),
        data.get('date'),
        data.get('contexte'),
        data.get('description'),
        data.get('role'),
        json.dumps(data.get('technologies', []), ensure_ascii=False),
        json.dumps(data.get('competences', []),  ensure_ascii=False),
        json.dumps(data.get('secteurs', []),      ensure_ascii=False),
        data.get('impact'),
        data.get('lien'),
        projet_id,
    ))
    conn.commit()
    conn.close()
    return jsonify({'message': 'Projet modifié avec succès'})


@projets_bp.route('/api/projets/<int:projet_id>', methods=['DELETE'])
def supprimer_projet(projet_id):
    conn = get_db()
    conn.execute('DELETE FROM projets WHERE id=?', (projet_id,))
    conn.commit()
    conn.close()
    return jsonify({'message': 'Projet supprimé'})


@projets_bp.route('/api/projets/pour-offre', methods=['POST'])
def projets_pour_offre():
    """
    Reçoit une description d'offre et retourne les projets les plus pertinents.
    Utilisé lors de la génération de CV/LM.
    Body JSON : { "description_offre": "...", "max": 5 }
    """
    data = request.json
    offre = data.get('description_offre', '').lower()
    max_results = data.get('max', 5)

    conn = get_db()
    rows = conn.execute('SELECT * FROM projets').fetchall()
    conn.close()

    projets = [row_to_dict(r) for r in rows]

    def score(p):
        texte = ' '.join([
            p.get('titre', ''),
            p.get('description', ''),
            p.get('impact', ''),
            ' '.join(p.get('technologies', [])),
            ' '.join(p.get('competences', [])),
            ' '.join(p.get('secteurs', [])),
        ]).lower()
        # Score = nombre de mots de l'offre présents dans le projet
        mots_offre = set(offre.split())
        return sum(1 for mot in mots_offre if mot in texte)

    projets_scores = sorted(projets, key=score, reverse=True)
    return jsonify(projets_scores[:max_results])


# ─── Page de gestion (rendue par Flask) ──────────────────────────────────────

@projets_bp.route('/projets')
def page_projets():
    return render_template("projets.html")
