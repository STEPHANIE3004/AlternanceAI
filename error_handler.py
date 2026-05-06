"""
error_handler.py — Gestion des erreurs propre pour AlternanceAI
"""
import functools
import sqlite3
from flask import jsonify, render_template

def init_error_handlers(app):

    @app.errorhandler(404)
    def not_found(e):
        return render_template("erreur.html",
            code=404,
            titre="Page introuvable",
            message="Cette page n'existe pas.",
            solution="Retourne au dashboard et réessaie."), 404

    @app.errorhandler(500)
    def server_error(e):
        return render_template("erreur.html",
            code=500,
            titre="Erreur serveur",
            message=str(e),
            solution="Redémarre l'app avec lancer.bat et réessaie."), 500

    @app.errorhandler(Exception)
    def handle_exception(e):
        if hasattr(e, 'code'):
            return e
        return render_template("erreur.html",
            code=500,
            titre="Erreur inattendue",
            message=str(e),
            solution="Redémarre l'app avec lancer.bat et réessaie."), 500

def gemini_safe(func):
    """Decorateur — si Gemini est indisponible, retourne le prompt pour copie manuelle"""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except Exception as e:
            err = str(e).lower()
            if any(x in err for x in ["gemini","api","quota","429","503","unavailable"]):
                return jsonify({
                    "mode": "manual",
                    "provider": None,
                    "text": None,
                    "error": "Gemini temporairement indisponible. Copie le prompt dans Claude Desktop.",
                    "prompt": "Relance la génération dans quelques secondes."
                })
            return jsonify({
                "mode": "error",
                "error": f"Erreur : {str(e)}"
            })
    return wrapper

def db_safe(func):
    """Decorateur — si la base est inaccessible, retourne un message clair"""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except sqlite3.OperationalError as e:
            return jsonify({
                "success": False,
                "error": f"Base de données inaccessible : {str(e)}. Redémarre l'app."
            })
        except sqlite3.DatabaseError as e:
            return jsonify({
                "success": False,
                "error": f"Erreur base de données : {str(e)}"
            })
    return wrapper

def scraper_safe(func):
    """Decorateur — si le scraper plante, retourne les liens de recherche directs"""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except Exception as e:
            return jsonify({
                "offres": [],
                "error": str(e),
                "liens_directs": {
                    "Indeed": "https://fr.indeed.com/jobs?q=syst%C3%A8mes+embarqu%C3%A9s+alternance",
                    "Hellowork": "https://www.hellowork.com/fr-fr/emploi/recherche.html?k=syst%C3%A8mes+embarqu%C3%A9s&c=Alternance",
                    "France Travail": "https://candidat.francetravail.fr/offres/recherche?motsCles=syst%C3%A8mes+embarqu%C3%A9s&typeContrat=EA",
                    "La Bonne Alternance": "https://labonnealternance.apprentissage.beta.gouv.fr",
                    "WTTJ": "https://www.welcometothejungle.com/fr/jobs?query=syst%C3%A8mes+embarqu%C3%A9s&contract_type=alternance"
                },
                "message": "Le scraping a rencontré une erreur. Utilise les liens directs ci-dessous."
            })
    return wrapper
