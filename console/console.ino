/*
  Bedienkonsole für die E-Paper-Anzeige
  Hardware: Seeed Studio XIAO ESP32-C3

  Bedienung
    Drehknopf drehen          nächstes / voriges Flugzeug (oder Seite)
    Drehknopf kurz drücken    Seite wechseln (ADS-B, Wetter, ...)
    Drehknopf lang drücken    zurück zur automatischen Rotation
    Kippschalter (mit Kappe)  Militärmodus ein / aus
    LED                       glimmt, solange ein Militärflugzeug in Reichweite ist,
                              blinkt kurz bei jeder Eingabe

  Verdrahtung (alle Eingänge gegen GND, interne Pull-ups)
    Drehgeber A        D1  (GPIO3)
    Drehgeber B        D2  (GPIO4)
    Drehgeber Taster   D3  (GPIO5)
    Kippschalter       D4  (GPIO6)   geschlossen = Militärmodus
    LED über 330 Ohm   D5  (GPIO7)   Anode an D5, Kathode an GND
    D0, D8, D9 bewusst frei: Strapping-Pins des ESP32-C3 (Bootverhalten)

  Zugangsdaten in secrets.h (Vorlage: secrets.example.h), nicht ins Repository.
*/
#include <WiFi.h>
#include <HTTPClient.h>
#include "secrets.h"

// ---------------------------------------------------------------- Pins
const int PIN_A = D1, PIN_B = D2, PIN_SW = D3, PIN_MIL = D4, PIN_LED = D5;

// Viele EC11-Drehgeber machen 4 Flanken pro Rastung, manche 2. Hier anpassen.
const int STEPS_PER_DETENT = 4;
const uint32_t LONG_PRESS_MS = 700;
const uint32_t HEARTBEAT_MS = 15000;   // Schalterstellung und Zustand abgleichen
const uint32_t SEND_COALESCE_MS = 120; // schnelles Drehen zu einem Befehl zusammenfassen

// LED-Helligkeit (0..255), bewusst zurückhaltend
const uint8_t LED_GLOW = 18, LED_FLASH = 160;

// ---------------------------------------------------------------- Drehgeber
volatile int32_t encCount = 0;
volatile uint8_t encState = 0;
// Zustandstabelle für Quadratur: gültige Übergänge +1 / -1, ungültige 0 (entprellt)
const int8_t ENC_TABLE[16] = {0, -1, 1, 0, 1, 0, 0, -1, -1, 0, 0, 1, 0, 1, -1, 0};

void IRAM_ATTR onEncoder() {
  encState = ((encState << 2) | (digitalRead(PIN_A) << 1) | digitalRead(PIN_B)) & 0x0F;
  encCount += ENC_TABLE[encState];
}

// ---------------------------------------------------------------- Zustand
int32_t sentDetents = 0;
uint32_t lastTurnMs = 0;
bool swDown = false, longFired = false;
uint32_t swDownMs = 0, swChangeMs = 0;
bool milState = false;
uint32_t milChangeMs = 0;
uint32_t lastBeat = 0, flashUntil = 0;
int militaryInRange = 0;

// ---------------------------------------------------------------- Netz
void wifiUp() {
  if (WiFi.status() == WL_CONNECTED) return;
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  uint32_t t = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t < 10000) {
    analogWrite(PIN_LED, (millis() / 250) % 2 ? LED_GLOW : 0);  // langsames Blinken: verbindet
    delay(50);
  }
}

// Schickt einen Befehl; liest "military" aus der Antwort für die LED.
bool send(const char *action, const String &value = "") {
  wifiUp();
  if (WiFi.status() != WL_CONNECTED) return false;
  HTTPClient http;
  http.setTimeout(2500);
  http.begin(String(SERVER_URL) + "/api/control/" + DEVICE_ID);
  http.addHeader("Content-Type", "application/json");
  String body = String("{\"action\":\"") + action + "\"";
  if (value.length()) body += ",\"value\":" + value;
  body += "}";
  int code = http.POST(body);
  if (code == 200) {
    String r = http.getString();
    int i = r.indexOf("\"military\":");
    if (i >= 0) militaryInRange = r.substring(i + 11).toInt();
  }
  http.end();
  return code == 200;
}

void flash() { flashUntil = millis() + 90; }

// ---------------------------------------------------------------- Ablauf
void setup() {
  pinMode(PIN_A, INPUT_PULLUP);
  pinMode(PIN_B, INPUT_PULLUP);
  pinMode(PIN_SW, INPUT_PULLUP);
  pinMode(PIN_MIL, INPUT_PULLUP);
  pinMode(PIN_LED, OUTPUT);
  attachInterrupt(digitalPinToInterrupt(PIN_A), onEncoder, CHANGE);
  attachInterrupt(digitalPinToInterrupt(PIN_B), onEncoder, CHANGE);
  milState = digitalRead(PIN_MIL) == LOW;
  wifiUp();
  send("mil", milState ? "true" : "false");
}

void loop() {
  uint32_t now = millis();

  // Drehen: ganze Rastungen zählen, kurz sammeln, dann senden
  noInterrupts();
  int32_t detents = encCount / STEPS_PER_DETENT;
  interrupts();
  if (detents != sentDetents) {
    if (lastTurnMs == 0) lastTurnMs = now;
    if (now - lastTurnMs >= SEND_COALESCE_MS) {
      int32_t diff = detents - sentDetents;
      if (send(diff > 0 ? "next" : "prev", String(abs(diff)))) sentDetents = detents;
      else sentDetents = detents;  // nicht nachholen, sonst springt die Anzeige später
      lastTurnMs = 0;
      flash();
    }
  }

  // Taster: kurz = Seite, lang = Automatik
  bool down = digitalRead(PIN_SW) == LOW;
  if (down != swDown && now - swChangeMs > 25) {
    swChangeMs = now;
    swDown = down;
    if (down) { swDownMs = now; longFired = false; }
    else if (!longFired) { send("page"); flash(); }
  }
  if (swDown && !longFired && now - swDownMs > LONG_PRESS_MS) {
    longFired = true;
    send("auto");
    flash();
  }

  // Kippschalter: entprellt, Änderung sofort melden
  bool mil = digitalRead(PIN_MIL) == LOW;
  if (mil != milState && now - milChangeMs > 40) {
    milChangeMs = now;
    milState = mil;
    send("mil", mil ? "true" : "false");
    flash();
  }

  // Herzschlag: Schalterstellung bestätigen (nach Server-Neustart), LED-Zustand holen
  if (now - lastBeat > HEARTBEAT_MS) {
    lastBeat = now;
    send("mil", milState ? "true" : "false");
  }

  // LED
  uint8_t level = militaryInRange > 0 ? LED_GLOW : 0;
  if (now < flashUntil) level = LED_FLASH;
  analogWrite(PIN_LED, level);

  delay(2);
}
