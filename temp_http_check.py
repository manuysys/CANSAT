import urllib.request, json

url = "http://192.168.68.240:8080/api/mission"
try:
    req = urllib.request.urlopen(url, timeout=5)
    data = json.loads(req.read())
    print(f"OK {req.status}")
    print(f"  Frames: {data.get('n_frames')}")
    print(f"  Diag: {data.get('ultimo', {}).get('diag')}")
    print(f"  Alt: {data.get('ultimo', {}).get('alt_m')} m")
    print(f"  People: {data.get('ultimo', {}).get('people')}")
    print(f"  Vehicles: {data.get('ultimo', {}).get('vehicles')}")
except Exception as e:
    print(f"ERR: {e}")
