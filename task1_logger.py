import csv
import json
import os
import statistics
import time
from collections import deque
import paho.mqtt.client as mqtt

BROKER = "192.168.1.5"    # Laptop Wi-Fi IPv4 running Mosquitto
PORT = 1883
ID = "23P0297"            # Smaller of 23P0297 and 23P0322
A = int(ID[-1])           # 7
N = 5 + A                 # 12

TOPIC_READING = f"mct431/{ID}/reading"
CSV_FILE = "readings.csv"

window = deque(maxlen=N)
expected_seq = None
seen_seqs = set()
missing_count = 0
repeat_count = 0


def ensure_csv_header(path: str) -> None:
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["time", "seq", "value"])


def on_connect(client, userdata, flags, reason_code, properties=None):
    if reason_code == 0:
        client.subscribe(TOPIC_READING, qos=1)
        print(f"Subscribed to {TOPIC_READING} (QoS 1), N={N}")
    else:
        print(f"Connect failed: {reason_code}")


def on_message(client, userdata, msg):
    global expected_seq, missing_count, repeat_count

    try:
        payload = json.loads(msg.payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(f"Invalid JSON payload: {exc}")
        return

    ts = payload.get("time", time.strftime("%H:%M:%S"))
    seq = int(payload["seq"])
    value = float(payload["value"])

    print(f"time={ts} seq={seq} value={value}")

    with open(CSV_FILE, "a", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow([ts, seq, value])

    # (c) Sequence gap / duplicate detection
    if expected_seq is None:
        expected_seq = seq
    elif seq > expected_seq:
        for k in range(expected_seq, seq):
            print(f"missing {k}")
            missing_count += 1
    elif seq < expected_seq or seq in seen_seqs:
        print(f"repeat {seq}")
        repeat_count += 1

    seen_seqs.add(seq)
    expected_seq = seq + 1

    # (b) Rolling min / mean / max every N readings
    window.append(value)
    if len(window) == N and len(seen_seqs) % N == 0:
        print(
            f"[STATS N={N}] min={min(window):.3f} "
            f"mean={statistics.mean(window):.3f} max={max(window):.3f}"
        )


def main():
    ensure_csv_header(CSV_FILE)
    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"logger-{ID}",
    )
    client.on_connect = on_connect
    client.on_message = on_message

    client.connect(BROKER, PORT, keepalive=60)
    client.loop_start()
    try:
        time.sleep(60)
    finally:
        client.loop_stop()
        client.disconnect()
        print(f"Done. missing={missing_count}, repeats={repeat_count}")


if __name__ == "__main__":
    main()