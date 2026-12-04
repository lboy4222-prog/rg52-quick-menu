"""R8 dry-run performance adapters. Output plans only; never launch or change configs."""
from argparse import ArgumentParser
import json
from pathlib import Path, PurePosixPath
import re

from profile_store import ProfileError, Store, _parse, _validate_values

RA_BACKEND = "retroarch64"
PSP_BACKEND = "ppsspp-modern"
RA_KEYS = {
    "video.vsync": "video_vsync",
    "video.filtering": "video_smooth",
    "video.integer_scale": "video_scale_integer",
}
PSP_KEY = "psp.internal_scale"
PSP_FILTER = "psp.texture_filtering"
DISC_ID = re.compile(r"[A-Z]{4}[0-9]{5}", re.ASCII)
RA_LINE = re.compile(r'^\s*([a-zA-Z0-9_]+)\s*=\s*(?:"(true|false)"|(true|false))\s*(?:#.*)?$')
PSP_SECTION = re.compile(r"^\[([^\]\r\n]+)\][^\r\n]*$")
MAX_FIXTURE = 1024 * 1024
MAX_RA_PATH_BYTES = 1023  # conservative pilot budget, not a firmware ABI claim


def _overrides(preview, backend):
    """Convert the R7 preview into only the values explicitly owned by this profile."""
    if not isinstance(preview, dict) or preview.get("mode") != "preview_only":
        raise ProfileError("expected an R7 preview")
    values = preview.get("values")
    if not isinstance(values, dict):
        raise ProfileError("invalid preview values")
    collected = {}
    for key, item in values.items():
        if (not isinstance(item, dict) or item.get("source") not in
                {"backend_default", "global", "backend", "system", "game", "session"}
                or item.get("applies") != "next_launch" or "value" not in item):
            raise ProfileError("invalid preview setting")
        _validate_values({key: item["value"]}, backend)
        # Defaults are displayed to the user, but left to the emulator rather than materialized.
        if item["source"] != "backend_default":
            collected[key] = item["value"]
    return collected


def _ra_segment(path):
    if (not isinstance(path, str) or not PurePosixPath(path).is_absolute()
            or any(ord(c) < 32 or ord(c) == 127 or c == "|" or 0xD800 <= ord(c) <= 0xDFFF for c in path)):
        raise ProfileError("expected an absolute Linux config path without separators or control characters")
    return path


def _ra_args(existing, managed):
    parts = []
    if existing is not None:
        if not isinstance(existing, str):
            raise ProfileError("invalid existing append-config argument")
        parts.extend(_ra_segment(p) for p in existing.split("|"))
    if managed is not None:
        path = _ra_segment(managed)
        if path in parts:
            raise ProfileError("managed config duplicates an existing append path")
        parts.append(path)
    joined = "|".join(parts)
    if len(joined.encode("utf-8")) > MAX_RA_PATH_BYTES:
        raise ProfileError("append-config argument too long for the pilot")
    return ["--appendconfig", joined] if parts else []


def plan_retroarch(preview, *, existing_append=None, managed_path=None, native_layers=()):
    """Plan a single appended fragment. Each supplied native fixture loads after the fragment."""
    values = _overrides(preview, RA_BACKEND)
    desired = {native: values[key] for key, native in RA_KEYS.items() if key in values}
    config = "".join(f'{native} = "{str(value).lower()}"\n' for native, value in desired.items())
    if config and managed_path is None:
        raise ProfileError("a managed scratch path is required when overrides exist")
    argv = _ra_args(existing_append, managed_path if config else None)
    uncertain = set()
    native_result = {}
    for index, doc in enumerate(native_layers, start=1):
        if not isinstance(doc, str) or len(doc) > MAX_FIXTURE:
            raise ProfileError("invalid native override fixture")
        for line in doc.splitlines():
            if re.match(r"^\s*#include\b", line):
                # A nested config is not resolved by this preview.
                uncertain.update(desired)
                continue
            assignment = re.match(r"\s*([A-Za-z0-9_]+)\s*=", line)
            if not assignment or assignment[1] not in desired:
                continue
            key = assignment[1]
            match = RA_LINE.fullmatch(line)
            if not match:
                uncertain.add(key)
                continue
            if native_result.get(key, (None, None))[0] == index:
                uncertain.add(key)  # do not guess duplicate-key semantics
            native_result[key] = (index, (match[2] or match[3]) == "true")
    expected = {}
    for key, value in desired.items():
        if key in uncertain:
            expected[key] = {"requested": value, "effective": None, "source": "unresolved_native_fixture"}
        elif key in native_result:
            index, effective = native_result[key]
            expected[key] = {"requested": value, "effective": effective, "source": f"native_fixture_{index}"}
        else:
            expected[key] = {"requested": value, "effective": value, "source": "managed_fragment"}
    return {"mode": "fixture_only", "backend": RA_BACKEND, "argv": argv,
            "managed_fragment": config or None, "expected_from_fixtures": expected,
            "warnings": ["Runtime precedence and wrapper integration not yet verified."]}


def _ppsspp_graphics(existing, value, key="InternalResolution"):
    if key not in ("InternalResolution", "TextureFiltering"):
        raise ProfileError("unsupported PPSSPP graphics key")
    heading = re.compile(r"^[ \t]*" + key + r"(?:\s|=|$)", re.I)
    setting = re.compile(r"^([ \t]*" + key + r"[ \t]*=[ \t]*)([-+]?[0-9]{1,6})([ \t]*(?:#.*)?)$", re.I)
    if not isinstance(existing, str) or len(existing) > MAX_FIXTURE or "\x00" in existing:
        raise ProfileError("invalid PPSSPP INI fixture")
    bom = "\ufeff" if existing.startswith("\ufeff") else ""
    if bom:
        existing = existing[1:]
    if "\ufeff" in existing:
        raise ProfileError("unexpected INI byte-order mark")
    if re.search(r"\r(?!\n)", existing) or ("\r\n" in existing and re.search(r"(?<!\r)\n", existing)):
        raise ProfileError("unsupported mixed or legacy INI line endings")
    nl = "\r\n" if "\r\n" in existing else "\n"
    lines = [line for line in re.findall(r"[^\n]*\n|[^\n]+$", existing)]
    section = None
    graphics_seen = False
    graphics_end = None
    candidate = None
    for index, line in enumerate(lines):
        body = line.rstrip("\r\n")
        match = PSP_SECTION.fullmatch(body)
        if body.lstrip().startswith("[") and not match:
            raise ProfileError("malformed INI section")
        if match:
            if section == "graphics":
                graphics_end = index
            section = match[1].lower()
            if section.strip() == "graphics" and section != "graphics":
                raise ProfileError("ambiguous whitespace inside Graphics section name")
            if section == "graphics":
                if graphics_seen:
                    raise ProfileError("ambiguous duplicate Graphics sections")
                graphics_seen = True
            continue
        if section == "graphics" and heading.match(body):
            match = setting.fullmatch(body)
            if candidate is not None or not match:
                raise ProfileError(f"ambiguous {key} in native INI")
            candidate = (index, match, line[len(body):])
    if candidate:
        i, match, ending = candidate
        if int(match[2]) == value:
            return bom + existing  # preserve exact formatting when there is no value change
        lines[i] = f"{match[1]}{value}{match[3]}{ending}"
        return bom + "".join(lines)
    if graphics_seen:
        i = len(lines) if graphics_end is None else graphics_end
        prefix = nl if i and not lines[i - 1].endswith("\n") else ""
        lines.insert(i, f"{prefix}{key} = {value}{nl}")
        return bom + "".join(lines)
    prefix = nl if existing and not existing.endswith("\n") else ""
    return f"{bom}{existing}{prefix}[Graphics]{nl}{key} = {value}{nl}"


def plan_ppsspp(preview, *, disc_id, existing_ini=""):
    if not isinstance(disc_id, str) or not DISC_ID.fullmatch(disc_id):
        raise ProfileError("expected a PSP disc ID of four capital letters and five digits")
    values = _overrides(preview, PSP_BACKEND)
    rewritten = existing_ini
    for profile_key, native_key in ((PSP_KEY, "InternalResolution"), (PSP_FILTER, "TextureFiltering")):
        if profile_key in values:
            rewritten = _ppsspp_graphics(rewritten, values[profile_key], native_key)
    proposed = rewritten if rewritten != existing_ini else None
    return {"mode": "fixture_only", "backend": PSP_BACKEND, "filename": f"{disc_id}_ppsspp.ini",
            "proposed_ini": proposed, "internal_scale": values.get(PSP_KEY),
            "warnings": ["Requires verified game identity and effective settings readback on the handheld."]}


def _read_fixture(path):
    with path.open("rb") as source:
        data = source.read(MAX_FIXTURE + 1)
    if len(data) > MAX_FIXTURE:
        raise ProfileError("fixture is too large")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ProfileError("fixture must be UTF-8") from error


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--store", required=True, type=Path, help="R7 store directory; read only")
    parser.add_argument("--system", required=True)
    parser.add_argument("--game", required=True, help="source game identity, not display title")
    parser.add_argument("--session", default="{}", help="optional temporary JSON overrides")
    sub = parser.add_subparsers(dest="backend", required=True)
    ra = sub.add_parser(RA_BACKEND)
    ra.add_argument("--existing-append")
    ra.add_argument("--managed-path")
    ra.add_argument("--native-layer", action="append", default=[], type=Path)
    psp = sub.add_parser(PSP_BACKEND)
    psp.add_argument("--disc-id", required=True)
    psp.add_argument("--existing-ini", type=Path)
    args = parser.parse_args()
    try:
        preview = Store(args.store).read().preview(args.backend, args.system, args.game,
                                                  session=_parse(args.session))
        if args.backend == RA_BACKEND:
            plan = plan_retroarch(preview, existing_append=args.existing_append,
                                  managed_path=args.managed_path,
                                  native_layers=[_read_fixture(p) for p in args.native_layer])
        else:
            plan = plan_ppsspp(preview, disc_id=args.disc_id,
                               existing_ini=_read_fixture(args.existing_ini) if args.existing_ini else "")
        if preview["warning"]:
            plan["warnings"].insert(0, preview["warning"])
        print(json.dumps(plan, indent=2, sort_keys=True))
    except (ProfileError, OSError) as error:
        parser.exit(2, f"performance adapter: {error}\n")


if __name__ == "__main__":
    main()
