import json
import hashlib
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import urllib.request
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk


VERSION = "0.2.0"
REPOSITORY = "taikhoanzaizai-ux/museai"
CONTENTS_URL = f"https://api.github.com/repos/{REPOSITORY}/contents/"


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
        path = Path(config_path)
        config = json.loads(path.read_text(encoding="utf-8-sig"))
        servers = config.get("mcpServers", {})
        server = servers.get("nhd-museai")
        if server is None and len(servers) == 1:
            server = next(iter(servers.values()))
        if not server or not server.get("command"):
            raise ValueError("Cấu hình cần một máy chủ MCP stdio có command.")
        self.inbox = queue.Queue()
        self.sequence = 0
        self.process = subprocess.Popen(
            [server["command"], *server.get("args", [])],
            cwd=server.get("cwd") or path.parent,
            env={**os.environ, **server.get("env", {})},
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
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
                raise ConnectionError("Máy chủ MCP đã đóng kết nối.")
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


class Studio:
    def __init__(self, root):
        self.root = root
        self.events = queue.Queue()
        self.tools = {}
        self.connected_config = None
        self.running = False
        self.stop_requested = threading.Event()
        root.title(f"QMG Muse Studio {VERSION}")
        root.protocol("WM_DELETE_WINDOW", self.close_window)
        root.geometry("1000x760")
        root.minsize(760, 600)
        panel = ttk.Frame(root, padding=20)
        panel.pack(fill="both", expand=True)
        panel.columnconfigure(1, weight=1)
        panel.rowconfigure(5, weight=2)
        panel.rowconfigure(8, weight=3)

        ttk.Label(panel, text="QMG Muse Studio", font=("Segoe UI", 22, "bold")).grid(
            row=0, columnspan=3, sticky="w", pady=(0, 12))
        self.config = tk.StringVar()
        self.tool = tk.StringVar()
        self.prompt_field = tk.StringVar()
        self.extra = tk.StringVar(value="{}")
        ttk.Label(panel, text="Cấu hình MCP").grid(row=1, column=0, sticky="w")
        ttk.Entry(panel, textvariable=self.config).grid(row=1, column=1, sticky="ew", padx=8)
        ttk.Button(panel, text="Chọn JSON", command=self.pick_config).grid(row=1, column=2, sticky="ew")
        ttk.Label(panel, text="Công cụ Muse").grid(row=2, column=0, sticky="w")
        self.tool_box = ttk.Combobox(panel, textvariable=self.tool, state="readonly")
        self.tool_box.grid(row=2, column=1, sticky="ew", padx=8)
        self.tool_box.bind("<<ComboboxSelected>>", self.select_tool)
        self.discover_button = ttk.Button(panel, text="Đọc công cụ MCP", command=self.discover)
        self.discover_button.grid(row=2, column=2, sticky="ew")
        ttk.Label(panel, text="Trường prompt").grid(row=3, column=0, sticky="w")
        self.field_box = ttk.Combobox(panel, textvariable=self.prompt_field, state="readonly")
        self.field_box.grid(row=3, column=1, sticky="ew", padx=8)
        ttk.Label(panel, text="Tham số JSON").grid(row=4, column=0, sticky="w")
        ttk.Entry(panel, textvariable=self.extra).grid(row=4, column=1, sticky="ew", padx=8)

        prompt_panel = ttk.LabelFrame(panel, text="Prompt từng cảnh · dùng --- trên một dòng để tách cảnh")
        prompt_panel.grid(row=5, columnspan=3, sticky="nsew", pady=10)
        self.prompts = self.text_box(prompt_panel)
        actions = ttk.Frame(panel)
        actions.grid(row=6, columnspan=3, sticky="ew")
        ttk.Button(actions, text="Mở dự án / TXT", command=self.load_project).pack(side="left")
        ttk.Button(actions, text="Lưu dự án", command=self.save_project).pack(side="left", padx=6)
        self.update_button = ttk.Button(actions, text="Update", command=self.check_update)
        self.update_button.pack(side="left")
        self.stop_button = ttk.Button(actions, text="Dừng sau cảnh này", command=self.stop_requested.set)
        self.stop_button.pack(side="right", padx=(6, 0))
        self.stop_button.state(["disabled"])
        self.submit = ttk.Button(actions, text="Gửi hàng đợi sang Muse", command=self.submit_batch)
        self.submit.pack(side="right")
        self.status = tk.StringVar(value="Chưa đọc công cụ MCP")
        ttk.Label(panel, textvariable=self.status).grid(row=7, columnspan=3, sticky="w", pady=8)
        results_panel = ttk.LabelFrame(panel, text="Kết quả và phản hồi MCP")
        results_panel.grid(row=8, columnspan=3, sticky="nsew")
        self.results = self.text_box(results_panel, readonly=True)
        self.root.after(80, self.poll)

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

    def pick_config(self):
        path = filedialog.askopenfilename(filetypes=[("Cấu hình JSON", "*.json")])
        if path:
            self.config.set(path)
            self.set_tools([])

    def discover(self):
        if not self.config.get().strip():
            messagebox.showerror("Cấu hình MCP", "Chọn tệp JSON chứa cấu hình máy chủ Muse.")
            return
        if messagebox.askyesno("Kết nối MCP", "Khởi động chương trình được chỉ định trong tệp cấu hình này?"):
            self.set_tools([])
            self.start(self.read_tools)

    def start(self, action, *args):
        if self.running:
            return
        self.set_busy(True)
        self.status.set("Đang kết nối MCP…")
        path = self.config.get().strip()
        threading.Thread(target=self.worker, args=(path, action, args), daemon=True).start()

    def set_busy(self, busy):
        self.running = busy
        for button in (self.submit, self.discover_button, self.update_button):
            button.state(["disabled" if busy else "!disabled"])
        if not busy:
            self.stop_button.state(["disabled"])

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
            f"Cài phiên bản {version}? Lưu các prompt đang soạn trước khi khởi động lại.",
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

    def set_tools(self, entries):
        self.connected_config = None
        self.tools = {entry["name"]: entry for entry in entries}
        self.tool_box.configure(values=list(self.tools))
        self.tool.set("")
        self.field_box.configure(values=[])
        self.prompt_field.set("")

    def select_tool(self, _event):
        tool = self.tools[self.tool.get()]
        fields = tool.get("inputSchema", {}).get("properties", {})
        candidates = [name for name, schema in fields.items()
                      if isinstance(schema, dict) and schema.get("type") in (None, "string")]
        self.field_box.configure(values=candidates)
        self.prompt_field.set("prompt" if "prompt" in candidates else "")
        self.log(json.dumps(tool, ensure_ascii=False, indent=2))

    def submit_batch(self):
        name, field = self.tool.get(), self.prompt_field.get()
        prompts = split_prompts(self.prompts.get("1.0", "end"))
        try:
            if self.config.get().strip() != self.connected_config:
                raise ValueError("Đọc công cụ MCP từ cấu hình hiện tại trước khi gửi.")
            if name not in self.tools or not field or not prompts:
                raise ValueError("Chọn công cụ, trường prompt và nhập ít nhất một cảnh.")
            arguments = json.loads(self.extra.get())
            if not isinstance(arguments, dict) or field in arguments:
                raise ValueError("Tham số JSON phải là một object và không chứa trường prompt đã chọn.")
            required = self.tools[name].get("inputSchema", {}).get("required", [])
            missing = [key for key in required if key != field and key not in arguments]
            if missing:
                raise ValueError("Thiếu tham số bắt buộc: " + ", ".join(missing))
        except ValueError as exc:
            messagebox.showerror("Chưa thể gửi", str(exc))
            return
        if messagebox.askyesno("Gửi tới Muse", f"Gửi {len(prompts)} cảnh tới công cụ {name}?"):
            self.stop_requested.clear()
            self.start(self.run_batch, name, field, arguments, prompts)
            self.stop_button.state(["!disabled"])

    def run_batch(self, client, _path, name, field, arguments, prompts):
        for index, prompt in enumerate(prompts, 1):
            if self.stop_requested.is_set():
                self.events.put(("status", f"Đã dừng. Cảnh {index} trở đi chưa được gửi."))
                return
            label = f"Cảnh {index}/{len(prompts)}"
            self.events.put(("status", f"Đang gửi {label.lower()}"))
            try:
                response = client.request("tools/call", {
                    "name": name, "arguments": {**arguments, field: prompt},
                })
            except Exception as exc:
                raise RuntimeError(f"{label}: {exc}") from exc
            self.events.put(("log", f"{label}\n" + json.dumps(response, ensure_ascii=False, indent=2)))
            if response.get("isError"):
                self.events.put(("status", f"{label} báo lỗi. Các cảnh sau chưa được gửi."))
                return
        self.events.put(("status", f"MCP đã phản hồi cho {len(prompts)} cảnh"))

    def poll(self):
        while not self.events.empty():
            event, value = self.events.get_nowait()
            if event == "log":
                self.log(value)
            elif event == "status":
                self.status.set(value)
            elif event == "tools":
                path, entries = value
                self.set_tools(entries)
                self.connected_config = path
            elif event == "idle":
                self.set_busy(False)
            elif event == "release":
                self.handle_release(value)
            elif event == "installed":
                self.set_busy(False)
                self.status.set(f"Đã cài {value}. Đóng và mở lại để dùng bản mới.")
                self.update_button.state(["disabled"])
                messagebox.showinfo("Đã cập nhật", f"Đã cài {value}. Lưu dự án rồi mở lại ứng dụng.")
            elif event == "update_error":
                self.set_busy(False)
                self.status.set("Cập nhật chưa hoàn tất")
                messagebox.showerror("Cập nhật GitHub", value)
        self.root.after(80, self.poll)

    def log(self, text):
        self.results.configure(state="normal")
        self.results.insert("end", text + "\n\n")
        self.results.see("end")
        self.results.configure(state="disabled")

    def load_project(self):
        filename = filedialog.askopenfilename(filetypes=[("Dự án hoặc danh sách prompt", "*.json *.txt")])
        if not filename:
            return
        try:
            path = Path(filename)
            content = path.read_text(encoding="utf-8-sig")
            if path.suffix.lower() == ".json":
                project = json.loads(content)
                if not isinstance(project, dict) or project.get("format") != "qmg-muse-studio-1":
                    raise ValueError("Định dạng dự án này chưa được hỗ trợ.")
                content = project["prompts"]
                if not isinstance(content, str):
                    raise ValueError("Dữ liệu prompt trong dự án không hợp lệ.")
            self.prompts.delete("1.0", "end")
            self.prompts.insert("1.0", content)
        except (OSError, ValueError, KeyError) as exc:
            messagebox.showerror("Không mở được dự án", str(exc))

    def save_project(self):
        filename = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("Dự án JSON", "*.json")])
        if not filename:
            return
        try:
            Path(filename).write_text(json.dumps({
                "format": "qmg-muse-studio-1",
                "prompts": self.prompts.get("1.0", "end-1c"),
            }, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as exc:
            messagebox.showerror("Không lưu được dự án", str(exc))


if __name__ == "__main__":
    window = tk.Tk()
    Studio(window)
    window.mainloop()
