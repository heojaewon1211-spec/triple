"""Makes what the installer carries small in number: every file costs the installer a moment when it is put in, and again when it is taken out.

    python -I -B installer\\trim.py <the Python that is installed>

Tests and demonstrations of other people's packages go, a package of thousands of little files that are only Python becomes one zip file (Python
reads from it as from a folder), and everything is compiled so that the same source gives the same file: an update leaves those alone.
Uses nothing but the standard library."""
import compileall
import shutil
import sys
import zipfile
from pathlib import Path
from py_compile import PycInvalidationMode, compile as compiled

NOT_NEEDED = ("test", "tests", "idle_test")
ROOT_NOT_NEEDED = ("include", "tcl/tk8.6/demos")
LIB_NOT_NEEDED = ("idlelib", "turtledemo", "test", "lib2to3/tests", "distutils/tests", "ensurepip/_bundled")
IN_A_ZIP = ("anthropic",)
STAYS = {".py", ".pyi", ".typed", ".md", ".keep", ".txt", ""}


def zipped(site: Path, name: str) -> int:
    """`name` as name.zip beside it, found through name.pth. Left as it is when anything in it is more than Python."""
    folder = site / name
    files = [p for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts] if folder.is_dir() else []
    if not files or any(p.suffix not in STAYS for p in files):
        return 0
    with zipfile.ZipFile(site / f"{name}.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for folder_in in sorted({d for p in files for d in p.relative_to(site).parents if d.parts}):
            z.writestr(zipfile.ZipInfo(folder_in.as_posix() + "/", (2020, 1, 1, 0, 0, 0)), b"")  # a package without __init__.py is found by its folder
        for p in sorted(files):
            inside = p.relative_to(site).as_posix()
            put(z, inside, p.read_bytes())
            if p.suffix == ".py":
                made = p.with_suffix(".tmp-pyc")
                compiled(str(p), str(made), dfile=inside, doraise=True, invalidation_mode=PycInvalidationMode.UNCHECKED_HASH)
                put(z, inside + "c", made.read_bytes())
                made.unlink()
    (site / f"{name}.pth").write_text(f"{name}.zip\n", encoding="ascii")
    shutil.rmtree(folder)
    return len(files)


def put(z: zipfile.ZipFile, name: str, data: bytes) -> None:
    """Always with the same time: the same source gives the same zip."""
    one = zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0))
    one.compress_type = zipfile.ZIP_DEFLATED
    z.writestr(one, data)


def main(root: Path) -> None:
    lib = next(p for p in (root / "Lib", *root.glob("lib/python3*")) if p.is_dir())
    site = lib / "site-packages"
    before = sum(p.is_file() for p in root.rglob("*"))
    for folder in (*(root / name for name in ROOT_NOT_NEEDED), *(lib / name for name in LIB_NOT_NEEDED)):
        shutil.rmtree(folder, ignore_errors=True)
    for folder in sorted(site.rglob("*"), reverse=True):
        if folder.is_dir() and folder.name in NOT_NEEDED and (folder / "__init__.py").exists() | any(folder.glob("test*.py")):
            shutil.rmtree(folder, ignore_errors=True)
    for cache in [*root.rglob("__pycache__")]:
        shutil.rmtree(cache, ignore_errors=True)
    for name in IN_A_ZIP:
        print(f"{name}: {zipped(site, name)} files in one")
    compileall.compile_dir(str(lib), quiet=2, force=True, workers=0, invalidation_mode=PycInvalidationMode.UNCHECKED_HASH, stripdir=str(root), maxlevels=30)
    print(f"{before} files, now {sum(p.is_file() for p in root.rglob('*'))}")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
