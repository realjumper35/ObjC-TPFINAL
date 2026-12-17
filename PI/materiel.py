from smbus2 import SMBus, i2c_msg
from gpiozero import RGBLED, LED

ADRESSE_ESP32 = 0x42

SEGMENTS = {"a": 23, "b": 18, "c": 20, "d": 16, "e": 12, "f": 24, "g": 25}

SYMBOLES = {"F": "aefg", "9": "abcdfg", "8": "abcdefg", "7": "abc", "6": "acdefg",
            "5": "acdfg", "4": "bcfg", "3": "abcdg", "2": "abdeg", "1": "bc",
            "0": "abcdef", "-": "g", " ": ""}


class Manette:
    def __init__(self):
        self.bus = SMBus(1)

    def lire(self):
        try:
            lecture = i2c_msg.read(ADRESSE_ESP32, 3)
            self.bus.i2c_rdwr(lecture)
            octets = bytes(list(lecture))
            if octets[2] & 0b10:
                return None
            angle = int.from_bytes(octets[0:2], "little", signed=True) / 10
            return angle, bool(octets[2] & 0b01)
        except OSError:
            return None


class TableauDeBord:
    def __init__(self):
        self.del_rgb = RGBLED(red=5, green=6, blue=13, active_high=False, pwm=False)
        self.segments = {nom: LED(gpio, active_high=False) for nom, gpio in SEGMENTS.items()}
        self._symbole = None
        self._couleur = None

    def afficher(self, symbole):
        if symbole == self._symbole:
            return
        self._symbole = symbole
        a_allumer = SYMBOLES.get(symbole, "")
        for nom, seg in self.segments.items():
            seg.on() if nom in a_allumer else seg.off()

    def couleur(self, rouge, vert, bleu):
        if (rouge, vert, bleu) == self._couleur:
            return
        self._couleur = (rouge, vert, bleu)
        self.del_rgb.color = (rouge, vert, bleu)
