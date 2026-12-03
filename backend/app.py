import time
import json
import math
import threading
import glob
import os
from flask import Flask, render_template, Response, jsonify, request
from flask_cors import CORS
import serial
import serial.tools.list_ports

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_DIR = os.path.join(BASE_DIR, '..', 'frontend', 'templates')

app = Flask(__name__, template_folder=TEMPLATE_DIR)
app.config['TEMPLATES_AUTO_RELOAD'] = True
CORS(app)

# Global Telemetry State
telemetry = {
    "dist": 45.0,
    "raw_dist": "45.0 cm",
    "threat": 15,
    "tti": 99.9,
    "vel": 0.0,
    "light": 1050,
    "isDark": True,
    "beacon": True,
    "guidance": "CLEAR_PATH",
    "mode": "HIGH_SENSITIVITY",
    "temp": 25.4,
    "hum": 52.0,
    "soundSpeed": 346.8,
    "alpha": 1.35,
    "attLoss": 25.0,
    "echoConf": 95,
    "kineticJ": 0.0,
    "impactF": 0.0,
    "dropRaw": 850,
    "dropHazard": False,
    "gas": 420,
    "gasHazard": False,
    "freeHeap": 320,
    "uptime": 0,
    "cpuMhz": 240,
    "ledCruise": 1,
    "ledWarn": 0,
    "ledStop": 0,
    "buzzer": False,
    "connected": False,
    "port": "None",
    "is_simulated": False,
    "error_msg": None,
    "history": [],
    "last_updated": time.time()
}

telemetry_lock = threading.Lock()
serial_instance = None
py_prev_dist = 999.0
py_prev_time = time.time()

def find_serial_port():
    env_port = os.environ.get("LUMINA_SERIAL_PORT")
    if env_port:
        return env_port

    # Cross-platform USB-UART discovery (Windows COM*, macOS /dev/cu.*, Linux /dev/ttyUSB*)
    usb_keywords = ("cp210", "ch340", "ch341", "ftdi", "silicon labs", "uart", "usb")
    candidates = []
    for p in serial.tools.list_ports.comports():
        dev = p.device or ""
        desc = (p.description or "").lower()
        hwid = (p.hwid or "").lower()
        if "bluetooth" in dev.lower() or "bluetooth" in desc or "debug-console" in dev.lower():
            continue
        if any(k in desc for k in usb_keywords) or "usb" in hwid or "usbserial" in dev.lower() or "ttyusb" in dev.lower() or "ttyacm" in dev.lower():
            candidates.append(dev)

    if candidates:
        return candidates[0]

    # macOS / Linux glob fallback
    ports = glob.glob('/dev/cu.usbserial*') + glob.glob('/dev/cu.SLAB_USBtoUART*') + glob.glob('/dev/cu.wchusbserial*') + glob.glob('/dev/ttyUSB*') + glob.glob('/dev/ttyACM*')
    if ports:
        return ports[0]

    return 'COM3' if os.name == 'nt' else '/dev/cu.usbserial-0001'

def parse_telemetry_line(line):
    global telemetry, py_prev_dist, py_prev_time
    idx = line.find("TELEMETRY:")
    if idx == -1:
        return

    try:
        data = json.loads(line[idx + len("TELEMETRY:"):].strip())
        with telemetry_lock:
            if telemetry["is_simulated"]:
                return

            now_t = time.time()
            dt = max(0.02, now_t - py_prev_time)
            cur_dist = float(data.get("dist", 999.0))
            telemetry["dist"] = cur_dist
            telemetry["raw_dist"] = "Clear (>80cm)" if cur_dist >= 900.0 else f"{cur_dist:.1f} cm"

            # Fallback kinematics tracking in Python
            calc_vel = 0.0
            if cur_dist < 80.0 and py_prev_dist < 80.0 and dt < 0.6:
                delta_d = py_prev_dist - cur_dist # positive = approaching
                if delta_d > 0.8:
                    calc_vel = delta_d / dt
            py_prev_dist = cur_dist
            py_prev_time = now_t

            raw_vel = float(data.get("vel", 0.0))
            final_vel = max(raw_vel, calc_vel)
            telemetry["vel"] = round(final_vel, 1)

            if final_vel > 1.8:
                telemetry["tti"] = round(max(0.15, cur_dist / final_vel), 1)
            else:
                telemetry["tti"] = float(data.get("tti", 99.9))

            telemetry["threat"] = int(data.get("threat", 0))
            telemetry["light"] = int(data.get("light", 1000))
            telemetry["isDark"] = bool(data.get("isDark", False))
            telemetry["beacon"] = bool(data.get("beacon", False))
            telemetry["guidance"] = str(data.get("guidance", "CLEAR_PATH"))
            telemetry["mode"] = str(data.get("mode", "HIGH_SENSITIVITY"))
            telemetry["temp"] = float(data.get("temp", 25.4))
            telemetry["hum"] = float(data.get("hum", 52.0))
            telemetry["soundSpeed"] = float(data.get("soundSpeed", 346.8))

            # Dynamic Work-Energy Theorem & Impact Force Calculation
            # Pedestrian mass m = 65 kg
            if "impactF" in data and float(data["impactF"]) > 0.0:
                telemetry["impactF"] = float(data["impactF"])
                telemetry["kineticJ"] = float(data.get("kineticJ", 0.0))
            elif telemetry["vel"] > 1.5:
                v_ms = telemetry["vel"] / 100.0
                eff_tti = max(0.15, telemetry["tti"])
                telemetry["kineticJ"] = round(0.5 * 65.0 * (v_ms ** 2), 2)
                telemetry["impactF"] = round((65.0 * v_ms) / eff_tti, 1)
            else:
                telemetry["kineticJ"] = 0.0
                telemetry["impactF"] = 0.0

            # Dynamic Acoustic Atmospheric Attenuation & Echo Confidence
            if "echoConf" in data and int(data["echoConf"]) > 0:
                telemetry["alpha"] = float(data.get("alpha", 1.35))
                telemetry["attLoss"] = float(data.get("attLoss", 25.0))
                telemetry["echoConf"] = int(data.get("echoConf", 95))
            else:
                t = telemetry["temp"]
                h = telemetry["hum"]
                d = min(telemetry["dist"], 120.0)
                alpha = 1.25 + 0.015 * (t - 20.0) + (0.8 / (1.0 + (h / 35.0)**2))
                path_m = (2.0 * d) / 100.0
                spread_loss = 20.0 * math.log10(max(1.0, 2.0 * d))
                abs_loss = alpha * path_m
                total_loss = spread_loss + abs_loss
                telemetry["alpha"] = round(alpha, 2)
                telemetry["attLoss"] = round(total_loss, 1)
                telemetry["echoConf"] = max(10, min(100, int(100.0 - (total_loss - 18.0) * 1.7)))

            telemetry["dropRaw"] = int(data.get("dropRaw", 850))
            telemetry["dropHazard"] = bool(data.get("dropHazard", False))
            telemetry["gas"] = int(data.get("gas", 0))
            telemetry["gasHazard"] = bool(data.get("gasHazard", False))
            telemetry["freeHeap"] = int(data.get("freeHeap", 320))
            telemetry["uptime"] = int(data.get("uptime", 0))
            telemetry["cpuMhz"] = int(data.get("cpuMhz", 240))
            telemetry["ledCruise"] = int(data.get("ledCruise", 1))
            telemetry["ledWarn"] = int(data.get("ledWarn", 0))
            telemetry["ledStop"] = int(data.get("ledStop", 0))
            telemetry["buzzer"] = bool(data.get("buzzer", False))
            telemetry["last_updated"] = time.time()

            telemetry["history"].append({
                "t": round(time.time() % 1000, 1),
                "d": min(80, telemetry["dist"]) if telemetry["dist"] < 900 else 80,
                "threat": telemetry["threat"],
                "gas": min(100, int((telemetry["gas"] / 4095.0) * 100))
            })
            if len(telemetry["history"]) > 30:
                telemetry["history"].pop(0)

    except Exception:
        pass

def serial_worker():
    global serial_instance
    while True:
        port = find_serial_port()
        try:
            with serial.Serial(port, 115200, timeout=1) as s:
                serial_instance = s
                with telemetry_lock:
                    telemetry["connected"] = True
                    telemetry["port"] = port
                    telemetry["error_msg"] = None
                print(f"[Serial] Synchronized with LUMINA Cane on {port}")

                while True:
                    raw = s.readline()
                    if raw:
                        line = raw.decode('utf-8', errors='ignore').strip()
                        parse_telemetry_line(line)
        except serial.SerialException as se:
            with telemetry_lock:
                telemetry["connected"] = False
                telemetry["port"] = port
                telemetry["error_msg"] = "Waiting for Cane connection"
            time.sleep(2)
        except Exception:
            time.sleep(2)

thread = threading.Thread(target=serial_worker, daemon=True)
thread.start()

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/telemetry')
def get_telemetry():
    with telemetry_lock:
        return jsonify(telemetry)

@app.route('/api/command', methods=['POST'])
def send_command():
    global serial_instance
    cmd = (request.json or {}).get("command", "")
    try:
        if serial_instance and serial_instance.is_open:
            serial_instance.write((cmd + "\n").encode('utf-8'))
            serial_instance.flush()
            return jsonify({"success": True, "sent": cmd})
        return jsonify({"success": False, "error": "Port not open"})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route('/api/simulate', methods=['POST'])
def simulate():
    data = request.json or {}
    with telemetry_lock:
        telemetry["is_simulated"] = data.get("is_simulated", False)
        if "dist" in data:
            telemetry["dist"] = float(data["dist"])
            telemetry["raw_dist"] = f"{telemetry['dist']:.1f} cm"
            telemetry["threat"] = max(0, min(100, int((1.0 - (telemetry["dist"] - 5.0) / 55.0) * 100)))

        if "temp" in data:
            telemetry["temp"] = float(data["temp"])
            telemetry["soundSpeed"] = round(331.4 + 0.606 * telemetry["temp"], 1)

        if "gas" in data:
            telemetry["gas"] = int(data["gas"])
            telemetry["gasHazard"] = (telemetry["gas"] > 2800)

        if "dropHazard" in data:
            telemetry["dropHazard"] = bool(data["dropHazard"])
            telemetry["dropRaw"] = 150 if telemetry["dropHazard"] else 850

        # Dynamic physics simulation
        d = telemetry["dist"]
        t = telemetry["temp"]
        h = telemetry.get("hum", 50.0)
        alpha = 1.25 + 0.015 * (t - 20.0) + (0.8 / (1.0 + (h / 35.0)**2))
        path_m = (2.0 * min(d, 120.0)) / 100.0
        spread_loss = 20.0 * math.log10(max(1.0, 2.0 * min(d, 120.0)))
        abs_loss = alpha * path_m
        total_loss = spread_loss + abs_loss
        telemetry["alpha"] = round(alpha, 2)
        telemetry["attLoss"] = round(total_loss, 1)
        telemetry["echoConf"] = max(10, min(100, int(100.0 - (total_loss - 18.0) * 1.7)))

        # Velocity and Impact Force
        if d < 50.0:
            sim_vel = round(max(0.0, (50.0 - d) * 1.6), 1)
            telemetry["vel"] = sim_vel
            telemetry["tti"] = round(max(0.2, d / max(0.5, sim_vel)), 1)
            v_ms = sim_vel / 100.0
            telemetry["kineticJ"] = round(0.5 * 65.0 * (v_ms**2), 2)
            telemetry["impactF"] = round((65.0 * v_ms) / max(0.15, telemetry["tti"]), 1)
        else:
            telemetry["vel"] = 0.0
            telemetry["tti"] = 99.9
            telemetry["kineticJ"] = 0.0
            telemetry["impactF"] = 0.0

        if d < 10.0:
            telemetry["guidance"] = "COLLISION_IMMINENT"
            telemetry["ledCruise"] = 0
            telemetry["ledWarn"] = 1
            telemetry["ledStop"] = 1
            telemetry["buzzer"] = True
        elif telemetry["dropHazard"]:
            telemetry["guidance"] = "DROP_OFF_HAZARD"
            telemetry["ledCruise"] = 0
            telemetry["ledWarn"] = 1
            telemetry["ledStop"] = 1
            telemetry["buzzer"] = True
        elif d < 25.0:
            telemetry["guidance"] = "OBSTACLE_NEAR"
            telemetry["ledCruise"] = 0
            telemetry["ledWarn"] = 1
            telemetry["ledStop"] = 0
            telemetry["buzzer"] = True
        elif telemetry["gasHazard"]:
            telemetry["guidance"] = "GAS_HAZARD"
            telemetry["ledCruise"] = 1
            telemetry["ledWarn"] = 1
            telemetry["ledStop"] = 0
            telemetry["buzzer"] = True
        else:
            telemetry["guidance"] = "CLEAR_PATH"
            telemetry["ledCruise"] = 1
            telemetry["ledWarn"] = 0
            telemetry["ledStop"] = 0
            telemetry["buzzer"] = False

        telemetry["last_updated"] = time.time()
        telemetry["history"].append({
            "t": round(time.time() % 1000, 1),
            "d": min(80, telemetry["dist"]) if telemetry["dist"] < 900 else 80,
            "threat": telemetry["threat"],
            "gas": min(100, int((telemetry["gas"] / 4095.0) * 100))
        })
        if len(telemetry["history"]) > 30:
            telemetry["history"].pop(0)
    return jsonify({"success": True, "telemetry": telemetry})

@app.route('/api/release_port', methods=['POST'])
def release_port():
    import subprocess
    try:
        if os.name != 'nt':
            subprocess.run(["pkill", "-f", "serial-monitor"], check=False)
        time.sleep(0.5)
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route('/stream')
def sse():
    def event_stream():
        while True:
            with telemetry_lock:
                data = json.dumps(telemetry)
            yield f"data: {data}\n\n"
            time.sleep(0.1)
    return Response(event_stream(), mimetype="text/event-stream")

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5050, debug=False, threaded=True)
