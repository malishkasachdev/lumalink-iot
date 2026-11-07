import time
import json
import threading
import glob
import os
from flask import Flask, render_template, Response, jsonify, request
from flask_cors import CORS
import serial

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

def find_serial_port():
    ports = glob.glob('/dev/cu.usbserial*') + glob.glob('/dev/cu.SLAB_USBtoUART*') + glob.glob('/dev/cu.wchusbserial*')
    return ports[0] if ports else '/dev/cu.usbserial-0001'

def parse_telemetry_line(line):
    global telemetry
    if not line.startswith("TELEMETRY:"):
        return

    try:
        data = json.loads(line[len("TELEMETRY:"):].strip())
        with telemetry_lock:
            if telemetry["is_simulated"]:
                return

            telemetry["dist"] = float(data.get("dist", 999.0))
            telemetry["raw_dist"] = "Clear (>80cm)" if telemetry["dist"] >= 900.0 else f"{telemetry['dist']:.1f} cm"
            telemetry["threat"] = int(data.get("threat", 0))
            telemetry["tti"] = float(data.get("tti", 99.9))
            telemetry["vel"] = float(data.get("vel", 0.0))
            telemetry["light"] = int(data.get("light", 1000))
            telemetry["isDark"] = bool(data.get("isDark", False))
            telemetry["beacon"] = bool(data.get("beacon", False))
            telemetry["guidance"] = str(data.get("guidance", "CLEAR_PATH"))
            telemetry["mode"] = str(data.get("mode", "HIGH_SENSITIVITY"))
            telemetry["temp"] = float(data.get("temp", 25.4))
            telemetry["hum"] = float(data.get("hum", 52.0))
            telemetry["soundSpeed"] = float(data.get("soundSpeed", 346.8))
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

        d = telemetry["dist"]
        if d < 10.0:
            telemetry["guidance"] = "COLLISION_IMMINENT"
            telemetry["ledCruise"] = 0
            telemetry["ledWarn"] = 1
            telemetry["ledStop"] = 1
            telemetry["buzzer"] = True
            telemetry["tti"] = 0.5
        elif d < 25.0:
            telemetry["guidance"] = "OBSTACLE_NEAR"
            telemetry["ledCruise"] = 0
            telemetry["ledWarn"] = 1
            telemetry["ledStop"] = 0
            telemetry["buzzer"] = True
            telemetry["tti"] = 1.4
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
            telemetry["tti"] = 99.9

        telemetry["last_updated"] = time.time()
    return jsonify({"success": True, "telemetry": telemetry})

@app.route('/api/release_port', methods=['POST'])
def release_port():
    import subprocess
    try:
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
