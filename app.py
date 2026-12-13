import json
import hashlib
import base64
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
from urllib.parse import urlsplit
from urllib.request import url2pathname
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk


VERSION = "0.5.0"
MUSE_URL = "https://muse.ai/"
MG_MUSE_ROOT = Path(r"D:\Codex\Quân Muse\TOOL MUSE - AUTO TẠO VIDEO TỪ SKILL\MG_MUSE")
REPOSITORY = "taikhoanzaizai-ux/museai"
CONTENTS_URL = f"https://api.github.com/repos/{REPOSITORY}/contents/"


def muse_dependency_home():
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    return base / "QMG Muse Studio" / "Dependencies" / sys.implementation.cache_tag


def load_muse_playwright():
    home = muse_dependency_home()
    try:
        name = (home / "active.txt").read_text(encoding="utf-8").strip()
    except OSError:
        name = ""
    if re.fullmatch(r"playwright-[a-zA-Z0-9_-]+", name):
        directory = home / name
        if (directory / "playwright" / "sync_api" / "__init__.py").is_file() and str(directory) not in sys.path:
            sys.path.insert(0, str(directory))
    from playwright.sync_api import sync_playwright
    return sync_playwright


def muse_media_url(url):
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    return (parsed.scheme == "https" and not parsed.username and not parsed.password
            and (host == "muse.ai" or host.endswith(".muse.ai") or host.endswith(".fbcdn.net")))


def save_muse_mp4(target, content):
    if not 16 <= len(content) <= 128 * 1024 * 1024 or content[4:8] != b"ftyp":
        return False
    replace_source(target, content)
    return True


def download_muse_result(page, target):
    sources = page.get_by_role("log").evaluate_all("""logs => logs.flatMap(log =>
      [...log.querySelectorAll('video, video source, a[href]')].flatMap(node => {
        if (node.tagName === 'VIDEO') return [node.currentSrc || node.src].filter(Boolean);
        if (node.tagName === 'SOURCE') return [node.src].filter(Boolean);
        const href = node.href || '';
        const label = [node.download, node.getAttribute('aria-label'), node.textContent].join(' ');
        return /\\.mp4(?:$|[?#])/i.test(href) || /\\.mp4\\b/i.test(label) ? [href] : [];
      }))""")
    for url in dict.fromkeys(reversed(sources)):
        if not muse_media_url(url):
            continue
        response = page.request.get(url, timeout=20000, max_redirects=0)
        try:
            if 300 <= response.status < 400:
                redirect = urllib.parse.urljoin(url, response.headers.get("location", ""))
                if redirect == url or not muse_media_url(redirect):
                    continue
                response.dispose()
                response = page.request.get(redirect, timeout=20000, max_redirects=0)
            if not response.ok:
                continue
            declared = response.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > 128 * 1024 * 1024:
                continue
            if save_muse_mp4(target, response.body()):
                return True
        finally:
            response.dispose()
    return False
def fetch_update_file(filename, limit, ref="main"):
    request = urllib.request.Request(
        f"{CONTENTS_URL}{filename}?ref={ref}",
        headers={"Accept": "application/vnd.github.raw+json", "User-Agent": "QMG-Muse-Studio"},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Tệp cập nhật vượt giới hạn kích thước.")
    return data


def version_tuple(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,6}(\.[0-9]{1,6}){2}", value):
        raise ValueError("Phiên bản cập nhật không hợp lệ.")
    return tuple(map(int, value.split(".")))


def check_for_update():
    release = json.loads(fetch_update_file("update.json", 8192))
    if not isinstance(release, dict):
        raise ValueError("Tệp thông tin cập nhật không hợp lệ.")
    if version_tuple(release.get("version")) <= version_tuple(VERSION):
        return None
    digest = release.get("sha256")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("Mã SHA-256 của bản cập nhật không hợp lệ.")
    commit = release.get("commit")
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Mã commit của bản cập nhật không hợp lệ.")
    return release


def replace_source(target, data):
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".muse-update-", delete=False) as file:
        staged = Path(file.name)
    try:
        staged.write_bytes(data)
        os.replace(staged, target)
    finally:
        staged.unlink(missing_ok=True)


def install_update(release, target):
    version = release["version"]
    version_tuple(version)
    data = fetch_update_file("app.py", 2_000_000, release["commit"])
    if hashlib.sha256(data).hexdigest() != release["sha256"]:
        raise ValueError("SHA-256 không khớp. Kiểm tra lại sau khi GitHub đồng bộ bản cập nhật.")
    compile(data, str(target), "exec")
    replace_source(target.with_suffix(".py.bak"), target.read_bytes())
    replace_source(target, data)


class MuseClient:
    def __init__(self, config_path):
        if isinstance(config_path, tuple):
            command, *args = config_path
            path = Path(command)
            server = {"command": command, "args": args}
        else:
            path = Path(config_path)
            config = json.loads(path.read_text(encoding="utf-8-sig"))
            servers = config.get("mcpServers", {})
            server = servers.get("mg-muse") or servers.get("nhd-museai")
            if server is None and len(servers) == 1:
                server = next(iter(servers.values()))
        if not server or not server.get("command"):
            raise ValueError("Cấu hình cần một máy chủ MCP stdio có command.")
        self.inbox = queue.Queue()
        self.home_startup_error = False
        self.diagnostics_finished = threading.Event()
        self.sequence = 0
        self.process = subprocess.Popen(
            [server["command"], *server.get("args", [])],
            cwd=server.get("cwd") or path.parent,
            env={**os.environ, **server.get("env", {})},
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        threading.Thread(target=self.read_diagnostics, daemon=True).start()
        threading.Thread(target=self.read_messages, daemon=True).start()
        try:
            self.request("initialize", {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "QMG Muse Studio", "version": VERSION},
            }, timeout=20)
            self.send({"method": "notifications/initialized"})
        except Exception:
            self.close()
            raise

    def read_messages(self):
        try:
            for line in self.process.stdout:
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if isinstance(message, dict):
                    self.inbox.put(message)
        finally:
            self.inbox.put(None)

    def read_diagnostics(self):
        try:
            for line in self.process.stderr:
                if "couldn't runtime expand spec '{HOME}'" in line:
                    self.home_startup_error = True
        finally:
            self.diagnostics_finished.set()

    def send(self, payload):
        self.process.stdin.write(json.dumps({"jsonrpc": "2.0", **payload}) + "\n")
        self.process.stdin.flush()

    def request(self, method, params, timeout=180):
        import time

        self.sequence += 1
        request_id = self.sequence
        self.send({"id": request_id, "method": method, "params": params})
        deadline = time.monotonic() + timeout
        while True:
            try:
                response = self.inbox.get(timeout=max(0, deadline - time.monotonic()))
            except queue.Empty:
                raise TimeoutError("MCP hết thời gian chờ. Kiểm tra trạng thái job trước khi gửi lại.") from None
            if response is None:
                self.diagnostics_finished.wait(timeout=1)
                if self.home_startup_error:
                    raise ConnectionError("NHD MuseAI không khởi động được vì Windows không cấp được thư mục hồ sơ {HOME}.")
                raise ConnectionError(f"Máy chủ MCP đã đóng kết nối (mã thoát: {self.process.poll()}).")
            if "method" in response and "id" in response:
                self.send({"id": response["id"], "error": {
                    "code": -32601, "message": "Method not supported by this client",
                }})
            elif response.get("id") == request_id:
                if "error" in response:
                    raise RuntimeError(response["error"].get("message", "Lỗi MCP"))
                return response["result"]

    def tools(self):
        entries, params = [], {}
        while True:
            response = self.request("tools/list", params, timeout=20)
            entries.extend(response.get("tools", []))
            cursor = response.get("nextCursor")
            if not cursor:
                return entries
            params = {"cursor": cursor}

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()


def split_prompts(text):
    return [part.strip() for part in re.split(r"(?m)^\s*---\s*$", text) if part.strip()]


class StudioServices:
    @staticmethod
    def text_box(parent, readonly=False):
        widget = tk.Text(parent, wrap="word", height=6, font=("Segoe UI", 11), padx=10, pady=8)
        scroll = ttk.Scrollbar(parent, command=widget.yview)
        widget.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        widget.pack(fill="both", expand=True)
        if readonly:
            widget.configure(state="disabled")
        return widget

    def close_window(self):
        if self.running:
            messagebox.showinfo("Đang xử lý", "Chờ tác vụ hiện tại kết thúc trước khi đóng.")
            return
        self.root.destroy()

    def check_update(self):
        self.set_busy(True)
        self.status.set("Đang kiểm tra cập nhật trên GitHub…")
        threading.Thread(target=self.update_worker, daemon=True).start()

    def update_worker(self, release=None):
        try:
            if release is None:
                self.events.put(("release", check_for_update()))
            else:
                install_update(release, Path(__file__).resolve())
                self.events.put(("installed", release["version"]))
        except Exception as exc:
            self.events.put(("update_error", str(exc)))

    def handle_release(self, release):
        if release is None:
            self.set_busy(False)
            self.status.set(f"Đang dùng phiên bản mới nhất ({VERSION})")
            return
        version = release["version"]
        if messagebox.askyesno(
            "Update từ GitHub",
            f"Cài phiên bản {version}? QMG sẽ lưu các card đang soạn rồi tự mở lại.",
        ):
            self.status.set(f"Đang tải phiên bản {version}…")
            threading.Thread(target=self.update_worker, args=(release,), daemon=True).start()
        else:
            self.set_busy(False)
            self.status.set(f"Có phiên bản {version} trên GitHub")

    def worker(self, path, action, args):
        client = None
        try:
            client = MuseClient(path)
            action(client, path, *args)
        except Exception as exc:
            self.events.put(("log", f"Lỗi: {exc}"))
            self.events.put(("status", "Tác vụ dừng do lỗi"))
        finally:
            try:
                if client:
                    client.close()
            finally:
                self.events.put(("idle", None))

    def read_tools(self, client, path):
        entries = client.tools()
        self.events.put(("tools", (path, entries)))
        self.events.put(("status", f"Đã đọc {len(entries)} công cụ MCP"))

    def log(self, text):
        self.results.configure(state="normal")
        self.results.insert("end", text + "\n\n")
        self.results.see("end")
        self.results.configure(state="disabled")


PAGES = {
    "overview": "Tổng quan", "assets": "Kho tài sản @tag",
    "media": "Thư viện thành phẩm", "merge": "Âm thanh và ghép clip",
    "mg": "MG Muse · Skill",
    "text": "Văn bản → Video", "image": "Ảnh → Video",
    "character": "Video đồng nhất", "still": "Ảnh theo kịch bản",
    "workflow": "Workflow", "youtube": "Kịch bản YouTube",
    "voice": "Voice Studio", "accounts": "Tài khoản", "proxy": "Quản lý Proxy",
    "upscale": "Upscale", "settings": "Cài đặt",
}
CARD_MODES = ("text", "image", "character", "still", "youtube", "voice")
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
VIDEO_SUFFIXES = {".mp4", ".mov", ".mkv", ".webm", ".avi"}
MEDIA_SUFFIXES = IMAGE_SUFFIXES | VIDEO_SUFFIXES | {".wav", ".mp3", ".m4a", ".flac"}


def new_card(mode, prompt="", files=()):
    return {"mode": mode, "prompt": prompt, "files": list(files), "result": None, "state": "Chờ tạo"}


def write_project(path, data):
    replace_source(Path(path), json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))


class MuseProfiles:
    def __init__(self, directory):
        self.directory = directory
        self.index = directory / "accounts.json"

    def list(self):
        if not self.index.exists():
            return []
        profiles = json.loads(self.index.read_text(encoding="utf-8"))
        if not isinstance(profiles, list) or any(
            not isinstance(profile, dict)
            or not isinstance(profile.get("name"), str)
            or not re.fullmatch(r"[a-f0-9]{32}", str(profile.get("id", "")))
            for profile in profiles
        ):
            raise ValueError("Tệp hồ sơ Muse không hợp lệ.")
        return profiles

    def add(self, name):
        name = name.strip()
        if not name or len(name) > 60 or not name.isprintable():
            raise ValueError("Nickname phải dài từ 1 đến 60 ký tự.")
        profiles = self.list()
        if any(profile["name"].casefold() == name.casefold() for profile in profiles):
            raise ValueError("Nickname này đã tồn tại.")
        profile = {"id": uuid.uuid4().hex, "name": name}
        self.directory.mkdir(parents=True, exist_ok=True)
        write_project(self.index, [*profiles, profile])
        return profile

    def set_group(self, profile_id, group):
        profiles = self.list()
        for profile in profiles:
            if profile["id"] == profile_id:
                profile["group"] = group
                write_project(self.index, profiles)
                return
        raise ValueError("Hồ sơ đã thay đổi. Mở lại màn Tài khoản.")

    def launch(self, profile):
        paths = []
        for key in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
            parent = os.environ.get(key)
            if parent:
                paths.append(Path(parent) / "Microsoft/Edge/Application/msedge.exe")
        browser = next((path for path in paths if path.is_file()), None)
        if browser is None:
            raise ValueError("Không tìm thấy Microsoft Edge trên máy.")
        user_data = self.directory / "profiles" / profile["id"]
        user_data.mkdir(parents=True, exist_ok=True)
        subprocess.Popen([str(browser), f"--user-data-dir={user_data.resolve()}", "--new-window", MUSE_URL])


def available_fields(tool, schema_type):
    return [key for key, schema in tool.get("inputSchema", {}).get("properties", {}).items()
            if isinstance(schema, dict) and schema.get("type") in (None, schema_type)]


def resolve_input(schema, root):
    ref = schema.get("$ref", "")
    seen = set()
    while ref.startswith("#/$defs/") and ref not in seen:
        seen.add(ref)
        name = ref.split("/")[-1].replace("~1", "/").replace("~0", "~")
        target = root.get("$defs", {}).get(name)
        if not isinstance(target, dict):
            break
        schema = {**target, **{key: value for key, value in schema.items() if key != "$ref"}}
        ref = schema.get("$ref", "")
    return schema


def input_fields(schema, prefix="", root=None, depth=0):
    if depth > 12:
        return
    root = schema if root is None else root
    for key, field in schema.get("properties", {}).items():
        if not isinstance(field, dict):
            continue
        field = resolve_input(field, root)
        path = prefix + key
        yield path, field
        if isinstance(field.get("properties"), dict):
            yield from input_fields(field, path + ".", root, depth + 1)
        if isinstance(field.get("items"), dict):
            item = resolve_input(field["items"], root)
            yield from input_fields(item, path + "[].", root, depth + 1)


def assign_input(target, path, value):
    parts = path.split(".")
    for part in parts[:-1]:
        if part.endswith("[]"):
            rows = target.setdefault(part[:-2], [{}])
            if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
                raise ValueError(f"Ánh xạ {path} cần đúng một card trong tham số JSON.")
            target = rows[0]
        else:
            target = target.setdefault(part, {})
            if not isinstance(target, dict):
                raise ValueError(f"Tham số {part} phải là JSON object.")
    if parts[-1] in target:
        raise ValueError(f"Tham số {path} đã có trong JSON bổ sung.")
    target[parts[-1]] = value


def missing_inputs(schema, value, prefix="", root=None):
    root = schema if root is None else root
    schema = resolve_input(schema, root)
    if isinstance(value, dict):
        missing = [prefix + key for key in schema.get("required", []) if key not in value]
        for key, child in schema.get("properties", {}).items():
            if key in value and isinstance(child, dict):
                missing.extend(missing_inputs(child, value[key], prefix + key + ".", root))
        return missing
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        return [key for index, item in enumerate(value)
                for key in missing_inputs(schema["items"], item, f"{prefix}[{index}].", root)]
    return []


def nhd_card_binding(mode, tool):
    fields = dict(input_fields(tool.get("inputSchema", {})))
    modes = {"text": "text-to-video", "image": "image-to-video",
             "character": "consistent-video", "still": "story-image"}
    if not tool.get("name") == "tao_card" or mode not in modes:
        return None
    if not {"man", "cards[].prompt", "chay"} <= fields.keys():
        return None
    if modes[mode] not in fields["man"].get("enum", []):
        return None
    return ("tao_card", "cards[].prompt",
            "cards[].anh" if mode != "text" and "cards[].anh" in fields else "",
            "ty_le" if "ty_le" in fields else "", "",
            json.dumps({"man": modes[mode], "chay": True}))


def output_files(response):
    """Read explicit local media references from MCP results."""
    if not isinstance(response, dict) or response.get("isError"):
        return []
    candidates = []
    structured = response.get("structuredContent")
    if isinstance(structured, dict):
        for key in ("output_path", "file_path", "path", "outputs", "files"):
            value = structured.get(key)
            candidates.extend(value if isinstance(value, list) else [value])
    for item in response.get("content", []):
        if isinstance(item, dict) and item.get("type") in ("resource", "resource_link"):
            resource = item.get("resource", item)
            if isinstance(resource, dict):
                candidates.append(resource.get("uri"))
    paths = []
    for value in candidates:
        if isinstance(value, dict):
            value = value.get("path") or value.get("uri")
        if not isinstance(value, str):
            continue
        if value.startswith("file:"):
            uri = urlsplit(value)
            if uri.netloc not in ("", "localhost"):
                continue
            value = url2pathname(uri.path)
        path = Path(value)
        if (not path.is_absolute() or path.suffix.lower() not in MEDIA_SUFFIXES
                or str(path).startswith(("\\\\", "//")) or path in paths):
            continue
        try:
            if path.is_file() and path.stat().st_size > 0:
                paths.append(path)
        except (OSError, ValueError):
            continue
    return paths


def card_arguments(card, binding, tool, options):
    name, prompt_key, file_key, ratio_key, count_key, extra = binding
    schema = tool.get("inputSchema", {})
    props = dict(input_fields(schema))
    arguments = json.loads(extra)
    if not isinstance(arguments, dict):
        raise ValueError("Tham số bổ sung phải là JSON object.")
    for key in (prompt_key, file_key, ratio_key, count_key):
        if key and key not in props:
            raise ValueError(f"Máy chủ không công bố trường {key}. Kiểm tra ánh xạ MCP.")
    keys = [key for key in (prompt_key, file_key, ratio_key, count_key) if key]
    if not prompt_key or len(keys) != len(set(keys)) or any(key in arguments for key in keys):
        raise ValueError("Chọn trường prompt và ánh xạ từng tham số một lần.")
    if card["mode"] == "image" and len(card["files"]) != 1:
        raise ValueError("Card Ảnh → Video cần đúng một ảnh nguồn.")
    if card["files"] and not file_key:
        raise ValueError("Chưa ánh xạ trường ảnh tham chiếu trong Cài đặt.")
    prefix, ratio, count = options
    assign_input(arguments, prompt_key, " ".join(part for part in (prefix.strip(), card["prompt"].strip()) if part))
    if file_key and card["files"]:
        if any(not Path(path).is_file() for path in card["files"]):
            raise ValueError("Ít nhất một ảnh tham chiếu không còn tồn tại.")
        files = card["files"]
        if props.get(file_key, {}).get("type") == "string":
            if len(files) != 1:
                raise ValueError("Công cụ này chỉ nhận một ảnh tham chiếu.")
            files = files[0]
        assign_input(arguments, file_key, files)
    if ratio_key:
        assign_input(arguments, ratio_key, ratio)
    if count_key:
        value = str(count) if props[count_key].get("type") == "string" else count
        assign_input(arguments, count_key, value)
    missing = missing_inputs(schema, arguments)
    if missing:
        raise ValueError("Thiếu tham số MCP: " + ", ".join(missing))
    return name, arguments


class CardStudio(StudioServices):
    def __init__(self, root):
        self.root = root
        self.events = queue.Queue()
        self.tools = {}
        self.connected_config = None
        self.running = False
        self.update_installed = False
        self.stop_requested = threading.Event()
        self.config = tk.StringVar()
        self.exe = tk.StringVar()
        default_exe = Path(r"D:\Codex\Muse\NHDMuseAI-v2.0.1.exe")
        if default_exe.is_file():
            self.exe.set(str(default_exe))
        self.status = tk.StringVar(value="Chưa kết nối Muse")
        self.prefix = tk.StringVar()
        self.ratio = tk.StringVar(value="9:16")
        self.count = tk.IntVar(value=1)
        self.mapping_mode = tk.StringVar(value="text")
        self.bindings = {}
        self.mapping = [tk.StringVar() for _ in range(5)] + [tk.StringVar(value="{}")]
        self.binding_boxes = []
        self.references = []
        self.video_sources = []
        self.resolution = tk.StringVar(value="1080p")
        self.speech_rate = tk.IntVar(value=0)
        self.ffmpeg = tk.StringVar(value=r"D:\Codex\Muse\ffmpeg\bin\ffmpeg.exe")
        self.page = "overview"
        self.media_dirs = []
        self.merge_sources = []
        self.merge_normalize = tk.BooleanVar(value=True)
        self.asset_tag = tk.StringVar()
        self.asset_name = tk.StringVar()
        self.asset_prompt = tk.StringVar()
        portable_accounts = Path(__file__).resolve().parent / "MuseAccounts"
        local_accounts = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "QMG Muse Studio" / "MuseAccounts"
        self.muse_profiles = MuseProfiles(portable_accounts if portable_accounts.is_dir() else local_accounts)
        mg_bridge = MG_MUSE_ROOT / "bin" / "mg-mcp-bridge.exe"
        self.mg_bridge = tk.StringVar(value=str(mg_bridge))
        self.use_mg = tk.BooleanVar(value=mg_bridge.is_file())
        self.mg_skill = tk.StringVar()
        self.mg_topic = tk.StringVar()
        self.mg_duration = tk.IntVar(value=60)
        self.mg_job_id = tk.StringVar()
        self.mg_project_id = tk.StringVar()
        self.mg_video_model = tk.StringVar(value="muse_spark")
        self.mg_image_model = tk.StringVar(value="muse_image_2k")
        self.mg_clip_seconds = tk.IntVar(value=10)
        self.mg_video_resolution = tk.StringVar(value="1080p")
        self.mg_image_resolution = tk.StringVar(value="2k")
        self.mg_voice_lang = tk.StringVar()
        self.mg_retry_prompt = tk.StringVar()
        self.account_search = tk.StringVar()
        self.account_group = tk.StringVar(value="Tất cả")
        self.account_checks = {}
        self.boards = {mode: [new_card(mode)] for mode in CARD_MODES}
        self.boards["youtube"].append(new_card("youtube"))
        self.boards["workflow"] = []
        self.card_widgets = []

        root.title(f"QMG Muse Studio {VERSION}")
        root.geometry("1270x820")
        root.minsize(950, 640)
        root.configure(bg="#eef2f7")
        root.protocol("WM_DELETE_WINDOW", self.close_window)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("TButton", padding=(10, 6), font=("Segoe UI", 9))
        style.configure("Accent.TButton", background="#2159c3", foreground="#ffffff")
        style.map("Accent.TButton", background=[("active", "#1948a3"), ("disabled", "#a4b4ac")])
        style.configure("Card.TFrame", background="#ffffff")
        style.configure("Card.TLabel", background="#ffffff", foreground="#172641")
        style.configure("Title.TLabel", font=("Segoe UI", 22, "bold"), foreground="#172641")
        style.configure("TFrame", background="#eef2f7")
        style.configure("TLabel", background="#eef2f7", foreground="#172641")

        style.configure("PanelTitle.TLabel", background="#ffffff", foreground="#172641",
                        font=("Segoe UI", 12, "bold"))
        style.configure("Muted.TLabel", foreground="#536781")
        style.configure("Qmg.TNotebook", background="#eef2f7", borderwidth=0)
        style.configure("Qmg.TNotebook.Tab", padding=(15, 8), font=("Segoe UI", 10))
        style.map("Qmg.TNotebook.Tab", background=[("selected", "#ffffff"), ("!selected", "#dfe7f4")])

        side = tk.Frame(root, width=204, bg="#14233b")
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        tk.Label(side, text="QMG\nMuse Studio", justify="left", anchor="w", padx=19, pady=16,
                 bg="#14233b", fg="#ffffff", font=("Segoe UI", 17, "bold")).pack(fill="x")
        self.nav = {}
        for heading, pages in [
            ("SẢN XUẤT", ("overview", "text", "image", "character", "still", "workflow", "mg")),
            ("THƯ VIỆN", ("assets", "media", "merge")),
            ("CÔNG CỤ", ("youtube", "voice", "upscale")),
            ("KẾT NỐI", ("accounts", "proxy", "settings")),
        ]:
            tk.Label(side, text=heading, anchor="w", padx=19, pady=4, bg="#14233b",
                     fg="#abc2e3", font=("Segoe UI", 8, "bold")).pack(fill="x", pady=(8, 0))
            for page in pages:
                button = tk.Button(side, text=PAGES[page], anchor="w", padx=19, pady=4,
                                   relief="flat", bd=0, bg="#14233b", fg="white",
                                   activebackground="#253b5d", activeforeground="white",
                                   command=lambda key=page: self.show_page(key))
                button.pack(fill="x", padx=5)
                self.nav[page] = button
        self.update_button = ttk.Button(side, text="Update qua GitHub", command=self.check_update)
        self.update_button.pack(side="bottom", fill="x", padx=12, pady=14)

        main = ttk.Frame(root, padding=(24, 14))
        main.pack(side="right", fill="both", expand=True)
        ttk.Label(main, textvariable=self.status).pack(side="bottom", fill="x", pady=(5, 0))
        logs = ttk.Frame(main)
        logs.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(logs, text="Nhật ký ▾", command=self.toggle_logs).pack(side="left")
        ttk.Button(logs, text="Xuất TXT", command=self.export_log).pack(side="right")
        ttk.Button(logs, text="Xóa log", command=self.clear_log).pack(side="right", padx=6)
        self.log_panel = ttk.Frame(main)
        self.results = self.text_box(self.log_panel, readonly=True)
        self.body = ttk.Frame(main)
        self.body.pack(fill="both", expand=True)
        self.show_page("overview")
        self.root.after(80, self.poll)

    def button(self, parent, label, command, accent=False, side="left"):
        widget = ttk.Button(parent, text=label, command=command,
                            style="Accent.TButton" if accent else "TButton")
        widget.pack(side=side, padx=(0, 6), pady=3)
        return widget

    def show_page(self, page):
        self.sync_cards()
        self.page = page
        for key, button in self.nav.items():
            button.configure(bg="#25467b" if key == page else "#14233b")
        for child in self.body.winfo_children():
            child.destroy()
        self.submit = self.discover_button = self.stop_button = None
        ttk.Label(self.body, text=PAGES[page], style="Title.TLabel").pack(anchor="w", pady=(0, 9))
        if page in self.boards:
            self.build_board()
        elif page == "overview":
            self.build_overview()
        elif page == "assets":
            self.build_asset_library()
        elif page == "media":
            self.build_media_library()
        elif page == "merge":
            self.build_merge()
        elif page == "settings":
            self.build_settings()
        elif page == "mg":
            self.build_mg_page()
        elif page == "upscale":
            self.build_upscale()
        elif page == "accounts":
            self.build_accounts()
        else:
            ttk.Label(self.body, text="Proxy tùy chọn do người dùng cấu hình trong ứng dụng Muse.").pack(anchor="w")
            self.button(self.body, "Cấu hình kết nối MCP", lambda: self.show_page("settings"))
        self.set_busy(self.running)

    def build_overview(self):
        cards = [card for board in self.boards.values() for card in board]
        results = [(card, output_files(card["result"])) for card in cards]
        try:
            profiles = str(len(self.muse_profiles.list()))
        except (OSError, ValueError):
            profiles = "—"
        metric_row = ttk.Frame(self.body)
        metric_row.pack(fill="x")
        for column, (label, value) in enumerate((
            ("Card có nội dung", sum(bool(c["prompt"].strip() or c["files"]) for c in cards)),
            ("Tệp đã xác nhận", len({path for _, files in results for path in files})),
            ("Hồ sơ Muse", profiles),
        )):
            metric_row.columnconfigure(column, weight=1, uniform="metric")
            panel = ttk.Frame(metric_row, style="Card.TFrame", padding=14)
            panel.grid(row=0, column=column, sticky="nsew", padx=(0, 8))
            ttk.Label(panel, text=str(value), style="PanelTitle.TLabel").pack(anchor="w")
            ttk.Label(panel, text=label, style="Card.TLabel").pack(anchor="w", pady=(5, 0))
        actions = ttk.Frame(self.body)
        actions.pack(fill="x", pady=12)
        for label, page in (("Tạo video", "text"), ("Tạo ảnh", "still"), ("Chạy Skill", "mg"),
                            ("Tài khoản", "accounts")):
            self.button(actions, label, lambda key=page: self.show_page(key), accent=page == "text")
        ttk.Label(self.body, text="Kết quả có tệp trong phiên", style="Muted.TLabel").pack(anchor="w", pady=(4, 5))
        listing = ttk.Treeview(self.body, columns=("category", "file"), show="headings", height=8)
        listing.heading("category", text="Loại")
        listing.heading("file", text="Tệp")
        listing.column("category", width=175, stretch=False)
        listing.pack(fill="both", expand=True)
        paths = {}
        for card, files in results:
            for path in files:
                item = listing.insert("", "end", values=(PAGES[card["mode"]], path.name))
                paths[item] = path
        listing.bind("<Double-1>", lambda event: self.open_media(paths[listing.identify_row(event.y)])
                     if listing.identify_row(event.y) in paths else None)

    def build_asset_library(self):
        actions = ttk.Frame(self.body)
        actions.pack(fill="x", pady=(0, 10))
        self.button(actions, "Xem kho MG Muse", lambda: self.mg_action("mg_muse_list_characters", {}),
                    accent=True)
        self.button(actions, "Thêm ảnh vào dự án", self.edit_library)
        group = ttk.LabelFrame(self.body, text="Lưu gói tài sản trong MG Muse", padding=12)
        group.pack(fill="x", pady=(0, 10))
        for label, value in (("Tên @tag", self.asset_tag), ("Tên hiển thị", self.asset_name),
                             ("Mô tả tham chiếu", self.asset_prompt)):
            ttk.Label(group, text=label).pack(anchor="w")
            ttk.Entry(group, textvariable=value).pack(fill="x", pady=(2, 7))
        self.button(group, "Lưu gói @tag", self.save_mg_asset, accent=True, side="bottom")
        ttk.Label(self.body, text="Ảnh tham chiếu trong dự án").pack(anchor="w", pady=(5, 4))
        library = tk.Listbox(self.body, height=7)
        library.pack(fill="both", expand=True)
        for path in self.references:
            library.insert("end", path)
        library.bind("<Double-1>", lambda _: self.open_media(Path(library.get(library.curselection()[0])))
                     if library.curselection() else None)

    def save_mg_asset(self):
        tag = self.asset_tag.get().strip().lstrip("@")
        if not re.fullmatch(r"[\w-]{1,40}", tag):
            messagebox.showerror("Kho @tag", "Nhập một tên tag tối đa 40 ký tự, không có khoảng trắng.")
            return
        args = {"tag": tag}
        for key, value in (("name", self.asset_name.get().strip()), ("prompt", self.asset_prompt.get().strip())):
            if value:
                args[key] = value
        self.mg_action("mg_muse_upsert_character_asset", args)

    def build_media_library(self):
        actions = ttk.Frame(self.body)
        actions.pack(fill="x", pady=(0, 7))
        self.button(actions, "Thêm thư mục đầu ra", self.add_media_directory, accent=True)
        self.button(actions, "Làm mới", lambda: self.show_page("media"))
        self.button(actions, "Mở tệp", lambda: self.media_selection(False))
        self.button(actions, "Đưa vào bàn ghép", lambda: self.media_selection(True))
        self.media_list = ttk.Treeview(self.body, columns=("name", "type", "folder"), show="headings")
        for key, label, width in (("name", "Tên tệp", 240), ("type", "Định dạng", 80), ("folder", "Thư mục", 280)):
            self.media_list.heading(key, text=label)
            self.media_list.column(key, width=width, stretch=key != "type")
        self.media_list.pack(fill="both", expand=True)
        self.media_paths = {}
        files = {path for board in self.boards.values() for card in board for path in output_files(card["result"])}
        for directory in self.media_dirs:
            try:
                files.update(path for path in directory.iterdir()
                             if path.is_file() and path.suffix.lower() in MEDIA_SUFFIXES)
            except OSError as exc:
                self.log(f"Không đọc được thư mục {directory.name}: {exc}")
        for path in sorted(files, key=lambda file: (file.name.casefold(), str(file))):
            item = self.media_list.insert("", "end", values=(path.name, path.suffix.upper()[1:], str(path.parent)))
            self.media_paths[item] = path
        self.media_list.bind("<Double-1>", lambda _: self.media_selection(False))

    def add_media_directory(self):
        path = filedialog.askdirectory(title="Chọn thư mục thành phẩm")
        if path:
            directory = Path(path)
            if directory not in self.media_dirs:
                self.media_dirs.append(directory)
            self.show_page("media")

    def media_selection(self, merge):
        selected = self.media_list.selection()
        paths = [self.media_paths[item] for item in self.media_list.get_children() if item in selected]
        if merge:
            clips = [path for path in paths if path.suffix.lower() in VIDEO_SUFFIXES]
            if clips:
                self.merge_sources.extend(clips)
                self.show_page("merge")
        elif paths:
            self.open_media(paths[0])

    def build_merge(self):
        row = ttk.Frame(self.body)
        row.pack(fill="x", pady=(0, 7))
        self.button(row, "Thêm clip", self.add_merge_clips, accent=True)
        self.button(row, "Lên", lambda: self.edit_merge_list(-1))
        self.button(row, "Xuống", lambda: self.edit_merge_list(1))
        self.button(row, "Bỏ clip", lambda: self.edit_merge_list(0))
        self.submit = self.button(row, "Xuất MP4", self.start_merge, side="right")
        ttk.Checkbutton(self.body, text="Chuẩn hóa âm lượng đầu ra về −14 LUFS",
                        variable=self.merge_normalize).pack(anchor="w", pady=(2, 8))
        self.merge_list = tk.Listbox(self.body, height=11)
        self.merge_list.pack(fill="both", expand=True)
        for path in self.merge_sources:
            self.merge_list.insert("end", path.name)

    def add_merge_clips(self):
        paths = filedialog.askopenfilenames(filetypes=[("Video", "*.mp4 *.mov *.mkv *.webm *.avi")])
        if paths:
            self.merge_sources.extend(Path(path) for path in paths)
            self.show_page("merge")

    def edit_merge_list(self, step):
        selection = self.merge_list.curselection()
        if not selection or self.running:
            return
        index = selection[0]
        if not step:
            self.merge_sources.pop(index)
        elif 0 <= index + step < len(self.merge_sources):
            self.merge_sources[index], self.merge_sources[index + step] = (
                self.merge_sources[index + step], self.merge_sources[index])
        self.show_page("merge")
        if step:
            self.merge_list.selection_set(max(0, min(len(self.merge_sources)-1, index + step)))

    def start_merge(self):
        if self.running or not self.merge_sources:
            return
        ffmpeg = MG_MUSE_ROOT / "bin" / "ffmpeg.exe"
        if not ffmpeg.is_file():
            ffmpeg = Path(self.ffmpeg.get())
        ffprobe = ffmpeg.with_name("ffprobe.exe")
        if not ffprobe.is_file():
            ffprobe = Path(self.ffmpeg.get()).with_name("ffprobe.exe")
        if not ffmpeg.is_file() or not ffprobe.is_file():
            messagebox.showerror("Ghép clip", "Cần FFmpeg và FFprobe. Kiểm tra đường dẫn trong mục Upscale.")
            return
        path = filedialog.asksaveasfilename(defaultextension=".mp4", filetypes=[("Video MP4", "*.mp4")])
        if path:
            output = Path(path)
            if any(output.resolve() == source.resolve() for source in self.merge_sources):
                messagebox.showerror("Ghép clip", "Chọn tên đầu ra khác các clip nguồn.")
                return
            self.set_busy(True)
            self.status.set("Đang chuẩn bị clip…")
            threading.Thread(target=self.merge_video_clips,
                             args=(ffmpeg, ffprobe, tuple(self.merge_sources), output,
                                   self.merge_normalize.get(), self.ratio.get()), daemon=True).start()

    def merge_video_clips(self, ffmpeg, ffprobe, clips, output, normalize, ratio):
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        def execute(args):
            result = subprocess.run([str(arg) for arg in args], capture_output=True,
                                    creationflags=flags, timeout=900)
            if result.returncode:
                raise RuntimeError(result.stderr.decode("utf-8", "replace").strip()[-700:])
            return result.stdout
        try:
            width, height = (1080, 1920) if ratio == "9:16" else (1080, 1080) if ratio == "1:1" else (1920, 1080)
            with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
                root = Path(scratch)
                manifest = []
                for i, clip in enumerate(clips, 1):
                    self.events.put(("status", f"Đang chuẩn hóa clip {i}/{len(clips)}"))
                    audio = execute([ffprobe, "-v", "error", "-select_streams", "a:0", "-show_entries",
                                     "stream=index", "-of", "csv=p=0", clip]).strip()
                    part = root / f"clip-{i:04d}.mp4"
                    extra = [] if audio else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
                    mapping = "0:a:0" if audio else "1:a:0"
                    execute([ffmpeg, "-v", "error", "-nostdin", "-i", clip, *extra,
                             "-map", "0:v:0", "-map", mapping,
                             "-vf", f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                                    f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30",
                             "-af", "apad", "-shortest", "-c:v", "libx264", "-preset", "fast",
                             "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", "-ac", "2", part])
                    manifest.append(f"file '{part.name}'")
                listing = root / "clips.txt"
                listing.write_text("\n".join(manifest) + "\n", encoding="utf-8")
                staged = root / "result.mp4"
                audio_args = ["-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "aac", "-ar", "48000"] if normalize else ["-c:a", "copy"]
                execute([ffmpeg, "-v", "error", "-nostdin", "-f", "concat", "-safe", "1", "-i",
                         listing, "-c:v", "copy", *audio_args, "-movflags", "+faststart", staged])
                os.replace(staged, output)
            self.events.put(("merged_file", output))
            self.events.put(("status", f"Đã ghép {len(clips)} clip · {output.name}"))
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            self.events.put(("log", f"Ghép clip: {exc}"))
            self.events.put(("status", "Ghép clip chưa hoàn tất"))
        finally:
            self.events.put(("idle", None))

    def build_board(self):
        toolbar = ttk.Frame(self.body)
        toolbar.pack(fill="x")
        self.submit = self.button(toolbar, "Chạy tất cả", lambda: self.submit_cards(), accent=True)
        self.stop_button = self.button(toolbar, "Dừng sau tác vụ", self.stop_requested.set)
        self.button(toolbar, "Nhập prompt", self.import_prompts)
        self.button(toolbar, "Thêm card", self.add_card)
        if self.page == "image":
            self.button(toolbar, "Thêm thư mục ảnh", self.import_images)
        if self.page in ("character", "still"):
            self.button(toolbar, "Kho ảnh tham chiếu", self.edit_library)
        project = ttk.Frame(self.body)
        project.pack(fill="x", pady=(5, 0))
        self.button(project, "Mở dự án", self.load_project, side="right")
        self.button(project, "Lưu dự án", self.save_project, side="right")
        uses_bridge = self.use_mg.get() and self.page in ("text", "image", "character", "still")
        if self.page in ("text", "image", "character", "still"):
            ttk.Label(project, text="Nguồn tạo: MG Muse" if uses_bridge else "Nguồn tạo: Muse",
                      style="Muted.TLabel").pack(side="left")
            self.button(project, "Cấu hình MG Muse", lambda: self.show_page("mg"))
        options = ttk.Frame(self.body)
        options.pack(fill="x", pady=(7, 10))
        if self.page in ("text", "image", "character", "still", "workflow"):
            ttk.Label(options, text="Tỷ lệ").pack(side="left")
            ttk.Combobox(options, textvariable=self.ratio, values=("9:16", "16:9", "1:1", "4:3", "3:4", "21:9", "auto") if uses_bridge
                         else ("9:16", "16:9", "1:1", "4:5"), width=6, state="readonly").pack(side="left", padx=(5, 12))
            if uses_bridge:
                self.mg_quick_options(options, image=self.page == "still")
            else:
                ttk.Label(options, text="Số đầu ra").pack(side="left")
                ttk.Combobox(options, textvariable=self.count, values=(1, 2, 3, 4), width=4,
                             state="readonly").pack(side="left", padx=(5, 12))
            ttk.Label(options, text="Tiền tố").pack(side="left")
            ttk.Entry(options, textvariable=self.prefix).pack(side="left", fill="x", expand=True, padx=6)
        self.button(options, "Xóa card", self.clear_board, side="right")
        if self.page == "workflow":
            self.flow_type = tk.StringVar(value=PAGES["text"])
            ttk.Combobox(options, textvariable=self.flow_type, values=[PAGES[k] for k in CARD_MODES],
                         width=20, state="readonly").pack(side="right")
        if self.page == "voice":
            self.button(options, "Xuất WAV bằng giọng Windows", self.export_voice, accent=True)
            ttk.Label(options, text="Tốc độ").pack(side="left", padx=(8, 3))
            ttk.Spinbox(options, from_=-10, to=10, textvariable=self.speech_rate, width=5).pack(side="left")

        pane = ttk.Frame(self.body)
        pane.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(pane, bg="#e4eaf3", highlightthickness=0)
        self.canvas.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(pane, command=self.canvas.yview)
        scroll.pack(side="right", fill="y")
        self.canvas.configure(yscrollcommand=scroll.set)
        self.card_grid = ttk.Frame(self.canvas, padding=10)
        self.canvas_window = self.canvas.create_window(0, 0, anchor="nw", window=self.card_grid)
        self.card_grid.bind("<Configure>", lambda _: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", self.fit_cards)
        self.canvas.bind("<MouseWheel>", lambda event: self.canvas.yview_scroll(-int(event.delta / 120), "units"))
        self.render_cards()

    def fit_cards(self, event):
        self.layout_cards(event.width)

    def layout_cards(self, width):
        self.canvas.itemconfigure(self.canvas_window, width=width)
        columns = max(1, width // 310)
        for index, (_, _, frame, _, _) in enumerate(self.card_widgets):
            frame.grid_configure(row=index // columns, column=index % columns)
        for column in range(max(columns, self.card_grid.grid_size()[0])):
            self.card_grid.columnconfigure(column, weight=int(column < columns), uniform="cards")

    def render_cards(self):
        for child in self.card_grid.winfo_children():
            child.destroy()
        self.card_widgets = []
        for index, card in enumerate(self.boards[self.page]):
            frame = ttk.Frame(self.card_grid, style="Card.TFrame", padding=13)
            frame.grid(row=index, column=0, sticky="nsew", padx=5, pady=5)
            ttk.Label(frame, text=f"{index + 1:02d}   {PAGES[card['mode']]}",
                      style="Card.TLabel", font=("Segoe UI", 11, "bold")).pack(anchor="w")
            if card["mode"] in ("image", "character", "still"):
                self.button_row(frame, [
                    (f"Ảnh nguồn ({len(card['files'])})", lambda c=card: self.attach(c)),
                    ("Từ kho", lambda c=card: self.attach_from_library(c)),
                ])
            ttk.Label(frame, text="URL và yêu cầu" if card["mode"] == "youtube" else
                      "Văn bản đọc" if card["mode"] == "voice" else "Prompt", style="Card.TLabel").pack(
                          anchor="w", pady=(7, 3))
            editor = tk.Text(frame, width=26, height=5, wrap="word", font=("Segoe UI", 10),
                             bg="#f6f8fc", fg="#14233b", relief="flat", padx=8, pady=7)
            editor.pack(fill="x")
            editor.insert("1.0", card["prompt"])
            output = tk.Label(frame, text="ĐẦU RA\n" + card["state"], bg="#e8f0ff", fg="#24477e",
                              font=("Segoe UI", 10, "bold"), justify="center", height=4, wraplength=240)
            output.pack(fill="x", pady=(10, 0))
            actions = ttk.Frame(frame, style="Card.TFrame")
            actions.pack(fill="x", pady=(5, 0))
            self.button(actions, "Tạo", lambda c=card: self.submit_cards(c), accent=True)
            self.button(actions, "Kết quả", lambda c=card: self.show_result(c))
            self.button_row(frame, [
                ("↑", lambda c=card: self.edit_card(c, -1)), ("↓", lambda c=card: self.edit_card(c, 1)),
                ("Nhân đôi", lambda c=card: self.edit_card(c, "copy")), ("Xóa", lambda c=card: self.edit_card(c, "delete")),
            ])
            self.card_widgets.append((card, editor, frame, output, index))
        self.layout_cards(self.canvas.winfo_width())

    def button_row(self, parent, actions):
        row = ttk.Frame(parent, style="Card.TFrame")
        row.pack(fill="x", pady=(5, 0))
        for label, callback in actions:
            self.button(row, label, callback)

    def sync_cards(self):
        for card, editor, _, _, _ in self.card_widgets:
            if editor.winfo_exists():
                card["prompt"] = editor.get("1.0", "end-1c")
        self.card_widgets = []

    def sync_and_render(self, change):
        if self.running:
            return
        self.sync_cards()
        change()
        self.render_cards()

    def active_mode(self):
        if self.page == "workflow":
            return next(key for key in CARD_MODES if PAGES[key] == self.flow_type.get())
        return self.page

    def add_card(self):
        self.sync_and_render(lambda: self.boards[self.page].append(new_card(self.active_mode())))

    def edit_card(self, card, move):
        def edit():
            board = self.boards[self.page]
            index = next(i for i, entry in enumerate(board) if entry is card)
            if move == "delete":
                board.pop(index)
            elif move == "copy":
                board.insert(index + 1, new_card(card["mode"], card["prompt"], card["files"]))
            elif 0 <= index + move < len(board):
                board.insert(index + move, board.pop(index))
        self.sync_and_render(edit)

    def clear_board(self):
        if not self.running and messagebox.askyesno("Xóa card", "Xóa toàn bộ card trên màn này?"):
            self.sync_and_render(self.boards[self.page].clear)

    def import_prompts(self):
        path = filedialog.askopenfilename(filetypes=[("Prompt UTF-8", "*.txt")])
        if path:
            try:
                prompts = split_prompts(Path(path).read_text(encoding="utf-8-sig"))
                self.sync_and_render(lambda: self.boards[self.page].extend(
                    new_card(self.active_mode(), prompt) for prompt in prompts))
            except (OSError, ValueError) as exc:
                messagebox.showerror("Nhập prompt", str(exc))

    def import_images(self):
        folder = filedialog.askdirectory()
        if folder:
            try:
                files = sorted(p for p in Path(folder).iterdir() if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES)
                self.sync_and_render(lambda: self.boards[self.page].extend(
                    new_card("image", files=[str(path)]) for path in files))
            except OSError as exc:
                messagebox.showerror("Nhập ảnh", str(exc))

    def attach(self, card):
        files = filedialog.askopenfilenames(filetypes=[("Ảnh", "*.png *.jpg *.jpeg *.webp *.bmp")])
        if files:
            self.apply_references(card, files)

    def apply_references(self, card, files):
        limit = 1 if card["mode"] == "image" else 10
        if len(files) > limit:
            messagebox.showerror("Ảnh nguồn", f"Card này nhận tối đa {limit} ảnh.")
            return
        self.sync_and_render(lambda: card.update(files=list(files)))

    def edit_library(self):
        files = filedialog.askopenfilenames(filetypes=[("Ảnh tham chiếu", "*.png *.jpg *.jpeg *.webp *.bmp")])
        if files and not self.running:
            self.references = list(dict.fromkeys([*self.references, *files]))
            self.status.set(f"Kho dự án có {len(self.references)} ảnh tham chiếu")

    def attach_from_library(self, card):
        if not self.references:
            self.edit_library()
        if not self.references:
            return
        dialog = tk.Toplevel(self.root)
        dialog.title("Kho ảnh tham chiếu")
        choices = tk.Listbox(dialog, selectmode="browse" if card["mode"] == "image" else "extended",
                             width=65, height=12)
        choices.pack(fill="both", expand=True, padx=12, pady=12)
        for path in self.references:
            choices.insert("end", f"{Path(path).name}  |  {Path(path).parent}")
        def use():
            files = [self.references[index] for index in choices.curselection()]
            if files:
                self.apply_references(card, files)
                dialog.destroy()
        self.button(dialog, "Dùng ảnh đã chọn", use, accent=True)

    def save_project(self):
        filename = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("Dự án QMG", "*.json")])
        if not filename:
            return
        try:
            write_project(filename, self.project_snapshot())
            self.status.set(f"Đã lưu {Path(filename).name}")
        except (OSError, ValueError) as exc:
            messagebox.showerror("Lưu dự án", str(exc))

    def project_snapshot(self):
        for card, editor, *_ in self.card_widgets:
            card["prompt"] = editor.get("1.0", "end-1c")
        boards = {key: [new_card(c["mode"], c["prompt"], c["files"]) for c in board]
                  for key, board in self.boards.items()}
        return {"format": "qmg-muse-studio-2", "boards": boards, "prefix": self.prefix.get(),
                "ratio": self.ratio.get(), "count": self.count.get(), "references": self.references}

    def load_project(self):
        if self.running:
            return
        filename = filedialog.askopenfilename(filetypes=[("Dự án QMG", "*.json")])
        if not filename:
            return
        try:
            self.apply_project(json.loads(Path(filename).read_text(encoding="utf-8-sig")))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            messagebox.showerror("Mở dự án", str(exc))

    def apply_project(self, project):
        marker = project["format"]
        if marker == "qmg-muse-studio-1":
            boards = {"text": [new_card("text", prompt) for prompt in split_prompts(project["prompts"])]}
        elif marker == "qmg-muse-studio-2":
            boards = {}
            for page in self.boards:
                cards = project["boards"].get(page, [])
                boards[page] = [new_card(c["mode"], c["prompt"], c["files"]) for c in cards
                                if c["mode"] in CARD_MODES and isinstance(c["prompt"], str)
                                and isinstance(c["files"], list) and all(isinstance(p, str) for p in c["files"])]
        else:
            raise ValueError("Chưa hỗ trợ định dạng dự án này.")
        self.sync_cards()
        self.boards.update(boards)
        self.prefix.set(project.get("prefix", ""))
        self.ratio.set(project.get("ratio", "9:16"))
        self.count.set(int(project.get("count", 1)))
        self.references = project.get("references", [])
        self.show_page("text" if marker == "qmg-muse-studio-1" else self.page)

    def restart_after_update(self, version):
        draft = None
        try:
            with tempfile.NamedTemporaryFile(prefix="qmg-muse-restart-", suffix=".json", delete=False) as file:
                draft = Path(file.name)
            write_project(draft, {"project": self.project_snapshot(), "page": self.page,
                                  "exe": self.exe.get(), "config": self.config.get()})
            subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--resume-update", str(draft)])
        except (OSError, ValueError, tk.TclError) as exc:
            if draft is not None:
                try:
                    draft.unlink(missing_ok=True)
                except OSError:
                    pass
            self.set_busy(False)
            self.status.set(f"Đã cài {version}. Chưa tự mở lại được.")
            messagebox.showerror("Update", f"Lưu dự án rồi mở lại QMG.\n{exc}")
            return False
        self.root.destroy()
        return True

    def restore_after_update(self, draft):
        state = json.loads(draft.read_text(encoding="utf-8"))
        page = state.get("page")
        if page in PAGES:
            self.page = page
        self.exe.set(state.get("exe", self.exe.get()))
        self.config.set(state.get("config", ""))
        self.apply_project(state["project"])
        draft.unlink()
        self.status.set(f"Đã cập nhật lên {VERSION} và khôi phục các card đang soạn.")

    def build_settings(self):
        for label, variable, chooser in (
            ("NHD MuseAI EXE", self.exe, lambda: self.pick_path(self.exe, "*.exe")),
            ("Hoặc cấu hình MCP JSON", self.config, lambda: self.pick_path(self.config, "*.json")),
        ):
            row = ttk.Frame(self.body)
            row.pack(fill="x", pady=4)
            ttk.Label(row, text=label, width=24).pack(side="left")
            ttk.Entry(row, textvariable=variable).pack(side="left", fill="x", expand=True, padx=7)
            self.button(row, "Chọn tệp", chooser)
        self.discover_button = self.button(self.body, "Đọc công cụ MCP", self.discover, accent=True)
        form = ttk.LabelFrame(self.body, text="Ánh xạ tham số theo từng màn", padding=10)
        form.pack(fill="x", pady=10)
        mode_box = ttk.Combobox(form, textvariable=self.mapping_mode, values=CARD_MODES, state="readonly")
        mode_box.pack(fill="x")
        mode_box.bind("<<ComboboxSelected>>", lambda _: self.load_binding())
        self.binding_boxes = []
        for index, (label, variable) in enumerate(zip(
            ("Tên công cụ", "Prompt", "Ảnh", "Tỷ lệ", "Số đầu ra", "Tham số bổ sung (JSON)"), self.mapping,
        )):
            row = ttk.Frame(form)
            row.pack(fill="x", pady=4)
            ttk.Label(row, text=label, width=24).pack(side="left")
            if index < 5:
                box = ttk.Combobox(row, textvariable=variable, state="readonly")
                box.pack(fill="x")
                self.binding_boxes.append(box)
                if index == 0:
                    box.bind("<<ComboboxSelected>>", lambda _: self.suggest_muse_fields())
            else:
                ttk.Entry(row, textvariable=variable).pack(fill="x")
        self.button(form, "Lưu ánh xạ cho màn này", self.save_binding, accent=True)
        self.button(form, "Xem cấu trúc công cụ", self.show_tool_schema)
        self.load_binding()

    def pick_path(self, variable, extension):
        if not self.running:
            path = filedialog.askopenfilename(filetypes=[("Tệp", extension)])
            if path:
                variable.set(path)

    def spec(self):
        if self.config.get().strip():
            return self.config.get().strip()
        exe = Path(self.exe.get().strip())
        if not exe.is_file():
            raise ValueError("Chọn file NHD MuseAI EXE hoặc cấu hình MCP JSON trong Cài đặt.")
        return (str(exe.resolve()), "--mcp")

    def discover(self):
        try:
            spec = self.spec()
        except ValueError as exc:
            messagebox.showerror("Kết nối Muse", str(exc))
            return
        if messagebox.askyesno("Kết nối Muse", "Khởi động máy chủ MCP từ đường dẫn đã chọn?"):
            self.start_card_job(spec, self.read_tools)

    def start_card_job(self, spec, action, *args):
        if self.running:
            return
        self.stop_requested.clear()
        self.set_busy(True)
        self.status.set("Đang kết nối Muse…")
        threading.Thread(target=self.worker, args=(spec, action, args), daemon=True).start()

    def set_tools(self, entries):
        self.tools = {entry["name"]: entry for entry in entries}
        for mode in CARD_MODES:
            binding = nhd_card_binding(mode, self.tools.get("tao_card", {}))
            if binding and (mode not in self.bindings or
                            self.bindings[mode][0] == "tao_card" and self.bindings[mode][1] != binding[1]):
                self.bindings[mode] = binding
        if self.page == "settings":
            self.load_binding()

    def load_binding(self):
        for variable, value in zip(self.mapping, self.bindings.get(self.mapping_mode.get(), ("", "", "", "", "", "{}"))):
            variable.set(value)
        self.refresh_binding_fields()

    def refresh_binding_fields(self):
        if self.page != "settings" or not self.binding_boxes:
            return
        self.binding_boxes[0].configure(values=list(self.tools))
        tool = self.tools.get(self.mapping[0].get(), {})
        props = dict(input_fields(tool.get("inputSchema", {})))
        fields = (
            [key for key, field in props.items() if field.get("type") in (None, "string")],
            [key for key, field in props.items() if field.get("type") in ("string", "array")],
            [key for key, field in props.items() if field.get("type") in (None, "string")],
            [key for key, field in props.items() if field.get("type") in ("integer", "number") or
             (field.get("type") == "string" and key.split(".")[-1] in ("so_anh", "so_dau_ra"))],
        )
        for box, values in zip(self.binding_boxes[1:], fields):
            box.configure(values=["", *values])

    def suggest_muse_fields(self):
        self.refresh_binding_fields()
        tool = self.tools.get(self.mapping[0].get(), {})
        binding = nhd_card_binding(self.mapping_mode.get(), tool)
        if binding:
            for variable, value in zip(self.mapping, binding):
                variable.set(value)
            return
        fields = dict(input_fields(tool.get("inputSchema", {})))
        prompt_names = {"prompt", "noi_dung", "text_prompt"}
        prompts = [key for key, field in fields.items() if field.get("type") in (None, "string")
                   and key.split(".")[-1] in prompt_names]
        self.mapping[1].set(prompts[0] if len(prompts) == 1 else "")
        self.mapping[2].set("")
        self.mapping[3].set("ty_le" if "ty_le" in fields else "")
        self.mapping[4].set("")
        if tool.get("name") == "tao_card" and self.mapping_mode.get() == "text":
            choices = fields.get("man", {}).get("enum", [])
            text_modes = {"text", "text_to_video", "text2video", "t2v", "van_ban_video", "van_ban_sang_video"}
            matches = [value for value in choices if isinstance(value, str) and value.casefold() in text_modes]
            if len(matches) == 1 and self.mapping[5].get().strip() == "{}":
                self.mapping[5].set(json.dumps({"man": matches[0]}, ensure_ascii=False))

    def show_tool_schema(self):
        tool = self.tools.get(self.mapping[0].get())
        if tool is None:
            messagebox.showinfo("Cấu trúc MCP", "Chọn tên công cụ trước.")
            return
        self.show_result({"result": tool})

    def save_binding(self):
        values = tuple(variable.get() for variable in self.mapping)
        try:
            if not isinstance(json.loads(values[-1]), dict) or values[0] not in self.tools or not values[1]:
                raise ValueError("Chọn công cụ, trường prompt và nhập tham số bổ sung dạng JSON object.")
            if len([key for key in values[1:5] if key]) != len({key for key in values[1:5] if key}):
                raise ValueError("Mỗi trường MCP chỉ được ánh xạ một lần.")
            self.bindings[self.mapping_mode.get()] = values
            self.status.set(f"Đã lưu ánh xạ phiên này cho {PAGES[self.mapping_mode.get()]}")
        except ValueError as exc:
            messagebox.showerror("Ánh xạ Muse", str(exc))

    def submit_cards(self, selected=None):
        if self.running:
            return
        for card, editor, *_ in self.card_widgets:
            card["prompt"] = editor.get("1.0", "end-1c")
        cards = [selected] if selected else list(self.boards[self.page])
        active = [card for card in cards if card["prompt"].strip() or card["files"]]
        if self.use_mg.get() and active and all(c["mode"] in ("text", "image", "character", "still") for c in active):
            self.submit_mg_cards(active)
            return
        if self.page == "text" or (active and all(c["mode"] == "text" for c in active)):
            self.submit_muse_web(active)
            return
        if any(c["mode"] == "text" for c in active):
            messagebox.showinfo("Muse.ai", "Chạy riêng các card Văn bản → Video để gửi qua Muse.ai.")
            return
        try:
            spec = self.spec()
            if self.connected_config != spec:
                raise ValueError("Đọc công cụ MCP trong Cài đặt trước khi tạo.")
            jobs = []
            for c in cards:
                if not c["prompt"].strip() and not c["files"]:
                    continue
                binding = self.bindings.get(c["mode"])
                if not binding or binding[0] not in self.tools:
                    raise ValueError(f"Chưa ánh xạ công cụ cho {PAGES[c['mode']]} trong Cài đặt.")
                options = (self.prefix.get() if c["mode"] not in ("voice", "youtube") else "",
                           self.ratio.get(), self.count.get())
                name, arguments = card_arguments(c, binding, self.tools[binding[0]], options)
                jobs.append((c, name, arguments))
            if not jobs:
                raise ValueError("Thêm nội dung vào ít nhất một card.")
        except ValueError as exc:
            messagebox.showerror("Chưa thể tạo", str(exc))
            return
        if messagebox.askyesno("Gửi tới Muse", f"Gửi {len(jobs)} card theo thứ tự đang hiển thị?"):
            self.start_card_job(spec, self.send_cards, jobs)

    def mg_quick_options(self, row, image=False):
        if image:
            fields = (("Model", self.mg_image_model, ("muse_spark", "muse_image_2k", "seedream_4"), 15),
                      ("Độ nét", self.mg_image_resolution, ("2k", "4k"), 5))
        else:
            fields = (("Model", self.mg_video_model, ("muse_spark", "muse_seedance_2", "muse_fast", "muse_cinema"), 17),
                      ("Giây", self.mg_clip_seconds, (5, 10, 15, 20, 30), 4),
                      ("Độ nét", self.mg_video_resolution, ("720p", "1080p"), 6))
        for label, variable, values, width in fields:
            ttk.Label(row, text=label).pack(side="left", padx=(0, 4))
            ttk.Combobox(row, textvariable=variable, values=values, width=width,
                         state="readonly").pack(side="left", padx=(0, 10))

    def build_mg_page(self):
        connection = ttk.Frame(self.body, style="Card.TFrame", padding=12)
        connection.pack(fill="x", pady=(0, 12))
        header = ttk.Frame(connection, style="Card.TFrame")
        header.pack(fill="x")
        ttk.Label(header, text="Kết nối MG Muse", style="PanelTitle.TLabel").pack(side="left")
        self.button(header, "Kiểm tra kết nối", lambda: self.mg_action("mg_muse_system_status", {}),
                    accent=True, side="right")
        row = ttk.Frame(connection, style="Card.TFrame")
        row.pack(fill="x", pady=(5, 0))
        ttk.Entry(row, textvariable=self.mg_bridge).pack(side="left", fill="x", expand=True)
        self.button(row, "Chọn cầu MCP", lambda: self.pick_path(self.mg_bridge, "*.exe"), side="right")
        ttk.Checkbutton(connection, text="Dùng MG Muse cho card ảnh và video",
                        variable=self.use_mg).pack(anchor="w", pady=(6, 0))

        sections = ttk.Notebook(self.body, style="Qmg.TNotebook")
        sections.pack(fill="both", expand=True)
        setup, skill, jobs = (ttk.Frame(sections, padding=16) for _ in range(3))
        for panel, label in ((setup, "Cấu hình tạo"), (skill, "Sản xuất theo Skill"), (jobs, "Hàng đợi và MP4")):
            sections.add(panel, text=label)

        for label, image in (("Video", False), ("Ảnh", True)):
            group = ttk.LabelFrame(setup, text=label, padding=9)
            group.pack(fill="x", pady=(0, 8))
            row = ttk.Frame(group)
            row.pack(fill="x")
            self.mg_quick_options(row, image=image)
        row = ttk.Frame(setup)
        row.pack(fill="x")
        ttk.Label(row, text="Ngôn ngữ thoại").pack(side="left")
        ttk.Entry(row, textvariable=self.mg_voice_lang, width=12).pack(side="left", padx=8)
        ttk.Label(row, text="Để trống dùng theo prompt", style="Muted.TLabel").pack(side="left")
        self.button(setup, "Kho @tag", lambda: self.mg_action("mg_muse_list_characters", {}))

        self.button(skill, "Xem danh sách Skill", lambda: self.mg_action("mg_muse_list_pro_skills", {}))
        fields = ttk.Frame(skill)
        fields.pack(fill="x", pady=(8, 4))
        for label, variable in (("Mã Skill", self.mg_skill), ("Chủ đề video", self.mg_topic)):
            ttk.Label(fields, text=label).pack(anchor="w", pady=(4, 0))
            ttk.Entry(fields, textvariable=variable).pack(fill="x", pady=(2, 4))
        row = ttk.Frame(skill)
        row.pack(fill="x")
        ttk.Label(row, text="Thời lượng (giây)").pack(side="left")
        ttk.Spinbox(row, from_=1, to=3600, textvariable=self.mg_duration, width=7).pack(side="left", padx=8)
        self.button(row, "Tạo video theo Skill", self.run_mg_skill, accent=True)

        self.button(jobs, "Xem trạng thái hàng đợi", lambda: self.mg_action("mg_muse_get_jobs_status", {}))
        fields = ttk.Frame(jobs)
        fields.pack(fill="x", pady=8)
        for label, variable in (("Mã tác vụ", self.mg_job_id), ("Mã dự án", self.mg_project_id)):
            ttk.Label(fields, text=label).pack(anchor="w", pady=(4, 0))
            ttk.Entry(fields, textvariable=variable).pack(fill="x", pady=(2, 4))
        self.button(jobs, "Lấy MP4", self.export_mg_video, accent=True)
        retry = ttk.Frame(jobs)
        retry.pack(fill="x", pady=(8, 0))
        ttk.Entry(retry, textvariable=self.mg_retry_prompt).pack(side="left", fill="x", expand=True, padx=(0, 7))
        self.button(retry, "Sửa prompt và tạo lại", self.retry_mg_video)

    def mg_action(self, name, args):
        if self.running:
            return
        bridge = Path(self.mg_bridge.get().strip())
        if not bridge.is_file() or bridge.name.lower() != "mg-mcp-bridge.exe":
            messagebox.showerror("MG Muse", "Chọn bin\\mg-mcp-bridge.exe trong bộ MG MUSE.")
            return
        self.start_card_job((str(bridge.resolve()),), self.call_mg_tool, name, args)

    def call_mg_tool(self, client, _spec, name, args):
        try:
            result = client.request("tools/call", {"name": name, "arguments": args},
                                    timeout=180 if args else 20)
        except TimeoutError as exc:
            raise RuntimeError("MG Muse chưa phản hồi. Kiểm tra MG MUSE đang mở và đã kích hoạt. "
                               "Nếu vừa tạo tác vụ, xem hàng đợi trước khi gửi lại.") from exc
        self.events.put(("account_result", result))
        self.events.put(("status", "MG Muse báo lỗi" if result.get("isError") else "Đã nhận phản hồi MG Muse"))

    def run_mg_skill(self):
        skill, topic = self.mg_skill.get().strip(), self.mg_topic.get().strip()
        try:
            duration = self.mg_duration.get()
        except tk.TclError:
            duration = 0
        if not skill or not topic or duration <= 0:
            messagebox.showerror("MG Muse", "Nhập mã Skill, chủ đề và thời lượng lớn hơn 0.")
            return
        self.mg_action("mg_muse_create_skill_video_1click",
                       {"skill_id": skill, "topic": topic, "duration_sec": duration})

    def export_mg_video(self):
        job, project = self.mg_job_id.get().strip(), self.mg_project_id.get().strip()
        if bool(job) == bool(project):
            messagebox.showerror("MG Muse", "Nhập đúng một mã tác vụ hoặc mã dự án.")
            return
        folder = filedialog.askdirectory(title="Chọn thư mục xuất video từ MG Muse")
        if folder:
            args = {"job_id": job} if job else {"project_id": project}
            self.mg_action("mg_muse_inspect_and_get_video", {**args, "export_to_folder": folder})

    def retry_mg_video(self):
        job, prompt = self.mg_job_id.get().strip(), self.mg_retry_prompt.get().strip()
        if not job or not prompt:
            messagebox.showerror("MG Muse", "Nhập mã tác vụ và prompt mới cần sửa.")
            return
        args = {"job_id": job, "new_prompt": prompt}
        if self.mg_voice_lang.get().strip():
            args["voice_lang"] = self.mg_voice_lang.get().strip()
        self.mg_action("mg_muse_fix_or_retry_job", args)

    def submit_mg_cards(self, cards):
        bridge = Path(self.mg_bridge.get().strip())
        if not bridge.is_file() or bridge.name.lower() != "mg-mcp-bridge.exe":
            messagebox.showerror("MG Muse", "Chọn cầu MCP trong mục MG Muse · Skill.")
            return
        ratio = self.ratio.get()
        if ratio not in ("16:9", "9:16", "1:1", "4:3", "3:4", "21:9", "auto"):
            messagebox.showerror("MG Muse", "Tỷ lệ này không có trong danh sách của MG Muse.")
            return
        jobs = []
        for index, card in enumerate(cards, 1):
            prompt = " ".join(part for part in (self.prefix.get().strip(), card["prompt"].strip()) if part)
            if not prompt:
                messagebox.showerror("MG Muse", f"Card {index} cần mô tả.")
                return
            args = {"prompt": prompt, "ratio": ratio}
            if card["files"]:
                args["refImages"] = card["files"]
            if card["mode"] == "still":
                name = "mg_muse_generate_image"
                args.update(model=self.mg_image_model.get(), resolution=self.mg_image_resolution.get())
            else:
                name = "mg_muse_generate_video"
                args.update(model=self.mg_video_model.get(), resolution=self.mg_video_resolution.get(),
                            durationSec=self.mg_clip_seconds.get())
                if self.mg_voice_lang.get().strip():
                    args["voice_lang"] = self.mg_voice_lang.get().strip()
            jobs.append((card, name, args))
        self.start_card_job((str(bridge.resolve()),), self.send_cards, jobs)

    def submit_muse_web(self, cards):
        try:
            if not cards or any(not card["prompt"].strip() for card in cards):
                raise ValueError("Nhập prompt trước khi gửi.")
            profiles = self.muse_profiles.list()
            if not profiles:
                raise ValueError("Tạo hồ sơ và đăng nhập Muse.ai trong mục Tài khoản.")
            if len(profiles) == 1:
                profile = profiles[0]
            else:
                name = simpledialog.askstring("Hồ sơ Muse.ai", "Nhập đúng nickname muốn dùng:\n" +
                                              "\n".join(p["name"] for p in profiles), parent=self.root)
                if name is None:
                    return
                profile = next((p for p in profiles if p["name"] == name.strip()), None)
                if profile is None:
                    raise ValueError("Nickname không khớp hồ sơ đã lưu.")
            sync_playwright = load_muse_playwright()
        except ImportError:
            if messagebox.askyesno("Cài Playwright", "Cài Playwright cho đúng phiên bản Python đang chạy QMG?"):
                self.set_busy(True)
                self.status.set("Đang cài Playwright cho QMG…")
                threading.Thread(target=self.install_muse_playwright, args=(cards,), daemon=True).start()
            return
        except (ValueError, OSError) as exc:
            messagebox.showerror("Muse.ai", str(exc))
            return
        output = filedialog.askdirectory(title="Chọn thư mục nhận MP4 từ Muse.ai")
        if not output:
            return
        prefix, ratio = self.prefix.get().strip(), self.ratio.get()
        jobs = [(card, f"Tạo một clip video tỉ lệ {ratio} từ prompt sau. "
                       "Nếu tạo được, trả tệp MP4 hoặc liên kết tải. Nếu thiếu quyền hay công cụ, "
                       "hãy báo rõ trước khi thực hiện.\n\n" +
                       " ".join(part for part in (prefix, card["prompt"].strip()) if part)) for card in cards]
        profile_dir = self.muse_profiles.directory / "profiles" / profile["id"]
        self.stop_requested.clear()
        self.set_busy(True)
        self.status.set("Đang mở Muse.ai bằng hồ sơ Edge đã lưu…")
        threading.Thread(target=self.run_muse_web,
                         args=(sync_playwright, profile_dir, jobs, Path(output)), daemon=True).start()

    def install_muse_playwright(self, cards):
        try:
            home = muse_dependency_home()
            home.mkdir(parents=True, exist_ok=True)
            directory = Path(tempfile.mkdtemp(prefix="playwright-", dir=home))
            result = subprocess.run(
                [sys.executable, "-m", "pip", "install", "--target", str(directory),
                 "--disable-pip-version-check", "--retries", "1",
                 "--timeout", "20", "playwright==1.66.0"],
                capture_output=True, timeout=240, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if result.returncode:
                raise RuntimeError(result.stderr.decode("utf-8", errors="replace").strip()[-500:] or "pip báo lỗi.")
            checked = subprocess.run(
                [sys.executable, "-c",
                 "import sys; sys.path.insert(0,sys.argv[1]); "
                 "from playwright.sync_api import sync_playwright; "
                 "driver=sync_playwright().start(); driver.stop()", str(directory)],
                capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if checked.returncode:
                raise RuntimeError("Playwright đã tải nhưng không khởi động được trên bản Python này.")
            replace_source(home / "active.txt", directory.name.encode("utf-8"))
            self.events.put(("playwright_ready", cards))
        except (OSError, ImportError, RuntimeError, subprocess.TimeoutExpired) as exc:
            self.events.put(("playwright_error", str(exc)))

    def run_muse_web(self, playwright, profile_dir, jobs, output):
        saved = 0
        try:
            with playwright() as driver:
                try:
                    browser = driver.chromium.launch_persistent_context(str(profile_dir), channel="msedge",
                                                                        headless=False, timeout=25000)
                except Exception as exc:
                    raise RuntimeError("Không mở được hồ sơ Edge cho QMG. Nếu hồ sơ này đang mở trong Edge, "
                                       "đóng các cửa sổ của hồ sơ đó trước khi gửi.") from exc
                try:
                    chat_label = re.compile(r"^(Chats|Đoạn chat)(?:$| )", re.I)
                    new_label = re.compile(r"^(New side chat|Đoạn chat phụ mới)$", re.I)
                    message_label = re.compile(r"^(Message|Nhắn tin)$", re.I)
                    for offset in range(0, len(jobs), 3):
                        if self.stop_requested.is_set():
                            break
                        pending = []
                        for index, (card, prompt) in enumerate(jobs[offset:offset + 3], offset + 1):
                            if self.stop_requested.is_set():
                                break
                            page = browser.new_page()
                            try:
                                page.goto(MUSE_URL, wait_until="domcontentloaded", timeout=30000)
                                if urlsplit(page.url).netloc != "muse.ai":
                                    raise RuntimeError("Phiên này cần đăng nhập lại trên Muse.ai.")
                                new = page.get_by_role("button", name=new_label)
                                if not new.is_visible():
                                    page.get_by_role("button", name=chat_label).first.click(timeout=12000)
                                new.click(timeout=12000)
                                composer = page.get_by_role("textbox", name=message_label).last
                                marker = f"QMG-{uuid.uuid4().hex[:10]}"
                                composer.fill(f"{prompt}\n\nMã tham chiếu: {marker}", timeout=12000)
                                if urlsplit(page.url).netloc != "muse.ai":
                                    raise RuntimeError("Trang đã rời Muse.ai. Dừng gửi.")
                                self.events.put(("card", (card, "Đang gửi Muse.ai", None)))
                                composer.press("Enter", timeout=12000)
                                page.get_by_role("log").get_by_text(marker, exact=False).first.wait_for(
                                    state="visible", timeout=15000)
                            except Exception as exc:
                                self.events.put(("card", (card, "Chưa xác nhận đã gửi", {"chat_url": page.url})))
                                self.events.put(("log", f"Card {index}: {exc}; kiểm tra chat trước khi gửi lại."))
                                page.close()
                                continue
                            target = output / f"muse-{index:03d}-{uuid.uuid4().hex[:10]}.mp4"
                            pending.append((index, card, page, target))
                            self.events.put(("card", (card, "Đang chờ MP4", {"chat_url": page.url})))
                        deadline = time.monotonic() + 720
                        while pending and time.monotonic() < deadline and not self.stop_requested.is_set():
                            for item in pending[:]:
                                index, card, page, target = item
                                try:
                                    if urlsplit(page.url).netloc != "muse.ai" or not download_muse_result(page, target):
                                        continue
                                except Exception:
                                    continue
                                saved += 1
                                result = {"chat_url": page.url, "structuredContent": {"output_path": str(target)}}
                                self.events.put(("card", (card, "Đã lưu MP4", result)))
                                self.events.put(("log", f"Card {index}: đã lưu {target.name}"))
                                page.close()
                                pending.remove(item)
                            if pending:
                                self.stop_requested.wait(4)
                        for index, card, page, _ in pending:
                            result = {"chat_url": page.url}
                            self.events.put(("card", (card, "Chưa nhận được MP4", result)))
                            self.events.put(("log", f"Card {index}: hãy xem kết quả trong chat Muse.ai."))
                            page.close()
                finally:
                    browser.close()
        except Exception as exc:
            self.events.put(("log", f"Muse.ai: {exc}"))
        finally:
            self.events.put(("status", f"Muse.ai: đã lưu {saved}/{len(jobs)} tệp MP4."))
            self.events.put(("idle", None))

    def send_cards(self, client, _spec, jobs):
        batches = []
        for card, name, args in jobs:
            batchable = name == "tao_card" and args.get("chay") is True and isinstance(args.get("cards"), list)
            settings = {key: value for key, value in args.items() if key != "cards"}
            if (batchable and batches and batches[-1][3] == settings
                    and len(batches[-1][2]["cards"]) + len(args["cards"]) <= 1000):
                batches[-1][0].append(card)
                batches[-1][2]["cards"].extend(args["cards"])
            else:
                payload = {**args, "cards": list(args["cards"])} if batchable else args
                batches.append(([card], name, payload, settings if batchable else None))
        sent = 0
        for index, (cards, name, args, _) in enumerate(batches, 1):
            if self.stop_requested.is_set():
                self.events.put(("status", f"Đã dừng. {len(jobs) - sent} card chưa gửi."))
                return
            for card in cards:
                self.events.put(("card", (card, "Đang gửi", None)))
            try:
                response = client.request("tools/call", {"name": name, "arguments": args})
            except Exception as exc:
                for card in cards:
                    self.events.put(("card", (card, "Chưa xác định kết quả", None)))
                raise RuntimeError(f"Lượt gửi {index}: {exc}") from exc
            failed = response.get("isError")
            files = output_files(response)
            state = "Muse báo lỗi" if failed else (f"Có {len(files)} tệp đầu ra" if files else "Muse đã phản hồi")
            for card in cards:
                self.events.put(("card", (card, state, response)))
            sent += len(cards)
            self.events.put(("log", f"Lượt {index}: {name} · {len(cards)} card · {'Lỗi' if failed else 'Đã phản hồi'}"))
            if failed:
                self.events.put(("status", "Đã dừng hàng đợi tại card báo lỗi"))
                return
        self.events.put(("status", f"Đã nhận phản hồi cho {len(jobs)} card"))

    def show_result(self, card):
        if card["result"] is None:
            messagebox.showinfo("Đầu ra", card["state"])
            return
        dialog = tk.Toplevel(self.root)
        dialog.title("Phản hồi Muse")
        dialog.geometry("720x460")
        content = json.dumps(card["result"], ensure_ascii=False, indent=2)
        actions = ttk.Frame(dialog)
        actions.pack(fill="x", padx=8, pady=5)
        self.button(actions, "Lưu phản hồi JSON", lambda: self.save_response(card["result"]))
        files = output_files(card["result"])
        if files:
            self.button(actions, f"Lưu {len(files)} tệp media", lambda: self.save_media(files), accent=True)
            if os.name == "nt":
                self.button(actions, "Phát video" if files[0].suffix.lower() in VIDEO_SUFFIXES else "Mở tệp",
                            lambda: self.open_media(files[0]))
        area = ttk.Frame(dialog)
        area.pack(fill="both", expand=True)
        text = self.text_box(area)
        text.insert("1.0", content)
        text.configure(state="disabled")

    def open_media(self, path):
        try:
            os.startfile(path)
        except OSError as exc:
            messagebox.showerror("Mở tệp", str(exc))

    def save_media(self, files):
        folder = filedialog.askdirectory(title="Chọn thư mục lưu media")
        if not folder:
            return
        count = 0
        for source in files:
            target = Path(folder) / source.name
            try:
                if source.resolve() == target.resolve():
                    continue
                with target.open("xb") as output:
                    try:
                        with source.open("rb") as content:
                            shutil.copyfileobj(content, output)
                    except OSError:
                        output.close()
                        target.unlink(missing_ok=True)
                        raise
                count += 1
            except FileExistsError:
                self.log(f"Đã có tệp: {target.name}")
            except OSError as exc:
                messagebox.showerror("Lưu media", str(exc))
                return
        self.status.set(f"Đã sao chép {count} tệp media")

    def save_response(self, response):
        filename = filedialog.asksaveasfilename(defaultextension=".json")
        if filename:
            try:
                write_project(filename, response)
            except OSError as exc:
                messagebox.showerror("Lưu phản hồi", str(exc))

    def export_voice(self):
        if self.running:
            return
        text = "\n\n".join(editor.get("1.0", "end-1c").strip()
                           for _, editor, *_ in self.card_widgets).strip()
        if not text:
            messagebox.showinfo("Voice Studio", "Nhập lời đọc vào ít nhất một card.")
            return
        try:
            rate = self.speech_rate.get()
            if not -10 <= rate <= 10:
                raise ValueError("Tốc độ phải từ -10 đến 10.")
        except (ValueError, tk.TclError) as exc:
            messagebox.showerror("Tốc độ đọc", str(exc))
            return
        filename = filedialog.asksaveasfilename(defaultextension=".wav", filetypes=[("Âm thanh WAV", "*.wav")])
        if filename:
            self.set_busy(True)
            self.status.set("Đang đọc bằng giọng mặc định của Windows…")
            threading.Thread(target=self.synthesize_voice, args=(text, rate, Path(filename)), daemon=True).start()

    def synthesize_voice(self, text, rate, target):
        script = """
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$reader = [System.Speech.Synthesis.SpeechSynthesizer]::new()
try {
    $reader.Rate = [int]$env:QMG_TTS_RATE
    $reader.SetOutputToWaveFile($env:QMG_TTS_WAVE)
    $reader.Speak([IO.File]::ReadAllText($env:QMG_TTS_TEXT, [Text.Encoding]::UTF8))
} finally {
    $reader.Dispose()
}
"""
        try:
            with tempfile.TemporaryDirectory(dir=target.parent) as folder:
                source, output = Path(folder) / "speech.txt", Path(folder) / "speech.wav"
                source.write_text(text, encoding="utf-8")
                command = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
                result = subprocess.run(
                    ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", command],
                    env={**os.environ, "QMG_TTS_RATE": str(rate), "QMG_TTS_TEXT": str(source),
                         "QMG_TTS_WAVE": str(output)}, capture_output=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=240,
                )
                if result.returncode or not output.is_file():
                    raise RuntimeError("Windows không tạo được WAV. Kiểm tra giọng nói đã cài trên máy.")
                os.replace(output, target)
            self.events.put(("status", f"Đã lưu {target.name}"))
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            self.events.put(("log", str(exc)))
            self.events.put(("status", "Không xuất được giọng Windows"))
        finally:
            self.events.put(("idle", None))

    def read_accounts(self):
        try:
            spec = self.spec()
            names = ("list_accounts", "get_accounts", "list_muse_accounts")
            tools = [name for name in names if name in self.tools and
                     not self.tools[name].get("inputSchema", {}).get("required")]
            if self.connected_config != spec or not tools:
                raise ValueError("Máy chủ chưa công bố công cụ danh sách tài khoản tương thích.")
        except ValueError as exc:
            messagebox.showinfo("Tài khoản", str(exc))
            return
        self.start_card_job(spec, self.fetch_accounts, tools[0])

    def build_accounts(self):
        style = ttk.Style(self.root)
        style.configure("Accounts.Treeview", background="#172641", fieldbackground="#172641",
                        foreground="#e8f0ff", rowheight=39, borderwidth=0, font=("Segoe UI", 10))
        style.configure("Accounts.Treeview.Heading", background="#223653", foreground="#e8f0ff",
                        padding=(8, 8), font=("Segoe UI", 9, "bold"))
        style.map("Accounts.Treeview", background=[("selected", "#2855a1")])
        summary = ttk.Frame(self.body, style="Card.TFrame", padding=12)
        summary.pack(fill="x", pady=(0, 10))
        ttk.Label(summary, text="Hồ sơ Edge dành cho Muse", style="PanelTitle.TLabel").pack(anchor="w")
        self.account_summary = ttk.Label(summary, style="Card.TLabel")
        self.account_summary.pack(anchor="w", pady=(5, 0))

        toolbar = ttk.Frame(self.body)
        toolbar.pack(fill="x", pady=(0, 6))
        self.button(toolbar, "Thêm hồ sơ", self.add_muse_profile, accent=True)
        self.button(toolbar, "Mở Edge", self.open_muse_profile)
        self.submit = self.button(toolbar, "Kiểm tra phiên", self.check_muse_profile)
        self.button(toolbar, "Gán nhóm", self.group_muse_profile)
        self.button(toolbar, "Mở thư mục", self.open_muse_profile_folder)

        filters = ttk.Frame(self.body)
        filters.pack(fill="x", pady=(0, 8))
        ttk.Label(filters, text="Nhóm").pack(side="left")
        self.account_group_box = ttk.Combobox(filters, textvariable=self.account_group,
                                               width=18, state="readonly")
        self.account_group_box.pack(side="left", padx=(6, 13))
        self.account_group_box.bind("<<ComboboxSelected>>", lambda _: self.refresh_muse_profiles())
        ttk.Label(filters, text="Tìm nickname").pack(side="left")
        entry = ttk.Entry(filters, textvariable=self.account_search)
        entry.pack(side="left", fill="x", expand=True, padx=(6, 0))
        entry.bind("<KeyRelease>", lambda _: self.refresh_muse_profiles())

        grid = ttk.Frame(self.body)
        grid.pack(fill="both", expand=True)
        self.profile_list = ttk.Treeview(grid, columns=("nickname", "group", "state", "checked"),
                                         show="headings", selectmode="browse", style="Accounts.Treeview")
        for key, label, width in (("nickname", "Nickname", 245), ("group", "Nhóm", 130),
                                  ("state", "Trạng thái phiên", 190), ("checked", "Kiểm tra gần nhất", 145)):
            self.profile_list.heading(key, text=label)
            self.profile_list.column(key, width=width, minwidth=85, stretch=key in ("nickname", "state"))
        scrollbar = ttk.Scrollbar(grid, command=self.profile_list.yview)
        scrollbar.pack(side="right", fill="y")
        self.profile_list.configure(yscrollcommand=scrollbar.set)
        self.profile_list.pack(side="left", fill="both", expand=True)
        self.profile_list.bind("<Double-1>", lambda _: self.open_muse_profile())
        self.refresh_muse_profiles()

    def refresh_muse_profiles(self):
        selection = self.profile_list.selection()
        self.profile_list.delete(*self.profile_list.get_children())
        try:
            self.visible_profiles = {profile["id"]: profile for profile in self.muse_profiles.list()}
        except (OSError, ValueError) as exc:
            self.visible_profiles = {}
            self.status.set(f"Không đọc được hồ sơ Muse: {exc}")
        groups = {"Chưa phân nhóm", *(p.get("group") or "Chưa phân nhóm" for p in self.visible_profiles.values())}
        values = ["Tất cả", *sorted(groups)]
        self.account_group_box.configure(values=values)
        selected_group = self.account_group.get()
        if selected_group not in values:
            selected_group = "Tất cả"
            self.account_group.set(selected_group)
        verified = sum(self.account_checks.get(key, ("", ""))[0] == "Đã đăng nhập"
                       for key in self.visible_profiles)
        self.account_summary.configure(text=f"{len(self.visible_profiles)} hồ sơ   /   {verified} phiên đã xác minh")
        search = self.account_search.get().strip().casefold()
        for profile_id, profile in self.visible_profiles.items():
            group = profile.get("group") or "Chưa phân nhóm"
            if selected_group not in ("Tất cả", group) or search not in profile["name"].casefold():
                continue
            status, checked = self.account_checks.get(profile_id, ("Chưa kiểm tra", "—"))
            self.profile_list.insert("", "end", iid=profile_id, values=(profile["name"], group, status, checked))
        if selection and self.profile_list.exists(selection[0]):
            self.profile_list.selection_set(selection[0])

    def selected_muse_profile(self):
        selected = self.profile_list.selection()
        if selected:
            return self.visible_profiles[selected[0]]
        messagebox.showinfo("Hồ sơ Muse", "Chọn một dòng trong bảng trước.")

    def group_muse_profile(self):
        profile = self.selected_muse_profile()
        if not profile:
            return
        group = simpledialog.askstring("Gán nhóm", "Tên nhóm (để trống để bỏ nhóm):",
                                       initialvalue=profile.get("group", ""), parent=self.root)
        if group is None:
            return
        group = group.strip()
        if len(group) > 40 or group in ("Tất cả", "Chưa phân nhóm") or (group and not group.isprintable()):
            messagebox.showerror("Gán nhóm", "Tên nhóm không hợp lệ hoặc dài quá 40 ký tự.")
            return
        try:
            self.muse_profiles.set_group(profile["id"], group)
            self.account_group.set("Tất cả")
            self.refresh_muse_profiles()
        except (OSError, ValueError) as exc:
            messagebox.showerror("Gán nhóm", str(exc))

    def open_muse_profile_folder(self):
        profile = self.selected_muse_profile()
        if not profile:
            return
        path = self.muse_profiles.directory / "profiles" / profile["id"]
        if path.is_dir():
            self.open_media(path)
        else:
            messagebox.showinfo("Hồ sơ Muse", "Mở Edge một lần để tạo thư mục cho hồ sơ này.")

    def check_muse_profile(self):
        if self.running:
            return
        profile = self.selected_muse_profile()
        if not profile:
            return
        path = self.muse_profiles.directory / "profiles" / profile["id"]
        if not path.is_dir():
            self.status.set("Hồ sơ chưa có phiên Edge. Bấm Mở Edge để đăng nhập.")
            return
        try:
            playwright = load_muse_playwright()
        except ImportError:
            messagebox.showinfo("Kiểm tra phiên", "Playwright chưa được cài. Dùng Văn bản → Video để khởi tạo thư viện.")
            return
        self.set_busy(True)
        self.status.set("Đang kiểm tra phiên trên Muse.ai…")
        threading.Thread(target=self.check_muse_session, args=(playwright, path, profile["id"]), daemon=True).start()

    def check_muse_session(self, playwright, path, profile_id):
        try:
            with playwright() as driver:
                browser = driver.chromium.launch_persistent_context(str(path), channel="msedge",
                                                                     headless=False, timeout=15000)
                try:
                    page = browser.new_page()
                    page.goto(MUSE_URL, wait_until="domcontentloaded", timeout=22000)
                    composer = page.get_by_role("textbox", name=re.compile(r"^(Message|Nhắn tin)$", re.I)).last
                    sign_in = page.get_by_role("button", name=re.compile(r"^(Log in|Sign in|Đăng nhập)$", re.I)).first
                    composer.or_(sign_in).first.wait_for(state="visible", timeout=12000)
                    if urlsplit(page.url).hostname not in ("muse.ai", "www.muse.ai"):
                        state = "Chưa xác minh được"
                    elif composer.is_visible():
                        state = "Đã đăng nhập"
                    elif sign_in.is_visible():
                        state = "Cần đăng nhập"
                    else:
                        state = "Chưa xác minh được"
                finally:
                    browser.close()
        except Exception:
            state = "Không kiểm tra được"
            self.events.put(("log", "Kiểm tra Muse thất bại. Nếu Edge đang mở hồ sơ này, đóng đúng cửa sổ đó rồi thử lại."))
        self.events.put(("muse_session_check", (profile_id, state)))
        self.events.put(("status", f"Trạng thái Muse: {state}"))
        self.events.put(("idle", None))

    def add_muse_profile(self):
        name = simpledialog.askstring("Tạo hồ sơ Muse", "Nhập nickname để nhận diện hồ sơ:", parent=self.root)
        if name is None:
            return
        try:
            profile = self.muse_profiles.add(name)
            self.account_group.set("Tất cả")
            self.account_search.set("")
            self.refresh_muse_profiles()
            self.profile_list.selection_set(profile["id"])
            self.status.set(f"Đã tạo hồ sơ {profile['name']}. Mở đăng nhập Muse để tiếp tục.")
        except (OSError, ValueError) as exc:
            messagebox.showerror("Tạo hồ sơ Muse", str(exc))

    def open_muse_profile(self):
        selection = self.profile_list.selection()
        if not selection:
            messagebox.showinfo("Đăng nhập Muse", "Tạo hoặc chọn một hồ sơ trước.")
            return
        profile = self.visible_profiles[selection[0]]
        try:
            self.muse_profiles.launch(profile)
            self.status.set(f"Đã mở trang Muse cho {profile['name']}. Hoàn tất đăng nhập trong Edge.")
        except (OSError, ValueError) as exc:
            messagebox.showerror("Mở Muse", str(exc))

    def fetch_accounts(self, client, _spec, name):
        result = client.request("tools/call", {"name": name, "arguments": {}})
        self.events.put(("account_result", result))

    def build_upscale(self):
        row = ttk.Frame(self.body)
        row.pack(fill="x")
        self.button(row, "Chọn thư mục video", self.pick_video_folder)
        self.button(row, "Chọn FFmpeg", lambda: self.pick_path(self.ffmpeg, "*.exe"))
        ttk.Combobox(row, textvariable=self.resolution, values=("1080p", "2K", "4K"), state="readonly",
                     width=8).pack(side="left", padx=5)
        self.submit = self.button(row, "Bắt đầu upscale", self.start_upscale, accent=True)
        self.video_list = tk.Listbox(self.body, height=12)
        self.video_list.pack(fill="both", expand=True, pady=10)
        for source in self.video_sources:
            self.video_list.insert("end", source.name)

    def pick_video_folder(self):
        folder = filedialog.askdirectory()
        if folder and not self.running:
            try:
                self.video_sources = sorted(p for p in Path(folder).iterdir()
                                            if p.is_file() and p.suffix.lower() in VIDEO_SUFFIXES)
                self.show_page("upscale")
            except OSError as exc:
                messagebox.showerror("Thư mục video", str(exc))

    def start_upscale(self):
        if self.running:
            return
        ffmpeg = Path(self.ffmpeg.get())
        if not ffmpeg.is_file() or not self.video_sources:
            messagebox.showinfo("Upscale", "Chọn FFmpeg và thư mục có video trước.")
            return
        output = filedialog.askdirectory(title="Thư mục lưu video")
        if output:
            dimension = {"1080p": 1080, "2K": 1440, "4K": 2160}[self.resolution.get()]
            self.set_busy(True)
            threading.Thread(target=self.upscale, args=(ffmpeg, list(self.video_sources),
                                                        Path(output), dimension), daemon=True).start()

    def upscale(self, ffmpeg, sources, output, size):
        try:
            for source in sources:
                self.events.put(("status", f"Đang upscale {source.name}"))
                destination = output / f"{source.stem}_{source.suffix[1:]}_{size}.mp4"
                if destination.exists():
                    self.events.put(("log", f"Bỏ qua tệp đã có: {destination.name}"))
                    continue
                with tempfile.TemporaryDirectory(dir=output) as stage:
                    encoded = Path(stage) / "video.mp4"
                    result = subprocess.run([
                        str(ffmpeg), "-hide_banner", "-loglevel", "error", "-nostdin",
                        "-i", str(source), "-vf",
                        f"scale=w='if(gte(iw,ih),-2,{size})':h='if(gte(iw,ih),{size},-2)':flags=lanczos",
                        "-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-movflags", "+faststart", str(encoded),
                    ], capture_output=True, text=True, errors="replace",
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    if result.returncode:
                        raise RuntimeError(result.stderr.strip() or f"FFmpeg lỗi với {source.name}")
                    encoded.rename(destination)
                self.events.put(("log", f"Đã lưu {destination.name}"))
            self.events.put(("status", "Đã xử lý thư mục video"))
        except (OSError, RuntimeError) as exc:
            self.events.put(("log", str(exc)))
            self.events.put(("status", "Upscale dừng do lỗi"))
        finally:
            self.events.put(("idle", None))

    def clear_log(self):
        self.results.configure(state="normal")
        self.results.delete("1.0", "end")
        self.results.configure(state="disabled")

    def export_log(self):
        path = filedialog.asksaveasfilename(defaultextension=".txt")
        if path:
            try:
                Path(path).write_text(self.results.get("1.0", "end-1c"), encoding="utf-8")
            except OSError as exc:
                messagebox.showerror("Xuất log", str(exc))

    def toggle_logs(self):
        if self.log_panel.winfo_manager():
            self.log_panel.pack_forget()
        else:
            self.log_panel.pack(side="bottom", fill="x", before=self.body)

    def set_busy(self, busy):
        self.running = busy
        for button in (self.submit, self.discover_button, self.update_button):
            if button is not None:
                disabled = busy or (button is self.update_button and self.update_installed)
                button.state(["disabled" if disabled else "!disabled"])
        if self.stop_button is not None:
            self.stop_button.state(["!disabled" if busy else "disabled"])

    def poll(self):
        while not self.events.empty():
            event, value = self.events.get_nowait()
            if event == "card":
                card, state, response = value
                card.update(state=state, result=response)
                for item, _, _, output, _ in self.card_widgets:
                    if item is card:
                        output.configure(text="ĐẦU RA\n" + state)
            elif event == "muse_session_check":
                profile_id, state = value
                self.account_checks[profile_id] = (state, time.strftime("%H:%M:%S"))
                if self.page == "accounts":
                    self.refresh_muse_profiles()
            elif event == "merged_file":
                if value.parent not in self.media_dirs:
                    self.media_dirs.append(value.parent)
                self.log(f"Đã xuất {value}")
                if self.page == "media":
                    self.show_page("media")
            elif event == "account_result":
                self.show_result({"result": value})
            elif event == "tools":
                spec, entries = value
                self.connected_config = spec
                self.set_tools(entries)
            elif event == "status":
                self.status.set(value)
            elif event == "log":
                self.log(value)
            elif event == "idle":
                self.set_busy(False)
            elif event == "playwright_ready":
                self.set_busy(False)
                self.status.set("Playwright đã sẵn sàng")
                self.submit_muse_web(value)
            elif event == "playwright_error":
                self.set_busy(False)
                self.status.set("Cài Playwright chưa hoàn tất")
                self.log(value)
                messagebox.showerror("Cài Playwright", value)
            elif event == "release":
                self.handle_release(value)
            elif event == "installed":
                self.update_installed = True
                if self.restart_after_update(value):
                    return
            elif event == "update_error":
                self.set_busy(False)
                self.status.set("Cập nhật chưa hoàn tất")
                messagebox.showerror("Update", value)
        self.root.after(80, self.poll)


if __name__ == "__main__":
    window = tk.Tk()
    studio = CardStudio(window)
    if len(sys.argv) == 3 and sys.argv[1] == "--resume-update":
        draft = Path(sys.argv[2]).resolve()
        if draft.parent == Path(tempfile.gettempdir()).resolve() and draft.name.startswith("qmg-muse-restart-") and draft.suffix == ".json":
            try:
                studio.restore_after_update(draft)
            except (OSError, ValueError, KeyError, TypeError, AttributeError, tk.TclError) as exc:
                messagebox.showerror("Khôi phục sau cập nhật", str(exc))
    window.mainloop()
