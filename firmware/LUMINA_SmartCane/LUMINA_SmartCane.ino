/*
 * =====================================================================
 * LUMINA-VISION // Smart Assistive Cane Firmware
 * Platform: ESP32 DOIT DevKit V1 (Edu-Robo IoT Trainer PCB BOM V14)
 * =====================================================================
 * Hardware Mapping:
 *   - HC-SR04 Ultrasonic Sonar : TRIG = GPIO 25, ECHO = GPIO 26
 *   - LDR Ambient Light Sensor : GPIO 35 (ADC1)
 *   - DHT-11 Climate Sensor    : DATA = GPIO 19
 *   - Gas / Hazard Sensor      : CD4051 MUX Channel X0 (Select: 4, 2, 5 -> OUT: 36)
 *   - 5V Active Acoustic Buzzer: GPIO 15
 *   - LED1 (Walking Status)    : GPIO 27
 *   - LED2 (Night Safety Light): GPIO 14
 *   - LED3 (Caution Warning)   : GPIO 12
 *   - LED4 (Collision Danger)  : GPIO 13
 * =====================================================================
 * Physics Implemented:
 *   1. Acoustic Thermodynamics: v_sound = 331.4 + 0.606 * Temp (m/s)
 *   2. Dynamic Distance: Dist = (Echo_time * v_sound * 0.0001) / 2 (cm)
 *   3. Kinematics Velocity: v_approach = Delta_d / Delta_t (cm/s)
 *   4. Time-To-Impact (TTI): TTI = Dist / v_approach (seconds)
 *   5. Gas / Air Quality Hazard Level (PPM estimation)
 * =====================================================================
 */

#include <Arduino.h>
#include <DHT.h>

// Sensor & Peripheral Pins
#define PIN_TRIG        25
#define PIN_ECHO        26
#define PIN_LDR         35
#define PIN_DHT         19
#define PIN_BUZZER      15

// LED Indicators
#define PIN_LED_CRUISE  27   // LED1: System Active / Path Clear
#define PIN_LED_HEAD    14   // LED2: Night Safety Visibility Beacon
#define PIN_LED_WARN    12   // LED3: Caution Obstacle Ahead
#define PIN_LED_STOP    13   // LED4: Emergency Collision Stop

// CD4051 Analog Multiplexer
#define PIN_MUX_A        4
#define PIN_MUX_B        2
#define PIN_MUX_C        5
#define PIN_MUX_OUT     36

// Safety Thresholds
#define DIST_WARN_CM    25.0
#define DIST_STOP_CM    10.0
#define LDR_DARK_VAL    1500
#define GAS_HAZARD_VAL  2800
#define DROP_HAZARD_VAL 400

const float PEDESTRIAN_MASS_KG = 65.0f; // Assumed pedestrian mass for kinetic calculations

DHT dht(PIN_DHT, DHT11);

// State & Kinematic Variables
bool manualBeacon = false;
bool forceBeaconOn = false;
String caneMode = "HIGH_SENSITIVITY";

float prevDist = 45.0;
unsigned long prevDistTime = 0;
float approachVelocity = 0.0; // cm/s
float timeToImpact = 99.9;    // seconds

float ambientTemp = 25.4;     // °C
float ambientHumidity = 52.0; // %
float soundVelocity = 346.8;  // m/s
float alphaAtten = 1.35;      // dB/m atmospheric attenuation
float totalLossDb = 25.0;     // Total acoustic path loss (dB)
int echoConfidence = 95;      // Echo return confidence (%)
float kineticJoules = 0.0;    // Kinetic energy (Joules)
float impactForceN = 0.0;     // Impact Force (Newtons)
bool dropHazard = false;      // Ground drop-off / curb hazard

unsigned long lastTelemetryTime = 0;
unsigned long lastDHTTime = 0;
unsigned long buzzerTimer = 0;
bool buzzerToggle = false;

void selectMUX(uint8_t ch) {
  pinMode(PIN_MUX_A, OUTPUT);
  pinMode(PIN_MUX_B, OUTPUT);
  pinMode(PIN_MUX_C, OUTPUT);
  digitalWrite(PIN_MUX_A, (ch >> 0) & 0x01);
  digitalWrite(PIN_MUX_B, (ch >> 1) & 0x01);
  digitalWrite(PIN_MUX_C, (ch >> 2) & 0x01);
  delayMicroseconds(80);
}

int readMUXChannel(uint8_t ch) {
  selectMUX(ch);
  delay(3);
  analogRead(PIN_MUX_OUT); // Dummy read to stabilize ADC
  delay(1);
  return analogRead(PIN_MUX_OUT);
}

// Temperature-Compensated Ultrasonic Rangefinder
float readUltrasonicCm() {
  digitalWrite(PIN_TRIG, LOW);
  delayMicroseconds(2);
  digitalWrite(PIN_TRIG, HIGH);
  delayMicroseconds(10);
  digitalWrite(PIN_TRIG, LOW);

  long duration = pulseIn(PIN_ECHO, HIGH, 28000UL); // 28ms max timeout
  if (duration == 0) return 999.0;

  // Real Acoustic Physics: Distance based on dynamic speed of sound
  // soundVelocity is in m/s. (soundVelocity * 0.0001) converts to cm/microsecond.
  float dist = (duration * (soundVelocity * 0.0001f)) / 2.0f;
  return dist;
}

void setup() {
  Serial.begin(115200);
  delay(400);

  pinMode(PIN_TRIG, OUTPUT);
  pinMode(PIN_ECHO, INPUT);
  pinMode(PIN_BUZZER, OUTPUT);

  pinMode(PIN_LED_CRUISE, OUTPUT);
  pinMode(PIN_LED_HEAD, OUTPUT);
  pinMode(PIN_LED_WARN, OUTPUT);
  pinMode(PIN_LED_STOP, OUTPUT);

  digitalWrite(PIN_TRIG, LOW);
  digitalWrite(PIN_BUZZER, LOW);
  digitalWrite(PIN_LED_CRUISE, HIGH);

  dht.begin();

  // Startup Acoustic Chime
  digitalWrite(PIN_BUZZER, HIGH); delay(70); digitalWrite(PIN_BUZZER, LOW);
  delay(50);
  digitalWrite(PIN_BUZZER, HIGH); delay(70); digitalWrite(PIN_BUZZER, LOW);

  prevDistTime = millis();
}

void loop() {
  unsigned long now = millis();

  // 1. Process Caregiver Commands from Web UI
  if (Serial.available()) {
    String cmd = Serial.readStringUntil('\n');
    cmd.trim();
    if (cmd == "HORN") {
      // Locator Chime / Find My Cane
      for (int i = 0; i < 3; i++) {
        digitalWrite(PIN_BUZZER, HIGH); delay(100);
        digitalWrite(PIN_BUZZER, LOW); delay(80);
      }
    } else if (cmd == "HEADLIGHT_TOGGLE") {
      manualBeacon = !manualBeacon;
      if (manualBeacon) forceBeaconOn = !forceBeaconOn;
    } else if (cmd == "MODE_AUTO") {
      caneMode = "HIGH_SENSITIVITY";
    } else if (cmd == "MODE_MANUAL") {
      caneMode = "STANDARD";
    }
  }

  // 2. Read Climate (DHT-11) every 2.5 seconds
  if (now - lastDHTTime >= 2500) {
    lastDHTTime = now;
    float t = dht.readTemperature();
    float h = dht.readHumidity();
    if (!isnan(t) && !isnan(h) && t > -10.0 && t < 70.0) {
      ambientTemp = t;
      ambientHumidity = h;
      // Physics: Recalculate Speed of Sound in real time!
      soundVelocity = 331.4f + (0.606f * ambientTemp);
    }
  }

  // 3. High-Rate Safety Navigation Cycle (every 100 ms)
  if (now - lastTelemetryTime >= 100) {
    float dt = (now - prevDistTime) / 1000.0f;
    prevDistTime = now;
    lastTelemetryTime = now;

    // A. Rangefinder (with Temperature Compensation)
    float dist = readUltrasonicCm();

    // B. Approach Kinematics (Velocity & TTI)
    if (dist < 80.0 && prevDist < 80.0 && dt > 0.0) {
      float deltaDist = prevDist - dist; // positive = approaching
      approachVelocity = deltaDist / dt; // cm per second
      if (approachVelocity > 1.8) {
        timeToImpact = dist / approachVelocity;
      } else {
        timeToImpact = 99.9; // Stable or moving away
      }
    } else {
      approachVelocity = 0.0;
      timeToImpact = 99.9;
    }
    prevDist = dist;

    // B2. Physics: Kinetic Energy & Impact Force Estimation
    if (approachVelocity > 1.8f) {
      float v_ms = approachVelocity / 100.0f; // m/s
      kineticJoules = 0.5f * PEDESTRIAN_MASS_KG * v_ms * v_ms;
      float effTTI = (timeToImpact > 0.1f) ? timeToImpact : 0.1f;
      impactForceN = (PEDESTRIAN_MASS_KG * v_ms) / effTTI;
    } else {
      kineticJoules = 0.0f;
      impactForceN = 0.0f;
    }

    // B3. Physics: Acoustic Atmospheric Attenuation & Echo Confidence
    // Empirical 40kHz attenuation coefficient alpha(T, RH) in dB/m
    alphaAtten = 1.25f + 0.015f * (ambientTemp - 20.0f) + (0.8f / (1.0f + pow(ambientHumidity / 35.0f, 2.0f)));
    if (alphaAtten < 0.4f) alphaAtten = 0.4f;

    float effectiveDist = (dist < 900.0f) ? dist : 120.0f;
    float pathDistM = (2.0f * effectiveDist) / 100.0f;
    float spreadLoss = 20.0f * log10(max(1.0f, 2.0f * effectiveDist));
    float absLoss = alphaAtten * pathDistM;
    totalLossDb = spreadLoss + absLoss;
    echoConfidence = constrain((int)(100.0f - (totalLossDb - 18.0f) * 1.7f), 10, 100);

    // C. Collision Threat Level Index (0% to 100%)
    int threat = 0;
    if (dist >= 60.0) {
      threat = 0;
    } else if (dist <= 5.0) {
      threat = 100;
    } else {
      threat = (int)((1.0f - ((dist - 5.0f) / 55.0f)) * 100.0f);
    }

    // D. Ambient Light & Night Safety Beacon
    int light = analogRead(PIN_LDR);
    bool isDark = (light < LDR_DARK_VAL);
    bool beaconActive = manualBeacon ? forceBeaconOn : isDark;
    digitalWrite(PIN_LED_HEAD, beaconActive ? HIGH : LOW);

    // E. Gas & Air Quality Sensor (MUX Channel X0)
    int gasRaw = readMUXChannel(0);
    bool gasHazard = (gasRaw > GAS_HAZARD_VAL);

    // E2. Negative Obstacle / Drop-off / Curb Detection (MUX Channel X1)
    int dropRaw = readMUXChannel(1);
    // When ground drops off (e.g. curb, stairs down, hole), IR reflection drops below threshold
    dropHazard = (dropRaw < DROP_HAZARD_VAL && dropRaw > 20);

    // F. Acoustic Guidance & Warning Decisions
    String guidanceStatus = "CLEAR_PATH";
    bool buzzerPulse = false;

    if (dist < DIST_STOP_CM) {
      // CRITICAL HAZARD: Immediate stop recommended
      guidanceStatus = "COLLISION_IMMINENT";
      digitalWrite(PIN_LED_CRUISE, LOW);
      digitalWrite(PIN_LED_WARN, HIGH);
      digitalWrite(PIN_LED_STOP, HIGH);

      // Fast emergency alarm pulse (70ms)
      if (now - buzzerTimer >= 70) {
        buzzerTimer = now;
        buzzerToggle = !buzzerToggle;
        digitalWrite(PIN_BUZZER, buzzerToggle ? HIGH : LOW);
      }
      buzzerPulse = true;

    } else if (dropHazard) {
      // NEGATIVE OBSTACLE: Drop-off / Step-down / Curb hazard ahead!
      guidanceStatus = "DROP_OFF_HAZARD";
      digitalWrite(PIN_LED_CRUISE, LOW);
      digitalWrite(PIN_LED_WARN, (now / 120) % 2);
      digitalWrite(PIN_LED_STOP, HIGH);

      // Distinct rapid warning chirp for drop-off
      if ((now / 100) % 2 == 0) digitalWrite(PIN_BUZZER, HIGH);
      else digitalWrite(PIN_BUZZER, LOW);
      buzzerPulse = true;

    } else if (dist < DIST_WARN_CM) {
      // CAUTION: Obstacle in forward path
      guidanceStatus = "OBSTACLE_NEAR";
      digitalWrite(PIN_LED_CRUISE, LOW);
      digitalWrite(PIN_LED_WARN, HIGH);
      digitalWrite(PIN_LED_STOP, LOW);

      // Slower warning cadence (150ms)
      if (now - buzzerTimer >= 150) {
        buzzerTimer = now;
        buzzerToggle = !buzzerToggle;
        digitalWrite(PIN_BUZZER, buzzerToggle ? HIGH : LOW);
      }
      buzzerPulse = true;

    } else if (gasHazard) {
      // GAS/AIR QUALITY HAZARD
      guidanceStatus = "GAS_HAZARD";
      digitalWrite(PIN_LED_CRUISE, HIGH);
      digitalWrite(PIN_LED_WARN, (now / 200) % 2);
      digitalWrite(PIN_LED_STOP, LOW);
      // Distinct double chirp for gas
      if ((now / 250) % 4 == 0) digitalWrite(PIN_BUZZER, HIGH);
      else digitalWrite(PIN_BUZZER, LOW);
      buzzerPulse = true;

    } else {
      // CLEAR & SAFE WALKING
      guidanceStatus = "CLEAR_PATH";
      digitalWrite(PIN_LED_CRUISE, HIGH);
      digitalWrite(PIN_LED_WARN, LOW);
      digitalWrite(PIN_LED_STOP, LOW);
      digitalWrite(PIN_BUZZER, LOW);
      buzzerPulse = false;
      buzzerToggle = false;
    }

    // G. ESP32 Internal Silicon Telemetry
    uint32_t freeHeap = ESP.getFreeHeap() / 1024; // KB
    uint32_t uptimeSec = now / 1000;
    uint32_t cpuMhz = ESP.getCpuFreqMHz();

    // H. Structured High-Speed JSON Output
    Serial.print("TELEMETRY:{");
    Serial.print("\"dist\":"); Serial.print(dist, 1);
    Serial.print(",\"threat\":"); Serial.print(threat);
    Serial.print(",\"tti\":"); Serial.print(timeToImpact, 1);
    Serial.print(",\"vel\":"); Serial.print(approachVelocity, 1);
    Serial.print(",\"light\":"); Serial.print(light);
    Serial.print(",\"isDark\":"); Serial.print(isDark ? "true" : "false");
    Serial.print(",\"beacon\":"); Serial.print(beaconActive ? "true" : "false");
    Serial.print(",\"guidance\":\""); Serial.print(guidanceStatus); Serial.print("\"");
    Serial.print(",\"mode\":\""); Serial.print(caneMode); Serial.print("\"");
    Serial.print(",\"temp\":"); Serial.print(ambientTemp, 1);
    Serial.print(",\"hum\":"); Serial.print(ambientHumidity, 1);
    Serial.print(",\"soundSpeed\":"); Serial.print(soundVelocity, 1);
    Serial.print(",\"alpha\":"); Serial.print(alphaAtten, 2);
    Serial.print(",\"attLoss\":"); Serial.print(totalLossDb, 1);
    Serial.print(",\"echoConf\":"); Serial.print(echoConfidence);
    Serial.print(",\"kineticJ\":"); Serial.print(kineticJoules, 2);
    Serial.print(",\"impactF\":"); Serial.print(impactForceN, 1);
    Serial.print(",\"gas\":"); Serial.print(gasRaw);
    Serial.print(",\"gasHazard\":"); Serial.print(gasHazard ? "true" : "false");
    Serial.print(",\"dropRaw\":"); Serial.print(dropRaw);
    Serial.print(",\"dropHazard\":"); Serial.print(dropHazard ? "true" : "false");
    Serial.print(",\"freeHeap\":"); Serial.print(freeHeap);
    Serial.print(",\"uptime\":"); Serial.print(uptimeSec);
    Serial.print(",\"cpuMhz\":"); Serial.print(cpuMhz);
    Serial.print(",\"ledCruise\":"); Serial.print(digitalRead(PIN_LED_CRUISE));
    Serial.print(",\"ledWarn\":"); Serial.print(digitalRead(PIN_LED_WARN));
    Serial.print(",\"ledStop\":"); Serial.print(digitalRead(PIN_LED_STOP));
    Serial.print(",\"buzzer\":"); Serial.print(buzzerPulse ? "true" : "false");
    Serial.println("}");
  }
}
