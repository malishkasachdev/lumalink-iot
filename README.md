# 🦯 LUMINA-VISION // Smart Assistive Navigation Cane
### An IoT & Edge-AI Mobility Aid with Real-Time Physics Modeling & Caregiver Telemetry

![Platform](https://img.shields.io/badge/Platform-ESP32%20Dual--Core%20240MHz-red.svg)
![Firmware](https://img.shields.io/badge/Firmware-Arduino%20C%2B%2B-00979D.svg)
![Backend](https://img.shields.io/badge/Backend-Python%20Flask%20%7C%20PySerial-3776AB.svg)
![Frontend](https://img.shields.io/badge/Frontend-HTML5%20%7C%20Glassmorphism%20%7C%20SSE-FF6F00.svg)
![License](https://img.shields.io/badge/License-MIT-green.svg)

---

## 🌟 Executive Overview

**LUMINA-VISION** transforms a traditional mobility white cane into an intelligent, sensor-fused assistive aid designed for the blind and visually impaired. Mounted on an **ESP32 Edu-Robo IoT Trainer PCB (BOM V14)**, the cane continuously senses the ambient physical environment, calculates kinematic threat factors, alerts the user through tactile acoustic pulses and warning LEDs, and streams live telemetry to a **Caregiver Web Portal** via Server-Sent Events (SSE).

---

## 🎛️ Core Capabilities & Hardware Features

| Feature | Hardware Component | Function & Benefit |
| :--- | :--- | :--- |
| **Echo Obstacle Sensing** | HC-SR04 Ultrasonic Sonar | Detects obstacles in the forward path (2 cm – 400 cm range). |
| **Negative Obstacle Drop-Off** | Downward IR Reflective Sensor | Detects sudden ground drop-offs (curbs, potholes, stairs down). |
| **Microclimate Sensing** | DHT-11 Digital Sensor | Measures ambient temperature & relative humidity for dynamic sound velocity calibration. |
| **Pedestrian Night Beacon**| LDR Light Sensor | Automates high-intensity safety LEDs when ambient illuminance drops below threshold. |
| **Toxic Gas Hazard Shield**| HW-870 Gas/IR via CD4051 MUX | Scans for smoke, combustible gas leaks, or industrial fumes along ground level. |
| **Acoustic Proximity Pulse**| Active 5V Buzzer | Modulates beep interval proportional to obstacle proximity for tactile audio feedback. |
| **Spoken Voice Assistant** | Native Web Speech API (TTS) | Real-time voice announcements of obstacles and drop-offs (100% offline, zero downloads). |
| **"Find My Cane" Locator** | Bidirectional Serial / Web | Allows a caregiver or user to trigger a continuous locator chime from the dashboard. |
| **Visual Threat Bar** | 4-LED Guidance Array | Real-time status display: Cruise (Green), Alert (Yellow), Hazard (Red). |

---

## 🔬 Embedded Physics & Mathematical Models

### 1. Temperature-Compensated Speed of Sound
Standard ultrasonic sensors assume a static speed of sound in air ($v = 340 \text{ m/s}$ at $15^\circ\text{C}$). However, ambient temperature alters air density and acoustic velocity:
$$v(T) = 331.4 + 0.606 \times T \quad (\text{m/s})$$
Where $T$ is the ambient temperature in degrees Celsius ($^\circ\text{C}$) measured directly by the **DHT-11**.
The firmware dynamically adjusts the echo distance formula:
$$d = \frac{\Delta t \times v(T)}{2 \times 10^4} \quad (\text{cm})$$
*(where $\Delta t$ is the echo round-trip time in microseconds).*

### 2. Acoustic Atmospheric Attenuation & Echo Confidence
Ultrasound at 40 kHz attenuates in air through molecular relaxation and thermal dissipation. The attenuation coefficient $\alpha$ (in dB/m) is a function of temperature and relative humidity ($RH$):
$$\alpha(T, RH) \approx 1.25 + 0.015 \times (T - 20) + \frac{0.8}{1 + \left(\frac{RH}{35}\right)^2} \quad (\text{dB/m})$$
Total two-way propagation path loss combines spherical spreading and atmospheric absorption:
$$L_{\text{loss}} = 20 \log_{10}(2d) + \alpha(T, RH) \times \left(\frac{2d}{100}\right) \quad (\text{dB})$$
The system calculates a dynamic **Sensor Echo Confidence Score ($C_{\text{echo}}$)**:
$$C_{\text{echo}} = \min\left(100, \, \max\left(10, \, 100 - (L_{\text{loss}} - 18) \times 1.7\right)\right) \%$$

### 3. Kinematic Approach Speed ($\Delta v$) & Time-to-Impact (TTI)
By tracking consecutive distance readings over discrete time windows:
$$v_{\text{approach}} = -\frac{d_t - d_{t-1}}{\Delta t}$$
When approaching an obstacle ($v_{\text{approach}} > 0$):
$$\text{TTI} = \frac{d_t}{v_{\text{approach}}} \quad (\text{seconds})$$
If $\text{TTI} < 2.0\text{ s}$, the cane triggers an emergency audible override and visual strobe.

### 4. Work-Energy Theorem & Collision Impact Force ($F_{\text{impact}}$)
Assuming average pedestrian momentum mass $m \approx 65 \text{ kg}$:
$$E_k = \frac{1}{2} m \left(\frac{v_{\text{approach}}}{100}\right)^2 \quad (\text{Joules})$$
$$F_{\text{impact}} = \frac{m \cdot (v_{\text{approach}} / 100)}{\max(0.15, \, \text{TTI})} \quad (\text{Newtons})$$
The dashboard classifies momentum severity into `Nominal Safe`, `Moderate Bump`, and `Severe Collision Risk`.

### 5. Non-Linear Threat Index
$$I_{\text{threat}} = \min\left(100, \, \max\left(0, \, \left(\frac{120 - d}{120}\right)^{1.35} \times 100\right)\right)$$

---

## 🔌 Hardware Pinout (ESP32 Trainer BOM V14)

| Signal / Peripheral | ESP32 GPIO Pin | Description |
| :--- | :--- | :--- |
| **Ultrasonic TRIG** | `GPIO 25` | Output trigger pulse (10 µs high) |
| **Ultrasonic ECHO** | `GPIO 26` | Input pulse width measurement |
| **DHT-11 Data** | `GPIO 19` | 1-Wire digital temperature & humidity |
| **LDR Sensor** | `GPIO 35` | Direct 12-bit ADC1 analog input |
| **Active Buzzer** | `GPIO 15` | Digital drive output for acoustic beeps |
| **LED 1 (Cruise)** | `GPIO 27` | Clear path indicator (Green) |
| **LED 2 (Caution)** | `GPIO 14` | Moderate proximity warning (Yellow) |
| **LED 3 (Danger)** | `GPIO 12` | Immediate collision hazard (Red) |
| **LED 4 (Night Beacon)** | `GPIO 13` | Pedestrian visibility headlight |
| **CD4051 MUX Ch A, B, C**| `GPIO 4, 2, 5`| Multiplexer channel select lines |
| **CD4051 Common Out** | `GPIO 36` (VP) | Analog reading for Gas Sensor on Channel X0 |

---

## 📂 Project Repository Structure

```
LUMINA-SmartCane/
├── README.md                      # Comprehensive project documentation
├── run.sh                         # One-click startup script (Backend + Browser)
├── .gitignore                     # Git ignore rules for Python & builds
├── firmware/
│   └── LUMINA_SmartCane/
│       └── LUMINA_SmartCane.ino   # Complete ESP32 C++ firmware
├── backend/
│   ├── app.py                     # Flask REST & SSE server + PySerial driver
│   └── requirements.txt           # Python dependencies (Flask, PySerial, CORS)
└── frontend/
    └── templates/
        └── index.html             # Glassmorphic Retro-Futuristic Caregiver Portal
```

---

## 🚀 Quick Start Guide

### 1. Requirements
- Python 3.8+
- Arduino IDE 2.0+ (or `arduino-cli`)
- ESP32 Board Core (`esp32:esp32` by Espressif)
- Libraries: `DHT sensor library` by Adafruit, `Adafruit Unified Sensor`

### 2. Flashing the ESP32 Firmware
1. Open `firmware/LUMINA_SmartCane/LUMINA_SmartCane.ino` in Arduino IDE.
2. Select **Board**: `DOIT ESP32 DEVKIT V1` (or `ESP32 Dev Module`).
3. Select your serial port (e.g., `/dev/cu.usbserial-0001` or `COM3`).
4. Click **Upload**.

*Or flash via command-line:*
```bash
arduino-cli compile --fqbn esp32:esp32:esp32 firmware/LUMINA_SmartCane
arduino-cli upload -p /dev/cu.usbserial-0001 --fqbn esp32:esp32:esp32 firmware/LUMINA_SmartCane
```

### 3. Launching the Caregiver Portal
**macOS / Linux:**
```bash
chmod +x run.sh
./run.sh
```

**Windows (Double-click `run.bat` or run in Command Prompt):**
```bat
run.bat
```
*(If Windows does not show a `COM` port when plugging in the ESP32, install the **Silicon Labs CP210x Universal Windows Driver**).*

This automatically configures the Python virtual environment, establishes the high-speed 115200 baud serial bridge (auto-detecting `COM*`, `/dev/cu.*`, or `/dev/ttyUSB*`), launches the web server, and opens **`http://localhost:5050`** in your default browser.

---

## 🎨 Caregiver Web Dashboard Features
- **3D Blueprint Cane Visualization**: Illustrates active sensor heads, night beacon status, and proximity envelopes.
- **Polar Sonar Horizon Radar**: Visual sweep displaying obstacle distance rings from 0 to 120 cm.
- **Kinematic Threat & TTI Meters**: Live approach velocity, time-to-impact calculations, and threat percentage.
- **Microclimate & Physics Inspector**: Displays real-time acoustic sound velocity ($v$) calibrated to DHT-11 room temperature.
- **Gas & Fume Hazard Shield**: Visual warning indicator whenever toxic gas/fume levels exceed safety thresholds.
- **"Find My Cane" Trigger**: Caregiver control button to audibly locate the misplaced cane.

---

## 📄 License
This project is open-source under the [MIT License](LICENSE).

