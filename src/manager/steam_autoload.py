"""Opt-in Steam startup using Lovely's default Windows mods path.

Normal startup is read-only. An explicitly approved local-cheat snapshot
can use the selected normal save directory, after a recognized-save backup.
Only this manager's exact loader and profile snapshot can be removed.
"""
from __future__ import annotations

from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
import os
import re
from pathlib import Path
import secrets
import tempfile
import urllib.request
from zipfile import ZipFile

from src.compatibility import check
from src.core.save_backup import SaveBackups
from src.runtime.game_export import literal
from src.runtime.native_trial import game_closed
from .retail_runs import (RetailRuns, archive_bytes, checked, read_json,
                          is_windows, ARCHIVE_LIMIT)

DLL_SHA = "6f707d32ff022f155584340bfb19cd93205cb47234e8bec80ccfc747222dfea2"
URL = "https://github.com/ethangreen-dev/lovely-injector/releases/download/v0.10.0/lovely-x86_64-pc-windows-msvc.zip"
MAX_GAME_FILE = 512 * 1024 * 1024
NAMES = ("lovely.toml", "observer.lua")


def mods_directory(*, check_override=True):
    appdata = os.environ.get("APPDATA")
    if not appdata:
        raise ValueError("Windows APPDATA path is unavailable")
    path = checked(Path(appdata).absolute() / "Slotbound" / "Mods")
    override = os.environ.get("LOVELY_MOD_DIR")
    if check_override and override and Path(override).absolute() != path:
        raise ValueError("LOVELY_MOD_DIR overrides the default Slotbound Mods folder; remove the override first")
    return path


@contextmanager
def install_lock(game):
    # Same mutex as Test-SBSERetail.ps1 and Recover-SBSERetail.ps1.
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    k.CreateMutexW.restype = wintypes.HANDLE
    k.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    k.WaitForSingleObject.restype = wintypes.DWORD
    k.ReleaseMutex.argtypes = (wintypes.HANDLE,)
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    key = sha256(str(game).upper().encode("utf-8")).hexdigest().upper()
    handle = k.CreateMutexW(None, False, "Local\\SBSE-Retail-" + key)
    if not handle:
        raise OSError("Could not create SBSE retail mutex")
    locked = False
    try:
        locked = k.WaitForSingleObject(handle, 0) in (0, 0x80)
        if not locked:
            raise ValueError("Another SBSE retail operation is active")
        if not game_closed():
            raise ValueError("Close Slotbound before changing Steam auto-load")
        yield
    finally:
        if locked:
            k.ReleaseMutex(handle)
        k.CloseHandle(handle)


def _verify_mod_root(mods, owned):
    if not mods.exists():
        return
    if not mods.is_dir():
        raise ValueError("Default Lovely Mods path is not an ordinary directory")
    allowed = {"lovely", "sbse"} if owned else {"lovely"}
    if any(p.name.lower() not in allowed for p in mods.iterdir()):
        raise ValueError("Default Lovely Mods folder contains other mods; no files replaced")
    logs = checked(mods / "lovely")
    if logs.exists() and (not logs.is_dir() or any(
            p.name.lower() not in {"log", "dump", "game-dump"} for p in logs.iterdir())):
        raise ValueError("Unexpected content in Lovely's diagnostic folder; left untouched")


def _digest(path):
    return check.sha256_file(checked(path))


def _identity(path):
    s = checked(path).stat()
    return {"inode": s.st_ino, "device": s.st_dev, "size": s.st_size,
            "modified_ns": s.st_mtime_ns}


def _json_new(path, value):
    with checked(path).open("x", encoding="utf-8") as f:
        json.dump(value, f, indent=2)
        f.flush()
        os.fsync(f.fileno())


def _exists(path):
    checked(path)
    return path.exists()


def _archive_dll(runs):
    archive = runs.cached_archive()
    if archive is None:
        with tempfile.TemporaryDirectory(prefix="sbse-lovely-") as temp:
            candidate = Path(temp) / "lovely.zip"
            with urllib.request.urlopen(URL, timeout=30) as response:
                raw = response.read(ARCHIVE_LIMIT + 1)
            if len(raw) > ARCHIVE_LIMIT:
                raise ValueError("Lovely archive exceeds limit")
            candidate.write_bytes(raw)
            archive = runs.remember_archive(candidate)
    with ZipFile(BytesIO(archive_bytes(archive))) as z:
        entries = [f for f in z.infolist() if f.filename == "winmm.dll"]
        if len(entries) != 1 or not 0 < entries[0].file_size <= ARCHIVE_LIMIT:
            raise ValueError("Pinned archive has no unique bounded winmm.dll")
        dll = z.read(entries[0])
    if sha256(dll).hexdigest() != DLL_SHA:
        raise ValueError("Lovely DLL SHA-256 mismatch")
    return dll


def _observer(report, payload, baseline, manifest, evidence, token, direct_save_dir=None):
    from tools.prepare_retail import build_observer, SDK, BUILD
    game = Path(baseline["game_directory"])
    files = []
    for name in check.REQUIRED_FILES:
        path = checked(game / name)
        size = path.stat().st_size
        if not 0 < size <= MAX_GAME_FILE:
            raise ValueError("Reviewed file exceeds startup guard limit: " + name)
        files.append(dict(name=name, path=str(path), size=size,
                          sha256=baseline["fingerprints"][name].lower()))
    expected = dict(exe=str(game / "Slotbound.exe"), manifest=str(manifest),
                    build=BUILD, files=files)
    # Reset the latest-start evidence before the guard. Refusals cannot expose
    # stale success from a prior launch; an evidence failure refuses startup.
    preamble = f"""local path={literal(str(evidence))}
local token={literal(token)}
local function mark(kind)
    local f=assert(io.open(path,"wb"))
    local ok=f:write(token," ",kind," 0\\n")
    f:close()
    assert(ok,"Cannot write auto-load status")
end
mark("guard_checking")
local guard=(function()
{(SDK / 'autoload_guard.lua').read_text(encoding='utf-8')}
end)()
local ok,err=pcall(guard,{literal(expected)},love)
if not ok then
    mark("guard_refused")
    print("SBSE auto-load refused: "..tostring(err))
    return false
end
mark("guard_ok")
"""
    versions = {p["id"]: p["version"] for p in report["packages"]}
    packages = [dict(p, version=versions[p["id"]]) for p in payload["packages"]]
    return preamble.encode("utf-8") + build_observer(
        token, evidence, packages, profile=report["profile"], starter=False,
        isolated=False, allow_effects=False,direct_save_dir=direct_save_dir)


class SteamAutoload:
    def __init__(self, state):
        self.state = checked(Path(state).absolute())
        self.root = checked(self.state / "steam-autoload")
        self.owner = self.root / "owner.json"
        self.evidence = self.root / "latest-evidence.txt"
        self.runs = RetailRuns(self.state)

    def _owned(self):
        if not _exists(self.owner):
            return None
        row = read_json(self.owner, 65536)
        if any(not isinstance(row.get(key), str) for key in
               ("manifest", "game", "target", "profile", "token", "approval_sha256")):
            raise ValueError("Invalid Steam auto-load ownership record")
        manifest = checked(Path(row["manifest"]))
        game = checked(Path(row["game"]))
        target = mods_directory(check_override=False) / "SBSE"
        if (row.get("schema") != 1 or type(row.get("effects_allowed")) is not bool
                or row.get("loader_sha256") != DLL_SHA or row.get("target") != str(target)
                or not manifest.is_absolute() or not game.is_absolute()
                or manifest.name != "appmanifest_4459590.acf"
                or manifest.parent.name.lower() != "steamapps"
                or game.parent != manifest.parent / "common"
                or row.get("build_id") != "27477013"
                or not re.fullmatch(r"[a-f0-9]{32}",row["token"])
                or not isinstance(row.get("packages"), list)
                or any(not isinstance(p,dict) or not isinstance(p.get("id"),str)
                       or not isinstance(p.get("version"),str) for p in row["packages"])
                or not isinstance(row.get("files"), dict) or set(row["files"]) != set(NAMES)
                or any(not isinstance(h,str) or not re.fullmatch(r"[a-f0-9]{64}",h)
                       for h in row["files"].values())
                or not isinstance(row.get("loader_identity"), dict)):
            raise ValueError("Invalid or relocated Steam auto-load ownership record")
        if row["effects_allowed"]:
            if (row.get("mode")!="direct-local-cheats" or not isinstance(row.get("direct_save_dir"),str)
                    or not Path(row["direct_save_dir"]).is_absolute()
                    or not isinstance(row.get("save_backup"),str)
                    or not re.fullmatch(r"[a-f0-9]{32}",row["save_backup"])):
                raise ValueError("Invalid local cheat ownership record")
        elif row.get("mode","observation")!="observation":
            raise ValueError("Invalid observation ownership record")
        return row

    def _verify_target(self, row, *, allow_missing=False):
        target = checked(Path(row["target"]))
        if not target.exists():
            if allow_missing:
                return
            raise ValueError("Auto-load profile snapshot is missing")
        present = set(p.name for p in target.iterdir()) if target.is_dir() else {""}
        if not present <= set(NAMES) or (not allow_missing and present != set(NAMES)):
            raise ValueError("Auto-load snapshot contains missing or unrelated files; left untouched")
        for name in present:
            if _digest(target / name) != row["files"][name]:
                raise ValueError("Auto-load snapshot changed; left untouched")

    def _verify_loader(self, row, *, allow_missing=False):
        loader = checked(Path(row["game"]) / "winmm.dll")
        if not loader.exists() and allow_missing:
            return
        if not loader.is_file() or _identity(loader) != row["loader_identity"] or _digest(loader) != DLL_SHA:
            raise ValueError("Loader missing or changed; SBSE will not remove an unrelated DLL")

    def status(self):
        row = self._owned()
        if row is None:
            return {"status": "Not installed"}
        try:
            self._verify_loader(row)
            self._verify_target(row)
        except (OSError, ValueError) as exc:
            return {**row, "status": "Needs recovery: " + str(exc)}
        latest = "No startup evidence yet"
        try:
            with checked(self.evidence).open("rb") as f:
                # Last startup uses a fresh log; read only a bounded prefix.
                lines = f.read(256 * 1024).decode("ascii", errors="replace").splitlines()
            prefix = row["token"] + " "
            events = {line[len(prefix):].split(" ")[0] for line in lines if line.startswith(prefix)}
            if "guard_refused" in events:
                latest = "Last recorded startup refused: reviewed game files changed or could not be checked"
            elif "shutdown" in events and "frame" in events:
                latest = "Last recorded startup: native frames and shutdown observed"
            elif "frame" in events:
                latest = "Last recorded startup: native frame observed"
            elif "guard_ok" in events:
                latest = "Last recorded startup: build checked; native frame not yet observed"
            elif "guard_checking" in events:
                latest = "Last recorded startup: build check began"
        except FileNotFoundError:
            pass
        mode = "Installed (local cheats, initially off)" if row["effects_allowed"] else "Installed (effect-blocked)"
        return {**row, "status": mode, "latest": latest}

    def _remove(self, row):
        # Loader first: disable automatic execution even if the mod snapshot
        # has changed. Never remove changed/unowned content.
        self._verify_loader(row, allow_missing=True)
        loader = Path(row["game"]) / "winmm.dll"
        if not game_closed():
            raise ValueError("Close Slotbound before removing the loader")
        if loader.exists():
            loader.unlink()
        self._verify_target(row, allow_missing=True)
        target = Path(row["target"])
        if target.exists():
            for name in NAMES:
                (target / name).unlink(missing_ok=True)
            target.rmdir()
        self.owner.unlink()

    def disable(self):
        if not is_windows():
            raise ValueError("Steam auto-load requires Windows")
        row = self._owned()
        if row is None:
            return {"status": "Not installed"}
        with install_lock(Path(row["game"])):
            if self._owned() != row:
                raise ValueError("Ownership changed; refresh and try again")
            self._remove(row)
        return {"status": "Disabled", "profile": row["profile"]}

    def enable(self, report, *, direct_save_dir=None, confirm_local=False):
        from tools.prepare_retail import review_profile, SDK, BUILD
        direct = direct_save_dir is not None
        if direct and confirm_local is not True:
            raise ValueError("Explicit local/offline cheat approval required")
        if not direct and confirm_local:
            raise ValueError("Local cheats require an explicit normal save directory")
        if not is_windows() or not game_closed():
            raise ValueError("Close Slotbound; Steam auto-load requires Windows")
        manifest = checked(Path(report["manifest"]).absolute())
        summary, payload = review_profile(self.state, manifest)
        if report != summary or summary["build_id"] != BUILD:
            raise ValueError("Profile changed; review it again")
        if direct:
            if "sbse.cheats" not in [p["id"] for p in summary["packages"]]:
                raise ValueError("Add and request the SBSE Cheats package first")
            direct_save_dir = checked(Path(direct_save_dir).absolute())
            if not checked(direct_save_dir / "save_fallback.dat").is_file():
                raise ValueError("Select the actual normal Slotbound save directory containing save_fallback.dat")
            direct_save_dir = direct_save_dir.resolve(strict=True)
        base = check.inspect(manifest)
        if base["status"] != "baseline_match" or base["build_id"] != BUILD:
            raise ValueError("Only reviewed Steam build " + BUILD + " is supported")
        game = checked(Path(base["game_directory"]))
        mods = mods_directory()
        target = mods / "SBSE"
        old = self._owned()
        if old and old["game"] != str(game):
            raise ValueError("Disable the previous installation before changing Steam libraries")
        if _exists(game / "version.dll") or (_exists(game / "winmm.dll") and not old):
            raise ValueError("Another mod loader is installed; no files replaced")
        _verify_mod_root(mods, bool(old))
        if _exists(target) and not old:
            raise ValueError("An unowned SBSE mod folder already exists")
        if old:
            self._verify_loader(old, allow_missing=True)
            self._verify_target(old, allow_missing=True)
        dll = _archive_dll(self.runs)
        token = secrets.token_hex(16)
        self.root.mkdir(parents=True, exist_ok=True)
        observer = _observer(summary, payload, base, manifest, self.evidence, token,direct_save_dir)
        files = {"lovely.toml": (SDK / "lovely.toml").read_bytes(), "observer.lua": observer}
        with install_lock(game):
            if self._owned() != old or check.inspect(manifest) != base or review_profile(self.state, manifest)[0] != summary:
                raise ValueError("Installation or approved profile changed during setup")
            if _exists(game / "version.dll") or (_exists(game / "winmm.dll") and not old):
                raise ValueError("Another loader was installed during setup")
            _verify_mod_root(mods, bool(old))
            if not game_closed():
                raise ValueError("Close Slotbound")
            backup = None
            if direct:
                storage=SaveBackups(self.state)
                backup=storage.create(direct_save_dir,confirm_closed=True)["snapshot"]
                storage.verify(backup)
                if not game_closed():
                    raise ValueError("Slotbound opened while backing up saves")
            if old:
                self._remove(old)
            if _exists(target):
                raise ValueError("Unowned mod folder appeared during setup")
            checked(mods).mkdir(parents=True, exist_ok=True)
            # Staging on each destination filesystem enables exclusive
            # publication of the DLL without ever overwriting another loader.
            with tempfile.TemporaryDirectory(dir=game, prefix=".sbse-loader-") as tmp:
                staged = Path(tmp) / "winmm.dll"
                staged.write_bytes(dll)
                if _digest(staged) != DLL_SHA:
                    raise ValueError("Staged loader changed")
                row = dict(schema=1, manifest=str(manifest), game=str(game), target=str(target),
                           build_id=BUILD, profile=summary["profile"], packages=summary["packages"],
                           approval_sha256=summary["approval_sha256"], effects_allowed=direct,
                           mode="direct-local-cheats" if direct else "observation",
                           token=token, loader_sha256=DLL_SHA, loader_identity=_identity(staged),
                           files={name: sha256(data).hexdigest() for name,data in files.items()})
                if direct:
                    row.update(direct_save_dir=str(direct_save_dir),save_backup=backup)
                # Record before publication, allowing recovery after interruption.
                with tempfile.TemporaryDirectory(dir=mods.parent, prefix=".sbse-profile-") as profile_tmp:
                    staged_profile = Path(profile_tmp) / "SBSE"
                    staged_profile.mkdir()
                    for name,data in files.items():
                        (staged_profile / name).write_bytes(data)
                    if any(_digest(staged_profile / name) != row["files"][name] for name in NAMES):
                        raise ValueError("Staged profile changed")
                    _json_new(self.owner,row)
                    # The owner record remains if publication is interrupted.
                    if _exists(target):
                        raise ValueError("Unowned mod folder appeared during setup")
                    staged_profile.rename(target)
                    self._verify_target(row)
                    if not game_closed():
                        raise ValueError("Slotbound opened during setup")
                    os.link(staged, game / "winmm.dll")
                    self._verify_loader(row)
        return self.status()
