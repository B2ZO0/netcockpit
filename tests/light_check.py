"""Used by CI on a real light install: waits until a device has the expected state in the cockpit.
python3 tests/light_check.py NAME up|down SECONDS   (from the NetCockpit folder: the password is read in .env)
"down" also expects the alert the cockpit raises by itself."""
import http.cookiejar
import json
import re
import sys
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8088"


def main():
    name, want, seconds = sys.argv[1], sys.argv[2], int(sys.argv[3])
    password = re.search(r"^COCKPIT_PASSWORD=(.*)$", open(".env", encoding="utf-8").read(), re.M).group(1)
    web = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    login = urllib.request.Request(f"{BASE}/api/login", json.dumps({"password": password}).encode(), {"Content-Type": "application/json"})
    end, seen = time.time() + seconds, None
    while time.time() < end:
        try:
            web.open(login, timeout=10)
            get = lambda path: json.load(web.open(f"{BASE}/{path}", timeout=20))
            state = {r["name"]: r["status"] for r in get("api/inventory")["rows"]}.get(name)
            d = get("api/alerts")
            alerts = [a["node_name"] for a in d["alerts"] if a["source"] == "NetCockpit"]
            seen = f"{name}: {state}, light: {d['features']['light']}, alerts: {alerts}"
            if d["features"]["light"] and state == want and (name in alerts) == (want == "down"):
                print(seen)
                return 0
        except (urllib.error.URLError, OSError) as e:
            seen = str(e)
        time.sleep(5)
    print(f"expected {want} within {seconds} s, got: {seen}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
