"""2.10.0: the installer carries half as many files (installer/trim.py), and the same source always gives the same file."""
import importlib.util
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("trim", ROOT / "installer" / "trim.py")
trim = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trim)


def python(root: Path, *more) -> Path:
    site = root / "Lib" / "site-packages"
    for name, text in {"os2.py": "x = 1\n", "idlelib/a.py": "", "site-packages/anthropic/__init__.py": "from .plain.thing import NUMBER\n", "site-packages/anthropic/plain/thing.py": "NUMBER = 7\n",
                       "site-packages/anthropic/py.typed": "", "site-packages/other/__init__.py": "", "site-packages/other/tests/__init__.py": "", "site-packages/other/tests/test_a.py": "",
                       "site-packages/other/test/data.bin": "needed", **dict(more)}.items():
        p = root / "Lib" / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return site


def test_a_package_of_many_files_is_read_from_one(tmp_path):
    site = python(tmp_path)
    trim.main(tmp_path)
    assert not (site / "anthropic").exists() and (site / "anthropic.pth").read_text() == "anthropic.zip\n"
    said = subprocess.run([sys.executable, "-I", "-S", "-c", f"import site; site.addsitedir({str(site)!r}); import anthropic; print(anthropic.NUMBER, anthropic.__file__)"], capture_output=True, text=True)
    assert said.stdout.startswith("7 ") and "anthropic.zip" in said.stdout, said.stderr


def test_only_tests_go(tmp_path):
    site = python(tmp_path)
    trim.main(tmp_path)
    assert not (site / "other" / "tests").exists() and not (tmp_path / "Lib" / "idlelib").exists()
    assert (site / "other" / "test" / "data.bin").exists() and (site / "other" / "__init__.py").exists() and (tmp_path / "Lib" / "os2.py").exists()


def test_what_is_more_than_python_stays_a_folder(tmp_path):
    site = python(tmp_path, ("site-packages/anthropic/fast.pyd", "x"))
    trim.main(tmp_path)
    assert (site / "anthropic" / "fast.pyd").exists() and not (site / "anthropic.zip").exists()


def test_the_same_source_gives_the_same_files(tmp_path):
    for name in ("a", "b"):
        python(tmp_path / name)
        trim.main(tmp_path / name)
    a, b = ({p.relative_to(tmp_path / n).as_posix(): p.read_bytes() for p in (tmp_path / n).rglob("*") if p.is_file()} for n in ("a", "b"))
    assert a == b and any(n.endswith(".pyc") for n in a)
    with zipfile.ZipFile(tmp_path / "a" / "Lib" / "site-packages" / "anthropic.zip") as z:
        assert {"anthropic/", "anthropic/plain/", "anthropic/plain/thing.pyc"} <= set(z.namelist())


def test_it_says_whose_work_the_installer_carries(tmp_path):
    """2.10.1: also of what was brought along inside another package."""
    site = tmp_path / "Lib" / "site-packages"
    for name, lines in {"triple": "License: MIT", "pystray": "License: LGPLv3\nHome-page: https://example.org/pystray", "pi_heif": "License: BSD-3-Clause\nProject-URL: Source, https://example.org/heif",
                        "av": "License-Expression: BSD-3-Clause", "long": "License: Copyright (c) somebody, and then the whole text of it, over many lines of text\nClassifier: License :: OSI Approved :: BSD License",
                        "silent": "Summary: says nothing"}.items():
        folder = site / f"{name}-1.0.dist-info"
        folder.mkdir(parents=True)
        (folder / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0\n{lines}\n", encoding="utf-8")
    to = tmp_path / "THIRD-PARTY.txt"
    done = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "installer" / "notices.py"), str(tmp_path), str(to)], capture_output=True, text=True)
    said = to.read_text(encoding="utf-8")
    assert done.returncode == 0, done.stderr
    assert "pystray 1.0: LGPLv3, https://example.org/pystray\n" in said and "long 1.0: BSD License, https://pypi.org/project/long/\n" in said and "silent 1.0: see its licence file, " in said
    assert "pi_heif 1.0: BSD-3-Clause, https://example.org/heif\n    with libheif and libde265 (GNU LGPL" in said and "    with FFmpeg, x264 and x265 (GNU GPL" in said and "\ntriple 1.0" not in said
    for name in ("GPL-2", "GPL-3", "LGPL-3"):
        assert "GENERAL PUBLIC LICENSE" in (ROOT / "installer" / "licenses" / f"{name}.txt").read_text(encoding="utf-8")[:120]
