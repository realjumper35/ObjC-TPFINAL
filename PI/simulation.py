import math
import random
from dataclasses import dataclass, asdict


@dataclass
class Parametres:
    gravite: float = 1.6                 # m/s²
    hauteur_depart: float = 100.0        # m
    carburant: float = 150.0
    vitesse_max_ascension: float = 10.0  # m/s
    vitesse_max_descente: float = 20.0
    vitesse_max_laterale: float = 10.0
    vitesse_seuil: float = 3.0
    ralentissement: float = 0.5          # m/s²
    poussee: float = 4.0                 # m/s², doit dépasser la gravité
    consommation: float = 5.0            # unités par seconde de poussée
    largeur_zone: float = 200.0          # m, de -100 à +100


class Mission:
    def __init__(self, params):
        self.p = params
        demi = params.largeur_zone / 2
        self.cible_x = random.uniform(-0.6 * demi, 0.6 * demi)
        self.x, self.y = 0.0, params.hauteur_depart
        self.vx, self.vy = 0.0, 0.0
        self.carburant = params.carburant
        self.resultat = None
        self.raison = ""
        self.score = None
        self.trajectoire = [(self.x, self.y)]
        self.angle = 0.0
        self.pousse = False

    def pas(self, dt, angle_deg, propulseurs):
        if self.resultat:
            return

        # la poussée suit l'axe de la navette : sin → horizontal, cos → vertical
        ax, ay = 0.0, -self.p.gravite
        self.angle = angle_deg
        self.pousse = propulseurs and self.carburant > 0
        if self.pousse:
            theta = math.radians(angle_deg)
            ax += self.p.poussee * math.sin(theta)
            ay += self.p.poussee * math.cos(theta)
            self.carburant = max(0.0, self.carburant - self.p.consommation * dt)

        # Euler : la vitesse d'abord, la position ensuite
        self.vx += ax * dt
        self.vy += ay * dt

        frein = self.p.ralentissement * dt
        if abs(self.vx) <= frein:
            self.vx = 0.0
        else:
            self.vx -= math.copysign(frein, self.vx)

        self.vx = max(-self.p.vitesse_max_laterale, min(self.p.vitesse_max_laterale, self.vx))
        self.vy = max(-self.p.vitesse_max_descente, min(self.p.vitesse_max_ascension, self.vy))

        self.x += self.vx * dt
        self.y += self.vy * dt
        self.trajectoire.append((round(self.x, 1), round(self.y, 1)))

        self._verifier_fin()

    def _verifier_fin(self):
        demi = self.p.largeur_zone / 2
        if self.y <= 0:
            self.y = 0.0
            if abs(self.vy) <= self.p.vitesse_seuil:
                self.resultat = "succès"
                self.score = round(abs(self.x - self.cible_x), 1)
            else:
                self.resultat, self.raison = "échec", "trop rapide"
        elif abs(self.x) > demi:
            self.resultat, self.raison = "échec", "sortie de zone"
        elif self.y > 1.5 * self.p.hauteur_depart:
            self.resultat, self.raison = "échec", "trop haut"

    def abandonner(self):
        if not self.resultat:
            self.resultat = "abandon"

    def chiffre_carburant(self):
        if self.carburant >= self.p.carburant:
            return "F"
        # arrondi vers le haut : 0 seulement quand le réservoir est vide
        return str(min(9, math.ceil(self.carburant / self.p.carburant * 10)))

    def etat(self):
        return {
            "x": round(self.x, 1), "y": round(self.y, 1),
            "vx": round(self.vx, 1), "vy": round(self.vy, 1),
            "carburant": round(self.carburant, 1),
            "chiffre_carburant": self.chiffre_carburant(),
            "cible_x": round(self.cible_x, 1),
            "angle": round(self.angle, 1), "pousse": self.pousse,
            "resultat": self.resultat, "raison": self.raison, "score": self.score,
            "parametres": asdict(self.p),
        }


if __name__ == "__main__":
    m = Mission(Parametres())
    t, dt = 0.0, 0.05
    while m.resultat is None and t < 300:
        m.pas(dt, 0.0, propulseurs=(m.vy < -2.0))
        t += dt
    print(f"Fin après {t:.1f} s : {m.resultat} {m.raison} score={m.score} "
          f"carburant restant={m.carburant:.1f} ({m.chiffre_carburant()})")
