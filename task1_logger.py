import csv
import json
import os
import statistics
import time
from collections import deque
import paho.mqtt.client as mqtt

BROKER = "192.168.1.5"
PORT = 1883
STUDENT_ID = "23P0297"
A = int(STUDENT_ID[-1])        # 7
N = 5 + A                      # 12
TOPIC_READING = f"mct431/{STUDENT_ID}/reading"
CSV_FILE = "readings.csv"
SUMMARY_FILE = "task1_summary.txt"

window = deque(maxlen=N)
expected_seq = None
seen_seqs = set()
received_count = 0
missing_count = 0
repeat_count = 0
stats_lines = []


def ensure_csv_header(path: str) -> None:
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        with open(path, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(["time", "seq", "value"])


def on_connect(client, userdata, flags, reason_code, properties=None):
    if reason_code == 0:
        client.subscribe(TOPIC_READING, qos=1)
        print(f"Connected & subscribed to {TOPIC_READING} (QoS 1), N={N}")
    else:
        print(f"Connect failed: rc={reason_code}")


def on_message(client, userdata, msg):
    global expected_seq, received_count, missing_count, repeat_count

    try:
        payload = json.loads(msg.payload.decode("utf-8"))
        ts = str(payload.get("time", time.strftime("%H:%M:%S")))
        seq = int(payload["seq"])
        value = float(payload["value"])
    except (ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"[WARN] Bad payload: {msg.payload!r} ({exc})")
        return

    print(f"time={ts} seq={seq} value={value:.2f}")
    with open(CSV_FILE, "a", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow([ts, seq, value])

    received_count += 1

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

    window.append(value)
    if len(window) == N and received_count % N == 0:
        line = (
            f"[STATS N={N}] min={min(window):.3f} "
            f"mean={statistics.mean(window):.3f} max={max(window):.3f}"
        )
        print(line)
        stats_lines.append(line)


def main():
    ensure_csv_header(CSV_FILE)
    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"logger-{STUDENT_ID}",
        clean_session=False,
    )
    client.on_connect = on_connect
    client.on_message = on_message

    client.connect(BROKER, PORT, keepalive=60)
    client.loop_start()
    try:
        time.sleep(60)
    except KeyboardInterrupt:
        print("\nStopped early by user.")
    finally:
        client.loop_stop()
        client.disconnect()

    summary = (
        f"received={received_count}, unique_seqs={len(seen_seqs)}, "
        f"missing={missing_count}, repeats={repeat_count}\n"
        + "\n".join(stats_lines[-3:])
    )
    print(f"Done. {summary}")
    with open(SUMMARY_FILE, "w", encoding="utf-8") as f:
        f.write(summary + "\n")


if __name__ == "__main__":
    main()
