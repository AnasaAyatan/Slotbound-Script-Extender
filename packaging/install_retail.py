"""Install a checksum-verified retail player in a versioned local app folder."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile

MAX_FILE = 32 * 1024 * 1024
MAX_TOTAL = 64 * 1024 * 1024
PACKAGE = re.compile(r"SBSE-\d+\.\d+\.\d+(?:-(?:retail-preview|rc)\.\d+)?-windows-x64(?:-native-only)?")
PART = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}")
RESERVED = re.compile(r"(?i)(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?")


def safe(path: Path):
    for part in (path, *path.parents):
        if part.is_symlink() or (hasattr(part,"is_junction") and part.is_junction()):
            raise ValueError("Linked paths refused")
        if (part / "Slotbound.exe").exists() or (part / "Slotbound.dat").exists():
            raise ValueError("Install outside the game directory")


def bounded(path: Path, limit=MAX_FILE):
    safe(path)
    if not path.is_file() or not stat.S_ISREG(path.stat().st_mode):
        raise ValueError("Missing package file: " + path.name)
    with path.open("rb") as stream:
        data=stream.read(limit+1)
    if len(data)>limit:
        raise ValueError("Package file exceeds limit: " + path.name)
    return data


def verify(folder: Path):
    import json
    safe(folder)
    if not PACKAGE.fullmatch(folder.name) and not folder.name.startswith(".install-"):
        raise ValueError("Not an SBSE retail package folder")
    sums=bounded(folder/"SHA256SUMS.txt",128*1024)
    expected={}
    total=0
    names=set()
    for line in sums.decode("ascii").splitlines():
        match=re.fullmatch(r"([a-f0-9]{64})  (.+)",line)
        if not match:
            raise ValueError("Malformed checksum list")
        digest,name=match.groups()
        parts=name.split("/")
        if (len(parts)>12 or any(not PART.fullmatch(p) or p.endswith(".") or RESERVED.fullmatch(p) for p in parts)
                or name.casefold() in names or name.casefold()=="sha256sums.txt"):
            raise ValueError("Unsafe or duplicate package path")
        names.add(name.casefold())
        if len(names)>256:
            raise ValueError("Too many package files")
        data=bounded(folder.joinpath(*parts))
        total+=len(data)
        if total>MAX_TOTAL or hashlib.sha256(data).hexdigest()!=digest:
            raise ValueError("Package checksum mismatch: "+name)
        expected[name]=digest
    actual=set()
    for directory, dirs, files in os.walk(folder, followlinks=False):
        for entry in dirs:
            safe(Path(directory)/entry)
        for entry in files:
            path=Path(directory)/entry
            safe(path)
            actual.add(path.relative_to(folder).as_posix())
            if len(actual)>257:
                raise ValueError("Unexpected files in package")
    if actual != set(expected) | {"SHA256SUMS.txt"}:
        raise ValueError("Package contains missing or unexpected files")
    for name in ("RETAIL-PACKAGE.json","start.py","Start-SBSE.cmd","Install-SBSE.cmd","install.py",
                 "tools/Test-SBSERetail.ps1","src/manager/player.py"):
        if name not in expected:
            raise ValueError("Missing required package file: "+name)
    package=json.loads(bounded(folder/"RETAIL-PACKAGE.json",4096))
    if (not isinstance(package,dict) or not isinstance(package.get("name"),str)
            or not PACKAGE.fullmatch(package["name"])
            or package.get("steam_build")!="27477013"
            or (not folder.name.startswith(".install-") and folder.name!=package["name"])):
        raise ValueError("Invalid retail package identity")
    return package["name"], expected, sums


def install(source: Path, app: Path):
    source=source.absolute()
    app=app.absolute()
    name,expected,sums=verify(source)
    safe(app)
    if app==source or app.is_relative_to(source) or source.is_relative_to(app):
        raise ValueError("Use a separate extracted package and destination")
    dest=app/"versions"/name
    safe(dest)
    if dest.exists():
        if verify(dest)[2]==sums:
            return dest
        raise ValueError("Existing version differs; no files overwritten")
    dest.parent.mkdir(parents=True,exist_ok=True)
    safe(dest.parent)
    with tempfile.TemporaryDirectory(prefix=".install-",dir=dest.parent) as temp:
        staging=Path(temp)
        for key,digest in expected.items():
            data=bounded(source.joinpath(*key.split("/")))
            if hashlib.sha256(data).hexdigest()!=digest:
                raise ValueError("Source changed during installation")
            output=staging.joinpath(*key.split("/"))
            output.parent.mkdir(parents=True,exist_ok=True)
            output.write_bytes(data)
        (staging/"SHA256SUMS.txt").write_bytes(sums)
        verify(staging)
        # Windows os.rename fails if the destination exists; never replace.
        if dest.exists():
            raise ValueError("Version installed by another process")
        staging.rename(dest)
    return dest


def main():
    if sys.argv[1:] not in ([], ["--launch"]):
        print("Usage: install.py [--launch]")
        return 2
    if os.name!="nt" or sys.version_info[:2]!=(3,13) or struct.calcsize("P")!=8:
        print("Install requires standard 64-bit Python 3.13 on Windows.")
        return 2
    try:
        root=Path(os.environ["LOCALAPPDATA"])/"SBSE-app"
        dest=install(Path(__file__).resolve().parent,root)
        print(f"Installed: {dest}\nStart SBSE later: {dest / 'Start-SBSE.cmd'}\n"
              "Profiles and saves are not replaced. Keep previous versions until ready to remove them.")
        if sys.argv[1:] == ["--launch"]:
            # Launch the verified installed entrypoint, not a script from PATH.
            subprocess.Popen([sys.executable, "-I", "-B", str(dest / "start.py")], cwd=dest)
        return 0
    except (OSError,ValueError,KeyError,RuntimeError) as exc:
        print("SBSE install refused: "+str(exc))
        return 2


if __name__=="__main__":
    sys.exit(main())
