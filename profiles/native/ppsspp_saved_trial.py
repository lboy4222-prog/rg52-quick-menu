"""Stage one proven PSP disc in an isolated PPSSPP mount; never edit live INIs."""
import argparse
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))

from performance_adapters import DISC_ID, MAX_FIXTURE, plan_ppsspp
from profile_store import ProfileError, Store

NATIVE = Path("/roms/psp/ppsspp")
BACKEND, SYSTEM = "ppsspp-modern", "ppsspp"


def root_owned(path, directory=False):
    st = path.lstat()
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if not expected(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o022:
        raise ProfileError("untrusted PSP trial input")
    return st


def read_ini(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise ProfileError("invalid title INI")
        data = f.read(MAX_FIXTURE + 1)
    if len(data) > MAX_FIXTURE:
        raise ProfileError("title INI too large")
    return data


def fingerprint(p):
    st = p.lstat()
    if not stat.S_ISREG(st.st_mode):
        raise ProfileError("expected a regular PSP ISO")
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns]


def authorized_target(root, rom, native=NATIVE):
    if not root.is_absolute() or root.resolve() != root:
        raise ProfileError("invalid PSP trial root")
    root_owned(root, directory=True)
    marker = root / "disc.json"
    if root_owned(marker).st_size > 8192:
        raise ProfileError("PSP trial manifest too large")
    manifest = json.loads(marker.read_text(encoding="utf-8"))
    if (not isinstance(manifest, dict) or set(manifest) != {"rom", "disc_id", "fingerprint"}
            or manifest["rom"] != str(rom) or rom.parent != Path("/roms/psp")
            or rom.suffix.lower() != ".iso" or not isinstance(manifest["disc_id"], str)
            or not DISC_ID.fullmatch(manifest["disc_id"])
            or manifest["fingerprint"] != fingerprint(rom)):
        raise ProfileError("not the provisioned PSP trial disc")
    trial = root / "ppsspp"
    if native.is_symlink() or trial.is_symlink() or not os.path.samefile(trial, native):
        raise ProfileError("PSP scratch is not mounted in place of live settings")
    paths = [trial, trial / "PSP", trial / "PSP" / "SYSTEM"]
    for path in paths:
        st = path.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise ProfileError("PPSSPP scratch directories must be private")
    return paths[-1] / (manifest["disc_id"] + "_ppsspp.ini"), manifest["disc_id"]


def replace(path, data):
    if data is None:
        path.unlink(missing_ok=True)
        return
    fd, tmp = tempfile.mkstemp(prefix=".rg52-psp-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def stage(store, rom, path, disc_id, baseline, receipt):
    """Preserve native fields and restore the baseline when the override inherits."""
    baseline_data = read_ini(baseline)
    current = read_ini(path)
    last = read_ini(receipt)
    if current != baseline_data and current != last:
        raise ProfileError("scratch title INI changed outside the saved-profile pilot")
    if current != baseline_data and last is None:
        raise ProfileError("scratch title INI has no matching staging receipt")
    view = store.read_game(BACKEND, SYSTEM, SYSTEM + ":" + str(rom))["next_launch"]
    original = (baseline_data or b"").decode("utf-8")
    plan = plan_ppsspp(view, disc_id=disc_id, existing_ini=original)
    proposed = plan["proposed_ini"]
    desired = baseline_data if proposed is None else proposed.encode("utf-8")
    # Publish the receipt first. A failed second write then refuses later
    # conflicting changes rather than guessing about backend ownership.
    if desired != current:
        replace(receipt, desired if desired != baseline_data else None)
        replace(path, desired)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--store", required=True, type=Path)
    p.add_argument("trial", type=Path)
    p.add_argument("rom", type=Path)
    a = p.parse_args()
    try:
        if os.geteuid() == 0:
            raise ProfileError("run as the frontend user")
        title, disc = authorized_target(a.trial, a.rom)
        baseline = a.trial / "baseline" / title.name
        root_owned(baseline.parent, directory=True)
        if baseline.exists():
            root_owned(baseline)
        stage(Store(a.store), a.rom, title, disc, baseline,
              title.with_name("." + title.name + ".rg52-staged"))
    except (ProfileError, ValueError, OSError) as error:
        p.exit(2, f"PSP profile: {error}\n")


if __name__ == "__main__":
    main()
