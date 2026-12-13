import json
from contextlib import contextmanager
import os
import platform
import re
import shutil
import subprocess
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
UPLOADS_DIR = DATA_DIR / "uploads"
CHAR_DIR = DATA_DIR / "characters"
DEFAULT_OUTPUT_DIR = BASE_DIR / "output"
DB_PATH = DATA_DIR / "db.json"

for _d in (DATA_DIR, UPLOADS_DIR, CHAR_DIR):
    _d.mkdir(parents=True, exist_ok=True)

_db_lock = threading.RLock()


def detect_ffmpeg() -> str:
    """Locate ffmpeg executable via PATH, imageio-ffmpeg, or local bin."""
    env_ff = os.environ.get("FFMPEG_PATH", "").strip()
    if env_ff and Path(env_ff).is_file():
        return env_ff
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).is_file():
            return exe
    except Exception:
        pass
    local_bin = BASE_DIR / "bin" / "ffmpeg.exe"
    if local_bin.is_file():
        return str(local_bin)
    return ""


def detect_nvenc(ffmpeg_exe: str) -> bool:
    if not ffmpeg_exe:
        return False
    try:
        res = subprocess.run(
            [ffmpeg_exe, "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        return "h264_nvenc" in (res.stdout or "")
    except Exception:
        return False


def detect_hardware() -> Dict[str, Any]:
    cpu_count = os.cpu_count() or 4
    ram_gb = 8.0
    try:
        if platform.system() == "Windows":
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                ram_gb = round(stat.ullTotalPhys / (1024 ** 3), 1)
    except Exception:
        pass

    ffmpeg_exe = detect_ffmpeg()
    nvenc = detect_nvenc(ffmpeg_exe)
    recommended_threads = max(2, min(16, cpu_count if ram_gb >= 16 else max(2, cpu_count // 2)))
    return {
        "os": f"{platform.system()} {platform.release()}",
        "cpu_cores": cpu_count,
        "ram_gb": ram_gb,
        "ffmpeg_ready": bool(ffmpeg_exe),
        "ffmpeg_path": ffmpeg_exe,
        "nvenc_ready": nvenc,
        "recommended_threads": recommended_threads,
    }


DEFAULT_SETTINGS: Dict[str, Any] = {
    "theme": "ocean-slate",  # ocean-slate, nebula-purple, pearl-light, emerald-dark, amber-dark, titan-gray
    "accent": "apple-blue",  # apple-blue, sunset, violet, emerald, ocean, rose, slate
    "compact_mode": False,
    "dock_right": False,
    "sidebar_collapsed": False,
    "language": "vi",
    "sound_notify": True,
    "auto_open_folder": False,
    "auto_translate_vi": False,
    "proxy": "",
    "proxy_protocol": "auto",  # auto, http, socks5
    "proxy_rotate_cooldown": 60,
    "max_accounts_per_proxy": 2,
    "proxy_last_ip": "",
    "proxy_last_country": "",
    "proxy_last_isp": "",
    "proxy_last_checked": "",
    "auto_switch_on_quota": True,
    "rotation_cooldown_sec": 4,
    "one_time_account": False,
    "pet_type": "cat",  # cat, fox, shiba, owl, panda, bunny, dragon, robot
    "pet_icon": "🐱",
    "pet_name": "Miu Studio",
    "pet_enabled": True,
    "output_dir": str(DEFAULT_OUTPUT_DIR),
    "filename_template": "{ngay}_{gio}_{loai}_{stt}_{prompt}",
    "max_threads": 4,
    "random_delay_min": 0,
    "random_delay_max": 2,
    "use_nvenc": False,
    "image_provider": "auto",  # auto, pollinations, gemini, openai, motion-card
    "llm_provider": "auto",  # auto, gemini, openai, anthropic, ollama, offline
    "ollama_url": "http://127.0.0.1:11434",
    "ollama_model": "qwen2.5:7b",
    "gemini_api_key": "",
    "openai_api_key": "",
    "anthropic_api_key": "",
    "muse_api_base_url": "https://openrouter.ai/api/v1",
    "muse_api_key": "",
    "elevenlabs_api_key": "",
    "pexels_api_key": "",
    "pixabay_api_key": "",
    "default_voice": "vi-VN-HoaiMyNeural",
    "default_bgm_volume": 0.18,
}


def _default_db() -> Dict[str, Any]:
    now_iso = datetime.now().isoformat()
    return {
        "settings": dict(DEFAULT_SETTINGS),
        "account_groups": ["Kho Chính US", "Kho Dự Phòng"],
        "primary_account_id": "acc_local_free",
        "proxy_pool": [],
        "accounts": [
            {
                "id": "acc_local_free",
                "name": "studio_free_01",
                "group": "Kho Chính US",
                "provider": "Pollinations / Edge-TTS",
                "uid": "local_free@muse.studio",
                "api_key": "",
                "proxy": "Trực tiếp",
                "status": "LIVE",
                "enabled": True,
                "single_use": False,
                "used_count": 0,
                "daily_limit": 999,
                "health": 100,
                "note": "Tài khoản miễn phí tích hợp sẵn (0 API Key)",
                "created_at": now_iso,
            },
        ],
        "pet_state": {
            "name": "Miu Studio",
            "xp": 60,
            "level": 2,
            "memories": [
                {
                    "id": "mem_1",
                    "text": "Ưu tiên ánh sáng điện ảnh 8K, bố cục rõ nét, chuyển động máy quay mượt.",
                    "created_at": now_iso,
                }
            ],
            "active_session_id": "pet_sess_1",
            "sessions": [
                {
                    "id": "pet_sess_1",
                    "title": "Trò chuyện sáng tạo #1",
                    "created_at": now_iso,
                    "messages": [
                        {
                            "role": "bot",
                            "text": "Xin chào! Mình là Miu Studio — Trợ lý Thú cưng AI. Bạn có thể kéo ảnh mẫu vào đây, bấm Gợi ý 5 Prompt Điện Ảnh, hoặc Chẩn đoán Tài Khoản & Proxy nhé!",
                            "suggested_prompt": "",
                        }
                    ],
                }
            ],
        },
        "characters": [
            {
                "id": "char_linh",
                "name": "linh_aodai",
                "tag": "@linh_aodai",
                "category": "NV",
                "project": "Dự Án Phim AI",
                "description": "Cô gái Việt Nam mặc áo dài trắng thanh lịch, ánh sáng điện ảnh ấm áp, phong cách chân thực 8K",
                "images": [],
                "created_at": datetime.now().isoformat(),
            },
            {
                "id": "char_kai",
                "name": "kai_warrior",
                "tag": "@kai_warrior",
                "category": "NV",
                "project": "Dự Án Phim AI",
                "description": "Chiến binh tương lai mặc giáp công nghệ cao phát sáng neon xanh, bối cảnh thành phố cyberpunk",
                "images": [],
                "created_at": datetime.now().isoformat(),
            },
        ],
        "jobs": [],
        "projects": [],
        "media_tools": [],
        "logs": [],
        "pet_history": [],
    }


def load_db() -> Dict[str, Any]:
    with _db_lock:
        if not DB_PATH.exists():
            db = _default_db()
            save_db(db)
            return db
        try:
            with open(DB_PATH, "r", encoding="utf-8") as f:
                db = json.load(f)
        except Exception:
            db = _default_db()
        # Ensure all keys exist
        settings = dict(DEFAULT_SETTINGS)
        settings.update(db.get("settings", {}))
        db["settings"] = settings
        for k, v in _default_db().items():
            if k not in db:
                db[k] = v
        return db


def account_partition(account_id: str) -> str:
    return sanitize_slug(account_id, 24)


def write_account_metadata(db: Dict[str, Any]) -> None:
    """Keep a portable, credential-free account inventory beside the private DB."""
    with _db_lock:
        path = DB_PATH.with_name("accounts.json")
        accounts = []
        for account in db.get("accounts", []):
            item = {key: account.get(key) for key in (
                "id", "name", "group", "provider", "uid", "status", "enabled",
                "used_count", "daily_limit", "health", "single_use",
            )}
            if str(item["provider"]).casefold() == "muse web":
                item["partition"] = account_partition(account["id"])
            accounts.append(item)
        content = json.dumps({
            "activePoolId": db.get("active_account_group", "ALL"),
            "primaryAccountId": db.get("primary_account_id"),
            "pools": db.get("account_groups", []),
            "accounts": accounts,
        }, ensure_ascii=False, indent=2) + "\n"
        if path.exists() and path.read_text(encoding="utf-8") == content:
            return
        temporary = path.with_suffix(".tmp")
        temporary.write_text(content, encoding="utf-8")
        temporary.replace(path)


def save_db(db: Dict[str, Any]) -> None:
    with _db_lock:
        if DB_PATH.exists():
            try:
                shutil.copy2(DB_PATH, DB_PATH.with_suffix(".json.bak"))
            except Exception:
                pass
        tmp = DB_PATH.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(db, f, ensure_ascii=False, indent=2)
        tmp.replace(DB_PATH)
        write_account_metadata(db)


def add_log(level: str, module: str, message: str) -> Dict[str, Any]:
    entry = {
        "id": uuid.uuid4().hex[:8],
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "level": level.upper(),
        "module": module,
        "message": message,
    }
    with _db_lock:
        db = load_db()
        db["logs"].insert(0, entry)
        db["logs"] = db["logs"][:500]
        save_db(db)
    return entry


def get_output_dir(custom_dir: Optional[str] = None) -> Path:
    db = load_db()
    raw = (custom_dir or db["settings"].get("output_dir") or str(DEFAULT_OUTPUT_DIR)).strip()
    p = Path(raw)
    p.mkdir(parents=True, exist_ok=True)
    return p


def sanitize_slug(text: str, max_len: int = 36) -> str:
    text = text.strip().lower()
    text = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE)
    text = re.sub(r"[\s_-]+", "_", text)
    return (text[:max_len].strip("_")) or "media"


def render_filename(template: str, variables: Dict[str, Any], ext: str) -> str:
    now = datetime.now()
    defaults = {
        "ngay": now.strftime("%Y%m%d"),
        "gio": now.strftime("%H%M%S"),
        "stt": "001",
        "prompt": "scene",
        "model": "studio",
        "tile": "16x9",
        "loai": "media",
        "skill": "general",
        "ngonngu": "vi",
        "giay": "5s",
        "tag": "none",
        "uid": uuid.uuid4().hex[:6],
    }
    defaults.update({k: sanitize_slug(str(v), 40) if k == "prompt" else str(v).replace(":", "x") for k, v in variables.items() if v is not None})
    name = template or "{ngay}_{stt}_{loai}_{prompt}"
    for k, v in defaults.items():
        name = name.replace("{" + k + "}", str(v))
    name = re.sub(r'[<>:"/\\|?*]', "_", name)
    name = re.sub(r"_+", "_", name).strip("_")
    if not ext.startswith("."):
        ext = "." + ext
    return f"{name}{ext}"


def normalize_proxy(raw: Optional[str], protocol_hint: str = "auto") -> Optional[str]:
    """Normalize HTTP/SOCKS5 proxy strings in all common formats into a valid URL for httpx/edge-tts.
    Supported formats:
      - ip:port
      - ip:port:user:pass
      - user:pass@ip:port
      - http://ip:port:user:pass  |  socks5://ip:port:user:pass
      - http://user:pass@ip:port  |  socks5://user:pass@ip:port
    """
    from urllib.parse import quote

    s = (raw or "").strip()
    if not s or s.lower() in ("trực tiếp", "truc tiep", "direct", "none"):
        return None

    scheme = "http"
    rest = s
    if "://" in s:
        sc, rest = s.split("://", 1)
        sc = sc.lower().strip()
        scheme = sc if sc in ("http", "https", "socks5", "socks5h") else "http"
    elif protocol_hint in ("http", "socks5"):
        scheme = protocol_hint

    # Already has user:pass@host:port (verify after last '@' is host:port, not '@' inside password)
    if "@" in rest:
        before_at, after_at = rest.rsplit("@", 1)
        if re.match(r"^[^:\s]+:\d+$", after_at.strip()):
            return f"{scheme}://{before_at}@{after_at.strip()}"

    parts = rest.split(":")
    if len(parts) == 2:
        host, port = parts[0].strip(), parts[1].strip()
        return f"{scheme}://{host}:{port}"
    if len(parts) >= 4:
        host = parts[0].strip()
        port = parts[1].strip()
        user = quote(parts[2].strip(), safe="")
        pwd = quote(":".join(parts[3:]).strip(), safe="")
        return f"{scheme}://{user}:{pwd}@{host}:{port}"

    return f"{scheme}://{rest}"


def get_active_proxy(override_proxy: Optional[str] = None) -> Optional[str]:
    db = load_db()
    proto = db["settings"].get("proxy_protocol", "auto")
    if override_proxy and override_proxy.strip().lower() not in ("", "trực tiếp", "direct"):
        return normalize_proxy(override_proxy, proto)
    return normalize_proxy(db["settings"].get("proxy", ""), proto)


def get_proxy_usage_map(db: Dict[str, Any]) -> Dict[str, List[str]]:
    """Map each raw/normalized proxy string to the list of account names currently bound to it."""
    proto = db["settings"].get("proxy_protocol", "auto")
    usage: Dict[str, List[str]] = {}
    for a in db.get("accounts", []):
        p_raw = (a.get("proxy") or "").strip()
        norm = normalize_proxy(p_raw, proto)
        if norm:
            usage.setdefault(norm, []).append(a.get("name", a.get("id", "")))
    return usage


def mark_proxy_cooldown(raw_proxy: Optional[str], reason: str = "rate_limit") -> None:
    """Put a proxy into COOLDOWN for proxy_rotate_cooldown seconds before it may be reused."""
    if not raw_proxy:
        return
    with _db_lock:
        db = load_db()
        proto = db["settings"].get("proxy_protocol", "auto")
        target_norm = normalize_proxy(raw_proxy, proto)
        if not target_norm:
            return
        cd_sec = int(db["settings"].get("proxy_rotate_cooldown", 60))
        now_ts = time.time()
        pool = db.setdefault("proxy_pool", [])
        found = next((x for x in pool if normalize_proxy(x.get("proxy"), proto) == target_norm), None)
        if not found:
            found = {"id": f"px_{uuid.uuid4().hex[:6]}", "proxy": raw_proxy, "status": "COOLDOWN", "fail_count": 0, "cooldown_until": 0}
            pool.append(found)
        found["status"] = "COOLDOWN"
        found["fail_count"] = int(found.get("fail_count", 0)) + 1
        found["cooldown_until"] = now_ts + cd_sec
        found["last_reason"] = reason
        save_db(db)
        add_log("WARN", "Proxy Pool", f"Proxy vào COOLDOWN {cd_sec}s ({reason})")


def pick_free_proxy_from_pool(db: Dict[str, Any], exclude_norm: Optional[str] = None) -> Optional[str]:
    """Pick a LIVE proxy from proxy_pool whose cooldown expired and has < max_accounts_per_proxy bound."""
    proto = db["settings"].get("proxy_protocol", "auto")
    max_per = max(1, int(db["settings"].get("max_accounts_per_proxy", 2)))
    usage = get_proxy_usage_map(db)
    now_ts = time.time()
    candidates = []
    for item in db.get("proxy_pool", []):
        norm = normalize_proxy(item.get("proxy"), proto)
        if not norm or norm == exclude_norm:
            continue
        # Check cooldown release
        cd_until = float(item.get("cooldown_until", 0) or 0)
        if item.get("status") == "COOLDOWN" and now_ts >= cd_until:
            item["status"] = "LIVE"
            item["cooldown_until"] = 0
        if item.get("status") in ("DEAD", "COOLDOWN"):
            continue
        bound_cnt = len(usage.get(norm, []))
        if bound_cnt < max_per:
            candidates.append((bound_cnt, int(item.get("fail_count", 0)), item["proxy"]))
    if not candidates:
        return None
    candidates.sort(key=lambda x: (x[0], x[1]))
    return candidates[0][2]


def swap_account_proxy(acc_id: str, reason: str = "manual_swap") -> Dict[str, Any]:
    """Swap an account's bound proxy to the next available healthy proxy in proxy_pool."""
    with _db_lock:
        db = load_db()
        proto = db["settings"].get("proxy_protocol", "auto")
        acc = next((a for a in db.get("accounts", []) if a["id"] == acc_id), None)
        if not acc:
            return {"ok": False, "error": "Không tìm thấy tài khoản."}
        old_px = acc.get("proxy", "")
        old_norm = normalize_proxy(old_px, proto)
        if old_norm:
            mark_proxy_cooldown(old_px, reason=reason)
            db = load_db()
            acc = next((a for a in db.get("accounts", []) if a["id"] == acc_id), None)
        new_px = pick_free_proxy_from_pool(db, exclude_norm=old_norm)
        if not new_px:
            return {"ok": False, "error": "Kho Proxy không còn Proxy trống (< 2 nick/proxy & hết cooldown). Hãy nạp thêm Proxy vào Kho Proxy!"}
        acc["proxy"] = new_px
        save_db(db)
        add_log("INFO", "Proxy Pool", f"Đã đổi Proxy cho {acc['name']}: {new_px[:28]}...")
        return {"ok": True, "account": acc, "new_proxy": new_px}


_muse_inflight: set[str] = set()


@contextmanager
def reserve_muse_api_account(excluded_keys=(), forced_account_id=None):
    """Reserve a compatible account until output is successfully saved."""
    with _db_lock:
        db = load_db()
        settings = db["settings"]
        protocol = settings.get("proxy_protocol", "auto")
        common_proxy = normalize_proxy(settings.get("proxy"), protocol)
        blocked = {
            normalize_proxy(item.get("proxy"), protocol)
            for item in db.get("proxy_pool", [])
            if item.get("status") == "DEAD" or (
                item.get("status") == "COOLDOWN" and item.get("cooldown_until", 0) > time.time()
            )
        }
        accounts = [
            account for account in db.get("accounts", [])
            if "muse" in account.get("provider", "").casefold()
            and account.get("provider", "").casefold() != "muse web"
            and (account.get("api_key") or "").strip()
        ]
        group = db.get("active_account_group", "ALL")
        primary = db.get("primary_account_id")
        candidates = []
        for account in accounts:
            proxy = normalize_proxy(account.get("proxy"), protocol) or common_proxy
            if (
                account.get("enabled", True) and account.get("status") == "LIVE"
                and (not forced_account_id or account["id"] == forced_account_id)
                and account["id"] not in _muse_inflight
                and account["api_key"].strip() not in excluded_keys
                and account.get("used_count", 0) < account.get("daily_limit", 999)
                and proxy not in blocked
                and (group == "ALL" or account.get("group") == group
                     or (group == "UNASSIGNED" and not account.get("group")))
                and (settings.get("auto_switch_on_quota", True) or not primary or account["id"] == primary)
            ):
                candidates.append((account, proxy))
        candidates.sort(key=lambda item: (
            item[0]["id"] != primary, item[0].get("used_count", 0), -item[0].get("health", 100),
        ))
        account_id = None
        if candidates:
            account, proxy = candidates[0]
            account_id = account["id"]
            _muse_inflight.add(account_id)
            result = {"key": account["api_key"].strip(), "name": account["name"], "proxy": proxy}
        else:
            key = "" if forced_account_id or accounts or excluded_keys or common_proxy in blocked else (
                settings.get("muse_api_key") or os.environ.get("MUSE_API_KEY", "")
            ).strip()
            result = {"key": key, "name": "Cài Đặt Chung", "proxy": common_proxy}
    try:
        yield result
    finally:
        if account_id is not None:
            with _db_lock:
                _muse_inflight.discard(account_id)
                if result.get("saved"):
                    db = load_db()
                    account = next((a for a in db["accounts"] if a["id"] == account_id), None)
                    if account is not None:
                        account["used_count"] = account.get("used_count", 0) + 1
                        account["health"] = 100
                        if (account.get("single_use") or db["settings"].get("one_time_account")) and (
                            account["used_count"] >= account.get("daily_limit", 999)
                        ):
                            account.update(enabled=False, status="PAUSED")
                        save_db(db)


def is_muse_account_quota_error(response) -> bool:
    """Retry only an explicit account quota rejection, never an ambiguous submission."""
    if response.status_code not in (402, 403, 429):
        return False
    try:
        payload = response.json()
    except ValueError:
        return False
    error = payload.get("error") if isinstance(payload, dict) else None
    if not isinstance(error, dict):
        return False
    return any(error.get(field) in (
        "insufficient_quota", "quota_exceeded", "account_quota_exceeded",
        "insufficient_credits", "credit_balance_exhausted",
    ) for field in ("code", "type"))


def set_active_account_group(group: str) -> bool:
    with _db_lock:
        db = load_db()
        if group not in {"ALL", "UNASSIGNED"} and group not in db["account_groups"]:
            return False
        db["active_account_group"] = group
        save_db(db)
        return True


def pick_account_for_provider(setting_key: str, env_name: str):
    """Select an enabled LIVE account for the given provider (prioritizing primary_account_id,
    then round-robin by lowest used_count). Returns (api_key, account_name, resolved_proxy).
    """
    db = load_db()
    provider_map = {
        "gemini_api_key": "gemini",
        "openai_api_key": "openai",
        "anthropic_api_key": "anthropic",
        "muse_api_key": "muse",
        "elevenlabs_api_key": "elevenlabs",
        "pexels_api_key": "pexels",
        "pixabay_api_key": "pixabay",
    }
    wanted = provider_map.get(setting_key, "")
    primary_id = db.get("primary_account_id")
    if wanted:
        candidates = [
            a for a in db.get("accounts", [])
            if a.get("enabled", True)
            and a.get("status") == "LIVE"
            and wanted in (a.get("provider") or "").lower()
            and (a.get("api_key") or "").strip()
            and a.get("used_count", 0) < a.get("daily_limit", 999)
        ]
        if candidates:
            candidates.sort(
                key=lambda x: (
                    0 if (x.get("id") == primary_id and x.get("used_count", 0) == 0) else 1,
                    x.get("used_count", 0),
                    -x.get("health", 100),
                )
            )
            chosen = candidates[0]
            chosen["used_count"] = chosen.get("used_count", 0) + 1
            if chosen.get("single_use") and chosen["used_count"] >= chosen.get("daily_limit", 1):
                chosen["enabled"] = False
                chosen["status"] = "PAUSED"
            save_db(db)
            px = get_active_proxy(chosen.get("proxy"))
            return chosen["api_key"].strip(), chosen.get("name", "account"), px

    val = (db["settings"].get(setting_key) or "").strip()
    if val:
        return val, "Cài Đặt Chung", get_active_proxy()
    env_val = os.environ.get(env_name, "").strip()
    if env_val:
        return env_val, "ENV", get_active_proxy()
    return "", "studio_free_01", get_active_proxy()


def get_api_key(setting_key: str, env_name: str) -> str:
    key, _, _ = pick_account_for_provider(setting_key, env_name)
    return key
