from datetime import datetime
import json
import random
import statistics
import time
import paho.mqtt.client as mqtt

BROKER = "192.168.1.5"
PORT = 1883
STUDENT_ID = "23P0297"
A = int(STUDENT_ID[-1])        # 7
T_HIGH = 25 + (A % 4)          # 28
T_LOW = T_HIGH - 1             # 27

TOPIC_READING = f"mct431/{STUDENT_ID}/reading"
TOPIC_REPLY = f"mct431/{STUDENT_ID}/reply"
TOPIC_CMD = f"mct431/{STUDENT_ID}/cmd"
SUMMARY_FILE = "task2_summary.txt"

led_state = None
pending_cmd = None
cmd_sent_ts = None
rtt_records = []  # list of (cmd_sent, reply_recv, rtt_ms)

noisy_state_hyst = None
noisy_state_single = None
prev_noisy_val = None
cmd_count_hyst = 0
cmd_count_single = 0
crossings_single = 0
samples_processed = 0


def publish_cmd(client, state: str):
    global pending_cmd, cmd_sent_ts, led_state
    cmd_sent_ts = time.perf_counter()
    pending_cmd = (f"LED {state}", f"led {state.lower()}")
    client.publish(TOPIC_CMD, f"LED {state}", qos=1)
    led_state = state
    stamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
    print(f"[{stamp}] Published LED {state}")


def on_connect(client, userdata, flags, reason_code, properties=None):
    if reason_code == 0:
        client.subscribe([(TOPIC_READING, 1), (TOPIC_REPLY, 1)])
        print(f"Subscribed to reading & reply. T_HIGH={T_HIGH}, T_LOW={T_LOW}")
    else:
        print(f"Connect failed: rc={reason_code}")


def on_message(client, userdata, msg):
    global pending_cmd, cmd_sent_ts
    global noisy_state_hyst, noisy_state_single, prev_noisy_val
    global cmd_count_hyst, cmd_count_single, crossings_single, samples_processed

    text = msg.payload.decode("utf-8").strip()

    if msg.topic == TOPIC_REPLY:
        if pending_cmd is not None and cmd_sent_ts is not None:
            sent_label, expected_reply = pending_cmd
            if text.lower() == expected_reply:
                rtt_ms = (time.perf_counter() - cmd_sent_ts) * 1000.0
                rtt_records.append((sent_label, text.lower(), rtt_ms))
                print(
                    f"  Reply '{text}' -> RTT = {rtt_ms:.2f} ms "
                    f"(n={len(rtt_records)})"
                )
                pending_cmd = None
                cmd_sent_ts = None
        return

    try:
        val = float(json.loads(text)["value"])
    except (ValueError, KeyError, json.JSONDecodeError):
        return

    samples_processed += 1

    # Hysteresis LED control
    if val > T_HIGH and led_state != "ON":
        publish_cmd(client, "ON")
    elif val < T_LOW and led_state != "OFF":
        publish_cmd(client, "OFF")

    # Offline noise-injection comparison
    noisy = val + random.uniform(-1.0, 1.0)
    if prev_noisy_val is not None:
        if (prev_noisy_val < T_HIGH <= noisy) or (prev_noisy_val > T_HIGH >= noisy):
            crossings_single += 1
    prev_noisy_val = noisy

    desired_single = "ON" if noisy >= T_HIGH else "OFF"
    if desired_single != noisy_state_single:
        noisy_state_single = desired_single
        cmd_count_single += 1

    if noisy > T_HIGH and noisy_state_hyst != "ON":
        noisy_state_hyst = "ON"
        cmd_count_hyst += 1
    elif noisy < T_LOW and noisy_state_hyst != "OFF":
        noisy_state_hyst = "OFF"
        cmd_count_hyst += 1


def main():
    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"ctrl-{STUDENT_ID}",
        clean_session=False,
    )
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(BROKER, PORT, keepalive=60)
    client.loop_forever()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        rtts = [r[2] for r in rtt_records]
        mean_rtt = statistics.mean(rtts) if rtts else 0.0
        ratio_single = (
            f"{cmd_count_single / crossings_single:.2f}"
            if crossings_single > 0
            else "N/A"
        )
        ratio_hyst = (
            f"{cmd_count_hyst / crossings_single:.2f}"
            if crossings_single > 0
            else "N/A"
        )

        lines = [
            f"samples={samples_processed}, replies={len(rtt_records)}, mean_rtt_ms={mean_rtt:.2f}",
            f"crossings={crossings_single}, single_cmds={cmd_count_single} (ratio={ratio_single}), "
            f"hyst_cmds={cmd_count_hyst} (ratio={ratio_hyst})",
        ]
        for idx, (s_cmd, r_cmd, ms) in enumerate(rtt_records[:6], start=1):
            lines.append(f"RTT_{idx}: {s_cmd} -> {r_cmd} = {ms:.2f} ms")

        output = "\n".join(lines)
        print("\n" + output)
        with open(SUMMARY_FILE, "w", encoding="utf-8") as f:
            f.write(output + "\n")