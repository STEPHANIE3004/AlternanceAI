# -*- coding: utf-8 -*-
"""
cv_module.py — Module CV Base pour AlternanceAI
Gère les 7 CV génériques, la recommandation intelligente et l'adaptation
"""

import sqlite3, json, os
from flask import Blueprint, jsonify, request, render_template

cv_module_bp = Blueprint("cv_module", __name__)

_BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(_BASE, "data", "alternance.db")

def get_db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    return con

# ─── Table cv_base ────────────────────────────────────────────────────────────
def init_cv_db():
    con = get_db()
    con.executescript("""
    CREATE TABLE IF NOT EXISTS cv_base (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        code        TEXT UNIQUE NOT NULL,
        categorie   TEXT NOT NULL,
        titre       TEXT NOT NULL,
        fichier     TEXT NOT NULL,
        entreprises TEXT NOT NULL,
        mots_cles   TEXT NOT NULL,
        projets     TEXT NOT NULL,
        accroche    TEXT NOT NULL,
        created_at  TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """)
    con.commit()

    # Vérifier si déjà peuplé
    count = con.execute("SELECT COUNT(*) FROM cv_base").fetchone()[0]
    if count == 0:
        _inserer_cv_base(con)
    con.close()

def _inserer_cv_base(con):
    cvs = [
        {
            "code": "CV1",
            "categorie": "Défense & Aéronautique",
            "titre": "Systèmes Embarqués Critiques, Temps Réel & Protocoles Industriels",
            "fichier": "CV1_Defense_Aeronautique.pdf",
            "entreprises": json.dumps([
                "Safran", "Thales", "Dassault Aviation", "Airbus", "MBDA",
                "Naval Group", "KNDS", "Arquus", "Nexter", "Safran Electronics",
                "Safran Aircraft Engines", "Safran Helicopter Engines"
            ], ensure_ascii=False),
            "mots_cles": json.dumps([
                "défense", "aéronautique", "embarqué critique", "temps réel",
                "bare-metal", "STM32", "contrôle-commande", "sûreté", "cycle en V",
                "RTOS", "CAN", "UART", "I2C", "firmware", "militaire", "systèmes critiques",
                "certifié", "DO-178", "avionique", "spatial"
            ], ensure_ascii=False),
            "projets": json.dumps([
                "Système Monitoring Capteurs UART/I2C",
                "Détection de gaz GSM",
                "Voiture Robot Intelligente",
                "Simulation Parking temps réel C"
            ], ensure_ascii=False),
            "accroche": "Systèmes bare-metal critiques, Cycle en V, documentation normée — Safran, Thales, Dassault"
        },
        {
            "code": "CV2",
            "categorie": "ESN Embarqué Généraliste",
            "titre": "Systèmes Embarqués, Firmware & Intégration IoT",
            "fichier": "CV2_ESN_Embarque.pdf",
            "entreprises": json.dumps([
                "SERMA", "Adentis", "ALTEN", "Expleo", "Akkodis", "Capgemini Engineering",
                "SII", "Scalian", "Assystem", "Segula", "Akka Technologies",
                "Bertrandt", "Altran", "Sopra Steria Engineering"
            ], ensure_ascii=False),
            "mots_cles": json.dumps([
                "ESN", "cabinet conseil", "ingénierie", "embarqué", "firmware",
                "IoT", "intégration", "mission", "client", "polyvalent",
                "Arduino", "Raspberry Pi", "STM32", "UART", "I2C", "SPI", "CAN",
                "C++", "Python", "temps réel"
            ], ensure_ascii=False),
            "projets": json.dumps([
                "Voiture Robot Intelligente",
                "Système Monitoring Capteurs UART/I2C",
                "Bras Robotisé tri couleurs",
                "AlternanceAI Flask/SQLite/MCP"
            ], ensure_ascii=False),
            "accroche": "Polyvalence, missions clients variées, chaîne complète embarqué — ALTEN, Expleo, SERMA"
        },
        {
            "code": "CV3",
            "categorie": "IA Embarquée & Vision par Ordinateur",
            "titre": "IA Embarquée, Vision par Ordinateur & Edge Computing",
            "fichier": "CV3_IA_Vision_Embarquee.pdf",
            "entreprises": json.dumps([
                "Valeo", "Continental", "Renault", "Netatmo", "Withings",
                "Preligens", "Safran.AI", "Idemia", "Dassault Systèmes",
                "Prophesee", "Datakalab", "startups IA vision"
            ], ensure_ascii=False),
            "mots_cles": json.dumps([
                "IA", "intelligence artificielle", "vision par ordinateur",
                "CNN", "deep learning", "TensorFlow", "Keras", "OpenCV",
                "edge computing", "edge AI", "traitement image", "détection",
                "classification", "réseau de neurones", "computer vision",
                "machine learning", "inference embarquée", "caméra"
            ], ensure_ascii=False),
            "projets": json.dumps([
                "Détection d'émotions faciales CNN",
                "Traitement d'image algorithmique OpenCV",
                "Voiture Robot (perception multi-modale)",
                "AlternanceAI (IA générative intégrée)"
            ], ensure_ascii=False),
            "accroche": "Pipeline CNN embarqué, Edge AI, latence < 30ms — Valeo, Netatmo, startups IA"
        },
        {
            "code": "CV4",
            "categorie": "Robotique & Autonomie",
            "titre": "Robotique Autonome, Systèmes Embarqués & Vision Industrielle",
            "fichier": "CV4_Robotique_Autonomie.pdf",
            "entreprises": json.dumps([
                "EXXACT Robotics", "Exail", "Aldebaran", "Lynxis", "Bluebotics",
                "Balyo", "BA Systèmes", "Synergie", "Robocath",
                "startups drone", "startups AGV", "startups AMR"
            ], ensure_ascii=False),
            "mots_cles": json.dumps([
                "robotique", "robot autonome", "AGV", "AMR", "drone",
                "navigation autonome", "ROS", "capteurs", "Lidar", "vision",
                "servomoteurs", "cinématique", "trajectoire", "perception",
                "multi-capteurs", "fusion capteurs", "bras robotisé",
                "cobotique", "manipulation", "agrirobot"
            ], ensure_ascii=False),
            "projets": json.dumps([
                "Voiture Robot Intelligente (véhicule autonome)",
                "Bras Robotisé tri automatisé",
                "Détection d'émotions CNN (vision embarquée)",
                "Robot esieabot FastMCP (IA + robotique)"
            ], ensure_ascii=False),
            "accroche": "Autonomie, perception, décision temps réel — EXXACT, Exail, startups robotique"
        },
        {
            "code": "CV5",
            "categorie": "Industrie & Automatisation",
            "titre": "Systèmes Embarqués Industriels, Automatisation & Contrôle-Commande",
            "fichier": "CV5_Industrie_Automatisation.pdf",
            "entreprises": json.dumps([
                "Schneider Electric", "Siemens", "ABB", "Bosch", "Rockwell Automation",
                "TotalEnergies", "Veolia", "Engie", "Air Liquide",
                "Michelin", "Saint-Gobain", "Faurecia"
            ], ensure_ascii=False),
            "mots_cles": json.dumps([
                "industrie", "automatisation", "automate", "GRAFCET", "Ladder",
                "PLC", "SCADA", "supervision", "contrôle-commande",
                "process", "capteurs industriels", "actionneurs",
                "maintenance", "production", "4.0", "industrie 4.0",
                "IoT industriel", "IIoT", "MES", "PLC"
            ], ensure_ascii=False),
            "projets": json.dumps([
                "Système Monitoring Capteurs (supervision industrielle)",
                "Détection de gaz GSM (sécurité industrielle)",
                "Bras Robotisé (GRAFCET, automatisation)",
                "Simulation Parking temps réel C"
            ], ensure_ascii=False),
            "accroche": "GRAFCET, Ladder, Cycle en V, documentation industrielle — Schneider, Siemens, Bosch"
        },
        {
            "code": "CV6",
            "categorie": "Logiciel & Développement",
            "titre": "Développement Logiciel Embarqué, Applications & IA",
            "fichier": "CV6_Logiciel_Dev.pdf",
            "entreprises": json.dumps([
                "Capgemini", "Sopra Steria", "Atos", "Devoteam", "CGI",
                "Orange Business", "SFR", "Bouygues Telecom",
                "Accenture", "IBM", "Wavestone", "Extia"
            ], ensure_ascii=False),
            "mots_cles": json.dumps([
                "logiciel", "développement", "software", "full stack",
                "Python", "Java", "Flask", "REST API", "architecture",
                "design patterns", "agile", "scrum", "git", "CI/CD",
                "Docker", "microservices", "backend", "applicatif",
                "SQLite", "base de données", "MCP", "IA générative"
            ], ensure_ascii=False),
            "projets": json.dumps([
                "AlternanceAI Flask/SQLite/MCP/IA",
                "GameStore Java POO Design Patterns",
                "Simulation Parking C architecture modulaire",
                "Détection d'émotions CNN déployée"
            ], ensure_ascii=False),
            "accroche": "Architectures logicielles, Agile, IA intégrée, full-stack — Capgemini, Orange, Sopra"
        },
        {
            "code": "CV7",
            "categorie": "Nucléaire & Énergie",
            "titre": "Systèmes Embarqués Critiques, Sûreté & Contrôle-Commande",
            "fichier": "CV7_Nucleaire_Energie.pdf",
            "entreprises": json.dumps([
                "EDF", "Framatome", "CEA", "Orano", "Edvance",
                "Tractebel", "Assystem", "Iosis", "Soitec",
                "TechnicAtome", "Naval Energies"
            ], ensure_ascii=False),
            "mots_cles": json.dumps([
                "nucléaire", "énergie", "sûreté", "sûreté de fonctionnement",
                "qualification", "IEC 61508", "SIL", "critique",
                "fiabilité", "documentation normée", "traçabilité",
                "contrôle-commande", "systèmes instrumentés de sécurité",
                "SIS", "validation", "vérification", "EPR", "PWR"
            ], ensure_ascii=False),
            "projets": json.dumps([
                "Système Monitoring Capteurs (supervision sûre CRC)",
                "Détection de gaz GSM (qualification sécurité)",
                "Simulation Parking C (fiabilité, modes dégradés)",
                "Voiture Robot (multi-capteurs, tolérance pannes)"
            ], ensure_ascii=False),
            "accroche": "Sûreté, qualification, Cycle en V, documentation normée — EDF, Framatome, CEA"
        }
    ]

    for cv in cvs:
        con.execute("""
            INSERT OR IGNORE INTO cv_base
            (code, categorie, titre, fichier, entreprises, mots_cles, projets, accroche)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            cv["code"], cv["categorie"], cv["titre"], cv["fichier"],
            cv["entreprises"], cv["mots_cles"], cv["projets"], cv["accroche"]
        ))
    con.commit()


# ─── Moteur de recommandation ─────────────────────────────────────────────────
def recommander_cv(texte_offre: str, entreprise: str = "") -> dict:
    """
    Analyse une offre et retourne le CV le plus adapté + adaptation nécessaire.
    """
    con = get_db()
    cvs = con.execute("SELECT * FROM cv_base").fetchall()
    con.close()

    texte = (texte_offre + " " + entreprise).lower()

    scores = []
    for cv in cvs:
        score = 0
        mots_cles = json.loads(cv["mots_cles"])
        entreprises = json.loads(cv["entreprises"])

        # Score mots-clés
        for mot in mots_cles:
            if mot.lower() in texte:
                score += 2

        # Score entreprise directe
        for ent in entreprises:
            if ent.lower() in texte or (entreprise and ent.lower() in entreprise.lower()):
                score += 10

        scores.append({
            "code": cv["code"],
            "categorie": cv["categorie"],
            "titre": cv["titre"],
            "fichier": cv["fichier"],
            "accroche": cv["accroche"],
            "projets": json.loads(cv["projets"]),
            "score": score
        })

    scores.sort(key=lambda x: x["score"], reverse=True)
    meilleur = scores[0]
    second = scores[1] if len(scores) > 1 else None

    # Déterminer si adaptation nécessaire
    adaptation = _analyser_adaptation(texte_offre, meilleur["code"])

    return {
        "recommandation": meilleur,
        "alternative": second,
        "adaptation": adaptation,
        "cv_ats": "CV_de_base_Vanelle_ATS.pdf"
    }


def _analyser_adaptation(texte_offre: str, code_cv: str) -> dict:
    """
    Analyse si le CV recommandé nécessite des adaptations.
    """
    texte = texte_offre.lower()
    adaptations = []

    # Détection technologies spécifiques mentionnées dans l'offre
    techs_specifiques = {
        "ros": "Mentionner le projet esieabot (contrôle robot via MCP) + ROS2 dans compétences",
        "linux embarqué": "Ajouter Linux embarqué dans compétences (Raspberry Pi OS)",
        "docker": "Mentionner AlternanceAI (Docker dans stack) + compétence Docker",
        "qt": "Si développement Qt/QML → adapter CV6 avec mention architecture MVC",
        "fpga": "Ajouter FPGA dans compétences section microcontrôleurs",
        "freertos": "Mentionner RTOS/FreeRTOS dans projets STM32",
        "vhdl": "Compétence FPGA/VHDL à mettre en avant",
        "autosar": "Adapter accroche avec mention AUTOSAR",
        "can": "Protocole CAN déjà présent — bien le mettre en évidence",
    }

    for tech, conseil in techs_specifiques.items():
        if tech in texte:
            adaptations.append(conseil)

    # Longueur de l'offre → analyse possible
    if len(texte_offre) > 200:
        adaptations.append("L'offre est détaillée — adapte l'accroche avec 2-3 mots-clés extraits directement de l'offre")

    return {
        "necessaire": len(adaptations) > 0,
        "points": adaptations if adaptations else ["Aucune adaptation nécessaire — CV prêt à l'emploi ✅"]
    }


# ─── Routes Flask ─────────────────────────────────────────────────────────────
@cv_module_bp.route("/cvs")
def page_cvs():
    con = get_db()
    rows = con.execute("SELECT * FROM cv_base ORDER BY id").fetchall()
    con.close()
    cvs = []
    for cv in rows:
        d = dict(cv)
        try: d["entreprises_list"] = json.loads(d.get("entreprises") or "[]")
        except Exception: d["entreprises_list"] = []
        try: d["mots_cles_list"] = json.loads(d.get("mots_cles") or "[]")
        except Exception: d["mots_cles_list"] = []
        cvs.append(d)
    return render_template("cvs.html", cvs=cvs)


@cv_module_bp.route("/api/cvs")
def api_lister_cvs():
    con = get_db()
    cvs = con.execute("SELECT * FROM cv_base ORDER BY id").fetchall()
    con.close()
    result = []
    for cv in cvs:
        d = dict(cv)
        d["entreprises"] = json.loads(d["entreprises"])
        d["mots_cles"] = json.loads(d["mots_cles"])
        d["projets"] = json.loads(d["projets"])
        result.append(d)
    return jsonify(result)


@cv_module_bp.route("/api/cvs/recommander", methods=["POST"])
def api_recommander():
    data = request.json or {}
    texte_offre = data.get("texte_offre", "")
    entreprise = data.get("entreprise", "")
    result = recommander_cv(texte_offre, entreprise)
    return jsonify(result)
