#include <WiFi.h>
#include <WiFiMulti.h>
#include <HTTPClient.h>
#include <ESPmDNS.h>
#include <Wire.h>
#include <LiquidCrystal_I2C.h>
#include <math.h>
#include "secrets.h"

WiFiMulti wifiMulti;
const char* NOM_PI = "pi-yl";
const IPAddress IP_PI_MAISON(192, 168, 0, 81);
const IPAddress IP_PI_LABO(172, 31, 99, 176);
const int PORT_FLASK = 5000;
const int PERIODE_GET_MS = 150;

const uint8_t MPU_ADDR         = 0x68;
const uint8_t REG_PWR_MGMT_1   = 0x6B;
const uint8_t REG_ACCEL_XOUT_H = 0x3B;
const uint8_t ADRESSE_LCD      = 0x27;
const uint8_t ADRESSE_ESCLAVE  = 0x42;
const int PIN_BOUTON = 23;
const int PIN_SDA_PI = 18;
const int PIN_SCL_PI = 19;

LiquidCrystal_I2C lcd(ADRESSE_LCD, 16, 2);

// bits 0-15 : angle x10, bit 16 : bouton, bit 17 : erreur MPU
volatile uint32_t etatManette = 0;

SemaphoreHandle_t verrouTexte;
char ligne1[17] = "Connexion WiFi";
char ligne2[17] = "...";
volatile bool texteChange = true;

void surDemande() {
  uint32_t e = etatManette;
  uint8_t trame[3] = { (uint8_t)(e & 0xFF), (uint8_t)((e >> 8) & 0xFF), (uint8_t)((e >> 16) & 0xFF) };
  Wire1.write(trame, 3);
}

bool ecrireRegistre(uint8_t reg, uint8_t valeur) {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(reg);
  Wire.write(valeur);
  return Wire.endTransmission() == 0;
}

bool lireAccel(int16_t &ax, int16_t &ay, int16_t &az) {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(REG_ACCEL_XOUT_H);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(MPU_ADDR, (uint8_t)6) != 6) return false;
  uint8_t b[6];
  for (int i = 0; i < 6; i++) b[i] = Wire.read();
  ax = (int16_t)((b[0] << 8) | b[1]);
  ay = (int16_t)((b[2] << 8) | b[3]);
  az = (int16_t)((b[4] << 8) | b[5]);
  return true;
}

void ecrireLignes(const String& l1, const String& l2) {
  xSemaphoreTake(verrouTexte, portMAX_DELAY);
  snprintf(ligne1, sizeof(ligne1), "%s", l1.c_str());
  snprintf(ligne2, sizeof(ligne2), "%s", l2.c_str());
  texteChange = true;
  xSemaphoreGive(verrouTexte);
}

void tacheReseau(void* param) {
  IPAddress ipPi;
  int echecs = 0;
  bool mdnsDemarre = false;
  for (;;) {
    if (wifiMulti.run(5000) != WL_CONNECTED) {
      Serial.printf("WiFi statut = %d\n", WiFi.status());
      ecrireLignes("Signal WiFi", "perdu...");
      ipPi = IPAddress();
      vTaskDelay(pdMS_TO_TICKS(1000));
      continue;
    }
    if (!mdnsDemarre) {
      mdnsDemarre = MDNS.begin("esp32-manette");
      Serial.printf("WiFi connecte a %s, IP %s\n", WiFi.SSID().c_str(), WiFi.localIP().toString().c_str());
    }
    if (ipPi == IPAddress()) {
      ipPi = MDNS.queryHost(NOM_PI, 2000);
      if (ipPi == IPAddress()) {
        ipPi = (WiFi.SSID() == WIFI_MAISON_SSID) ? IP_PI_MAISON : IP_PI_LABO;
      }
      Serial.printf("Pi : %s\n", ipPi.toString().c_str());
    }

    HTTPClient http;
    http.setConnectTimeout(300);
    http.setTimeout(300);
    http.begin("http://" + ipPi.toString() + ":" + String(PORT_FLASK) + "/api/lcd");
    int code = http.GET();
    if (code == 200) {
      String texte = http.getString();
      int saut = texte.indexOf('\n');
      ecrireLignes(texte.substring(0, saut), texte.substring(saut + 1));
      echecs = 0;
    } else if (++echecs >= 5) {
      ecrireLignes("Pi injoignable", "Verifier Flask");
      ipPi = IPAddress();
      echecs = 0;
    }
    http.end();
    vTaskDelay(pdMS_TO_TICKS(PERIODE_GET_MS)); É
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_BOUTON, INPUT);

  Wire.begin(21, 22);
  ecrireRegistre(REG_PWR_MGMT_1, 0x00);
  lcd.init();
  lcd.backlight();

  Wire1.onRequest(surDemande);
  Wire1.begin(ADRESSE_ESCLAVE, PIN_SDA_PI, PIN_SCL_PI, 100000);

  verrouTexte = xSemaphoreCreateMutex();
  WiFi.mode(WIFI_STA);
  wifiMulti.addAP(WIFI_MAISON_SSID, WIFI_MAISON_MDP);
  wifiMulti.addAP(WIFI_LABO_SSID, WIFI_LABO_MDP);

  xTaskCreatePinnedToCore(tacheReseau, "reseau", 8192, NULL, 1, NULL, 0);
}

void loop() {
  static unsigned long dernierMPU = 0, dernierReveil = 0;
  static int16_t angle10 = 0;
  static int echecsMPU = 0;

  // après une micro-coupure d'alimentation, le MPU redémarre en veille (valeurs figées)
  if (millis() - dernierReveil >= 1000) {
    dernierReveil = millis();
    ecrireRegistre(REG_PWR_MGMT_1, 0x00);
  }

  if (millis() - dernierMPU >= 50) {
    dernierMPU = millis();
    int16_t ax, ay, az;
    if (lireAccel(ax, ay, az)) {
      angle10 = (int16_t)(atan2((float)ay, (float)az) * 1800.0 / PI);
      echecsMPU = 0;
    } else {
      echecsMPU++;
    }
    uint32_t bouton = (digitalRead(PIN_BOUTON) == LOW) ? 1 : 0;
    uint32_t erreur = (echecsMPU >= 3) ? 1 : 0;
    etatManette = (uint16_t)angle10 | (bouton << 16) | (erreur << 17);
  }

  if (texteChange) {
    char l1[17], l2[17];
    xSemaphoreTake(verrouTexte, portMAX_DELAY);
    memcpy(l1, ligne1, sizeof(l1));
    memcpy(l2, ligne2, sizeof(l2));
    texteChange = false;
    xSemaphoreGive(verrouTexte);

    lcd.setCursor(0, 0);
    lcd.printf("%-16s", l1);
    lcd.setCursor(0, 1);
    lcd.printf("%-16s", l2);
  }
}
