"""Build trusted project recipes in a fresh directory from portable prompt archives."""

import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import zipfile
import zlib


_ENTRY_LIMIT = 64 * 1024**2
_TOTAL_LIMIT = 256 * 1024**2
_SHA256 = re.compile(r"[a-f0-9]{64}")
_DEVICE = re.compile(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", re.I)


def _digest(blob):
    return hashlib.sha256(blob).hexdigest()


def validate(root, recipe):
    """Validate the trusted path list and command without needing a checkout."""
    if not isinstance(recipe, dict) or recipe.keys() != {"files", "command", "outputs"}:
        raise ValueError("Rebuild requires files, command and outputs")
    files, command, outputs = recipe["files"], recipe["command"], recipe["outputs"]
    if (not isinstance(command, list) or not command or
            not all(isinstance(arg, str) and "\0" not in arg for arg in command) or
            not command[0].strip()):
        raise ValueError("Expected a nonempty Rebuild command array of strings")
    if not isinstance(files, list) or not files or not isinstance(outputs, dict) or not outputs:
        raise ValueError("Rebuild requires a nonempty file list and output digest mapping")
    for path, digest in outputs.items():
        if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
            raise ValueError(f"Expected a lowercase SHA-256 for output {path}")

    names, folders = set(), {}
    for name in [*files, *outputs]:
        if not isinstance(name, str) or not re.fullmatch(r"[\w.-]+(?:/[\w.-]+)*", name):
            raise ValueError(f"Unsafe Rebuild path: {name!r}")
        parts = name.split("/")
        if parts[0].casefold() == "references" or any(
                p.endswith(".") or _DEVICE.fullmatch(p) for p in parts):
            raise ValueError(f"Unsafe Rebuild path: {name}")
        key = name.casefold()
        if key in names or key in folders:
            raise ValueError(f"Duplicate or conflicting Rebuild path: {name}")
        for parent in Path(name).parents:
            spelled = parent.as_posix()
            prefix = spelled.casefold()
            if prefix in names or folders.setdefault(prefix, spelled) != spelled:
                raise ValueError(f"Conflicting Rebuild path: {name}")
        names.add(key)
    if not any(path.endswith(".prompt") for path in files):
        raise ValueError("Include at least one .prompt file in Rebuild")


def _regular(root, name):
    current = root
    for part in name.split("/"):
        current /= part
        if current.is_symlink():
            raise ValueError(f"Symlink in Rebuild path: {name}")
    if not current.is_file():
        raise ValueError(f"Missing regular Rebuild file: {name}")
    return current


def _member(name):
    return name if name.endswith(".prompt") else f"references/{name}.prompt"


def _reference(name, blob):
    return (f"Asset: {name}\n"
            "  Behavior:\n"
            "    Restore the exact reference bytes after verifying their SHA-256.\n"
            "  Examples:\n"
            "    Given:\n"
            f"      path: {json.dumps(name)}\n"
            "    Expect:\n"
            f'      sha256: "{_digest(blob)}"\n'
            f'      base64: "{base64.b64encode(blob).decode("ascii")}"\n').encode()


def _check_size(name, size, total):
    if size > _ENTRY_LIMIT or total + size > _TOTAL_LIMIT:
        raise ValueError(f"Reconstruction archive exceeds size limit at {name}")
    return total + size


def _bundle(root, files):
    if root.is_symlink() or not root.is_dir():
        raise ValueError(f"Expected a real Rebuild source directory: {root}")
    stream = io.BytesIO()
    total = 0
    with zipfile.ZipFile(stream, "w") as out:
        for name in sorted(files, key=_member):
            source = _regular(root, name)
            _check_size(name, source.stat().st_size, total)
            data = source.read_bytes()
            if name.endswith(".prompt"):
                data.decode("utf-8")
            else:
                data = _reference(name, data)
            total = _check_size(name, len(data), total)
            info = zipfile.ZipInfo(_member(name))  # Fixed 1980 timestamp.
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            out.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
    return stream.getvalue()


def pack(root, recipe, destination):
    """Write only complete archives. Never replace a declared input."""
    validate(root, recipe)
    if destination.is_symlink() or destination.resolve() in {
            (root / name).resolve() for name in recipe["files"]}:
        raise ValueError(f"Unsafe archive destination: {destination}")
    data = _bundle(root, recipe["files"])
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as folder:
        temp = Path(folder) / "archive.zip"
        temp.write_bytes(data)
        os.replace(temp, destination)
    return _digest(data)


def _decode(name, data):
    if name.endswith(".prompt"):
        data.decode("utf-8")
        return data
    # Regenerating the entire record checks the path, digest and exact syntax.
    payload = data.rpartition(b'      base64: "')[2]
    if not payload.endswith(b'"\n'):
        raise ValueError(f"Missing base64 reference in {name}")
    blob = base64.b64decode(payload[:-2], validate=True)
    if _reference(name, blob) != data:
        raise ValueError(f"Invalid reference or SHA-256 for {name}")
    return blob


def _unpack(data, files):
    # Only the checked recipe determines which paths can be written.
    expected = {_member(name): name for name in files}
    entries = {}
    total = 0
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for entry in archive.infolist():
                name = expected.pop(entry.orig_filename, None)
                if (not name or entry.filename != entry.orig_filename or
                        stat.S_IFMT(entry.external_attr >> 16) != stat.S_IFREG or
                        entry.flag_bits & 1):
                    raise ValueError(f"Unexpected, duplicate or unsafe member: {entry.filename}")
                total = _check_size(name, entry.file_size, total)
                entries[name] = entry
            if expected:
                raise ValueError(f"Missing archive member: {next(iter(expected))}")
            return {name: _decode(name, archive.read(entry)) for name, entry in entries.items()}
    except (zipfile.BadZipFile, EOFError, RuntimeError, zlib.error, OSError) as error:
        raise ValueError(f"Invalid reconstruction ZIP: {error}") from error


def rebuild(root, recipe, work, archive=None, sha256=None, *, verify=True):
    """Restore and build trusted code. A fresh directory is not a sandbox."""
    validate(root, recipe)
    if work.is_symlink() or not work.is_dir() or any(work.iterdir()):
        raise ValueError("Rebuild needs an empty work directory")
    if archive is None:
        if sha256 is not None:
            raise ValueError("An archive SHA-256 requires an archive")
        data = _bundle(root, recipe["files"])
    else:
        if not isinstance(sha256, str) or not _SHA256.fullmatch(sha256):
            raise ValueError("A trusted lowercase SHA-256 is required for an archive")
        if archive.is_symlink() or not archive.is_file() or archive.stat().st_size > 2 * _TOTAL_LIMIT:
            raise ValueError("Expected a regular reconstruction archive within the size limit")
        data = archive.read_bytes()
        if _digest(data) != sha256:
            raise ValueError("Reconstruction archive SHA-256 mismatch")
    inputs = _unpack(data, recipe["files"])
    for name, blob in inputs.items():
        target = work / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(blob)

    command = [sys.executable if arg == "{python}" else arg for arg in recipe["command"]]
    try:
        result = subprocess.run(command, cwd=work, stdin=subprocess.DEVNULL, capture_output=True,
                                timeout=180)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ValueError(f"Rebuild command failed: {error}") from error
    if result.returncode:
        detail = (result.stderr or result.stdout)[-2000:].decode(errors="replace")
        raise ValueError(f"Rebuild command exited {result.returncode}: {detail}")
    outputs = {}
    for name, expected in recipe["outputs"].items():
        with _regular(work, name).open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if verify and actual != expected:
            raise ValueError(f"Rebuild mismatch for {name}: expected {expected}, got {actual}")
        outputs[name] = actual
    return {"files": len(inputs), "sha256": _digest(data), "outputs": outputs}
