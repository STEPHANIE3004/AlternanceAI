"""
AlternanceAI — Notificateur de relances et entretiens.
Fonctionne en cross-platform (Windows / macOS / Linux).
"""

import time
import datetime
import sqlite3
import os
import sys

# ---------- Chemin DB dynamique ----------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE_DIR, "data", "alternance.db")


# ---------- Notification cross-platform ----------
def popup(titre: str, message: str):
    """Affiche une notification système selon la plateforme."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, message, titre, 0x40)
            return
        except Exception:
            pass

    if sys.platform == "darwin":
        try:
            os.system(
                f'osascript -e \'display notification "{message}" '
                f'with title "{titre}"\''
            )
            return
        except Exception:
            pass

    # Linux — essaie notify-send, sinon affiche dans la console
    try:
        os.system(f'notify-send "{titre}" "{message}"')
    except Exception:
        print(f"[{titre}] {message}")


# ---------- Vérifications ----------
def verifier():
    """Vérifie les relances dues et entretiens proches."""
    if not os.path.exists(DB):
        return

    try:
        con = sqlite3.connect(DB)
        con.row_factory = sqlite3.Row

        # Relances dues (candidatures envoyées depuis + de 14 jours sans relance)
        relances = con.execute("""
            SELECT entreprise, poste FROM candidatures
            WHERE statut IN ('Envoyée', 'En attente')
              AND date(date_postule, '+14 days') <= date('now')
              AND (date_relance1 IS NULL OR date_relance1 = '')
        """).fetchall()

        # Entretiens dans les 2 prochains jours
        entretiens = con.execute("""
            SELECT entreprise, poste, date_entretien FROM candidatures
            WHERE statut = 'Entretien planifié'
              AND date_entretien IS NOT NULL
              AND date_entretien != ''
        """).fetchall()

        con.close()

        for r in relances:
            popup(
                "AlternanceAI — Relance due !",
                f"Relance a envoyer :\n\n"
                f"{r['entreprise']} — {r['poste']}\n\n"
                f"Ouvre AlternanceAI pour generer le mail.",
            )

        aujourd_hui = datetime.date.today()
        for e in entretiens:
            try:
                date_e = datetime.date.fromisoformat(e["date_entretien"])
                jours = (date_e - aujourd_hui).days
                if 0 <= jours <= 2:
                    popup(
                        "AlternanceAI — Entretien proche !",
                        f"Entretien dans {jours} jour(s) :\n\n"
                        f"{e['entreprise']} — {e['poste']}\n\n"
                        f"Prepare ta fiche memo !",
                    )
            except ValueError:
                pass

    except Exception as ex:
        print(f"[AlternanceAI notifier] Erreur : {ex}")


# ---------- Boucle principale ----------
def main():
    """Boucle toutes les 5 min, vérifie une fois par heure entre 8h et 20h."""
    print("AlternanceAI notifier demarre...")
    heure_derniere = -1
    while True:
        heure = datetime.datetime.now().hour
        if heure != heure_derniere and 8 <= heure <= 20:
            verifier()
            heure_derniere = heure
        time.sleep(300)


if __name__ == "__main__":
    main()
