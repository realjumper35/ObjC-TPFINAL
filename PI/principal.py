import threading
import time
from dataclasses import asdict, fields

from flask import Flask, jsonify, render_template, request

from materiel import Manette, TableauDeBord
from simulation import Mission, Parametres

PERIODE = 0.05
DUREE_APPUI_LONG = 3.0
DUREE_DECOMPTE = 3.0
ZONE_MORTE = 2.0
ANGLE_MAX = 45.0
SENS_MANETTE = -1


class Controleur:
    def __init__(self, manette, tableau):
        self.manette = manette
        self.tableau = tableau
        self.verrou = threading.Lock()
        self.etat = "attente"
        self.mission = None
        self.historique = []
        self.i2c_ok = True
        self.debut_appui = None
        self.debut_decompte = None
        self.angles_calibration = []
        self.decalage = 0.0
        self.attendre_relachement = False

    def demarrer(self, params):
        if self.etat not in ("attente", "terminee"):
            return False
        self.mission = Mission(params)
        self.etat = "decompte"
        self.debut_decompte = time.monotonic()
        self.angles_calibration = []
        return True

    def abandonner(self):
        if self.etat not in ("decompte", "en_cours", "pause"):
            return False
        self.mission.abandonner()
        self._terminer()
        return True

    def _terminer(self):
        self.etat = "terminee"
        self.attendre_relachement = True
        m = self.mission
        self.historique.append({
            "numero": len(self.historique) + 1,
            "heure": time.strftime("%H:%M:%S"),
            "resultat": m.resultat, "raison": m.raison, "score": m.score,
        })

    def tour(self, lecture, maintenant):
        if lecture is None:
            self.i2c_ok = False
            if self.etat == "en_cours":
                self.etat = "pause"
            self._mettre_a_jour_tableau(maintenant)
            return
        self.i2c_ok = True
        if self.etat == "pause":
            self.etat = "en_cours"

        angle, bouton = lecture

        if self.etat in ("attente", "terminee"):
            if self.attendre_relachement:
                if not bouton:
                    self.attendre_relachement = False
            elif bouton:
                if self.debut_appui is None:
                    self.debut_appui = maintenant
                elif maintenant - self.debut_appui >= DUREE_APPUI_LONG:
                    self.debut_appui = None
                    self.demarrer(Parametres())
            else:
                self.debut_appui = None

        elif self.etat == "decompte":
            # calibration : angle moyen de la manette au repos
            self.angles_calibration.append(angle)
            if maintenant - self.debut_decompte >= DUREE_DECOMPTE:
                self.decalage = sum(self.angles_calibration) / len(self.angles_calibration)
                self.etat = "en_cours"

        elif self.etat == "en_cours":
            a = SENS_MANETTE * (angle - self.decalage)
            if abs(a) < ZONE_MORTE:
                a = 0.0
            a = max(-ANGLE_MAX, min(ANGLE_MAX, a))
            self.mission.pas(PERIODE, a, bouton)
            if self.mission.resultat:
                self._terminer()

        self._mettre_a_jour_tableau(maintenant)

    def _mettre_a_jour_tableau(self, maintenant):
        clignote = (maintenant * 2) % 2 < 1
        t = self.tableau
        if self.etat == "attente":
            t.afficher(" ")
            t.couleur(0, 0, 1 if self.debut_appui else 0)
        elif self.etat == "decompte":
            ecoule = maintenant - self.debut_decompte
            t.afficher(str(max(1, 3 - int(ecoule))))
            t.couleur(1 if (ecoule % 1) < 0.5 else 0, 0, 0)
        elif self.etat == "en_cours":
            t.afficher(self.mission.chiffre_carburant())
            trop_rapide = -self.mission.vy > self.mission.p.vitesse_seuil
            t.couleur(1, 0, 0) if trop_rapide else t.couleur(0, 1, 0)
        elif self.etat == "pause":
            t.afficher("-")
            t.couleur(0, 0, 1 if clignote else 0)
        elif self.etat == "terminee":
            r = self.mission.resultat
            if r == "succès":
                t.couleur(0, 1 if clignote else 0, 0)
            elif r == "échec":
                t.couleur(1 if clignote else 0, 0, 0)
            else:
                t.couleur(0, 0, 1)

    def etat_json(self):
        m = self.mission
        return {
            "etat": self.etat,
            "i2c_ok": self.i2c_ok,
            "mission": m.etat() if m else None,
            "trajectoire": m.trajectoire[::4] if m else [],
            "historique": self.historique,
        }

    def lignes_lcd(self):
        m = self.mission
        if self.etat == "attente":
            if self.debut_appui:
                return "Mission spatiale", "Maintenez..."
            return "Mission spatiale", "Appui 3s=depart"
        if self.etat == "decompte":
            reste = max(1, 3 - int(time.monotonic() - self.debut_decompte))
            return "Pret au depart", f"       {reste}"
        if self.etat == "pause":
            return "PAUSE", "Manette perdue"
        if self.etat == "en_cours":
            return f"A:{m.y:3.0f} Vy:{m.vy:+5.1f}", self._mini_carte(m)
        if m.resultat == "succès":
            return "SUCCES !", f"Ecart: {m.score:.1f} m"
        if m.resultat == "échec":
            return "ECHEC", m.raison
        return "Mission", "abandonnee"

    @staticmethod
    def _mini_carte(m):
        # 16 cases pour toute la largeur de la zone : X = cible, ^ = navette, * = les deux
        demi = m.p.largeur_zone / 2
        def case(x):
            return max(0, min(15, int((x + demi) / m.p.largeur_zone * 16)))
        ligne = ["."] * 16
        c_cible, c_nav = case(m.cible_x), case(m.x)
        ligne[c_cible] = "X"
        ligne[c_nav] = "*" if c_nav == c_cible else "^"
        return "".join(ligne)


def boucle_de_controle(ctrl):
    while True:
        debut = time.monotonic()
        lecture = ctrl.manette.lire()
        with ctrl.verrou:
            ctrl.tour(lecture, debut)
        time.sleep(max(0.0, PERIODE - (time.monotonic() - debut)))


app = Flask(__name__)
ctrl = None


@app.route("/")
def page():
    return render_template("index.html", defauts=asdict(Parametres()))


@app.route("/api/etat")
def api_etat():
    with ctrl.verrou:
        return jsonify(ctrl.etat_json())


@app.route("/api/lcd")
def api_lcd():
    with ctrl.verrou:
        l1, l2 = ctrl.lignes_lcd()
    return f"{l1[:16]}\n{l2[:16]}", 200, {"Content-Type": "text/plain; charset=ascii"}


@app.route("/api/demarrer", methods=["POST"])
def api_demarrer():
    donnees = request.get_json(silent=True) or {}
    valeurs = {}
    for champ in fields(Parametres):
        if champ.name in donnees:
            try:
                v = float(donnees[champ.name])
            except (TypeError, ValueError):
                return jsonify(erreur=f"{champ.name} doit être un nombre"), 400
            if not (0 < v < 10000):
                return jsonify(erreur=f"{champ.name} doit être positif"), 400
            valeurs[champ.name] = v
    params = Parametres(**valeurs)
    if params.poussee <= params.gravite:
        return jsonify(erreur="La poussée doit dépasser la gravité"), 400
    with ctrl.verrou:
        ok = ctrl.demarrer(params)
    return (jsonify(ok=True), 200) if ok else (jsonify(erreur="Une mission est déjà en cours"), 409)


@app.route("/api/abandonner", methods=["POST"])
def api_abandonner():
    with ctrl.verrou:
        ok = ctrl.abandonner()
    return (jsonify(ok=True), 200) if ok else (jsonify(erreur="Aucune mission en cours"), 409)


if __name__ == "__main__":
    ctrl = Controleur(Manette(), TableauDeBord())
    threading.Thread(target=boucle_de_controle, args=(ctrl,), daemon=True).start()
    # pas de debug=True : il relance le programme, donc deux boucles sur le même matériel
    app.run(host="0.0.0.0", port=5000, debug=False, threaded=True)
