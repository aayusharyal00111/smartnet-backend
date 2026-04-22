
"""
Scheduler jobs – wired up in app factory via APScheduler.

Each job runs inside the Flask application context.
"""

import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


# ── Job: Router check ─────────────────────────────────────────────────────────

def job_check_router(app):
    """Ping router, measure bandwidth, save metric, run anomaly rules."""
    with app.app_context():
        from app.extensions import db
        from app.models import NetworkMetric
        from app.modules.router_monitor import collect_router_metrics
        from app.modules.anomaly_detector import evaluate_metric_rules, save_anomaly
        from app.modules.alert_system import create_alert

        cfg = app.config
        data = collect_router_metrics(cfg["ROUTER_IP"])

        metric = NetworkMetric(**data)
        db.session.add(metric)
        db.session.commit()

        
        
        # Enhanced logging with emoji for better visibility
        if data['is_online']:
            logger.info(f"✅ Router ONLINE | Latency: {data['latency_ms']}ms | Bandwidth: {data['bandwidth_usage_mbps']}Mbps")
        else:
            logger.warning(f"⚠️ Router OFFLINE | No response from {cfg['ROUTER_IP']}")

        # Run rules
        anomalies = evaluate_metric_rules(data, cfg)
        for a in anomalies:
            saved = save_anomaly(a)
            if saved:
                create_alert(saved, cfg)


# ── Job: Speed test ──────────────────────────────────────────────────────────

def job_speed_test(app):
    """Run speedtest and update the most recent metric row (or create new)."""
    with app.app_context():
        from app.extensions import db
        from app.models import NetworkMetric
        from app.modules.router_monitor import run_speed_test

        result = run_speed_test()
        if not result or not result.get('download_mbps'):
            logger.warning("⚠️ Speed test failed - check internet connection")
            return

        metric = NetworkMetric(
            is_online=True,
            download_mbps=result.get("download_mbps"),
            upload_mbps=result.get("upload_mbps"),
        )
        db.session.add(metric)
        db.session.commit()
        logger.info(f"✅ Speed test saved: ↓{result.get('download_mbps')} Mbps ↑{result.get('upload_mbps')} Mbps")


# ── Job: Device scan ─────────────────────────────────────────────────────────

def job_scan_devices(app):
    """Scan local network; update device records; fire anomaly rules."""
    with app.app_context():
        from app.extensions import db
        from app.models import Device, DeviceHistory
        from app.modules.device_scanner import scan_network
        from app.modules.anomaly_detector import evaluate_device_rules, save_anomaly
        from app.modules.alert_system import create_alert

        cfg = app.config
        found_devices = scan_network(cfg["LOCAL_NETWORK"])
        found_macs = {d["mac"] for d in found_devices}

        # Mark previously active devices as inactive if not found
        active_devices = Device.query.filter_by(is_active=True).all()
        for dev in active_devices:
            if dev.mac_address not in found_macs:
                dev.is_active = False
                db.session.add(DeviceHistory(device_id=dev.id, status="offline",
                                            ip_address=dev.ip_address))
                anomaly = evaluate_device_rules(dev.to_dict(), "disconnected")
                if anomaly:
                    saved = save_anomaly(anomaly)
                    if saved:
                        create_alert(saved, cfg)

        # Track statistics for logging
        new_devices_count = 0
        auto_named_count = 0
        updated_devices_count = 0

        # Upsert found devices
        for d in found_devices:
            device = Device.query.filter_by(mac_address=d["mac"]).first()
            is_new = device is None

            if is_new:
                # Get the suggested name from the scanner (if available)
                suggested_name = d.get("suggested_name")
                
                # Create new device with enriched info
                device = Device(
                    mac_address=d["mac"],
                    ip_address=d["ip"],
                    hostname=d.get("hostname"),
                    name=suggested_name,  # Auto-name from suggestion!
                    vendor=d.get("vendor", "Unknown"),
                    device_type=d.get("device_type", "unknown"),
                    is_active=True,
                )
                db.session.add(device)
                db.session.flush()   # get device.id
                new_devices_count += 1
                
                # Log with emoji for better visibility
                if device.name:
                    logger.info(f"✨ NEW DEVICE: {device.name} ({d['ip']}) - {device.vendor}")
                else:
                    logger.info(f"📱 NEW DEVICE: {d['mac']} ({d['ip']}) - No name suggestion")
            else:
                # Update existing device
                was_active = device.is_active
                device.ip_address = d["ip"]
                device.hostname = d.get("hostname") or device.hostname
                
                # Update vendor if it was Unknown and we have better info
                if (device.vendor == "Unknown" or not device.vendor) and d.get("vendor") != "Unknown":
                    device.vendor = d["vendor"]
                    updated_devices_count += 1
                    logger.debug(f"Updated vendor for {device.mac_address}: {device.vendor}")
                
                # Update device_type if it was unknown and we have better info
                if (device.device_type == "unknown" or not device.device_type) and d.get("device_type") != "unknown":
                    device.device_type = d["device_type"]
                    updated_devices_count += 1
                    logger.debug(f"Updated type for {device.mac_address}: {device.device_type}")
                
                # Auto-name if device doesn't have a name yet and we have a suggestion
                if not device.name and d.get("suggested_name"):
                    device.name = d["suggested_name"]
                    auto_named_count += 1
                    logger.info(f"🏷️ AUTO-NAMED: {device.name} ({d['ip']})")
                
                device.is_active = True
                device.last_seen = datetime.now(timezone.utc)

                if not was_active:
                    # Came back online
                    db.session.add(DeviceHistory(device_id=device.id, status="online",
                                                ip_address=d["ip"]))
                    logger.info(f"🟢 DEVICE ONLINE: {device.name or device.mac_address} ({d['ip']})")

            # Unknown device anomaly (new or previously flagged)
            if is_new or not device.is_known:
                anomaly = evaluate_device_rules(device.to_dict(), "connected")
                if anomaly:
                    saved = save_anomaly(anomaly)
                    if saved:
                        create_alert(saved, cfg)

        db.session.commit()
        
        # Summary statistics
        total_named = Device.query.filter(Device.name.isnot(None)).count()
        total_devices = Device.query.count()
        
        logger.info(f"✅ Device scan complete: {len(found_devices)} devices found")
        if new_devices_count > 0 or auto_named_count > 0:
            logger.info(f"   📊 Stats: {new_devices_count} new, {auto_named_count} auto-named, "
                       f"{updated_devices_count} updated")
        logger.info(f"   🏷️ Named devices: {total_named}/{total_devices} "
                   f"({total_named*100//total_devices if total_devices else 0}%)")


# ── Register jobs with scheduler ─────────────────────────────────────────────

def register_jobs(scheduler, app):
    """Attach all background jobs to the APScheduler instance."""
    cfg = app.config

    # Add scheduled jobs
    scheduler.add_job(
        id="check_router",
        func=job_check_router,
        args=[app],
        trigger="interval",
        seconds=cfg["ROUTER_CHECK_INTERVAL"],
        replace_existing=True,
    )

    scheduler.add_job(
        id="speed_test",
        func=job_speed_test,
        args=[app],
        trigger="interval",
        seconds=cfg["SPEED_TEST_INTERVAL"],
        replace_existing=True,
    )

    scheduler.add_job(
        id="scan_devices",
        func=job_scan_devices,
        args=[app],
        trigger="interval",
        seconds=cfg["DEVICE_SCAN_INTERVAL"],
        replace_existing=True,
    )
    
    import threading

    # ── RUN ALL JOBS IMMEDIATELY ON STARTUP ──
    print("\n" + "="*70)
    print("🚀 NETWORK MONITOR STARTING")
    print("="*70)
    print("📡 Running initial data collection...")
    print("-"*70)

    # Run router check immediately (fast ~2s)
    print("  📶 Checking router status...")
    try:
        job_check_router(app)
        print("  ✅ Router check complete")
    except Exception as e:
        print(f"  ❌ Router check failed: {e}")

    # Run device scan immediately (fast ~5s)
    print("\n  🔍 Scanning network for devices...")
    try:
        job_scan_devices(app)
        print("  ✅ Device scan complete")
    except Exception as e:
        print(f"  ❌ Device scan failed: {e}")

    # Run speed test in a BACKGROUND thread — takes 30-60s and would
    # otherwise freeze the entire app startup. The scheduler will also
    # repeat it every SPEED_TEST_INTERVAL seconds automatically.
    def _run_speed_test_bg():
        print("\n  🚀 Speed test running in background (30-60s)...")
        try:
            job_speed_test(app)
            print("  ✅ Background speed test complete")
        except Exception as e:
            print(f"  ❌ Background speed test failed: {e}")

    threading.Thread(target=_run_speed_test_bg, daemon=True).start()

    print("-"*70)
    print("✅ Router + device init complete! Speed test running in background.")
    print(f"🔁 Speed test repeats every {cfg['SPEED_TEST_INTERVAL']}s automatically.")
    print("📊 API available at: http://localhost:5000/api/dashboard/")
    print("="*70 + "\n")

    logger.info("📋 All background jobs registered. Speed test started in background thread.")