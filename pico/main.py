"""
cat-feed-tracker / pico/main.py
Pico W: detect the reed switch -> send events to the VPS

Wiring:
  - GP14 : reed switch (LOW when shorted to GND = closed)
  - uses the internal pull-up

States:
  - LOW  = the shelf is closed (the magnet is near the reed switch)
  - HIGH = the shelf opened -> feeding event

secrets.py (only on the Pico W itself, not managed in dotfiles):
  WIFI_SSID, WIFI_PASSWORD, SERVER_URL, DEVICE_TOKEN
"""

import network
import ntptime
import urequests
import ujson
import utime
import machine
from machine import Pin
from secrets import WIFI_SSID, WIFI_PASSWORD, SERVER_URL, DEVICE_TOKEN

PIN_SWITCH = 14
DEBOUNCE_MS = 200
COOLDOWN_SEC = 30
RETRY_MAX = 3
RETRY_WAIT_MS = 2000

# machine.reset() once consecutive errors reach this count
MAX_CONSECUTIVE_ERRORS = 10
# Interval for checking the WiFi connection (seconds)
WIFI_CHECK_INTERVAL_SEC = 60

switch = Pin(PIN_SWITCH, Pin.IN, Pin.PULL_UP)
last_open_time = 0


def connect_wifi():
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if wlan.isconnected():
        return True
    wlan.connect(WIFI_SSID, WIFI_PASSWORD)
    for _ in range(20):
        if wlan.isconnected():
            print("WiFi connected:", wlan.ifconfig()[0])
            return True
        utime.sleep(1)
    print("WiFi connect failed")
    return False


def ensure_wifi():
    """Try to reconnect if WiFi is down. True on success."""
    wlan = network.WLAN(network.STA_IF)
    if wlan.isconnected():
        return True
    print("WiFi lost, reconnecting...")
    wlan.active(False)
    utime.sleep(1)
    wlan.active(True)
    wlan.connect(WIFI_SSID, WIFI_PASSWORD)
    for _ in range(20):
        if wlan.isconnected():
            print("WiFi reconnected:", wlan.ifconfig()[0])
            return True
        utime.sleep(1)
    print("WiFi reconnect failed")
    return False


def sync_ntp():
    try:
        ntptime.settime()
        print("NTP synced:", utime.localtime())
    except Exception as e:
        print("NTP sync failed (continuing):", e)


def send_event(sent_at_iso: str) -> bool:
    headers = {
        "Authorization": "Bearer " + DEVICE_TOKEN,
        "Content-Type": "application/json",
    }
    payload = ujson.dumps({"sent_at": sent_at_iso})
    for attempt in range(1, RETRY_MAX + 1):
        try:
            res = urequests.post(SERVER_URL, data=payload, headers=headers)
            status = res.status_code
            res.close()
            if status in (200, 201):
                print("event sent ok:", sent_at_iso)
                return True
            print("server error:", status, "attempt", attempt)
        except Exception as e:
            print("send error:", e, "attempt", attempt)
        if attempt < RETRY_MAX:
            utime.sleep_ms(RETRY_WAIT_MS)
    print("send failed after", RETRY_MAX, "attempts")
    return False


def iso_now() -> str:
    t = utime.localtime()
    return "{:04d}-{:02d}-{:02d}T{:02d}:{:02d}:{:02d}Z".format(
        t[0], t[1], t[2], t[3], t[4], t[5]
    )


def main():
    global last_open_time
    if not connect_wifi():
        utime.sleep(10)
        machine.reset()

    sync_ntp()

    prev_state = switch.value()
    last_open_time = utime.time()  # treat right after boot as cooldown (prevents false sends)
    print(
        "cat-feed-tracker started. initial state:", "OPEN" if prev_state else "CLOSED"
    )

    consecutive_errors = 0
    last_wifi_check = utime.time()

    while True:
        try:
            # Check the WiFi connection periodically
            now = utime.time()
            if now - last_wifi_check >= WIFI_CHECK_INTERVAL_SEC:
                last_wifi_check = now
                if not ensure_wifi():
                    print("WiFi unavailable, will retry later")
                    consecutive_errors += 1
                    if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                        print("too many errors, resetting...")
                        utime.sleep(2)
                        machine.reset()
                    continue
                else:
                    consecutive_errors = 0


            current_state = switch.value()
            if prev_state == 0 and current_state == 1:
                utime.sleep_ms(DEBOUNCE_MS)
                if switch.value() == 1:
                    now = utime.time()
                    if now - last_open_time >= COOLDOWN_SEC:
                        last_open_time = now
                        print("shelf opened → sending event")
                        if not ensure_wifi():
                            print("WiFi down, event lost")
                            consecutive_errors += 1
                        elif not send_event(iso_now()):
                            consecutive_errors += 1
                        else:
                            consecutive_errors = 0
                    else:
                        print("cooldown active, skip")
            prev_state = current_state

            utime.sleep_ms(50)

        except KeyboardInterrupt:
            print("interrupted, exiting")
            break
        except Exception as e:
            consecutive_errors += 1
            print(
                "loop error ({}/{}): {}".format(
                    consecutive_errors, MAX_CONSECUTIVE_ERRORS, e
                )
            )
            if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                print("too many consecutive errors, resetting...")
                utime.sleep(2)
                machine.reset()
            utime.sleep(5)


main()
