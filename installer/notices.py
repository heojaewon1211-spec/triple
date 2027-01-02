"""Writes down whose work the installer carries besides Triple, under which licence, and where its source is.

    python -I -B installer\\notices.py <the Python that is installed> <the file to write>

The list is made of what is really there. Uses nothing but the standard library."""
import sys
from importlib.metadata import distributions
from pathlib import Path

INSIDE = {  # libraries that a package brings along under another licence than its own
    "av": ("FFmpeg, x264 and x265 (GNU GPL, version 2 or later) and other libraries", "https://github.com/PyAV-Org/pyav-ffmpeg"),
    "pi-heif": ("libheif and libde265 (GNU LGPL, version 3 or later)", "https://github.com/strukturag/libheif and https://github.com/strukturag/libde265"),
    "sherpa-onnx": ("espeak-ng (GNU GPL, version 3 or later)", "https://github.com/k2-fsa/sherpa-onnx and https://github.com/csukuangfj/espeak-ng"),
}
HEAD = """Triple is under the MIT licence (LICENSE.txt). This installer also carries the programs and libraries of others, each in files of its own in
the folder "python", as their makers built them (without their tests), and each under its own licence. You may replace any of them with another
version of it.

Those under the GNU General Public License or the GNU Lesser General Public License come without any warranty; the texts of these licences are in the
folder "licenses", and the source of each is at the address beside it. The licence files that the others bring along are in
python\\Lib\\site-packages\\<name>-<version>.dist-info.

Python: Python Software Foundation License, https://www.python.org (python\\LICENSE.txt); built by https://github.com/astral-sh/python-build-standalone
"""


def licence_of(meta) -> str:
    said = meta.get("License-Expression") or " ".join((meta.get("License") or "").split())
    known = [c.rsplit(" :: ", 1)[-1] for c in meta.get_all("Classifier") or [] if c.startswith("License :: ") and not c.endswith("OSI Approved")]
    return said if 0 < len(said) <= 60 else ", ".join(known) or said[:60] or "see its licence file"


def address_of(meta) -> str:
    there = {label.strip().casefold(): at.strip() for label, _, at in (u.partition(",") for u in meta.get_all("Project-URL") or [])}
    for label in ("source", "source code", "sources", "repository", "github", "code"):
        if label in there:
            return there[label]
    return meta.get("Home-page") or there.get("homepage") or next(iter(there.values()), "") or f"https://pypi.org/project/{meta['Name']}/"


def main(root: Path, to: Path) -> None:
    site = next(p for p in (root / "Lib" / "site-packages", *root.glob("lib/python3*/site-packages")) if p.is_dir())
    lines = []
    for meta in sorted((d.metadata for d in distributions(path=[str(site)])), key=lambda m: m["Name"].casefold()):
        name = meta["Name"]
        if name.casefold() in ("triple", "pip"):
            continue
        lines.append(f"{name} {meta['Version']}: {licence_of(meta)}, {address_of(meta)}")
        inside = INSIDE.get(name.casefold().replace("_", "-"))
        if inside:
            lines.append(f"    with {inside[0]}, {inside[1]}")
    to.write_text(HEAD + "\n" + "\n".join(lines) + "\n", encoding="utf-8", newline="\r\n")
    print(f"{to.name}: {len(lines)} lines")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
