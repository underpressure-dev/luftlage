/*
  E-Paper-Anzeige, Firmware für das TRMNL 7.5" (OG) DIY Kit
  (XIAO ESP32-S3 Plus, ePaper Driver Board EE04, Panel 800x480 UC8179)

  Ablauf
  - Holt das Bild vom eigenen Server:  GET /d/<GERAET>.bin?usb=..&have=<ETag>&bat=<Volt>
  - Antwort 304: nichts geändert, Panel bleibt unberührt.
  - Antwort 200 mit Kopfzeile X-Rect "x,y,w,h": nur dieses Rechteck kommt, das Panel
    aktualisiert nur diesen Bereich (Teil-Aktualisierung, etwa 0.3 s, kein Flackern).
  - Antwort 200 ohne X-Rect: ganzes Bild (48 000 Bytes), voller Neuaufbau.
  - Nach VOLL_ALLE Teil-Aktualisierungen ein voller Neuaufbau, damit sich keine
    Geisterbilder ansammeln.

  Strom
  - Am Netzteil (kurzes Intervall vom Server): bleibt wach, Bild im RAM, Teil-Aktualisierung.
  - Am Akku (langes Intervall): Tiefschlaf zwischen den Abrufen. Das Bild im RAM geht dabei
    verloren, deshalb fragt das Gerät nach dem Aufwachen das ganze Bild ab.

  Tasten (auf dem Board): D1 sofort aktualisieren, D2 Militärmodus ein/aus, D4 nächster Kontakt.

  WLAN einrichten (ohne Programmieren)
  - Findet das Gerät kein bekanntes WLAN, öffnet es ein eigenes WLAN "Luftlage-Einrichtung" und zeigt
    die Anleitung auf dem Display. Mit dem Handy verbinden, es erscheint eine Seite: WLAN wählen,
    Passwort eingeben, speichern. Die Serveradresse lässt sich dort ebenfalls ändern.
  - D1 beim Einschalten 3 Sekunden halten: Einrichtung erneut öffnen (anderes WLAN).
  - Zugangsdaten bleiben im Flash, auch ohne Strom. config.h liefert nur die Vorgaben.

  Benötigt: Bibliotheken Seeed_GFX (TFT_eSPI entfernen) und WiFiManager (tzapu), Board "XIAO_ESP32S3_PLUS",
  PSRAM "OPI PSRAM". driver.h liegt neben dieser Datei. Zugangsdaten in config.h
  (Vorlage config.example.h kopieren).
*/
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <WiFiManager.h>
#include <esp_sleep.h>
#include <HTTPUpdate.h>
#include <esp_task_wdt.h>
#include <esp_ota_ops.h>
#include "TFT_eSPI.h"
#include "config.h"
#include "bilder.h"   // Einrichtungsbild und Hinweis, von bauen.py erzeugt
#include "wurzeln.h"  // Stammzertifikate für HTTPS

#ifndef EPAPER_ENABLE
#error "driver.h fehlt oder ist falsch: BOARD_SCREEN_COMBO 502 und USE_XIAO_EPAPER_DISPLAY_BOARD_EE04"
#endif

// ------------------------------------------------------------------ Einstellungen
#ifndef FW_VERSION
#define FW_VERSION 1                                     // beim Bauen gesetzt (bauen.py), Minuten seit 1970
#endif
static const int      BREITE = 800, HOEHE = 480, ZEILE = BREITE / 8;
static const uint32_t BILD_BYTES = ZEILE * HOEHE;        // 48 000
static const uint32_t WACH_GRENZE_S = 300;               // kürzere Intervalle: wach bleiben
static const uint32_t FEHLER_PAUSE_S = 60;               // nach einem Fehler
static const char    *AP_NAME = "Luftlage-Einrichtung";  // eigenes WLAN für die Einrichtung
static const int      PORTAL_S = 300;                    // Einrichtung offen (läuft weiter, solange ein Handy verbunden ist)
static const int      WLAN_FEHLER_MAX = 3;               // so viele Abrufe ohne WLAN, dann Einrichtung öffnen
static const int      SERVER_FEHLER_MAX = 5;             // so viele Abrufe ohne Server, dann Hinweis zeigen
static const int      SERVER_WECHSEL = 10;               // so viele ohne Server: zur anderen bekannten Adresse wechseln
static const uint32_t WACHHUND_S = 90;                   // hängt etwas länger (Panel, Netz), startet das Gerät neu
static const uint32_t NEUSTART_NACH_S = 20UL * 3600;     // im Dauerbetrieb einmal täglich frisch starten (nachts)
static const int      UPDATE_VERSUCHE = 2;               // so oft pro angebotener Version, dann nicht mehr

// Board (Seeed-Wiki, Arduino Cookbook des Kits)
static const int TASTE_JETZT = D1, TASTE_MIL = D2, TASTE_WEITER = D4;
static const int AKKU_PIN = 1;       // GPIO1, BAT_ADC (Spannungsteiler 1:2)
static const int AKKU_EIN_PIN = 6;   // GPIO6, Messung nur während des Lesens ein

// ------------------------------------------------------------------ Panel
// Teil-Aktualisierung wie im ESPHome-Treiber für den UC8179: Der Controller vergleicht mit dem alten
// Bild in seinem Speicher. Darum bleibt er zwischen den Teil-Aktualisierungen in Bereitschaft
// (Spannung aus, Speicher bleibt) statt im Tiefschlaf, der den Speicher löscht. Wellenform aus dem
// Controller (OTP) über die Temperatur-Vorgabe 0x6E, Fenster exakt auf ganze Bytes.
class Panel : public EPaper {
  bool wach = false;   // Controller initialisiert, Speicher enthält das Bild auf dem Panel
 public:
  void schlafen() {    // vor dem Tiefschlaf des ESP und vor einem vollen Neuaufbau der Bibliothek
    if (!wach) return;
    writecommand(0x07); writedata(0xA5);
    wach = false;
  }
  void voll() {        // voller Neuaufbau über die Bibliothek (blinkt), danach schläft der Controller
    schlafen();
    update();
  }
  void teil(const uint8_t *alt, const uint8_t *neu, int x, int y, int w, int h) {
    if (!wach) {
      sleep();                     // Zustand der Bibliothek: schläft
      digitalWrite(TFT_RST, LOW); delay(10); digitalWrite(TFT_RST, HIGH); delay(10);
      CHECK_BUSY();
      EPD_INIT_FULL();             // Spannungen, Auflösung, Wellenform aus dem OTP
      wach = true;
    } else {
      writecommand(0x04); delay(100); CHECK_BUSY();   // Spannung ein
    }
    writecommand(0x50); writedata(0xA9); writedata(0x07);
    writecommand(0xE0); writedata(0x02);
    writecommand(0xE5); writedata(0x6E);                // Teil-Wellenform
    int x0 = x & ~7, x1 = (x + w - 1) | 7, y1 = y + h - 1;
    writecommand(0x91);
    writecommand(0x90);
    writedata(x0 >> 8); writedata(x0 & 0xFF); writedata(x1 >> 8); writedata(x1 & 0xFF);
    writedata(y >> 8); writedata(y & 0xFF); writedata(y1 >> 8); writedata(y1 & 0xFF);
    writedata(0x01);
    int b0 = x0 / 8, nb = (x1 + 1 - x0) / 8;
    writecommand(0x10);            // altes Bild (nach dem Neustart des Controllers nötig, sonst gleich)
    for (int r = y; r <= y1; r++) for (int i = 0; i < nb; i++) writedata(alt[r * 100 + b0 + i]);
    writecommand(0x13);            // neues Bild
    for (int r = y; r <= y1; r++) for (int i = 0; i < nb; i++) writedata(neu[r * 100 + b0 + i]);
    writecommand(0x12); delay(1); CHECK_BUSY();
    writecommand(0x92);
    writecommand(0x02); CHECK_BUSY();                 // Spannung aus, Speicher bleibt
  }
};

// ------------------------------------------------------------------ Zustand
Panel epaper;
RTC_DATA_ATTR char     rtcEtag[20] = "";     // überlebt den Tiefschlaf (Bild selbst nicht)
RTC_DATA_ATTR bool     rtcMilMode = false;
RTC_DATA_ATTR uint32_t rtcStarts = 0;
RTC_DATA_ATTR bool     rtcAnleitung = false;  // Einrichtungsbild steht auf dem Panel
RTC_DATA_ATTR int      rtcWlanFehler = 0;     // Abrufe in Folge ohne WLAN
RTC_DATA_ATTR int      rtcServerFehler = 0;   // Abrufe in Folge ohne Antwort vom Server
RTC_DATA_ATTR int16_t  rtcLive[4] = {0, 0, 0, 0}; // Statusfeld LIVE im Bild (x, y, w, h), vom Server gemeldet
RTC_DATA_ATTR bool     rtcOffline = false;    // dort steht gerade OFFLINE

static uint8_t *puffer = nullptr;   // Bildpuffer des Panels (Sprite von Seeed_GFX)
static bool     weissIstEins = true;  // Bitbedeutung im Puffer, beim Start gemessen
static bool     bildGueltig = false;  // Puffer zeigt, was auf dem Panel steht
static uint8_t *panelAlt = nullptr;   // genau das, was auf dem Panel steht (für saubere Übergänge)
static uint8_t *zwischen = nullptr;   // Zwischenstufen des Pixel-Übergangs
static bool     panelBekannt = false; // panelAlt stimmt mit dem Panel überein
enum { ABRUF_OK, ABRUF_KEIN_WLAN, ABRUF_SERVER };
static char     etag[20] = "";
static long     fwAngeboten = 0;      // Firmware-Version, die der Server anbietet
static bool     neustartFaellig = false;  // nach dem nächtlichen Neuaufbau einmal neu starten
static uint32_t intervallS = 60;
static String   serverUrl;                // aus dem Flash, Vorgabe SERVER aus config.h
static String   geraet;                   // Gerätename auf dem Server, Vorgabe GERAET
static String   schluessel;               // Geräteschlüssel für den Zugriff von aussen (leer im Heimnetz)
#ifndef SCHLUESSEL
#define SCHLUESSEL ""
#endif
static Preferences prefs;

// ------------------------------------------------------------------ Hilfen
// Server und eingebaute Bilder: 1 = weiss. Hat der Puffer die andere Bedeutung, Bits umdrehen.
static inline uint8_t wandeln(uint8_t b) { return weissIstEins ? b : (uint8_t)~b; }

// ------------------------------------------------------------------ Wachhund und Rückfall
// Neue Firmware gilt erst als gut, wenn sie einmal erfolgreich ein Bild geholt hat. Startet sie vorher
// neu (Absturz, Wachhund), kehrt der Bootloader zur vorherigen Version zurück.
extern "C" bool verifyRollbackLater() { return true; }

static void firmwareBestaetigen() {
  static bool erledigt = false;
  if (erledigt) return;
  esp_ota_img_states_t zustand;
  if (esp_ota_get_state_partition(esp_ota_get_running_partition(), &zustand) == ESP_OK &&
      zustand == ESP_OTA_IMG_PENDING_VERIFY) {
    esp_ota_mark_app_valid_cancel_rollback();
    Serial.println("Firmware bestaetigt");
  }
  erledigt = true;
}

static void wachhundStart() {
  esp_task_wdt_config_t k = {.timeout_ms = WACHHUND_S * 1000, .idle_core_mask = 0, .trigger_panic = true};
  if (esp_task_wdt_reconfigure(&k) != ESP_OK) esp_task_wdt_init(&k);
  esp_task_wdt_add(NULL);
}
static inline void wachhund() { esp_task_wdt_reset(); }

static float akkuVolt() {
  pinMode(AKKU_EIN_PIN, OUTPUT);
  digitalWrite(AKKU_EIN_PIN, HIGH);
  delay(10);
  analogReadResolution(12);
  analogSetPinAttenuation(AKKU_PIN, ADC_11db);
  uint32_t summe = 0;
  for (int i = 0; i < 16; i++) summe += analogRead(AKKU_PIN);
  digitalWrite(AKKU_EIN_PIN, LOW);
  return (summe / 16.0f) / 4095.0f * 3.6f * 2.0f * 0.968f;   // Faktor laut Seeed-Wiki
}

// Netzteil oder Akku: Lädt der Akku (über 4.12 V) oder fehlt er (unter 2.5 V), hängt das Gerät am USB.
static bool amNetz(float v) { return v > 4.12f || v < 2.5f; }

static bool wlanVerbinden() {
  if (WiFi.status() == WL_CONNECTED) return true;
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(true);   // Modem schläft zwischen den Abrufen
  WiFi.begin();                                   // zuletzt eingerichtetes WLAN (im Flash)
  for (int i = 0; i < 100 && WiFi.status() != WL_CONNECTED; i++) delay(100);
#ifdef WLAN_NAME
  if (WiFi.status() != WL_CONNECTED && strlen(WLAN_NAME)) {   // Vorgabe aus config.h
    WiFi.begin(WLAN_NAME, WLAN_PASSWORT);
    for (int i = 0; i < 100 && WiFi.status() != WL_CONNECTED; i++) delay(100);
  }
#endif
  Serial.printf("WLAN: %s, IP %s\n", WiFi.status() == WL_CONNECTED ? "verbunden" : "nicht verbunden", WiFi.localIP().toString().c_str());
  return WiFi.status() == WL_CONNECTED;
}

// ------------------------------------------------------------------ Anzeige
// Voller Neuaufbau (das Panel blinkt einmal): nach dem Start und einmal nachts, hält das Bild sauber.
static void vollNeu() {
  epaper.voll();
  if (panelAlt) memcpy(panelAlt, puffer, BILD_BYTES);
  panelBekannt = panelAlt != nullptr;
}

// Bayer-Raster: welche Punkte eines Bytes in Stufe "schwelle" (1..16) schon das neue Bild zeigen
static uint8_t rasterMaske(int zeile, int schwelle) {
  static const uint8_t B[4][4] = {{0, 8, 2, 10}, {12, 4, 14, 6}, {3, 11, 1, 9}, {15, 7, 13, 5}};
  uint8_t m = 0;
  for (int k = 0; k < 8; k++)
    if (B[zeile & 3][k & 3] < schwelle) m |= 0x80 >> k;
  return m;
}

// Rechteck aus dem Puffer aufs Panel bringen. Grosse Wechsel als Pixel-Übergang in Rasterstufen:
// das neue Bild löst sich ein, ohne schwarzes Blinken.
static void zeigen(int x, int y, int w, int h) {
  if (!panelBekannt || !zwischen) { vollNeu(); return; }
  long flaeche = (long)w * h;
  int stufen = 1;   // direkt umschalten: Zwischenstufen wirken auf dem Panel sandig
  int b0 = x / 8, b1 = (x + w) / 8;
  for (int s = 1; s <= stufen; s++) {
    int schwelle = s * 16 / stufen;
    for (int r = y; r < y + h; r++) {
      uint8_t m = rasterMaske(r, schwelle);
      for (int i = b0; i < b1; i++) {
        size_t k = (size_t)r * ZEILE + i;
        zwischen[k] = (panelAlt[k] & ~m) | (puffer[k] & m);
      }
    }
    epaper.teil(panelAlt, zwischen, x, y, w, h);
    for (int r = y; r < y + h; r++) memcpy(panelAlt + (size_t)r * ZEILE + b0, zwischen + (size_t)r * ZEILE + b0, b1 - b0);
  }
}

// Einrichtungsbild (Lagekarte, Hornet, Anleitung), fest in der Firmware: geht auch ohne Server
static void anleitungZeigen() {
  Serial.println("Einrichtung offen: WLAN Luftlage-Einrichtung");
  if (rtcAnleitung) return;   // steht schon da (Neustart im Einrichtungsmodus): nicht nochmals zeichnen
  for (uint32_t i = 0; i < BILD_BYTES; i++) puffer[i] = wandeln(pgm_read_byte(EINRICHTUNG_BILD + i));
  zeigen(0, 0, BREITE, HOEHE);
  rtcAnleitung = true;
  bildGueltig = false;
}

// Selbstdiagnose: Abruf fehlgeschlagen (kein WLAN oder Server stumm). Wo im Bild LIVE steht, setzt das Gerät
// selbst OFFLINE ein, damit das stehende Bild nicht Aktualität vortäuscht. Nur wenn das Gerät wach ist und
// weiss, was auf dem Panel steht (am Netz); nach dem Tiefschlaf ginge es nur mit einem vollen Neuaufbau.
static void offlineZeigen() {
  if (rtcOffline || rtcLive[2] != OFFLINE_W || rtcLive[3] != OFFLINE_H || !panelBekannt) return;
  int x = rtcLive[0], y = rtcLive[1], nb = OFFLINE_W / 8;
  for (int r = 0; r < OFFLINE_H; r++)
    for (int i = 0; i < nb; i++)
      puffer[(size_t)(y + r) * ZEILE + x / 8 + i] = wandeln(pgm_read_byte(OFFLINE_BILD + r * nb + i));
  zeigen(x, y, OFFLINE_W, OFFLINE_H);
  rtcOffline = true;
  bildGueltig = false;        // nächster Erfolg holt das ganze Bild und ersetzt OFFLINE durch LIVE
  Serial.println("Statusfeld: OFFLINE");
}

// Kleiner Hinweis unten rechts, wenn das WLAN steht, der Server aber nicht antwortet
static void hinweisZeigen() {
  int nb = HINWEIS_W / 8;
  for (int r = 0; r < HINWEIS_H; r++)
    for (int i = 0; i < nb; i++)
      puffer[(size_t)(HINWEIS_Y + r) * ZEILE + HINWEIS_X / 8 + i] = wandeln(pgm_read_byte(HINWEIS_BILD + r * nb + i));
  zeigen(HINWEIS_X, HINWEIS_Y, HINWEIS_W, HINWEIS_H);
  bildGueltig = false;        // nächster Erfolg holt das ganze Bild und ersetzt den Hinweis
}

// Einrichtungsseite (eigener Zugangspunkt). Rückgabe: true, wenn danach ein WLAN verbunden ist.
static bool einrichten(bool erzwingen) {
  WiFiManager wm;
  wm.setConfigPortalTimeout(PORTAL_S);
  wm.setTitle("Luftlage");
  WiFiManagerParameter feldServer("server", "Serveradresse (z. B. http://192.168.1.20:8090)", serverUrl.c_str(), 120);
  WiFiManagerParameter feldGeraet("geraet", "Geraetename", geraet.c_str(), 32);
  WiFiManagerParameter feldSchluessel("schluessel", "Geraeteschluessel (nur fuer Zugriff von aussen)", schluessel.c_str(), 64);
  wm.addParameter(&feldServer);
  wm.addParameter(&feldGeraet);
  wm.addParameter(&feldSchluessel);
  wm.setAPCallback([](WiFiManager *) { anleitungZeigen(); });
  esp_task_wdt_delete(NULL);
  bool ok = erzwingen ? wm.startConfigPortal(AP_NAME) : wm.autoConnect(AP_NAME);
  esp_task_wdt_add(NULL);
  Serial.printf("Einrichtung beendet: %s\n", ok ? "WLAN verbunden" : "abgelaufen");
  String neu = String(feldServer.getValue());
  neu.trim();
  while (neu.endsWith("/")) neu.remove(neu.length() - 1);
  if (neu.length() && neu != serverUrl) {
    serverUrl = neu;
    prefs.putString("server", serverUrl);
  }
  String g = String(feldGeraet.getValue());
  g.trim();
  if (g.length() && g != geraet) {
    geraet = g;
    prefs.putString("geraet", geraet);
  }
  String k = String(feldSchluessel.getValue());
  k.trim();
  if (k != schluessel) {
    schluessel = k;
    prefs.putString("schluessel", schluessel);
  }
  return ok;
}

// http (nur im Heimnetz) oder https; bei https wird das Zertifikat gegen die Stammzertifikate in
// wurzeln.h geprüft, auch für Firmware-Updates. Eine fremde Gegenstelle wird abgewiesen.
static WiFiClient *klientFuer(const String &url) {
  static WiFiClient klar;
  static WiFiClientSecure sicher;
  if (url.startsWith("https://")) {
    sicher.setCACert(WURZELN);
    return &sicher;
  }
  return &klar;
}

// Liest genau n Bytes aus dem Datenstrom (mit Zeitlimit)
static bool lesen(WiFiClient *s, uint8_t *ziel, size_t n) {
  size_t got = 0;
  uint32_t t0 = millis();
  while (got < n && millis() - t0 < 15000) {
    wachhund();
    int avail = s->available();
    if (avail > 0) {
      got += s->readBytes(ziel + got, min((size_t)avail, n - got));
      t0 = millis();
    } else {
      delay(2);
    }
  }
  return got == n;
}


static void tasteSenden(const char *aktion, const char *wert) {
  if (!wlanVerbinden()) return;
  HTTPClient http;
  String url = serverUrl + "/api/control/" + geraet;
  http.begin(*klientFuer(url), url);
  http.addHeader("Content-Type", "application/json");
  if (schluessel.length()) http.addHeader("X-Key", schluessel);
  String body = String("{\"action\":\"") + aktion + "\"" + (wert ? String(",\"value\":") + wert : String("")) + "}";
  http.POST(body);
  http.end();
}

// ------------------------------------------------------------------ Abruf und Anzeige
// Rückgabe: ABRUF_OK (auch 304), ABRUF_KEIN_WLAN oder ABRUF_SERVER
static int abrufen(bool netz, float volt) {
  if (!wlanVerbinden()) return ABRUF_KEIN_WLAN;
  HTTPClient http;
  String url = serverUrl + "/d/" + geraet + ".bin?usb=" + (netz ? "1" : "0") + "&bat=" + String(volt, 2) +
               "&fw=" + String((long)FW_VERSION);
  if (bildGueltig && etag[0]) url += String("&have=") + etag;
  http.begin(*klientFuer(url), url);
  if (schluessel.length()) http.addHeader("X-Key", schluessel);
  http.setTimeout(15000);
  const char *kopf[] = {"X-Sleep", "ETag", "X-Rect", "X-Firmware", "X-Voll", "X-Server", "X-Live"};
  http.collectHeaders(kopf, 7);
  int code = http.GET();
  Serial.printf("Abruf Bild -> %d\n", code);   // ohne URL: die kann den Geräteschlüssel enthalten
  if (http.hasHeader("X-Sleep")) intervallS = max(10L, http.header("X-Sleep").toInt());
  fwAngeboten = http.hasHeader("X-Firmware") ? http.header("X-Firmware").toInt() : 0;
  if (code == 200 || code == 304) {
    // Neue Adresse vom Server (z. B. Zugang von aussen): merken, die bisherige bleibt als Rückfall
    String neu = http.header("X-Server");
    neu.trim();
    if (neu.length() > 10 && neu.length() < 120 && neu.startsWith("http") && neu != serverUrl) {
      prefs.putString("server_alt", serverUrl);
      prefs.putString("server", neu);
      Serial.println("Neue Serveradresse gespeichert");
      serverUrl = neu;
    }
  }

  if (code == 304) {          // unverändert
    http.end();
    return ABRUF_OK;
  }
  if (code != 200) {
    http.end();
    return ABRUF_SERVER;
  }
  // Wo im neuen Bild das Statusfeld LIVE steht (nur wenn es genau zum eingebauten OFFLINE-Feld passt)
  {
    int lx, ly, lw, lh;
    String lv = http.header("X-Live");
    if (lv.length() && sscanf(lv.c_str(), "%d,%d,%d,%d", &lx, &ly, &lw, &lh) == 4 && lx >= 0 && lx % 8 == 0 &&
        ly >= 0 && lw == OFFLINE_W && lh == OFFLINE_H && lx + lw <= BREITE && ly + lh <= HOEHE) {
      rtcLive[0] = lx; rtcLive[1] = ly; rtcLive[2] = lw; rtcLive[3] = lh;
    } else {
      rtcLive[2] = 0;
    }
  }
  bool voll = http.hasHeader("X-Voll");   // Server: jetzt einmal voll neu aufbauen (nachts)
  if (voll && millis() / 1000 > NEUSTART_NACH_S) neustartFaellig = true;
  WiFiClient *s = http.getStreamPtr();
  String rect = http.header("X-Rect");
  String neuEtag = http.header("ETag");

  if (rect.length() && bildGueltig) {
    // Teil-Aktualisierung: Rechteck x,y,w,h (x und w ganze Bytes)
    int x, y, w, h;
    if (sscanf(rect.c_str(), "%d,%d,%d,%d", &x, &y, &w, &h) != 4 || x % 8 || w % 8 ||
        x < 0 || y < 0 || x + w > BREITE || y + h > HOEHE || w <= 0 || h <= 0) {
      http.end();
      bildGueltig = false;    // nächstes Mal ganzes Bild holen
      return ABRUF_SERVER;
    }
    size_t zb = w / 8;
    uint8_t *zeile = (uint8_t *)malloc(zb);
    if (!zeile) { http.end(); return ABRUF_SERVER; }
    bool ok = true;
    for (int r = 0; r < h && ok; r++) {
      ok = lesen(s, zeile, zb);
      uint8_t *ziel = puffer + (size_t)(y + r) * ZEILE + x / 8;
      for (size_t i = 0; i < zb; i++) ziel[i] = wandeln(zeile[i]);
    }
    free(zeile);
    http.end();
    if (!ok) { bildGueltig = false; return ABRUF_SERVER; }
    if (voll) vollNeu(); else zeigen(x, y, w, h);
  } else {
    // ganzes Bild, direkt in den Puffer
    bool ok = true;
    const size_t BLOCK = 4800;
    for (size_t off = 0; off < BILD_BYTES && ok; off += BLOCK) {
      ok = lesen(s, puffer + off, BLOCK);
      for (size_t i = off; i < off + BLOCK; i++) puffer[i] = wandeln(puffer[i]);
    }
    http.end();
    if (!ok) { bildGueltig = false; return ABRUF_SERVER; }
    if (voll) vollNeu(); else zeigen(0, 0, BREITE, HOEHE);
  }
  rtcAnleitung = false;
  bildGueltig = true;
  neuEtag.toCharArray(etag, sizeof(etag));
  strncpy(rtcEtag, etag, sizeof(rtcEtag));
  return ABRUF_OK;
}

// ------------------------------------------------------------------ Update per WLAN
// Bietet der Server eine neuere Firmware an, wird sie in den freien Programmplatz geladen und
// erst nach vollständiger Prüfung aktiviert. Schlägt etwas fehl, läuft die bisherige Version weiter.
static void firmwareAktualisieren() {
  if (fwAngeboten <= (long)FW_VERSION || !wlanVerbinden()) return;
  // Höchstens UPDATE_VERSUCHE Mal pro Version: eine fehlerhafte Version, die zurückfällt, wird nicht
  // endlos neu geladen
  if (prefs.getLong("fw_ziel", 0) != fwAngeboten) {
    prefs.putLong("fw_ziel", fwAngeboten);
    prefs.putInt("fw_versuche", 0);
  }
  int versuche = prefs.getInt("fw_versuche", 0);
  if (versuche >= UPDATE_VERSUCHE) return;
  prefs.putInt("fw_versuche", versuche + 1);
  String url = serverUrl + "/d/" + geraet + ".fw";
  if (schluessel.length()) url += "?k=" + schluessel;
  Serial.printf("Update von %ld auf %ld\n", (long)FW_VERSION, fwAngeboten);
  httpUpdate.rebootOnUpdate(true);
  httpUpdate.onProgress([](int, int) { wachhund(); });
  t_httpUpdate_return r = httpUpdate.update(*klientFuer(url), url);
  Serial.printf("Update fehlgeschlagen: %d %s\n", (int)r, httpUpdate.getLastErrorString().c_str());
  fwAngeboten = 0;   // nicht in jeder Runde neu versuchen; der Server bietet es beim nächsten Abruf wieder an
}

// ------------------------------------------------------------------ Tasten
static volatile bool tasteGedrueckt = false;
static void IRAM_ATTR tasteISR() { tasteGedrueckt = true; }

static void tastenPruefen() {
  if (!tasteGedrueckt) return;
  delay(30);   // entprellen
  tasteGedrueckt = false;
  if (digitalRead(TASTE_MIL) == LOW) {
    rtcMilMode = !rtcMilMode;
    tasteSenden("mil", rtcMilMode ? "true" : "false");
  } else if (digitalRead(TASTE_WEITER) == LOW) {
    tasteSenden("next", "1");
  }
  // jede Taste: sofort neu abrufen
  float v = akkuVolt();
  abrufen(amNetz(v), v);
  while (digitalRead(TASTE_JETZT) == LOW || digitalRead(TASTE_MIL) == LOW || digitalRead(TASTE_WEITER) == LOW) delay(10);
}

// ------------------------------------------------------------------ Start
void setup() {
  Serial.begin(115200);
  wachhundStart();
  rtcStarts++;
  pinMode(TASTE_JETZT, INPUT_PULLUP);
  pinMode(TASTE_MIL, INPUT_PULLUP);
  pinMode(TASTE_WEITER, INPUT_PULLUP);

  esp_sleep_wakeup_cause_t grund = esp_sleep_get_wakeup_cause();
  epaper.begin(grund == ESP_SLEEP_WAKEUP_TIMER || grund == ESP_SLEEP_WAKEUP_EXT1);
  puffer = (uint8_t *)epaper.getPointer();
  panelAlt = (uint8_t *)ps_malloc(BILD_BYTES);
  zwischen = (uint8_t *)ps_malloc(BILD_BYTES);

  // Bitbedeutung messen statt raten: weiss füllen und nachsehen
  epaper.fillScreen(TFT_WHITE);
  weissIstEins = (puffer[0] == 0xFF);

  // Serveradresse aus dem Flash
  prefs.begin("luftlage", false);
  serverUrl = prefs.getString("server", SERVER);
  geraet = prefs.getString("geraet", GERAET);
  Serial.printf("Start, Server %s, Geraet %s\n", serverUrl.c_str(), geraet.c_str());
  schluessel = prefs.getString("schluessel", SCHLUESSEL);

  // D1 beim Einschalten 3 s gehalten: Einrichtung öffnen
  bool erzwingen = false;
  if (grund != ESP_SLEEP_WAKEUP_TIMER && digitalRead(TASTE_JETZT) == LOW) {
    uint32_t t0 = millis();
    while (digitalRead(TASTE_JETZT) == LOW && millis() - t0 < 3000) delay(20);
    erzwingen = millis() - t0 >= 3000;
  }
  // Ohne bekanntes WLAN (oder auf Wunsch): Einrichtung. Nach dem Tiefschlaf nicht, das spart Strom.
  if (erzwingen || (grund != ESP_SLEEP_WAKEUP_TIMER && !wlanVerbinden())) {
    if (!einrichten(erzwingen)) ESP.restart();   // Zeit abgelaufen: neu versuchen
  }
  wachhund();

  // Taste im Tiefschlaf gedrückt: gleich wie im Wachbetrieb behandeln
  if (grund == ESP_SLEEP_WAKEUP_EXT1) {
    uint64_t pins = esp_sleep_get_ext1_wakeup_status();
    if (pins & (1ULL << digitalPinToGPIONumber(TASTE_MIL))) {
      rtcMilMode = !rtcMilMode;
      tasteSenden("mil", rtcMilMode ? "true" : "false");
    } else if (pins & (1ULL << digitalPinToGPIONumber(TASTE_WEITER))) {
      tasteSenden("next", "1");
    }
  }

  attachInterrupt(TASTE_JETZT, tasteISR, FALLING);
  attachInterrupt(TASTE_MIL, tasteISR, FALLING);
  attachInterrupt(TASTE_WEITER, tasteISR, FALLING);
}

static void tiefschlaf(uint32_t sekunden) {
  WiFi.disconnect(true);
  WiFi.mode(WIFI_OFF);
  epaper.schlafen();
  epaper.sleep();
  esp_sleep_enable_timer_wakeup((uint64_t)sekunden * 1000000ULL);
  uint64_t maske = (1ULL << digitalPinToGPIONumber(TASTE_JETZT)) | (1ULL << digitalPinToGPIONumber(TASTE_MIL)) |
                   (1ULL << digitalPinToGPIONumber(TASTE_WEITER));
  esp_sleep_enable_ext1_wakeup(maske, ESP_EXT1_WAKEUP_ANY_LOW);
  esp_deep_sleep_start();
}

void loop() {
  wachhund();
  float v = akkuVolt();
  bool netz = amNetz(v);
  int ergebnis = abrufen(netz, v);
  bool ok = ergebnis == ABRUF_OK;
  rtcWlanFehler = ergebnis == ABRUF_KEIN_WLAN ? rtcWlanFehler + 1 : 0;
  if (ok) rtcOffline = false; else offlineZeigen();
  if (ergebnis == ABRUF_SERVER) {
    if (++rtcServerFehler == SERVER_FEHLER_MAX) hinweisZeigen();   // einmal, nicht bei jedem Versuch
  } else if (ok) {
    rtcServerFehler = 0;
    firmwareBestaetigen();
  }
  // Server lange nicht erreichbar: zur anderen bekannten Adresse wechseln (und später wieder zurück)
  if (rtcServerFehler > 0 && rtcServerFehler % SERVER_WECHSEL == 0) {
    String alt = prefs.getString("server_alt", "");
    if (alt.length()) {
      prefs.putString("server_alt", serverUrl);
      prefs.putString("server", alt);
      serverUrl = alt;
      Serial.println("Serveradresse gewechselt");
    }
  }
  // WLAN länger weg (umgezogen, Router getauscht): Einrichtung öffnen. Kommt das bekannte WLAN
  // zurück, verbindet sich das Display ohne Zutun wieder (autoConnect probiert es zuerst).
  if (rtcWlanFehler >= WLAN_FEHLER_MAX) {
    rtcWlanFehler = 0;
    if (!einrichten(false)) ESP.restart();
    return;
  }
  if (ok) firmwareAktualisieren();   // startet bei Erfolg neu
  if (neustartFaellig) ESP.restart();  // einmal täglich frisch, direkt nach dem nächtlichen Neuaufbau
  uint32_t pause = ok ? intervallS : FEHLER_PAUSE_S;

  // Der Server entscheidet über das Intervall (Netz kurz, Akku lang, auf der Steuerseite festlegbar).
  // Die Spannungsmessung allein irrt, solange der Akku am Netzteil noch lädt.
  if (pause > WACH_GRENZE_S || (!netz && !ok)) {
    tiefschlaf(pause);       // kehrt nicht zurück
  }
  // wach bleiben: warten, dabei auf Tasten reagieren
  uint32_t t0 = millis();
  while (millis() - t0 < pause * 1000UL) {
    wachhund();
    tastenPruefen();
    delay(50);
  }
}
