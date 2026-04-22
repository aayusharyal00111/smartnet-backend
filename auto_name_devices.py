#!/usr/bin/env python
"""
Auto-name existing devices based on MAC address.
Run this once to apply suggestions to all current devices.
"""

import sys
import os

# Add the project root to Python path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import create_app
from app.extensions import db
from app.models import Device
from app.modules.vendor_db import get_device_suggestion

def main():
    app = create_app()
    
    with app.app_context():
        devices = Device.query.all()
        updated_count = 0
        named_count = 0
        
        print(f"Found {len(devices)} devices in database")
        print("-" * 80)
        
        for device in devices:
            suggestion = get_device_suggestion(device.mac_address)
            
            if suggestion:
                # Update vendor if it's Unknown
                if device.vendor == "Unknown" and suggestion.get("vendor"):
                    device.vendor = suggestion["vendor"]
                    updated_count += 1
                
                # Update device_type if it's unknown
                if device.device_type == "unknown" and suggestion.get("device_type"):
                    device.device_type = suggestion["device_type"]
                    updated_count += 1
                
                # Set name if it doesn't have one
                if not device.name and suggestion.get("suggested_name"):
                    device.name = suggestion["suggested_name"]
                    named_count += 1
                
                if device.vendor != "Unknown" or device.device_type != "unknown" or device.name:
                    print(f"✓ {device.ip_address:15} | "
                          f"{device.vendor:20} | "
                          f"{device.device_type:15} | "
                          f"{device.name or 'No name':15} | "
                          f"{device.mac_address}")
            else:
                print(f"? {device.ip_address:15} | No suggestion for {device.mac_address}")
        
        if updated_count > 0 or named_count > 0:
            db.session.commit()
            print("-" * 80)
            print(f"✅ Updated {updated_count} devices (vendor/type)")
            print(f"✅ Named {named_count} devices")
        else:
            print("-" * 80)
            print("No devices needed updating")
        
        # Show final summary
        print("\nFinal device list:")
        print("-" * 80)
        for device in Device.query.order_by(Device.last_seen.desc()).all():
            print(f"  {device.name or 'Unnamed':20} | "
                  f"{device.vendor:20} | "
                  f"{device.device_type:15} | "
                  f"{device.ip_address:15}")

if __name__ == "__main__":
    main()





# for running 
# python3 auto_name_devices.py or python auto_name_devices.py