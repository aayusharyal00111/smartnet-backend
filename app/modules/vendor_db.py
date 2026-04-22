"""
MAC address vendor and device type database.
Provides auto-suggestions for device identification based on MAC prefixes.
"""

import logging

logger = logging.getLogger(__name__)

# Known MAC prefixes with vendor and device type information
MAC_DATABASE = {
    # Apple Devices
    "b8:3b:cc": {"vendor": "Apple Inc.", "type": "iPhone/iPad", "name": "iPhone"},
    "ac:84:c6": {"vendor": "Apple Inc.", "type": "iPhone/iPad", "name": "iPhone"},
    "f8:1a:67": {"vendor": "Apple Inc.", "type": "iPhone/iPad", "name": "iPhone"},
    
    # Samsung Devices
    "70:28:8b": {"vendor": "Samsung", "type": "Smart TV", "name": "Samsung TV"},
    "00:1e:3d": {"vendor": "Samsung", "type": "Smart TV", "name": "Samsung TV"},
    
    # Network Devices
    "04:75:f9": {"vendor": "Router/Modem", "type": "Network Gateway", "name": "Router"},
    "00:1e:06": {"vendor": "Netgear", "type": "Network Device", "name": "Netgear"},
    "00:13:10": {"vendor": "Linksys", "type": "Network Device", "name": "Linksys"},
    
    # Media Devices
    "00:17:88": {"vendor": "Roku", "type": "Streaming Device", "name": "Roku"},
    "44:65:0d": {"vendor": "Google", "type": "Chromecast", "name": "Chromecast"},
    "00:25:9e": {"vendor": "Sony", "type": "PlayStation", "name": "PlayStation"},
    "00:26:5e": {"vendor": "Microsoft", "type": "Xbox", "name": "Xbox"},
    
    # Smart Home
    "b8:27:eb": {"vendor": "Raspberry Pi", "type": "Raspberry Pi", "name": "Raspberry Pi"},
    "dc:a6:32": {"vendor": "Amazon", "type": "Echo Device", "name": "Amazon Echo"},
    
    # Printers
    "00:1e:8f": {"vendor": "HP", "type": "Printer", "name": "HP Printer"},
    "00:21:b7": {"vendor": "Canon", "type": "Printer", "name": "Canon Printer"},
}

# Randomized MAC patterns (common for privacy features)
RANDOMIZED_MAC_PATTERNS = [
    "12:", "1a:", "3e:", "4e:", "72:", "7a:", "c6:", "da:", "ea:", "fa:",
    "2e:", "6e:", "ae:", "be:", "ce:", "de:", "ee:", "fe:"
]

def get_device_suggestion(mac_address):
    """
    Return suggested device info based on MAC address prefix.
    
    Args:
        mac_address (str): MAC address in format XX:XX:XX:XX:XX:XX
        
    Returns:
        dict or None: Dictionary with vendor, device_type, and suggested_name
    """
    if not mac_address:
        return None
    
    # Normalize MAC to uppercase for comparison
    mac_upper = mac_address.upper()
    
    # Check for known MAC prefixes (first 8 chars including colon)
    for prefix, info in MAC_DATABASE.items():
        if mac_upper.startswith(prefix.upper()):
            logger.debug(f"Matched MAC {mac_address} to prefix {prefix}")
            return {
                "vendor": info["vendor"],
                "device_type": info["type"],
                "suggested_name": info["name"]
            }
    
    # Check for randomized MAC addresses (privacy feature)
    for pattern in RANDOMIZED_MAC_PATTERNS:
        if mac_upper.startswith(pattern.upper()):
            logger.debug(f"Identified randomized MAC: {mac_address}")
            return {
                "vendor": "Private/Randomized",
                "device_type": "Mobile Device",
                "suggested_name": "Smartphone/Tablet"
            }
    
    # No match found
    return None