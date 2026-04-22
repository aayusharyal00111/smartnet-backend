# #!/usr/bin/env python
# """
# Network IP checker - shows all devices on your network
# """

# import subprocess
# import socket
# import sys

# def get_my_ip():
#     """Get your computer's IP address"""
#     try:
#         # Connect to a remote server to determine interface
#         s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
#         s.connect(("8.8.8.8", 80))
#         ip = s.getsockname()[0]
#         s.close()
#         return ip
#     except:
#         return "Unknown"

# def get_gateway():
#     """Get router/gateway IP"""
#     try:
#         # Linux/Unix
#         result = subprocess.run(['ip', 'route'], capture_output=True, text=True)
#         for line in result.stdout.split('\n'):
#             if 'default via' in line:
#                 return line.split()[2]
#     except:
#         pass
    
#     try:
#         # macOS alternative
#         result = subprocess.run(['netstat', '-rn'], capture_output=True, text=True)
#         for line in result.stdout.split('\n'):
#             if 'default' in line and 'UG' in line:
#                 parts = line.split()
#                 return parts[1]
#     except:
#         pass
    
#     return "192.168.1.254"  # Default guess

# def ping_host(ip):
#     """Check if host is reachable"""
#     try:
#         result = subprocess.run(
#             ['ping', '-c', '1', '-W', '1', ip],
#             capture_output=True,
#             text=True
#         )
#         return result.returncode == 0
#     except:
#         return False

# def get_hostname(ip):
#     """Try to get hostname"""
#     try:
#         return socket.gethostbyaddr(ip)[0]
#     except:
#         return None

# def scan_network(network_prefix):
#     """Scan a /24 network"""
#     devices = []
#     print(f"\n🔍 Scanning {network_prefix}.0/24...")
#     print("-" * 80)
    
#     for i in range(1, 255):
#         ip = f"{network_prefix}.{i}"
#         if ping_host(ip):
#             hostname = get_hostname(ip)
#             devices.append((ip, hostname))
#             print(f"✓ {ip:15} | {hostname or 'No hostname'}")
    
#     return devices

# if __name__ == "__main__":
#     print("=" * 80)
#     print("Network Information")
#     print("=" * 80)
    
#     my_ip = get_my_ip()
#     gateway = get_gateway()
    
#     print(f"Your IP:      {my_ip}")
#     print(f"Router/Gateway: {gateway}")
    
#     # Determine network prefix
#     if my_ip != "Unknown":
#         network_prefix = ".".join(my_ip.split(".")[:3])
#     else:
#         network_prefix = "192.168.1"
    
#     print(f"Network:      {network_prefix}.0/24")
#     print("=" * 80)
    
#     # Scan network
#     devices = scan_network(network_prefix)
    
#     print("=" * 80)
#     print(f"Total devices found: {len(devices)}")
#     print("=" * 80)





#     #run command
#     # python check_network.py or python3 check_network.py



#!/usr/bin/env python

import subprocess
import socket
import threading
from queue import Queue

def get_my_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except:
        return "Unknown"

def get_hostname(ip):
    try:
        return socket.gethostbyaddr(ip)[0]
    except:
        return None

def ping_host(ip):
    try:
        result = subprocess.run(
            ["ping", "-n", "1", "-w", "500", ip],  # ✅ Windows fix
            stdout=subprocess.DEVNULL
        )
        return result.returncode == 0
    except:
        return False

def worker(queue, results):
    while not queue.empty():
        ip = queue.get()
        if ping_host(ip):
            hostname = get_hostname(ip)
            print(f"✓ {ip:15} | {hostname or 'No hostname'}")
            results.append((ip, hostname))
        queue.task_done()

def scan_network(network_prefix):
    print(f"\n🔍 Scanning {network_prefix}.0/24...")
    print("-" * 60)

    queue = Queue()
    results = []

    for i in range(1, 255):
        queue.put(f"{network_prefix}.{i}")

    threads = []
    for _ in range(50):  # 🔥 faster scanning
        t = threading.Thread(target=worker, args=(queue, results))
        t.start()
        threads.append(t)

    for t in threads:
        t.join()

    return results

if __name__ == "__main__":
    print("=" * 60)
    print("Network Scanner (Improved)")
    print("=" * 60)

    my_ip = get_my_ip()
    print(f"Your IP: {my_ip}")

    if my_ip != "Unknown":
        network_prefix = ".".join(my_ip.split(".")[:3])
    else:
        network_prefix = "192.168.1"

    print(f"Network: {network_prefix}.0/24")

    devices = scan_network(network_prefix)

    print("=" * 60)
    print(f"Total devices found: {len(devices)}")
    print("=" * 60)