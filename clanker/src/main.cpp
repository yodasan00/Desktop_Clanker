#include <Arduino.h>
#include <ArduinoJson.h>
#include <ESP32Servo.h>

// Confirmed ESP32-WROOM-32 pinout (7 servos)
static constexpr int PIN_MOUTH = 13;
static constexpr int PIN_L_LR  = 14;
static constexpr int PIN_L_UD  = 25;
static constexpr int PIN_L_LID = 26;
static constexpr int PIN_R_LR  = 27;
static constexpr int PIN_R_UD  = 32;
static constexpr int PIN_R_LID = 33;

// Calibrated mechanical limits
static constexpr int MOUTH_CLOSED = 95;
static constexpr int MOUTH_OPEN   = 20;

static constexpr int L_LR_LEFT   = 130;
static constexpr int L_LR_CENTER = 85;
static constexpr int L_LR_RIGHT  = 55;

static constexpr int L_UD_DOWN   = 70;
static constexpr int L_UD_CENTER = 100;
static constexpr int L_UD_UP     = 145;

static constexpr int L_LID_OPEN  = 58;
static constexpr int L_LID_CLOSE = 134;

static constexpr int R_LR_LEFT   = 118;
static constexpr int R_LR_CENTER = 90;
static constexpr int R_LR_RIGHT  = 50;

static constexpr int R_UD_DOWN   = 120;
static constexpr int R_UD_CENTER = 90;
static constexpr int R_UD_UP     = 40;

static constexpr int R_LID_OPEN  = 130;
static constexpr int R_LID_CLOSE = 50;

// ManlyMorgan/Animatronic-Eye geometry & inverse-kinematics coefficients
static constexpr float EYE_DISTANCE_MM = 65.8f;
static constexpr float LR_COEFFS[4] = {0.0000011343f, 0.0039990389f, 0.9812176147f, 0.1148424022f};
static constexpr float UP_COEFFS[4] = {0.0000408673f, 0.0021149326f, 1.2047511527f, 0.6274157224f};

static constexpr unsigned long UPDATE_INTERVAL_MS  = 15;
static constexpr unsigned long SPEAKING_TIMEOUT_MS = 350;

struct ServoAxis {
  const char *name;
  int pin;
  Servo servo;
  int currentAngle;
  int startAngle;
  int targetAngle;
  unsigned long moveStartMs;
  unsigned long moveDurationMs;
};

ServoAxis axes[7] = {
  {"mouth", PIN_MOUTH, Servo(), MOUTH_CLOSED, MOUTH_CLOSED, MOUTH_CLOSED, 0, 0},
  {"l_lr",  PIN_L_LR,  Servo(), L_LR_CENTER,  L_LR_CENTER,  L_LR_CENTER,  0, 0},
  {"l_ud",  PIN_L_UD,  Servo(), L_UD_CENTER,  L_UD_CENTER,  L_UD_CENTER,  0, 0},
  {"l_lid", PIN_L_LID, Servo(), L_LID_OPEN,   L_LID_OPEN,   L_LID_OPEN,   0, 0},
  {"r_lr",  PIN_R_LR,  Servo(), R_LR_CENTER,  R_LR_CENTER,  R_LR_CENTER,  0, 0},
  {"r_ud",  PIN_R_UD,  Servo(), R_UD_CENTER,  R_UD_CENTER,  R_UD_CENTER,  0, 0},
  {"r_lid", PIN_R_LID, Servo(), R_LID_OPEN,   R_LID_OPEN,   R_LID_OPEN,   0, 0},
};

bool calibrating = false;
unsigned long lastUpdateMs    = 0;
unsigned long lastSpeakingMs  = 0;
unsigned long nextBlinkMs     = 2000;
unsigned long nextWanderMs    = 1200;
unsigned long nextIdleExprMs  = 10000;
unsigned long exprHoldUntilMs = 0;
String rxLine;

int clampBetween(int val, int a, int b) {
  return constrain(val, min(a, b), max(a, b));
}

void setAxisEase(int idx, int target, unsigned long durationMs) {
  ServoAxis &ax = axes[idx];
  if (ax.targetAngle == target) return;
  ax.startAngle = ax.currentAngle;
  ax.targetAngle = target;
  ax.moveStartMs = millis();
  ax.moveDurationMs = durationMs;
}

float evalPoly3(float x, const float coeffs[4]) {
  return ((coeffs[0] * x + coeffs[1]) * x + coeffs[2]) * x + coeffs[3];
}

// ManlyMorgan/Animatronic-Eye 3D lookAt(posX, posY, posZ)
// posX: +right / -left (mm), posY: forward depth (mm), posZ: +up / -down (mm)
void lookAt(float posX, float posY, float posZ, unsigned long durationMs = 220) {
  if (posY < 50.0f) posY = 50.0f;

  float leftAngleLR  = 90.0f - (57.2958f * atan2f(posY, posX - (EYE_DISTANCE_MM * 0.5f)));
  float rightAngleLR = 90.0f - (57.2958f * atan2f(posY, posX + (EYE_DISTANCE_MM * 0.5f)));

  float leftAngleUD  = 90.0f - (57.2958f * atan2f(cosf(leftAngleLR / 57.2958f) * posY, posZ));
  float rightAngleUD = 90.0f - (57.2958f * atan2f(cosf(rightAngleLR / 57.2958f) * posY, posZ));

  // Map optical angle through linkage polynomial + calibrated center/direction
  // Left/Right: higher servo angle = robot's left (negative posX)
  int lLR = L_LR_CENTER - static_cast<int>(roundf(evalPoly3(leftAngleLR, LR_COEFFS)));
  int rLR = R_LR_CENTER - static_cast<int>(roundf(evalPoly3(rightAngleLR, LR_COEFFS)));

  // Up/Down: left eye higher=up, right eye lower=up (mirrored)
  int lUD = L_UD_CENTER + static_cast<int>(roundf(evalPoly3(leftAngleUD, UP_COEFFS)));
  int rUD = R_UD_CENTER - static_cast<int>(roundf(evalPoly3(rightAngleUD, UP_COEFFS)));

  setAxisEase(1, clampBetween(lLR, L_LR_LEFT, L_LR_RIGHT), durationMs);
  setAxisEase(4, clampBetween(rLR, R_LR_LEFT, R_LR_RIGHT), durationMs);
  setAxisEase(2, clampBetween(lUD, L_UD_DOWN, L_UD_UP),    durationMs);
  setAxisEase(5, clampBetween(rUD, R_UD_DOWN, R_UD_UP),    durationMs);
}

int mapMouthLevel(float level) {
  level = constrain(level, 0.0f, 1.0f);
  int angle = static_cast<int>(roundf(MOUTH_CLOSED + level * (MOUTH_OPEN - MOUTH_CLOSED)));
  return clampBetween(angle, MOUTH_CLOSED, MOUTH_OPEN);
}

int mapLidAxis(float openFrac, int openAngle, int closeAngle) {
  openFrac = constrain(openFrac, 0.0f, 1.0f);
  int angle = static_cast<int>(roundf(closeAngle + openFrac * (openAngle - closeAngle)));
  return clampBetween(angle, openAngle, closeAngle);
}

void setLids(float leftOpenFrac, float rightOpenFrac, unsigned long durationMs = 120) {
  setAxisEase(3, mapLidAxis(leftOpenFrac, L_LID_OPEN, L_LID_CLOSE), durationMs);
  setAxisEase(6, mapLidAxis(rightOpenFrac, R_LID_OPEN, R_LID_CLOSE), durationMs);
}

void doBlink(int count = 1) {
  int prevL = axes[3].targetAngle;
  int prevR = axes[6].targetAngle;
  for (int i = 0; i < count; i++) {
    axes[3].servo.write(L_LID_CLOSE);
    axes[6].servo.write(R_LID_CLOSE);
    axes[3].currentAngle = L_LID_CLOSE;
    axes[6].currentAngle = R_LID_CLOSE;
    delay(90);
    axes[3].servo.write(prevL);
    axes[6].servo.write(prevR);
    axes[3].currentAngle = prevL;
    axes[6].currentAngle = prevR;
    if (i + 1 < count) delay(90);
  }
}

void applyGazeName(const char *gaze, float depth = 300.0f) {
  if (strcmp(gaze, "left") == 0) {
    lookAt(-160.0f, depth, 0.0f, 220);
  } else if (strcmp(gaze, "right") == 0) {
    lookAt(160.0f, depth, 0.0f, 220);
  } else if (strcmp(gaze, "up") == 0) {
    lookAt(0.0f, depth, 140.0f, 220);
  } else if (strcmp(gaze, "down") == 0) {
    lookAt(0.0f, depth, -120.0f, 220);
  } else {
    lookAt(0.0f, depth, 0.0f, 220);
  }
}

void applyExpression(const char *preset, float intensity, const char *gaze, unsigned long durationMs) {
  calibrating = false;
  intensity = constrain(intensity, 0.0f, 1.0f);
  applyGazeName(gaze, 300.0f);

  if (strcmp(preset, "blink") == 0) {
    doBlink(1);
    return;
  } else if (strcmp(preset, "curious") == 0) {
    setLids(0.65f, 1.0f, 160);
    if (strcmp(gaze, "user") == 0) lookAt(70.0f * intensity, 260.0f, 45.0f * intensity, 240);
  } else if (strcmp(preset, "confused") == 0) {
    setLids(0.55f, 0.95f, 160);
    lookAt(-80.0f * intensity, 240.0f, 55.0f * intensity, 240);
  } else if (strcmp(preset, "amused") == 0 || strcmp(preset, "smirk") == 0) {
    setLids(0.50f, 0.90f, 160);
  } else if (strcmp(preset, "annoyed") == 0 || strcmp(preset, "side_glance") == 0) {
    setLids(0.45f, 0.45f, 160);
    if (strcmp(gaze, "user") == 0) lookAt(140.0f * intensity, 300.0f, 0.0f, 200);
  } else if (strcmp(preset, "sleepy") == 0) {
    setLids(0.30f, 0.30f, 350);
    lookAt(0.0f, 300.0f, -90.0f, 350);
  } else {
    setLids(1.0f, 1.0f, 140);
  }
  exprHoldUntilMs = millis() + constrain(durationMs, 200UL, 8000UL);
}

void handleJsonCommand(const String &line) {
  JsonDocument doc;
  if (deserializeJson(doc, line)) return;

  const char *type = doc["type"] | "";
  if (strcmp(type, "speaking_level") == 0) {
    calibrating = false;
    float level = doc["level"] | 0.0f;
    float boosted = (level < 0.03f) ? 0.0f : constrain(level * 2.8f, 0.0f, 1.0f);
    setAxisEase(0, mapMouthLevel(boosted), 45);
    lastSpeakingMs = millis();
  } else if (strcmp(type, "expression") == 0) {
    const char *preset = doc["preset"] | "neutral";
    float intensity = doc["intensity"] | 0.5f;
    const char *gaze = doc["gaze"] | "user";
    unsigned long dur = doc["duration_ms"] | 1000;
    applyExpression(preset, intensity, gaze, dur);
  } else if (strcmp(type, "heartbeat") == 0) {
    Serial.println("{\"version\":1,\"type\":\"ack\",\"ok\":true}");
  }
}

void handleSerialLine(String &line) {
  line.trim();
  if (line.length() == 0) return;

  if (line.startsWith("{")) {
    handleJsonCommand(line);
    return;
  }
  if (line == "?" || line == "help") {
    Serial.println("Clanker 3D lookAt + Easing LIVE. Commands: center, close, blink, left, right, up, down, curious, annoyed, sleepy");
  } else if (line == "center" || line == "live") {
    calibrating = false;
    lookAt(0.0f, 300.0f, 0.0f, 220);
    setLids(1.0f, 1.0f, 150);
    setAxisEase(0, MOUTH_CLOSED, 60);
    exprHoldUntilMs = 0;
  } else if (line == "close") {
    lookAt(0.0f, 120.0f, 0.0f, 280); // Close-up convergence test!
  } else if (line == "blink") {
    doBlink(1);
  } else if (line == "left" || line == "right" || line == "up" || line == "down") {
    applyExpression("neutral", 0.8f, line.c_str(), 2000);
  } else if (line == "curious" || line == "amused" || line == "annoyed" || line == "sleepy") {
    applyExpression(line.c_str(), 0.85f, "user", 2500);
  }
}

void setup() {
  Serial.begin(115200);
  delay(300);

  ESP32PWM::allocateTimer(0);
  ESP32PWM::allocateTimer(1);
  ESP32PWM::allocateTimer(2);
  ESP32PWM::allocateTimer(3);

  for (int i = 0; i < 7; i++) {
    axes[i].servo.setPeriodHertz(50);
    axes[i].servo.attach(axes[i].pin, 500, 2400);
    axes[i].servo.write(axes[i].currentAngle);
  }

  rxLine.reserve(256);
  nextBlinkMs = millis() + random(600, 2000);
  nextWanderMs = millis() + random(400, 1000);
  Serial.println("{\"version\":1,\"type\":\"ack\",\"ok\":true,\"status\":\"ready_3d_lookat\"}");
}

void loop() {
  while (Serial.available()) {
    char c = static_cast<char>(Serial.read());
    if (c == '\n') {
      handleSerialLine(rxLine);
      rxLine = "";
    } else if (rxLine.length() < 512) {
      rxLine += c;
    }
  }

  if (calibrating) return;

  unsigned long now = millis();
  if (axes[0].targetAngle != MOUTH_CLOSED && (now - lastSpeakingMs) > SPEAKING_TIMEOUT_MS) {
    setAxisEase(0, MOUTH_CLOSED, 80);
  }

  if (exprHoldUntilMs > 0 && now >= exprHoldUntilMs) {
    exprHoldUntilMs = 0;
    lookAt(0.0f, 300.0f, 0.0f, 250);
    setLids(1.0f, 1.0f, 150);
  }

  // Less frequent natural idle blinking (7..14s) to keep servo noise low
  if (now >= nextBlinkMs) {
    doBlink(1);
    if (random(0, 8) == 0) {
      nextBlinkMs = millis() + random(300, 420);
    } else {
      nextBlinkMs = millis() + random(7000, 14000);
    }
  }

  // Lively idle gaze glances (600..1600ms)
  if (exprHoldUntilMs == 0 && now >= nextWanderMs) {
    float depth = static_cast<float>(random(200, 500));
    float maxX = depth * 0.45f;
    float maxZ = depth * 0.30f;
    float px = random(-100, 101) / 100.0f * maxX;
    float pz = random(-100, 101) / 100.0f * maxZ;
    unsigned long dur = static_cast<unsigned long>(random(140, 320));
    lookAt(px, depth, pz, dur);
    nextWanderMs = now + random(600, 1600);
  }

  // Occasional subtle idle personality expressions (every 12..22s)
  if (exprHoldUntilMs == 0 && (now - lastSpeakingMs) > 2000 && now >= nextIdleExprMs) {
    static const char *IDLE_PRESETS[4] = {"curious", "amused", "annoyed", "sleepy"};
    const char *pick = IDLE_PRESETS[random(0, 4)];
    applyExpression(pick, 0.75f, "user", 2200);
    nextIdleExprMs = now + random(12000, 22000);
  }

  // Non-blocking cubic ease-in-out update for all 7 servos
  if ((now - lastUpdateMs) >= UPDATE_INTERVAL_MS) {
    lastUpdateMs = now;
    for (int i = 0; i < 7; i++) {
      ServoAxis &ax = axes[i];
      if (ax.currentAngle == ax.targetAngle) continue;
      int nextAngle;
      if (ax.moveDurationMs == 0 || (now - ax.moveStartMs) >= ax.moveDurationMs) {
        nextAngle = ax.targetAngle;
      } else {
        float t = static_cast<float>(now - ax.moveStartMs) / static_cast<float>(ax.moveDurationMs);
        float ease = t * t * (3.0f - 2.0f * t); // Smooth cubic ease-in-out
        nextAngle = ax.startAngle + static_cast<int>(roundf(ease * (ax.targetAngle - ax.startAngle)));
      }
      if (nextAngle != ax.currentAngle) {
        ax.currentAngle = nextAngle;
        ax.servo.write(ax.currentAngle);
      }
    }
  }
}
