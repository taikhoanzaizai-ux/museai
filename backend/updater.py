"""Install Muse Studio Pro updates from its GitHub main branch."""
import io
import json
import os
import tempfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE_URL = "https://codeload.github.com/taikhoanzaizai-ux/museai/zip/refs/heads/main"
VERSION_FILE = "version.json"
MAX_BYTES = 10 * 1024 * 1024
FILES = (
    ".gitignore", "README.md", "requirements.txt", "RUN_MUSE_STUDIO.bat",
    "run_server.py", "backend/__init__.py", "backend/app.py", "backend/config.py",
    "backend/ffmpeg_engine.py", "backend/mcp_server.py", "backend/media_engine.py",
    "backend/skills_22.py", "backend/tts_engine.py", "backend/updater.py",
    "frontend/app.js", "frontend/index.html", "frontend/styles.css", VERSION_FILE,
)


def read_version(data):
    value = json.loads(data)["version"]
    parts = value.split(".")
    if len(parts) != 3 or not all(part.isascii() and part.isdecimal() for part in parts):
        raise ValueError("Invalid update version")
    return tuple(map(int, parts))


def current_version():
    return read_version((ROOT / VERSION_FILE).read_bytes())


def stage_update():
    request = urllib.request.Request(ARCHIVE_URL, headers={"User-Agent": "Muse-Studio-Pro"})
    with urllib.request.urlopen(request, timeout=20) as response:
        archive = response.read(MAX_BYTES + 1)
    if len(archive) > MAX_BYTES:
        raise ValueError("Update archive is too large")
    with zipfile.ZipFile(io.BytesIO(archive)) as package:
        members = {}
        for entry in package.infolist():
            parts = PurePosixPath(entry.filename).parts
            relative = "/".join(parts[1:])
            if relative in FILES:
                if relative in members or entry.is_dir():
                    raise ValueError("Invalid update archive entry")
                members[relative] = entry
        if set(members) != set(FILES) or sum(e.file_size for e in members.values()) > MAX_BYTES:
            raise ValueError("Incomplete or oversized update archive")
        files = {name: package.read(entry) for name, entry in members.items()}
    version = read_version(files[VERSION_FILE])
    if version <= current_version():
        return None
    for name, content in files.items():
        if name.endswith(".py"):
            compile(content, name, "exec")
    if files["requirements.txt"].splitlines() != (ROOT / "requirements.txt").read_bytes().splitlines():
        raise ValueError("Ban cap nhat doi thu vien. Hay cai ban ZIP moi tu GitHub.")
    return files


def replace_file(path, content):
    fd, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def install(files):
    previous = {}
    for name in FILES:
        path = ROOT / name
        if path.resolve() != path:
            raise ValueError("Update target points outside its expected path")
        previous[name] = path.read_bytes() if path.exists() else None

    applied = []
    try:
        for name in FILES:
            replace_file(ROOT / name, files[name])
            applied.append(name)
    except OSError:
        for name in reversed(applied):
            if previous[name] is None:
                (ROOT / name).unlink(missing_ok=True)
            else:
                replace_file(ROOT / name, previous[name])
        raise
