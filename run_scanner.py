"""
Background device scanner for Flask.
Continuously scans network and updates devices table + broadcasts updates.
"""


import time
import threading

SCAN_INTERVAL = 3

def periodic_scan(app):
    with app.app_context():         
        while True:
            try:
                from app.update_devices import update_devices
                update_devices()
            except Exception as e:
                print(f"[periodic_scan] Error during update: {e}")
            time.sleep(SCAN_INTERVAL)

def start_background_scanner(app):   
    thread = threading.Thread(target=periodic_scan, args=(app,), daemon=True)
    thread.start()
    print("[run_scanner] Device scanner started in background thread.")