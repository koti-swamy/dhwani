"""Run JavaScript in the app's page on the connected phone, and print the answer. Needs the debug build, adb and `websockets`.

    python android/tools/page.py "location.href"      (add -s SERIAL first if more than one device is connected)
"""
import json
import subprocess
import sys
import urllib.request

from websockets.sync.client import connect

arguments = sys.argv[1:]
adb = ["adb"]
if arguments[0] == "-s":
    adb += arguments[:2]
    del arguments[:2]
pid = subprocess.run([*adb, "shell", "pidof", "io.github.kotiswamy.dhwani.debug"], capture_output=True, text=True, check=True).stdout.strip()
port = subprocess.run([*adb, "forward", "tcp:0", f"localabstract:webview_devtools_remote_{pid}"], capture_output=True, text=True, check=True).stdout.strip()
try:
    page = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=10))[0]
    with connect(page["webSocketDebuggerUrl"], origin=None, max_size=None, open_timeout=10) as to:
        to.send(json.dumps({"id": 1, "method": "Runtime.evaluate", "params": {
            "expression": f"(async () => ({arguments[0]}))()", "awaitPromise": True, "returnByValue": True, "userGesture": True}}))
        while (answer := json.loads(to.recv(timeout=300))).get("id") != 1:
            pass
finally:
    subprocess.run([*adb, "forward", "--remove", f"tcp:{port}"], check=False)
result = answer.get("result", {})
if "exceptionDetails" in result:
    sys.exit(result["exceptionDetails"].get("exception", {}).get("description", "failed"))
print(json.dumps(result.get("result", {}).get("value"), ensure_ascii=False, indent=1))
