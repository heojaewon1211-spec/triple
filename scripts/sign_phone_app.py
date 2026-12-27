"""Signs the phone app with the key of make-phone-key.ps1, from the environment (PHONE_KEY), and checks the result.

    python scripts/sign_phone_app.py app-release-unsigned.apk Triple-Phone-2.7.0.apk
"""
import base64
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path


def apksigner() -> str:
    home = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or ""
    tools = [d for d in Path(home, "build-tools").glob("*") if re.fullmatch(r"[\d.]+", d.name)]
    if not tools:
        raise SystemExit("no build-tools in ANDROID_HOME")
    newest = max(tools, key=lambda d: [int(n) for n in d.name.split(".") if n])
    return str(newest / ("apksigner.bat" if os.name == "nt" else "apksigner"))


def main(apk: str, out: str) -> None:
    password, _, pfx = os.environ.get("PHONE_KEY", "").strip().partition(" ")
    if not pfx:
        raise SystemExit("PHONE_KEY is not set, or is not the line make-phone-key.ps1 made")
    tool = apksigner()
    with tempfile.TemporaryDirectory() as folder:
        store = Path(folder) / "key.pfx"
        store.write_bytes(base64.b64decode(pfx, validate=True))
        env = {k: v for k, v in os.environ.items() if k != "PHONE_KEY"} | {"KEY_WORD": password}
        subprocess.run([tool, "sign", "--ks", str(store), "--ks-type", "PKCS12", "--ks-pass", "env:KEY_WORD", "--key-pass", "env:KEY_WORD", "--out", out, apk],
                       check=True, env=env)
    said = subprocess.run([tool, "verify", "--print-certs", out], check=True, capture_output=True, text=True).stdout
    print(out, "is signed;", next((r.strip() for r in said.splitlines() if "SHA-256" in r), said))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
