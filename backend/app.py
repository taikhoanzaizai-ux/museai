"""QUÂN MUSE — FastAPI Backend Server."""
import concurrent.futures
import json
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .config import (
    BASE_DIR,
    CHAR_DIR,
    UPLOADS_DIR,
    add_log,
    detect_hardware,
    get_active_proxy,
    get_api_key,
    get_output_dir,
    get_proxy_usage_map,
    load_db,
    normalize_proxy,
    mark_proxy_cooldown,
    reserve_muse_api_account,
    is_muse_account_quota_error,
    set_active_account_group,
    account_partition,
    write_account_metadata,
    pick_account_for_provider,
    pick_free_proxy_from_pool,
    render_filename,
    sanitize_slug,
    save_db,
    swap_account_proxy,
)
from .ffmpeg_engine import (
    image_to_video_clip,
    merge_videos,
    probe_duration,
    process_audio_tool,
)
from .media_engine import (
    expand_character_tags,
    call_llm,
    generate_image,
    generate_skill_blueprint,
    generate_thumbnails_3,
    translate_or_optimize_prompt,
)
from .skills_22 import SKILLS_22, get_skill_by_id
from .tts_engine import list_voices_async, synthesize_speech

FRONTEND_DIR = BASE_DIR / "frontend"
FRONTEND_DIR.mkdir(parents=True, exist_ok=True)

from . import updater

app = FastAPI(title="QUÂN MUSE", version=".".join(map(str, updater.current_version())))
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_executor = concurrent.futures.ThreadPoolExecutor(max_workers=8)
_job_lock = threading.RLock()
_stop_flag = threading.Event()


def _update_job(job_id: str, patch: Dict[str, Any]) -> None:
    with _job_lock:
        db = load_db()
        for j in db["jobs"]:
            if j["id"] == job_id:
                j.update(patch)
                break
        save_db(db)


def _update_project(project_id: str, patch: Dict[str, Any]) -> None:
    with _job_lock:
        db = load_db()
        for p in db["projects"]:
            if p["id"] == project_id:
                p.update(patch)
                break
        save_db(db)


# ----------------------------- Pydantic Models -----------------------------

class ImageJobRequest(BaseModel):
    prompts: List[str]
    model: str = "Muse Spark"
    aspect: str = "16:9"
    quality: str = "2K"
    provider: str = "auto"
    custom_output_dir: Optional[str] = None
    ref_images: Optional[List[str]] = None
    delay_min: int = 0
    delay_max: int = 1


VIDEO_API_MODELS = {
    "Muse Spark": "bytedance/seedance-2.0",
    "Muse Seedance 2.0": "bytedance/seedance-2.0",
    "Muse Fast": "bytedance/seedance-1-0-lite",
    "Muse Cinema Pro": "bytedance/seedance-2.0",
}


MG_MUSE_MODELS = {
    "Muse Spark": "muse_spark",
    "Muse Seedance 2.0": "muse_seedance_2",
    "Muse Fast": "muse_fast",
    "Muse Cinema Pro": "muse_cinema",
}
_mg_submit_lock = threading.Lock()


def _mg_installation():
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        raise ValueError("Không tìm thấy cấu hình MCP của MG MUSE.")
    vault = Path(local) / "MG_MUSE_Vault"
    try:
        config = json.loads((vault / "mcp-vault.json").read_text(encoding="utf-8-sig"))
        root = Path(config["latestRootDir"]).resolve()
        bridge = Path(config["bridgeExe"]).resolve()
    except (OSError, ValueError, KeyError, TypeError):
        raise ValueError("Mở MG MUSE và bật cầu nối MCP trước khi chạy video.") from None
    allowed = {(root / "bin" / "mg-mcp-bridge.exe").resolve(), (vault / "bin" / "mg-mcp-bridge.exe").resolve()}
    if bridge not in allowed or not bridge.is_file():
        raise ValueError("Không tìm thấy cầu nối MCP của bộ cài MG MUSE.")
    return bridge, root


def _mg_tool(bridge, name, arguments):
    message = {
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    }
    try:
        process = subprocess.run(
            [str(bridge)], input=json.dumps(message) + "\n", capture_output=True,
            encoding="utf-8", timeout=120,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        for line in process.stdout.splitlines():
            reply = json.loads(line)
            if reply.get("id") != 1:
                continue
            result = reply.get("result") or {}
            if reply.get("error") or result.get("isError"):
                break
            return "\n".join(part.get("text", "") for part in result.get("content", []) if part.get("type") == "text")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    raise ValueError("Cầu nối MG MUSE không trả kết quả hợp lệ. Kiểm tra MG MUSE đang mở.")


def _mg_video_jobs(root):
    try:
        return json.loads((root / "data" / "jobs.json").read_text(encoding="utf-8-sig")).get("videos", [])
    except (OSError, ValueError):
        return []


def _run_mg_muse_video(req, prompt, keyframe, output):
    bridge, root = _mg_installation()
    arguments = {
        "prompt": prompt, "model": MG_MUSE_MODELS[req.model], "ratio": req.aspect,
        "durationSec": int(req.duration), "resolution": req.resolution, "workers": 1,
        "refImages": [str(keyframe)] if keyframe else list(req.ref_images or []),
    }
    with _mg_submit_lock:
        status = _mg_tool(bridge, "mg_muse_system_status", {})
        if not re.search(r"Nick Muse LIVE:\s*[1-9]\d*\s*/", status):
            raise ValueError("MG MUSE chưa có nick LIVE. Đăng nhập Muse trong MG MUSE trước.")
        before = {job.get("id") for job in _mg_video_jobs(root)}
        reply = _mg_tool(bridge, "mg_muse_generate_video", arguments)
        ids = set(re.findall(r"\bjob_\d+_[a-z0-9]+\b", reply, re.I)) - before
        if len(ids) != 1:
            candidates = [
                job["id"] for job in _mg_video_jobs(root)
                if job.get("id") and job["id"] not in before and job.get("prompt") == prompt
            ]
            ids = set(candidates)
        if len(ids) != 1:
            raise ValueError("Không xác định được mã tác vụ MG MUSE. Kiểm tra hàng đợi MG trước khi chạy lại.")
        job_id = ids.pop()
    deadline = time.monotonic() + 900
    while time.monotonic() < deadline:
        job = next((item for item in _mg_video_jobs(root) if item.get("id") == job_id), {})
        if job.get("status") in {"error", "cancelled", "failed"}:
            raise ValueError(str(job.get("error") or "MG MUSE báo tác vụ không hoàn tất."))
        if job.get("status") == "done":
            source = Path(job.get("outputPath") or "")
            if job.get("engineSource") != "muse_web" or not source.is_file():
                raise ValueError("MG MUSE chưa trả tệp MP4 từ Muse Web cho tác vụ này.")
            with source.open("rb") as stream:
                if stream.read(8)[4:8] != b"ftyp":
                    raise ValueError("Tệp trả về không phải MP4 hợp lệ.")
            temporary = output.with_suffix(".mp4.part")
            try:
                shutil.copyfile(source, temporary)
                temporary.replace(output)
            finally:
                temporary.unlink(missing_ok=True)
            return job
        time.sleep(2)
    raise ValueError("Hết thời gian chờ MG MUSE. Kiểm tra tác vụ trong MG trước khi chạy lại.")


class VideoJobRequest(BaseModel):
    engine: str = "builtin"
    account_id: Optional[str] = None
    prompts: List[str]
    model: str = "Muse Seedance 2.0"
    mode: str = "batch"
    copies: int = 1
    aspect: str = "16:9"
    duration: float = 5.0
    resolution: str = "720p"
    provider: str = "auto"
    motion: str = "zoom_in"
    custom_output_dir: Optional[str] = None
    ref_images: Optional[List[str]] = None
    pair_images: Optional[List[str]] = None
    source_tag: str = "video"
    delay_min: int = 0
    delay_max: int = 1


class SkillRunRequest(BaseModel):
    skill_id: str
    topic: str = ""
    voice: str = "vi-VN-HoaiMyNeural"
    rate: str = "+0%"
    aspect: str = "16:9"
    resolution: str = "720p"
    num_scenes: int = 5
    provider: str = "auto"
    character_tag: str = ""
    bgm_path: Optional[str] = None
    bgm_volume: float = 0.16


class RegenerateSceneRequest(BaseModel):
    project_id: str
    scene_index: int
    narration: Optional[str] = None
    visual_prompt: Optional[str] = None
    motion: Optional[str] = None
    voice: Optional[str] = None
    provider: str = "auto"


class MergeRequest(BaseModel):
    video_paths: List[str]
    output_name: str = "Video_Hoan_Chinh.mp4"
    aspect: str = "16:9"
    resolution: str = "1080p"
    normalize_lufs: bool = True
    bgm_path: Optional[str] = None
    bgm_volume: float = 0.16


class AudioProcessRequest(BaseModel):
    input_path: str
    action: str = "lufs14"  # lufs14, extract_mp3, extract_wav, mix_bgm, trim_silence
    bgm_path: Optional[str] = None
    bgm_volume: float = 0.2
    trim_silence: bool = False


class CharacterCreateRequest(BaseModel):
    name: str
    category: str = "NV"
    project: str = "Dự Án Phim AI"
    description: str = ""
    images: List[str] = []


class AccountCreateRequest(BaseModel):
    name: str
    group: str = "Kho Chính"
    provider: str = "Gemini API"
    uid: str = ""
    api_key: str = ""
    proxy: str = "Trực tiếp"
    daily_limit: int = 100
    single_use: bool = False
    note: str = ""


class AccountBulkRequest(BaseModel):
    lines: str
    group: str = "Kho Chính"
    provider: str = "Gemini API"
    single_use: bool = False


class AccountGroupRequest(BaseModel):
    name: str


class PromptToolRequest(BaseModel):
    text: str
    mode: str = "translate"  # translate | optimize


class PetChatRequest(BaseModel):
    message: str


class OpenPathRequest(BaseModel):
    path: str


class TTSPreviewRequest(BaseModel):
    text: str
    voice: str = "vi-VN-HoaiMyNeural"
    rate: str = "+0%"


# ----------------------------- Worker Functions -----------------------------

def _run_image_job(job_id: str, req: ImageJobRequest, idx: int) -> None:
    if _stop_flag.is_set():
        _update_job(job_id, {"status": "CANCELLED", "error": "Đã dừng theo yêu cầu"})
        return
    start_t = time.time()
    _update_job(job_id, {"status": "RUNNING"})
    try:
        if idx > 0 and req.delay_max > 0:
            time.sleep(random.uniform(max(0, req.delay_min), max(req.delay_min, req.delay_max)))

        db = load_db()
        prompt = ""
        for j in db["jobs"]:
            if j["id"] == job_id:
                prompt = j["prompt"]
                break

        out_dir = get_output_dir(req.custom_output_dir) / "images"
        out_dir.mkdir(parents=True, exist_ok=True)
        fname = render_filename(
            db["settings"].get("filename_template", "{ngay}_{stt}_{loai}_{prompt}"),
            {"stt": f"{idx+1:03d}", "loai": "img", "prompt": prompt, "model": req.model, "tile": req.aspect},
            ".png",
        )
        out_path = out_dir / fname
        refs = [Path(p) for p in (req.ref_images or []) if p and Path(p).exists()]

        info = generate_image(
            prompt=prompt,
            output_png=out_path,
            aspect=req.aspect,
            quality=req.quality,
            provider=req.provider,
            scene_index=idx + 1,
            ref_images=refs,
        )
        elapsed = round(time.time() - start_t, 1)
        _update_job(
            job_id,
            {
                "status": "DONE",
                "output_path": info["path"],
                "filename": Path(info["path"]).name,
                "provider_used": info["provider"],
                "account_name": info.get("account_name", "studio_free_01"),
                "proxy_used": info.get("proxy_used", "Proxy" if get_active_proxy() else "Direct IP"),
                "width": info["width"],
                "height": info["height"],
                "tags": info.get("tags", []),
                "elapsed": elapsed,
            },
        )
        add_log("INFO", "Tạo Ảnh", f"Hoàn tất ảnh {Path(info['path']).name} ({info['provider']}, {elapsed}s)")
    except Exception as e:
        elapsed = round(time.time() - start_t, 1)
        _update_job(job_id, {"status": "ERROR", "error": str(e), "elapsed": elapsed})
        add_log("ERROR", "Tạo Ảnh", f"Lỗi job {job_id}: {e}")


_video_account_locks: Dict[str, Any] = {}


def _dispatch_video_job(job_id, req, index, paired_image=None):
    if not req.account_id:
        _run_video_job(job_id, req, index, paired_image)
        return
    with _job_lock:
        lock = _video_account_locks.setdefault(req.account_id, threading.Lock())
    with lock:
        _run_video_job(job_id, req, index, paired_image)


def _run_video_job(job_id: str, req: VideoJobRequest, idx: int, paired_img: Optional[str] = None) -> None:
    if _stop_flag.is_set():
        _update_job(job_id, {"status": "CANCELLED", "error": "Đã dừng theo yêu cầu"})
        return
    start_t = time.time()
    _update_job(job_id, {"status": "RUNNING"})
    try:
        if idx > 0 and req.delay_max > 0:
            time.sleep(random.uniform(max(0, req.delay_min), max(req.delay_min, req.delay_max)))

        db = load_db()
        prompt = ""
        for j in db["jobs"]:
            if j["id"] == job_id:
                prompt = j["prompt"]
                break

        out_dir = get_output_dir(req.custom_output_dir) / "videos"
        out_dir.mkdir(parents=True, exist_ok=True)
        fname = render_filename(
            db["settings"].get("filename_template", "{ngay}_{stt}_{loai}_{prompt}"),
            {
                "stt": f"{idx+1:03d}",
                "loai": req.source_tag or "vid",
                "prompt": prompt,
                "model": req.model,
                "tile": req.aspect,
                "giay": f"{int(req.duration)}s",
            },
            ".mp4",
        )
        out_mp4 = out_dir / f"{Path(fname).stem}_{job_id}.mp4"

        # 1. If Muse / OpenRouter / BytePlus API Key is configured and T2V mode, try Seedance 2.0 Video API first
        keyframe: Optional[Path] = Path(paired_img) if paired_img and Path(paired_img).exists() else None
        if req.engine == "mg_muse_web":
            result = _run_mg_muse_video(req, prompt, keyframe, out_mp4)
            _update_job(job_id, {
                "status": "DONE", "output_path": str(out_mp4), "filename": out_mp4.name,
                "provider_used": "Muse Web qua MG MUSE", "account_name": result.get("accountName", ""),
                "proxy_used": result.get("proxyModeLabel", ""), "elapsed": round(time.time() - start_t, 1),
                "duration": result.get("durationSec") or req.duration,
            })
            return

        expanded_prompt = expand_character_tags(prompt)[0]
        if req.model in VIDEO_API_MODELS:
            attempted_keys = set()
            while True:
                with reserve_muse_api_account(attempted_keys, req.account_id) as reservation:
                    muse_key, muse_acc, muse_px = (reservation[k] for k in ("key", "name", "proxy"))
                    if not muse_key:
                        if req.account_id and not attempted_keys:
                            raise ValueError("Tài khoản đã chọn không sẵn sàng hoặc proxy đang chờ.")
                        break
                    if muse_key:
                        try:
                            import base64
                            import httpx
                            base_url = (db["settings"].get("muse_api_base_url") or "https://openrouter.ai/api/v1").rstrip("/")
                            with httpx.Client(proxy=muse_px, timeout=120.0) as client:
                                payload = {
                                    "model": VIDEO_API_MODELS[req.model],
                                    "prompt": f"{expanded_prompt}\nVideo: {req.aspect}, {req.duration:g} seconds, {req.resolution}.",
                                    "aspect_ratio": req.aspect,
                                    "duration": int(req.duration),
                                }
                                if keyframe:
                                    mime = "image/jpeg" if keyframe.suffix.lower() in {".jpg", ".jpeg"} else "image/png"
                                    payload["image"] = f"data:{mime};base64,{base64.b64encode(keyframe.read_bytes()).decode('ascii')}"
                                vr = client.post(
                                    f"{base_url}/videos",
                                    headers={"Authorization": f"Bearer {muse_key}"},
                                    json=payload,
                                )
                                if vr.status_code in (403, 429) and muse_px:
                                    mark_proxy_cooldown(muse_px, reason=f"HTTP {vr.status_code}")
                                if db["settings"].get("auto_switch_on_quota", True) and not req.account_id and is_muse_account_quota_error(vr):
                                    attempted_keys.add(muse_key)
                                    continue
                                if vr.status_code == 200:
                                    vdata = vr.json()
                                    vurl = (vdata.get("data", [{}])[0].get("url") if isinstance(vdata.get("data"), list) else vdata.get("url")) or ""
                                    if vurl:
                                        dl = client.get(vurl)
                                        if dl.status_code == 200 and len(dl.content) > 10000:
                                            out_mp4.write_bytes(dl.content)
                                            reservation["saved"] = True
                                            elapsed = round(time.time() - start_t, 1)
                                            _update_job(
                                                job_id,
                                                {
                                                    "status": "DONE",
                                                    "output_path": str(out_mp4),
                                                    "filename": out_mp4.name,
                                                    "provider_used": "Muse / Seedance 2.0 API",
                                                    "account_name": muse_acc,
                                                    "proxy_used": "Proxy" if muse_px else "Direct IP",
                                                    "duration": probe_duration(out_mp4) or req.duration,
                                                    "elapsed": elapsed,
                                                },
                                            )
                                            add_log("INFO", "Tạo Video", f"Hoàn tất Seedance 2.0 ({muse_acc}): {out_mp4.name} ({elapsed}s)")
                                            return
                        except Exception as ve:
                            if muse_px and isinstance(ve, httpx.TransportError):
                                mark_proxy_cooldown(muse_px, reason="video_network_error")
                            add_log("WARN", "Tạo Video", f"Seedance 2.0 API fallback sang FFmpeg Motion: {type(ve).__name__}")
                break

        if req.account_id:
            raise ValueError("Tài khoản đã chọn chưa trả về video. Kiểm tra model, proxy và hạn mức.")

        # 2. Use paired image (I2V) or generate keyframe image first (T2V)
        provider_used = "I2V FFmpeg Motion"
        if not keyframe:
            refs = [Path(p) for p in (req.ref_images or []) if p and Path(p).exists()]
            kf_path = out_dir / f"{out_mp4.stem}_keyframe.png"
            info = generate_image(
                prompt=prompt,
                output_png=kf_path,
                aspect=req.aspect,
                quality="1080p" if "1080" in req.resolution else "720p",
                provider=req.provider,
                scene_index=idx + 1,
                ref_images=refs,
            )
            keyframe = Path(info["path"])
            provider_used = f"{info['provider']} → FFmpeg Motion"

        motions = ["zoom_in", "pan_right", "zoom_out", "pan_left"]
        chosen_motion = req.motion if req.motion in motions else motions[idx % len(motions)]
        ok, msg = image_to_video_clip(
            image_path=keyframe,
            output_mp4=out_mp4,
            duration=req.duration,
            aspect=req.aspect,
            resolution=req.resolution,
            motion=chosen_motion,
            use_nvenc=bool(db["settings"].get("use_nvenc", False)),
        )
        elapsed = round(time.time() - start_t, 1)
        if not ok:
            raise RuntimeError(msg)

        _update_job(
            job_id,
            {
                "status": "DONE",
                "output_path": str(out_mp4),
                "thumbnail_path": str(keyframe),
                "filename": out_mp4.name,
                "provider_used": provider_used,
                "duration": req.duration,
                "elapsed": elapsed,
            },
        )
        add_log("INFO", "Tạo Video", f"Hoàn tất video {out_mp4.name} ({req.duration}s, {elapsed}s)")
    except Exception as e:
        elapsed = round(time.time() - start_t, 1)
        _update_job(job_id, {"status": "ERROR", "error": str(e), "elapsed": elapsed})
        add_log("ERROR", "Tạo Video", f"Lỗi video job {job_id}: {e}")


def _run_skill_pipeline(project_id: str, req: SkillRunRequest) -> None:
    """7-Step A->Z Automated Video Production Pipeline."""
    start_t = time.time()
    skill = get_skill_by_id(req.skill_id)
    try:
        # STEP 1 & 2: Topic + Script + Scene Prompts
        _update_project(project_id, {"status": "RUNNING", "step": 1, "step_label": "Bước 1–2/7: Viết kịch bản, tiêu đề & prompt từng cảnh..."})
        bp = generate_skill_blueprint(
            skill_id=req.skill_id,
            topic=req.topic,
            num_scenes=req.num_scenes,
            character_tag=req.character_tag,
        )
        slug = sanitize_slug(bp["title"], 32)
        proj_dir = get_output_dir() / "projects" / f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{slug}"
        (proj_dir / "voice").mkdir(parents=True, exist_ok=True)
        (proj_dir / "assets").mkdir(parents=True, exist_ok=True)
        (proj_dir / "clips").mkdir(parents=True, exist_ok=True)
        (proj_dir / "thumbs").mkdir(parents=True, exist_ok=True)

        scenes = bp["scenes"]
        _update_project(
            project_id,
            {
                "title": bp["title"],
                "description": bp["description"],
                "tags": bp["tags"],
                "llm_provider": bp["provider"],
                "project_dir": str(proj_dir),
                "scenes": scenes,
                "step": 3,
                "step_label": f"Bước 3/7: Lồng tiếng AI ({req.voice}) cho {len(scenes)} cảnh...",
            },
        )

        # STEP 3: Voiceover TTS + SRT per scene
        full_srt_blocks: List[str] = []
        for idx, sc in enumerate(scenes):
            mp3_path = proj_dir / "voice" / f"scene_{idx+1:02d}.mp3"
            srt_path = proj_dir / "voice" / f"scene_{idx+1:02d}.srt"
            synthesize_speech(
                text=sc["narration"],
                voice=req.voice,
                output_mp3=mp3_path,
                rate=req.rate,
                output_srt=srt_path,
            )
            dur = probe_duration(mp3_path) or 5.0
            sc["audio_path"] = str(mp3_path)
            sc["srt_path"] = str(srt_path)
            sc["duration"] = round(dur, 2)
            full_srt_blocks.append(f"[{idx+1:02d}] {sc['narration']}")
            _update_project(project_id, {"scenes": scenes})

        # STEP 4: Generate Visuals per scene
        _update_project(project_id, {"step": 4, "step_label": f"Bước 4/7: Tạo hình ảnh / thẻ đồ họa cho {len(scenes)} cảnh..."})
        for idx, sc in enumerate(scenes):
            img_path = proj_dir / "assets" / f"scene_{idx+1:02d}.png"
            info = generate_image(
                prompt=sc["visual_prompt"],
                output_png=img_path,
                aspect=req.aspect,
                quality="1080p" if "1080" in req.resolution else "720p",
                provider=req.provider,
                accent_hex=skill["accent"],
                scene_index=idx + 1,
                card_title=sc.get("heading", bp["title"]),
                card_subtitle=sc.get("narration", "")[:140],
            )
            sc["image_path"] = info["path"]
            sc["image_provider"] = info["provider"]
            _update_project(project_id, {"scenes": scenes})

        # STEP 5: Render per-scene animated MP4 clips synced to voice duration
        _update_project(project_id, {"step": 5, "step_label": f"Bước 5/7: Dựng {len(scenes)} clip chuyển động khớp giọng đọc..."})
        db = load_db()
        use_nvenc = bool(db["settings"].get("use_nvenc", False))
        clip_paths: List[Path] = []
        for idx, sc in enumerate(scenes):
            clip_mp4 = proj_dir / "clips" / f"scene_{idx+1:02d}.mp4"
            ok, msg = image_to_video_clip(
                image_path=Path(sc["image_path"]),
                output_mp4=clip_mp4,
                duration=max(3.5, float(sc.get("duration", 5.0))),
                aspect=req.aspect,
                resolution=req.resolution,
                motion=sc.get("motion", "zoom_in"),
                audio_path=Path(sc["audio_path"]),
                use_nvenc=use_nvenc,
            )
            if not ok:
                raise RuntimeError(f"Lỗi dựng cảnh {idx+1}: {msg}")
            sc["clip_path"] = str(clip_mp4)
            clip_paths.append(clip_mp4)
            _update_project(project_id, {"scenes": scenes})

        # STEP 6: Merge final MP4 with -14 LUFS + optional BGM auto-ducking
        _update_project(project_id, {"step": 6, "step_label": "Bước 6/7: Ghép phim hoàn chỉnh MP4 & chuẩn hoá âm lượng -14 LUFS..."})
        final_mp4 = proj_dir / "final.mp4"
        bgm = Path(req.bgm_path) if req.bgm_path and Path(req.bgm_path).exists() else None
        ok, msg = merge_videos(
            video_paths=clip_paths,
            output_mp4=final_mp4,
            aspect=req.aspect,
            resolution=req.resolution,
            normalize_lufs=True,
            bgm_path=bgm,
            bgm_volume=req.bgm_volume,
            use_nvenc=use_nvenc,
        )
        if not ok:
            raise RuntimeError(f"Lỗi ghép phim cuối: {msg}")

        # STEP 7: Generate 3 Thumbnails + metadata.json + script.md
        _update_project(project_id, {"step": 7, "step_label": "Bước 7/7: Tạo 3 Ảnh Bìa Thumbnail 1920x1080 & bộ SEO 20 Tags..."})
        first_img = Path(scenes[0]["image_path"]) if scenes and scenes[0].get("image_path") else None
        thumbs = generate_thumbnails_3(
            title=bp["title"],
            skill_name=skill["name"],
            accent_hex=skill["accent"],
            output_dir=proj_dir / "thumbs",
            base_image=first_img,
        )
        meta = {
            "title": bp["title"],
            "description": bp["description"],
            "tags": bp["tags"],
            "skill": skill["code"] + " - " + skill["name"],
            "voice": req.voice,
            "aspect": req.aspect,
            "resolution": req.resolution,
            "final_video": str(final_mp4),
            "thumbnails": thumbs,
            "created_at": datetime.now().isoformat(),
        }
        (proj_dir / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        (proj_dir / "script.md").write_text(
            f"# {bp['title']}\n\n" + "\n\n".join(
                f"## Cảnh {s['index']}: {s.get('heading','')}\n- **Lời đọc:** {s['narration']}\n- **Visual Prompt:** {s['visual_prompt']}"
                for s in scenes
            ),
            encoding="utf-8",
        )

        elapsed = round(time.time() - start_t, 1)
        total_dur = probe_duration(final_mp4)
        _update_project(
            project_id,
            {
                "status": "DONE",
                "step": 7,
                "step_label": f"Hoàn tất 7/7 bước trong {elapsed}s! Video dài {total_dur:.1f}s (-14 LUFS).",
                "final_video": str(final_mp4),
                "thumbnails": thumbs,
                "duration": total_dur,
                "elapsed": elapsed,
            },
        )
        add_log("INFO", "TUT VIP 1-Chạm", f"Hoàn tất dự án '{bp['title']}' -> {final_mp4.name} ({elapsed}s)")
    except Exception as e:
        _update_project(project_id, {"status": "ERROR", "step_label": f"Lỗi: {e}", "error": str(e)})
        add_log("ERROR", "TUT VIP 1-Chạm", f"Lỗi pipeline {project_id}: {e}")


# ----------------------------- API Endpoints -----------------------------

@app.get("/", response_class=HTMLResponse)
def serve_index():
    idx = FRONTEND_DIR / "index.html"
    if not idx.exists():
        return HTMLResponse("<h1>QUÂN MUSE frontend missing</h1>", status_code=404)
    return HTMLResponse(idx.read_text(encoding="utf-8"))


app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/api/file")
def serve_local_file(path: str):
    p = Path(path)
    if not p.exists() or not p.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(str(p))


@app.post("/api/open-explorer")
def open_in_explorer(req: OpenPathRequest):
    p = Path(req.path)
    if not p.exists():
        p = get_output_dir()
    try:
        if sys.platform == "win32":
            if p.is_file():
                subprocess.Popen(["explorer", "/select,", str(p)])
            else:
                os.startfile(str(p))
        return {"ok": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/dashboard")
def get_dashboard():
    db = load_db()
    hw = detect_hardware()
    jobs = db.get("jobs", [])
    projects = db.get("projects", [])
    images_done = sum(1 for j in jobs if j.get("type") == "IMAGE" and j.get("status") == "DONE")
    videos_done = sum(1 for j in jobs if j.get("type") == "VIDEO" and j.get("status") == "DONE") + sum(
        1 for p in projects if p.get("status") == "DONE"
    )
    running = sum(1 for j in jobs if j.get("status") == "RUNNING") + sum(
        1 for p in projects if p.get("status") == "RUNNING"
    )
    total = len(jobs) + len(projects)
    done_total = images_done + videos_done
    rate = round((done_total / total) * 100) if total > 0 else 100

    # 7-day bar chart data
    today = datetime.now().date()
    day_labels = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]
    chart = []
    for offset in range(6, -1, -1):
        d = today - timedelta(days=offset)
        ds = d.isoformat()
        cnt = sum(1 for j in jobs if str(j.get("created_at", "")).startswith(ds)) + sum(
            1 for p in projects if str(p.get("created_at", "")).startswith(ds)
        )
        chart.append({"date": ds, "label": day_labels[d.weekday()], "count": cnt})

    return {
        "stats": {
            "total_jobs": total,
            "images_done": images_done,
            "videos_done": videos_done,
            "running": running,
            "success_rate": rate,
            "characters_count": len(db.get("characters", [])),
            "skills_count": len(SKILLS_22),
            "accounts_total": len(db.get("accounts", [])),
            "accounts_live": sum(1 for a in db.get("accounts", []) if a.get("enabled", True) and a.get("status") == "LIVE"),
        },
        "chart_7d": chart,
        "hardware": hw,
        "recent_jobs": jobs[:12],
        "recent_projects": projects[:6],
        "output_dir": str(get_output_dir()),
    }


@app.get("/api/hardware")
def api_hardware(apply: bool = False):
    hw = detect_hardware()
    if apply:
        db = load_db()
        db["settings"]["max_threads"] = hw["recommended_threads"]
        db["settings"]["use_nvenc"] = hw["nvenc_ready"]
        save_db(db)
        add_log("INFO", "Đo Máy", f"Tự động tối ưu: {hw['recommended_threads']} luồng, NVENC={hw['nvenc_ready']}")
    return hw


@app.get("/api/skills")
def api_skills():
    return {"skills": SKILLS_22}


@app.get("/api/voices")
async def api_voices(lang: Optional[str] = None, search: Optional[str] = None):
    voices = await list_voices_async()
    if lang and lang != "ALL":
        voices = [v for v in voices if v["country_code"] == lang.upper() or v["lang"] == lang.lower()]
    if search:
        q = search.lower()
        voices = [v for v in voices if q in v["id"].lower() or q in v["name"].lower() or q in v["country"].lower()]
    return {"voices": voices, "total": len(voices)}


@app.post("/api/tts/preview")
def api_tts_preview(req: TTSPreviewRequest):
    out = UPLOADS_DIR / f"tts_preview_{uuid.uuid4().hex[:8]}.mp3"
    info = synthesize_speech(req.text or "Xin chào! Đây là giọng đọc thử nghiệm từ QUÂN MUSE.", req.voice, out, req.rate)
    return {"ok": True, "audio_path": info["audio_path"], "url": f"/api/file?path={info['audio_path']}"}


# ----------------------------- Jobs: Image & Video -----------------------------

@app.get("/api/jobs")
def api_list_jobs(job_type: Optional[str] = None):
    db = load_db()
    jobs = db.get("jobs", [])
    if job_type:
        jobs = [j for j in jobs if j.get("type") == job_type.upper()]
    return {"jobs": jobs}


@app.post("/api/jobs/image")
def api_create_image_jobs(req: ImageJobRequest):
    _stop_flag.clear()
    prompts = [p.strip() for p in req.prompts if p and p.strip()]
    if not prompts:
        raise HTTPException(status_code=400, detail="Vui lòng nhập ít nhất 1 prompt.")

    created = []
    with _job_lock:
        db = load_db()
        for idx, p in enumerate(prompts):
            job = {
                "id": uuid.uuid4().hex[:10],
                "type": "IMAGE",
                "status": "QUEUED",
                "prompt": p,
                "model": req.model,
                "aspect": req.aspect,
                "quality": req.quality,
                "provider_used": req.provider,
                "output_path": "",
                "filename": "",
                "elapsed": 0,
                "error": "",
                "created_at": datetime.now().isoformat(),
            }
            db["jobs"].insert(0, job)
            created.append(job)
        save_db(db)

    for idx, job in enumerate(created):
        _executor.submit(_run_image_job, job["id"], req, idx)
    return {"ok": True, "created": len(created), "jobs": created}


@app.post("/api/jobs/video")
def api_create_video_jobs(req: VideoJobRequest):
    if req.engine == "mg_muse_web":
        if req.model not in MG_MUSE_MODELS or req.account_id not in (None, "", "AUTO"):
            raise HTTPException(422, "Chọn một model Muse và để MG MUSE chọn nick trong kho của nó.")
        if req.duration not in (5, 10, 15, 20, 30):
            raise HTTPException(422, "MG MUSE hỗ trợ thời lượng 5, 10, 15, 20 hoặc 30 giây.")
    if req.account_id == "AUTO":
        req.account_id = None
    if req.account_id and req.model not in VIDEO_API_MODELS:
        raise HTTPException(422, "Chọn Tự xoay khi dùng FFmpeg Motion.")
    if req.account_id:
        account = next((a for a in load_db()["accounts"] if a["id"] == req.account_id), None)
        if not account or not account.get("api_key") or not account.get("enabled", True) or account.get("status") != "LIVE" or "muse" not in account.get("provider", "").lower() or account.get("provider", "").lower() == "muse web":
            raise HTTPException(422, "Tài khoản được chọn cần là Muse API đang LIVE.")
    if req.aspect == "auto" and req.engine != "mg_muse_web":
        req.aspect = "16:9"
        for ratio in ("16:9", "9:16", "1:1", "4:3", "3:4", "21:9"):
            if re.search(r"(?<!\d)" + ratio + r"(?!\d)", " ".join(req.prompts)):
                req.aspect = ratio
                break
    prompts = [p.strip() for p in req.prompts if p and p.strip()]
    if not prompts:
        raise HTTPException(status_code=400, detail="Vui lòng nhập ít nhất 1 prompt video.")

    if not 1 <= req.copies <= 20 or len(prompts) * req.copies > 500:
        raise HTTPException(422, "Tối đa 20 bản mỗi cảnh và 500 tác vụ mỗi lần.")
    if not 0 <= req.delay_min <= req.delay_max <= 60:
        raise HTTPException(422, "Thời gian chờ phải tăng dần và trong khoảng 0–60 giây.")
    pairs = req.pair_images or []
    if req.mode == "folder" and (len(pairs) != len(prompts) or any(not Path(path).is_file() for path in pairs)):
        raise HTTPException(422, "Chế độ SLL Folder cần đúng một ảnh có sẵn cho mỗi dòng kịch bản.")
    items = [
        (prompt, pairs[index] if index < len(pairs) else None)
        for index, prompt in enumerate(prompts)
        for _ in range(req.copies)
    ]
    _stop_flag.clear()
    created = []
    with _job_lock:
        db = load_db()
        for p, paired_image in items:
            job = {
                "id": uuid.uuid4().hex[:10],
                "type": "VIDEO",
                "status": "QUEUED",
                "prompt": p,
                "model": req.model,
                "paired_image": paired_image,
                "video_options": req.model_dump(exclude={"prompts", "pair_images", "copies"}),
                "aspect": req.aspect,
                "duration": req.duration,
                "resolution": req.resolution,
                "provider_used": req.provider,
                "output_path": "",
                "thumbnail_path": "",
                "filename": "",
                "elapsed": 0,
                "error": "",
                "created_at": datetime.now().isoformat(),
            }
            db["jobs"].insert(0, job)
            created.append(job)
        save_db(db)

    for idx, job in enumerate(created):
        p_img = job["paired_image"]
        _executor.submit(_dispatch_video_job, job["id"], req, idx, p_img)
    return {"ok": True, "created": len(created), "jobs": created}


class VideoPromptUpdate(BaseModel):
    prompt: str
    rerun: bool = False


@app.patch("/api/jobs/{job_id}")
def update_video_prompt(job_id: str, req: VideoPromptUpdate):
    prompt = req.prompt.strip()
    if not prompt:
        raise HTTPException(422, "Prompt không được để trống.")
    with _job_lock:
        db = load_db()
        job = next((j for j in db["jobs"] if j["id"] == job_id and j["type"] == "VIDEO"), None)
        if job is None:
            raise HTTPException(404, "Không tìm thấy tác vụ video.")
        if job["status"] in {"QUEUED", "RUNNING"}:
            raise HTTPException(409, "Đợi tác vụ chạy xong để sửa prompt.")
        options = job.get("video_options") or {
            key: job[key] for key in ("model", "aspect", "duration", "resolution") if key in job
        }
        if req.rerun:
            video_request = VideoJobRequest(prompts=[prompt], **options)
            job.update(status="QUEUED", error="", elapsed=0, output_path="", thumbnail_path="", filename="", account_name="", proxy_used="")
        job["prompt"] = prompt
        save_db(db)
    if req.rerun:
        _stop_flag.clear()
        _executor.submit(_dispatch_video_job, job_id, video_request, 0, job.get("paired_image"))
    return {"ok": True}


@app.post("/api/jobs/stop")
def api_stop_jobs():
    _stop_flag.set()
    add_log("WARN", "Hệ Thống", "Đã gửi lệnh dừng tất cả job đang chờ.")
    return {"ok": True}


@app.post("/api/jobs/retry-errors")
def api_retry_error_jobs(job_type: str = "IMAGE"):
    _stop_flag.clear()
    retried = 0
    with _job_lock:
        db = load_db()
        err_jobs = [j for j in db["jobs"] if j.get("type") == job_type.upper() and j.get("status") == "ERROR"]
        for j in err_jobs:
            j["status"] = "QUEUED"
            j["error"] = ""
            retried += 1
        save_db(db)
    for idx, j in enumerate(err_jobs):
        if job_type.upper() == "IMAGE":
            req = ImageJobRequest(prompts=[j["prompt"]], aspect=j.get("aspect", "16:9"), quality=j.get("quality", "2K"), provider="auto")
            _executor.submit(_run_image_job, j["id"], req, idx)
        else:
            options = j.get("video_options") or {
                "model": j.get("model", "Muse Seedance 2.0"),
                "aspect": j.get("aspect", "16:9"),
                "duration": float(j.get("duration", 5)),
                "resolution": j.get("resolution", "720p"),
            }
            req = VideoJobRequest(prompts=[j["prompt"]], **options)
            _executor.submit(_dispatch_video_job, j["id"], req, idx, j.get("paired_image"))
    return {"ok": True, "retried": retried}


@app.get("/api/network/check-ip")
def api_check_ip(proxy: Optional[str] = None, protocol: str = "auto"):
    import httpx
    t0 = time.time()
    norm = normalize_proxy(proxy, protocol) if proxy is not None else get_active_proxy()
    mode = "Direct IP"
    if norm:
        mode = "Proxy SOCKS5" if norm.startswith("socks") else "Proxy HTTP"
    try:
        with httpx.Client(proxy=norm, timeout=10.0) as client:
            r = client.get("http://ip-api.com/json/?fields=status,country,countryCode,city,query,isp")
            data = r.json()
            ms = round((time.time() - t0) * 1000)
            ip = data.get("query", "N/A")
            country = data.get("country", "Unknown")
            code = data.get("countryCode", "")
            city = data.get("city", "")
            isp = data.get("isp", "")
            checked_at = datetime.now().strftime("%H:%M:%S %d/%m")
            with _job_lock:
                db = load_db()
                db["settings"]["proxy_last_ip"] = ip
                db["settings"]["proxy_last_country"] = f"{country} [{code}]"
                db["settings"]["proxy_last_isp"] = isp
                db["settings"]["proxy_last_checked"] = checked_at
                save_db(db)
            return {
                "ok": True,
                "mode": mode,
                "latency_ms": ms,
                "ip": ip,
                "country": country,
                "code": code,
                "city": city,
                "isp": isp,
                "checked_at": checked_at,
            }
    except Exception as e:
        return {"ok": False, "mode": mode, "error": str(e)}


@app.delete("/api/jobs/{job_id}")
def api_delete_job(job_id: str):
    with _job_lock:
        db = load_db()
        db["jobs"] = [j for j in db["jobs"] if j["id"] != job_id]
        save_db(db)
    return {"ok": True}


@app.delete("/api/jobs")
def api_clear_jobs(job_type: Optional[str] = None, only_errors: bool = False):
    with _job_lock:
        db = load_db()
        if only_errors:
            db["jobs"] = [j for j in db["jobs"] if j.get("status") != "ERROR"]
        elif job_type:
            db["jobs"] = [j for j in db["jobs"] if j.get("type") != job_type.upper()]
        else:
            db["jobs"] = []
        save_db(db)
    return {"ok": True}


# ----------------------------- TUT VIP 1-Click 22 Skills -----------------------------

@app.post("/api/skill/run")
def api_run_skill(req: SkillRunRequest):
    skill = get_skill_by_id(req.skill_id)
    pid = uuid.uuid4().hex[:10]
    proj = {
        "id": pid,
        "skill_id": skill["id"],
        "skill_code": skill["code"],
        "skill_name": skill["name"],
        "topic": req.topic or random.choice(skill["sample_topics"]),
        "title": req.topic or skill["name"],
        "voice": req.voice,
        "aspect": req.aspect,
        "resolution": req.resolution,
        "status": "QUEUED",
        "step": 0,
        "step_label": "Đang khởi tạo xưởng 7 bước...",
        "scenes": [],
        "final_video": "",
        "thumbnails": [],
        "tags": [],
        "description": "",
        "project_dir": "",
        "created_at": datetime.now().isoformat(),
    }
    with _job_lock:
        db = load_db()
        db["projects"].insert(0, proj)
        save_db(db)
    _executor.submit(_run_skill_pipeline, pid, req)
    return {"ok": True, "project": proj}


@app.get("/api/projects")
def api_list_projects():
    db = load_db()
    return {"projects": db.get("projects", [])}


@app.post("/api/skill/regenerate-scene")
def api_regenerate_scene(req: RegenerateSceneRequest):
    """Regenerate a single scene (voice + image + clip) and fast-remerge final MP4."""
    db = load_db()
    proj = next((p for p in db.get("projects", []) if p["id"] == req.project_id), None)
    if not proj:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án.")

    def _worker():
        try:
            _update_project(req.project_id, {"status": "RUNNING", "step_label": f"Đang tạo lại riêng Cảnh #{req.scene_index} và ghép nhanh MP4..."})
            scenes = proj["scenes"]
            sc = next((s for s in scenes if s["index"] == req.scene_index), None)
            if not sc:
                raise RuntimeError("Không tìm thấy cảnh cần sửa.")

            if req.narration is not None:
                sc["narration"] = req.narration
            if req.visual_prompt is not None:
                sc["visual_prompt"] = req.visual_prompt
            if req.motion is not None:
                sc["motion"] = req.motion

            proj_dir = Path(proj["project_dir"])
            skill = get_skill_by_id(proj["skill_id"])
            voice = req.voice or proj.get("voice", "vi-VN-HoaiMyNeural")

            mp3_path = proj_dir / "voice" / f"scene_{req.scene_index:02d}.mp3"
            synthesize_speech(sc["narration"], voice, mp3_path)
            sc["audio_path"] = str(mp3_path)
            sc["duration"] = round(probe_duration(mp3_path) or 5.0, 2)

            img_path = proj_dir / "assets" / f"scene_{req.scene_index:02d}.png"
            info = generate_image(
                prompt=sc["visual_prompt"],
                output_png=img_path,
                aspect=proj.get("aspect", "16:9"),
                quality="1080p" if "1080" in proj.get("resolution", "720p") else "720p",
                provider=req.provider,
                accent_hex=skill["accent"],
                scene_index=req.scene_index,
                card_title=sc.get("heading", proj["title"]),
                card_subtitle=sc["narration"][:140],
            )
            sc["image_path"] = info["path"]

            clip_mp4 = proj_dir / "clips" / f"scene_{req.scene_index:02d}.mp4"
            ok, msg = image_to_video_clip(
                image_path=Path(sc["image_path"]),
                output_mp4=clip_mp4,
                duration=max(3.5, float(sc["duration"])),
                aspect=proj.get("aspect", "16:9"),
                resolution=proj.get("resolution", "720p"),
                motion=sc.get("motion", "zoom_in"),
                audio_path=mp3_path,
            )
            if not ok:
                raise RuntimeError(msg)
            sc["clip_path"] = str(clip_mp4)

            final_mp4 = proj_dir / f"final_rev_{int(time.time())}.mp4"
            clips = [Path(s["clip_path"]) for s in scenes if s.get("clip_path") and Path(s["clip_path"]).exists()]
            ok2, msg2 = merge_videos(clips, final_mp4, aspect=proj.get("aspect", "16:9"), resolution=proj.get("resolution", "720p"), normalize_lufs=True)
            if not ok2:
                raise RuntimeError(msg2)

            _update_project(
                req.project_id,
                {
                    "status": "DONE",
                    "scenes": scenes,
                    "final_video": str(final_mp4),
                    "duration": probe_duration(final_mp4),
                    "step_label": f"Đã tạo lại Cảnh #{req.scene_index} và ghép nhanh thành {final_mp4.name}!",
                },
            )
        except Exception as e:
            _update_project(req.project_id, {"status": "ERROR", "step_label": f"Lỗi sửa cảnh: {e}"})

    _executor.submit(_worker)
    return {"ok": True}


# ----------------------------- Character Packs (@tag) -----------------------------

@app.get("/api/characters")
def api_list_characters():
    db = load_db()
    return {"characters": db.get("characters", [])}


@app.post("/api/characters")
def api_create_character(req: CharacterCreateRequest):
    slug = sanitize_slug(req.name, 28)
    char = {
        "id": f"char_{uuid.uuid4().hex[:8]}",
        "name": slug,
        "tag": f"@{slug}",
        "category": req.category,
        "project": req.project,
        "description": req.description,
        "images": req.images,
        "created_at": datetime.now().isoformat(),
    }
    with _job_lock:
        db = load_db()
        db["characters"].insert(0, char)
        save_db(db)
    add_log("INFO", "Gói @tag", f"Đã tạo gói nhân vật {char['tag']} ({req.category})")
    return {"ok": True, "character": char}


@app.delete("/api/characters/{char_id}")
def api_delete_character(char_id: str):
    with _job_lock:
        db = load_db()
        db["characters"] = [c for c in db["characters"] if c["id"] != char_id]
        save_db(db)
    return {"ok": True}


@app.post("/api/characters/auto-group")
async def api_auto_group_characters(files: List[UploadFile] = File(...), category: str = Form("NV"), project: str = Form("Dự Án Phim AI")):
    """Auto-group uploaded images by filename prefix (e.g. kai_1.png, kai_2.png -> @kai)."""
    groups: Dict[str, List[str]] = {}
    for uf in files:
        fname = uf.filename or f"asset_{uuid.uuid4().hex[:6]}.png"
        stem = Path(fname).stem
        prefix = re.sub(r"[\s_-]*\d+$", "", stem).strip("_- ") or stem
        prefix_slug = sanitize_slug(prefix, 24)
        dest_dir = CHAR_DIR / prefix_slug
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_file = dest_dir / f"{uuid.uuid4().hex[:4]}_{Path(fname).name}"
        content = await uf.read()
        dest_file.write_bytes(content)
        groups.setdefault(prefix_slug, []).append(str(dest_file))

    created = []
    with _job_lock:
        db = load_db()
        for name, imgs in groups.items():
            existing = next((c for c in db["characters"] if c["name"] == name), None)
            if existing:
                existing["images"] = list(dict.fromkeys(existing.get("images", []) + imgs))
                created.append(existing)
            else:
                char = {
                    "id": f"char_{uuid.uuid4().hex[:8]}",
                    "name": name,
                    "tag": f"@{name}",
                    "category": category,
                    "project": project,
                    "description": f"Tài sản {name} nhập tự động ({len(imgs)} góc tham chiếu đồng nhất)",
                    "images": imgs,
                    "created_at": datetime.now().isoformat(),
                }
                db["characters"].insert(0, char)
                created.append(char)
        save_db(db)
    add_log("INFO", "Gói @tag", f"Tự gom {len(files)} ảnh thành {len(created)} gói @tag")
    return {"ok": True, "created": created}


@app.post("/api/upload")
async def api_upload_files(files: List[UploadFile] = File(...)):
    saved = []
    for uf in files:
        fname = f"{uuid.uuid4().hex[:6]}_{Path(uf.filename or 'file.bin').name}"
        dest = UPLOADS_DIR / fname
        dest.write_bytes(await uf.read())
        saved.append({"filename": Path(uf.filename or fname).name, "path": str(dest), "url": f"/api/file?path={dest}"})
    return {"ok": True, "files": saved}


# ----------------------------- FFmpeg Video Merge & Audio Studio -----------------------------

@app.post("/api/media/merge")
def api_merge_videos(req: MergeRequest):
    out_dir = get_output_dir() / "media_tools"
    out_dir.mkdir(parents=True, exist_ok=True)
    name = req.output_name.strip() or "Video_Hoan_Chinh.mp4"
    if not name.lower().endswith(".mp4"):
        name += ".mp4"
    out_mp4 = out_dir / f"{datetime.now().strftime('%H%M%S')}_{name}"
    paths = [Path(p) for p in req.video_paths if p and Path(p).exists()]
    bgm = Path(req.bgm_path) if req.bgm_path and Path(req.bgm_path).exists() else None
    db = load_db()
    ok, msg = merge_videos(
        video_paths=paths,
        output_mp4=out_mp4,
        aspect=req.aspect,
        resolution=req.resolution,
        normalize_lufs=req.normalize_lufs,
        bgm_path=bgm,
        bgm_volume=req.bgm_volume,
        use_nvenc=bool(db["settings"].get("use_nvenc", False)),
    )
    if not ok:
        raise HTTPException(status_code=500, detail=msg)
    rec = {
        "id": uuid.uuid4().hex[:8],
        "label": f"Ghép {len(paths)} clip → {out_mp4.name}",
        "output_path": str(out_mp4),
        "duration": probe_duration(out_mp4),
        "created_at": datetime.now().isoformat(),
    }
    with _job_lock:
        db = load_db()
        db["media_tools"].insert(0, rec)
        save_db(db)
    return {"ok": True, "record": rec}


@app.post("/api/media/audio")
def api_process_audio(req: AudioProcessRequest):
    inp = Path(req.input_path)
    if not inp.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp đầu vào.")
    out_dir = get_output_dir() / "media_tools"
    out_dir.mkdir(parents=True, exist_ok=True)
    ext = ".mp3" if req.action == "extract_mp3" else (".wav" if req.action == "extract_wav" else inp.suffix)
    out_path = out_dir / f"{inp.stem}_{req.action}_{datetime.now().strftime('%H%M%S')}{ext}"
    bgm = Path(req.bgm_path) if req.bgm_path and Path(req.bgm_path).exists() else None
    ok, msg = process_audio_tool(
        input_path=inp,
        output_path=out_path,
        action=req.action,
        bgm_path=bgm,
        bgm_volume=req.bgm_volume,
        trim_silence=req.trim_silence,
    )
    if not ok:
        raise HTTPException(status_code=500, detail=msg)
    rec = {
        "id": uuid.uuid4().hex[:8],
        "label": f"{req.action.upper()} → {out_path.name}",
        "output_path": str(out_path),
        "duration": probe_duration(out_path),
        "created_at": datetime.now().isoformat(),
    }
    with _job_lock:
        db = load_db()
        db["media_tools"].insert(0, rec)
        save_db(db)
    return {"ok": True, "record": rec}


@app.get("/api/media/library")
def api_media_library():
    db = load_db()
    items = []
    for j in db.get("jobs", []):
        if j.get("status") == "DONE" and j.get("output_path") and Path(j["output_path"]).exists():
            items.append({
                "id": j["id"],
                "type": j["type"],
                "filename": j.get("filename") or Path(j["output_path"]).name,
                "path": j["output_path"],
                "thumbnail": j.get("thumbnail_path") or (j["output_path"] if j["type"] == "IMAGE" else ""),
                "prompt": j.get("prompt", ""),
                "model": j.get("model", ""),
                "aspect": j.get("aspect", "16:9"),
                "created_at": j.get("created_at", ""),
            })
    for p in db.get("projects", []):
        if p.get("status") == "DONE" and p.get("final_video") and Path(p["final_video"]).exists():
            items.append({
                "id": p["id"],
                "type": "VIDEO",
                "filename": Path(p["final_video"]).name,
                "path": p["final_video"],
                "thumbnail": (p.get("thumbnails") or [""])[0],
                "prompt": f"[{p.get('skill_code')}] {p.get('title')}",
                "model": "TUT VIP 7-Bước",
                "aspect": p.get("aspect", "16:9"),
                "created_at": p.get("created_at", ""),
            })
    return {"items": items, "media_tools": db.get("media_tools", [])}


# ----------------------------- Prompt Tools, Settings, Logs, Pet, MCP -----------------------------

@app.post("/api/prompt/tool")
def api_prompt_tool(req: PromptToolRequest):
    return translate_or_optimize_prompt(req.text, req.mode)


@app.get("/api/settings")
def api_get_settings():
    db = load_db()
    mcp_cfg = {
        "mcpServers": {
            "muse-studio-pro": {
                "command": sys.executable,
                "args": [str(BASE_DIR / "backend" / "mcp_server.py")],
            }
        }
    }
    return {"settings": db["settings"], "mcp_config": mcp_cfg}


@app.post("/api/settings")
def api_save_settings(payload: Dict[str, Any]):
    with _job_lock:
        db = load_db()
        db["settings"].update(payload)
        save_db(db)
    add_log("INFO", "Cài Đặt", "Đã lưu cấu hình hệ thống.")
    return {"ok": True, "settings": db["settings"]}


@app.get("/api/logs")
def api_get_logs():
    db = load_db()
    return {"logs": db.get("logs", [])}


@app.delete("/api/logs")
def api_clear_logs():
    with _job_lock:
        db = load_db()
        db["logs"] = []
        save_db(db)
    return {"ok": True}


@app.get("/api/pet/state")
def api_pet_state():
    db = load_db()
    return db.get("pet_state", {})


@app.post("/api/pet/memory")
def api_pet_add_memory(payload: Dict[str, Any]):
    txt = str(payload.get("text") or "").strip()
    if not txt:
        raise HTTPException(status_code=400, detail="Nội dung ghi nhớ trống.")
    mem = {"id": f"mem_{uuid.uuid4().hex[:6]}", "text": txt, "created_at": datetime.now().isoformat()}
    with _job_lock:
        db = load_db()
        db["pet_state"].setdefault("memories", []).insert(0, mem)
        save_db(db)
    return {"ok": True, "memory": mem, "pet_state": db["pet_state"]}


@app.delete("/api/pet/memory/{mem_id}")
def api_pet_del_memory(mem_id: str):
    with _job_lock:
        db = load_db()
        db["pet_state"]["memories"] = [m for m in db["pet_state"].get("memories", []) if m["id"] != mem_id]
        save_db(db)
    return {"ok": True, "pet_state": db["pet_state"]}


@app.post("/api/pet/session")
def api_pet_new_session(payload: Dict[str, Any] = {}):
    with _job_lock:
        db = load_db()
        ps = db["pet_state"]
        sessions = ps.setdefault("sessions", [])
        n = len(sessions) + 1
        sid = f"pet_sess_{uuid.uuid4().hex[:6]}"
        sess = {
            "id": sid,
            "title": str(payload.get("title") or f"Trò chuyện sáng tạo #{n}"),
            "created_at": datetime.now().isoformat(),
            "messages": [
                {"role": "bot", "text": f"Phiên mới #{n} đã sẵn sàng! Bạn muốn lên ý tưởng hay viết Prompt cho chủ đề gì?", "suggested_prompt": ""}
            ],
        }
        sessions.insert(0, sess)
        ps["active_session_id"] = sid
        save_db(db)
    return {"ok": True, "session": sess, "pet_state": db["pet_state"]}


@app.post("/api/pet/chat")
def api_pet_chat(req: PetChatRequest):
    msg = (req.message or "").strip()
    if not msg:
        return {"reply": "Meow! Hãy nhập ý tưởng video hoặc chủ đề để mình viết Prompt điện ảnh giúp bạn nhé!", "suggested_prompt": ""}

    db = load_db()
    ps = db.get("pet_state", {})
    mems = " | ".join(m.get("text", "") for m in ps.get("memories", [])[:5])

    sys_p = (
        "Bạn là Miu Studio — trợ lý sáng tạo AI thân thiện trong QUÂN MUSE. "
        f"Ghi nhớ phong cách của người dùng: {mems or 'Ánh sáng điện ảnh 8K, sắc nét'}. "
        "Trả lời ngắn gọn bằng tiếng Việt, và luôn kèm 1 dòng bắt đầu bằng 'PROMPT:' chứa prompt tiếng Anh điện ảnh 8K để người dùng bấm 1 chạm đẩy thẳng sang Tạo Ảnh / Tạo Video."
    )
    out, prov = call_llm(sys_p, msg)
    if out:
        m = re.search(r"PROMPT:\s*(.+)", out)
        suggested = m.group(1).strip() if m else msg
        reply = out.strip()
    else:
        style_hint = "8k cinematic lighting, sharp composition, smooth camera movement, photorealistic film grading"
        suggested = f"Cinematic scene of {msg}, {style_hint}"
        reply = (
            f"Meow! Mình đã áp dụng Sổ tay phong cách của bạn để chuyển \"{msg}\" thành Prompt chuẩn 8K:\n\n"
            f"PROMPT: {suggested}\n\n"
            "Bấm nút bên dưới để đẩy thẳng sang Tạo Ảnh, Tạo Video hoặc TUT VIP!"
        )
        prov = "Miu Offline Helper"

    # Persist chat + award +10 XP
    with _job_lock:
        db = load_db()
        ps = db["pet_state"]
        ps["xp"] = int(ps.get("xp", 0)) + 10
        ps["level"] = 1 + (ps["xp"] // 100)
        sessions = ps.setdefault("sessions", [])
        active_id = ps.get("active_session_id")
        sess = next((s for s in sessions if s["id"] == active_id), sessions[0] if sessions else None)
        if sess:
            sess["messages"].append({"role": "user", "text": msg, "suggested_prompt": ""})
            sess["messages"].append({"role": "bot", "text": reply, "suggested_prompt": suggested})
            sess["messages"] = sess["messages"][-40:]
        save_db(db)

    return {"reply": reply, "suggested_prompt": suggested, "provider": prov, "xp": ps["xp"], "level": ps["level"]}


# ----------------------------- Accounts & Pool Rotation -----------------------------

@app.post("/api/accounts/active-group")
def api_set_active_account_group(payload: Dict[str, str]):
    if not set_active_account_group(payload.get("group", "ALL")):
        raise HTTPException(422, "Không tìm thấy kho tài khoản.")
    return {"ok": True}


@app.get("/api/accounts")
def api_list_accounts(group: Optional[str] = None):
    db = load_db()
    write_account_metadata(db)
    accounts = db.get("accounts", [])
    group = group or db.get("active_account_group", "ALL")
    groups = db.get("account_groups", ["Kho Chính", "Kho Dự Phòng"])
    filtered = accounts
    if group and group != "ALL":
        if group == "UNASSIGNED":
            filtered = [a for a in accounts if not (a.get("group") or "").strip()]
        else:
            filtered = [a for a in accounts if a.get("group") == group]

    total = len(accounts)
    live = sum(1 for a in accounts if a.get("enabled", True) and a.get("status") == "LIVE")
    paused = sum(1 for a in accounts if not a.get("enabled", True) or a.get("status") == "PAUSED")
    no_proxy = sum(1 for a in accounts if (a.get("proxy") or "Trực tiếp").strip() in ("", "Trực tiếp"))
    errors = sum(1 for a in accounts if a.get("status") == "ERROR")
    checked = [a for a in accounts if a.get("status") in {"LIVE", "ERROR"}]
    avg_health = round(sum(a.get("health", 100) for a in checked) / len(checked)) if checked else None

    usage_map = get_proxy_usage_map(db)
    proto = db["settings"].get("proxy_protocol", "auto")
    max_per = max(1, int(db["settings"].get("max_accounts_per_proxy", 2)))
    now_ts = time.time()

    enriched = []
    for a in filtered:
        item = dict(a)
        provider_name = a.get("provider", "").casefold()
        item["video_api_eligible"] = bool(a.get("api_key")) and "muse" in provider_name and provider_name != "muse web"
        if a.get("provider", "").casefold() == "muse web":
            item["uid"] = (a.get("uid") or "").split("|", 1)[0].strip()
            partition = account_partition(a["id"])
            profile = BASE_DIR / "data" / "browser_profiles" / partition
            item["partition"] = partition
            item["profile_initialized"] = (profile / "Local State").is_file()
        norm = normalize_proxy(a.get("proxy"), proto)
        bound = usage_map.get(norm, []) if norm else []
        item["proxy_bound_count"] = len(bound)
        item["proxy_bound_names"] = bound
        item["proxy_max"] = max_per
        item["proxy_overloaded"] = len(bound) > max_per
        enriched.append(item)

    pool_out = []
    for px in db.get("proxy_pool", []):
        p = dict(px)
        norm = normalize_proxy(px.get("proxy"), proto)
        cd_left = max(0, int(float(px.get("cooldown_until", 0) or 0) - now_ts))
        if p.get("status") == "COOLDOWN" and cd_left == 0:
            p["status"] = "LIVE"
        p["cooldown_left_sec"] = cd_left
        p["bound_accounts"] = usage_map.get(norm, []) if norm else []
        p["max_accounts"] = max_per
        pool_out.append(p)

    return {
        "accounts": enriched,
        "active_account_group": group,
        "groups": groups,
        "primary_account_id": db.get("primary_account_id"),
        "proxy_pool": pool_out,
        "max_accounts_per_proxy": max_per,
        "stats": {
            "total": total,
            "live": live,
            "paused": paused,
            "no_proxy": no_proxy,
            "errors": errors,
            "avg_health": avg_health,
        },
    }


def _new_account(req: AccountCreateRequest):
    muse_web = req.provider.strip() == "Muse Web"
    return {
        "id": f"acc_{uuid.uuid4().hex[:8]}",
        "name": req.name.strip() or f"acc_{uuid.uuid4().hex[:4]}",
        "group": req.group.strip() or "Kho Chính",
        "provider": req.provider.strip() or "Gemini API",
        "uid": req.uid.strip(),
        "api_key": "" if muse_web else req.api_key.strip(),
        "proxy": req.proxy.strip() or "Trực tiếp",
        "status": "UNVERIFIED" if muse_web else "LIVE",
        "enabled": True,
        "single_use": req.single_use,
        "used_count": 0,
        "daily_limit": max(1, int(req.daily_limit)),
        "health": 0 if muse_web else 100,
        "note": req.note.strip(),
        "created_at": datetime.now().isoformat(),
    }



@app.post("/api/accounts")
def api_add_account(req: AccountCreateRequest):
    acc = _new_account(req)
    with _job_lock:
        db = load_db()
        if acc["group"] and acc["group"] not in db["account_groups"]:
            db["account_groups"].append(acc["group"])
        db["accounts"].insert(0, acc)
        save_db(db)
    add_log("INFO", "Tài Khoản", f"Đã thêm tài khoản {acc['name']} ({acc['provider']})")
    return {"ok": True, "account": acc}


class MuseWebBatchRequest(BaseModel):
    emails: list[str]
    group: str = "Kho Chính"


@app.post("/api/accounts/muse-web/bulk")
def add_muse_web_batch(req: MuseWebBatchRequest):
    group = req.group.strip() or "Kho Chính"
    emails = [email.strip() for email in req.emails if email.strip()]
    if not 1 <= len(emails) <= 200:
        raise HTTPException(422, "Nhập từ 1 đến 200 email mỗi lần.")
    for line, email in enumerate(emails, 1):
        if not re.fullmatch(r"[^\s@|:]+@[^\s@|:]+\.[^\s@|:]+", email) or len(email) > 254:
            raise HTTPException(422, f"Dòng {line} cần có đúng một địa chỉ email.")
    with _job_lock:
        db = load_db()
        known = {
            str(acc.get("uid") or acc.get("name") or "").casefold()
            for acc in db["accounts"] if acc.get("provider", "").casefold() == "muse web"
        }
        created = []
        for email in emails:
            if email.casefold() in known:
                continue
            known.add(email.casefold())
            created.append(_new_account(AccountCreateRequest(
                name=email, uid=email, provider="Muse Web", group=group
            )))
        if created:
            if group not in db["account_groups"]:
                db["account_groups"].append(group)
            db["accounts"][0:0] = created
            save_db(db)
    return {"created": len(created), "duplicates": len(emails) - len(created)}


@app.post("/api/accounts/bulk")
def api_bulk_accounts(req: AccountBulkRequest):
    lines = [ln.strip() for ln in (req.lines or "").splitlines() if ln.strip()]
    if not lines:
        raise HTTPException(status_code=400, detail="Vui lòng nhập ít nhất 1 dòng tài khoản.")
    added = []
    with _job_lock:
        db = load_db()
        for idx, ln in enumerate(lines, start=1):
            parts = [p.strip() for p in ln.split("|")]
            uid = parts[0]
            key_or_tok = parts[1] if len(parts) > 1 else ""
            proxy = parts[2] if len(parts) > 2 and parts[2] else "Trực tiếp"
            name = sanitize_slug(uid.split("@")[0], 22) or f"acc_{idx}"
            acc = {
                "id": f"acc_{uuid.uuid4().hex[:8]}",
                "name": name,
                "group": req.group or "Kho Chính",
                "provider": req.provider or "Gemini API",
                "uid": uid,
                "api_key": key_or_tok,
                "proxy": proxy,
                "status": "LIVE",
                "enabled": True,
                "single_use": req.single_use,
                "used_count": 0,
                "daily_limit": 100,
                "health": 100,
                "note": "Nạp hàng loạt",
                "created_at": datetime.now().isoformat(),
            }
            db["accounts"].insert(0, acc)
            added.append(acc)
        save_db(db)
    add_log("INFO", "Tài Khoản", f"Đã nạp hàng loạt {len(added)} tài khoản vào '{req.group}'")
    return {"ok": True, "added": len(added)}


@app.post("/api/accounts/import-json")
def api_import_accounts_json(payload: Dict[str, Any]):
    raw_list = payload.get("accounts") if isinstance(payload, dict) else []
    if not isinstance(raw_list, list):
        raise HTTPException(status_code=400, detail="JSON phải có trường 'accounts' dạng danh sách.")
    count = 0
    with _job_lock:
        db = load_db()
        for item in raw_list:
            if not isinstance(item, dict):
                continue
            acc = {
                "id": f"acc_{uuid.uuid4().hex[:8]}",
                "name": str(item.get("name") or f"acc_{uuid.uuid4().hex[:4]}"),
                "group": str(item.get("group") or "Kho Chính"),
                "provider": str(item.get("provider") or "Gemini API"),
                "uid": str(item.get("uid") or item.get("email") or ""),
                "api_key": str(item.get("api_key") or item.get("token") or ""),
                "proxy": str(item.get("proxy") or "Trực tiếp"),
                "status": str(item.get("status") or "LIVE"),
                "enabled": bool(item.get("enabled", True)),
                "single_use": bool(item.get("single_use", False)),
                "used_count": int(item.get("used_count", 0)),
                "daily_limit": int(item.get("daily_limit", 100)),
                "health": int(item.get("health", 100)),
                "note": str(item.get("note") or "Nhập JSON"),
                "created_at": datetime.now().isoformat(),
            }
            db["accounts"].insert(0, acc)
            count += 1
        save_db(db)
    add_log("INFO", "Tài Khoản", f"Đã nhập {count} tài khoản từ JSON.")
    return {"ok": True, "imported": count}


@app.post("/api/accounts/groups")
def api_add_account_group(req: AccountGroupRequest):
    g = req.name.strip()
    if not g:
        raise HTTPException(status_code=400, detail="Tên kho không được để trống.")
    with _job_lock:
        db = load_db()
        if g not in db["account_groups"]:
            db["account_groups"].append(g)
            save_db(db)
    return {"ok": True, "groups": db["account_groups"]}


@app.post("/api/accounts/{acc_id}/primary")
def api_set_primary_account(acc_id: str):
    with _job_lock:
        db = load_db()
        db["primary_account_id"] = acc_id
        save_db(db)
    return {"ok": True, "primary_account_id": acc_id}


@app.put("/api/accounts/{acc_id}")
def api_update_account(acc_id: str, req: AccountCreateRequest):
    with _job_lock:
        db = load_db()
        for a in db["accounts"]:
            if a["id"] == acc_id:
                a["name"] = req.name.strip() or a["name"]
                a["group"] = req.group.strip() or a["group"]
                a["provider"] = req.provider.strip() or a["provider"]
                a["uid"] = req.uid.strip()
                if a["provider"].casefold() == "muse web":
                    a["uid"] = a["uid"].split("|", 1)[0].strip()
                if a["provider"].casefold() == "muse web":
                    a["api_key"] = ""
                    a["status"] = "UNVERIFIED" if a.get("enabled", True) else "PAUSED"
                elif req.api_key.strip():
                    a["api_key"] = req.api_key.strip()
                a["proxy"] = req.proxy.strip() or "Trực tiếp"
                a["daily_limit"] = max(1, int(req.daily_limit))
                a["single_use"] = req.single_use
                save_db(db)
                add_log("INFO", "Tài Khoản", f"Đã cập nhật tài khoản {a['name']}")
                return {"ok": True, "account": a}
    raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản.")


@app.post("/api/accounts/{acc_id}/reset")
def api_reset_account_quota(acc_id: str):
    with _job_lock:
        db = load_db()
        for a in db["accounts"]:
            if a["id"] == acc_id:
                a["used_count"] = 0
                a["enabled"] = True
                a["status"] = "LIVE"
                a["health"] = 100
                save_db(db)
                return {"ok": True, "account": a}
    raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản.")


@app.post("/api/accounts/{acc_id}/toggle")
def api_toggle_account(acc_id: str):
    with _job_lock:
        db = load_db()
        for a in db["accounts"]:
            if a["id"] == acc_id:
                a["enabled"] = not a.get("enabled", True)
                a["status"] = ("UNVERIFIED" if a.get("provider", "").casefold() == "muse web" else "LIVE") if a["enabled"] else "PAUSED"
                save_db(db)
                return {"ok": True, "account": a}
    raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản.")


def _verify_single_account(a: Dict[str, Any]) -> None:
    import httpx
    prov = (a.get("provider") or "").lower()
    if prov == "muse web":
        a["status"] = "UNVERIFIED" if a.get("enabled", True) else "PAUSED"
        return
    key = (a.get("api_key") or "").strip()
    acc_proxy = get_active_proxy(a.get("proxy"))
    if "pollinations" in prov or "edge-tts" in prov or "offline" in prov:
        a["status"] = "LIVE" if a.get("enabled", True) else "PAUSED"
        a["health"] = 100
        return
    if not key:
        a["status"] = "LIVE" if a.get("enabled", True) else "PAUSED"
        a["health"] = 85
        return
    try:
        db = load_db()
        with httpx.Client(proxy=acc_proxy, timeout=8.0) as client:
            if "gemini" in prov:
                r = client.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={key}")
                ok = r.status_code == 200
            elif "openai" in prov:
                r = client.get("https://api.openai.com/v1/models", headers={"Authorization": f"Bearer {key}"})
                ok = r.status_code == 200
            elif "muse" in prov or "openrouter" in prov or "byteplus" in prov:
                base_url = (db["settings"].get("muse_api_base_url") or "https://openrouter.ai/api/v1").rstrip("/")
                r = client.get(f"{base_url}/models", headers={"Authorization": f"Bearer {key}"})
                ok = r.status_code == 200
            elif "anthropic" in prov or "claude" in prov:
                r = client.get("https://api.anthropic.com/v1/models", headers={"x-api-key": key, "anthropic-version": "2023-06-01"})
                ok = r.status_code == 200
            else:
                ok = len(key) >= 8
        a["status"] = ("LIVE" if a.get("enabled", True) else "PAUSED") if ok else "ERROR"
        a["health"] = 100 if ok else 20
    except Exception:
        a["status"] = "ERROR"
        a["health"] = 30


@app.post("/api/accounts/{acc_id}/check")
def api_check_account(acc_id: str):
    with _job_lock:
        db = load_db()
        for a in db["accounts"]:
            if a["id"] == acc_id:
                _verify_single_account(a)
                save_db(db)
                return {"ok": True, "account": a}
    raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản.")


@app.post("/api/accounts/check-all")
def api_check_all_accounts():
    with _job_lock:
        db = load_db()
        for a in db["accounts"]:
            _verify_single_account(a)
        save_db(db)
    add_log("INFO", "Tài Khoản", f"Đã kiểm tra LIVE toàn bộ {len(db['accounts'])} tài khoản.")
    return {"ok": True, "checked": len(db["accounts"])}


def muse_web_proxy_args(raw: str, protocol: str) -> tuple[list[str], bool]:
    proxy_url = normalize_proxy(raw, protocol)
    if proxy_url is None:
        return ["--no-proxy-server"], False
    try:
        proxy = urlsplit(proxy_url)
        if not proxy.hostname or not proxy.port or proxy.path or proxy.query or proxy.fragment:
            raise ValueError()
    except ValueError:
        raise HTTPException(422, "Proxy của hồ sơ Muse không hợp lệ.") from None
    requires_auth = proxy.username is not None or proxy.password is not None
    scheme = "socks5" if proxy.scheme == "socks5h" else proxy.scheme
    if requires_auth and scheme == "socks5":
        raise HTTPException(422, "Hồ sơ Web hỗ trợ xác thực cho proxy HTTP/HTTPS. Hãy chọn đúng giao thức của proxy.")
    if requires_auth and (not proxy.username or not proxy.password):
        raise HTTPException(422, "Proxy xác thực cần có cả tên đăng nhập và mật khẩu.")
    host = f"[{proxy.hostname}]" if ":" in proxy.hostname else proxy.hostname
    return [f"--proxy-server={scheme}://{host}:{proxy.port}", "--disable-quic"], requires_auth


_MUSE_EMAIL_AUTOFILL = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$profile = $env:QMG_AUTOFILL_PROFILE
$email = $env:QMG_AUTOFILL_EMAIL
$browser = $env:QMG_AUTOFILL_BROWSER
$processName = [IO.Path]::GetFileName($browser)
$dirArg = '--user-data-dir=' + $profile
$dirPattern = '(?:^|\s)"?' + [regex]::Escape($dirArg) + '(?:"|\s|$)'
$desktop = [Windows.Automation.AutomationElement]::RootElement
$children = [Windows.Automation.TreeScope]::Children
$descendants = [Windows.Automation.TreeScope]::Descendants
$all = [Windows.Automation.Condition]::TrueCondition
$deadline = [DateTime]::UtcNow.AddSeconds(90)
do {
    $ids = @(Get-CimInstance Win32_Process -Filter "Name='$processName'" |
        Where-Object { $_.ExecutablePath -eq $browser -and $_.CommandLine -match $dirPattern -and $_.CommandLine -notmatch '--type=' } |
        ForEach-Object { [int]$_.ProcessId })
    foreach ($window in $desktop.FindAll($children, $all)) {
        if ($window.Current.ProcessId -notin $ids) { continue }
        $documentCondition = [Windows.Automation.PropertyCondition]::new(
            [Windows.Automation.AutomationElement]::ControlTypeProperty,
            [Windows.Automation.ControlType]::Document)
        foreach ($document in $window.FindAll($descendants, $documentCondition)) {
            $pattern = $null
            if (!$document.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern, [ref]$pattern)) { continue }
            if ($pattern.Current.Value -notmatch '^https://muse\.ai/?$') { continue }
            $editCondition = [Windows.Automation.PropertyCondition]::new(
                [Windows.Automation.AutomationElement]::ControlTypeProperty,
                [Windows.Automation.ControlType]::Edit)
            foreach ($inputBox in $document.FindAll($descendants, $editCondition)) {
                if ($inputBox.Current.Name -notmatch '(?i)mobile number or email|số di động hoặc email|số điện thoại hoặc email') { continue }
                if (!$inputBox.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern, [ref]$pattern)) { continue }
                if (!$pattern.Current.IsReadOnly -and !$pattern.Current.Value) { $pattern.SetValue($email) }
                exit 0
            }
        }
    }
    Start-Sleep -Milliseconds 700
} while ([DateTime]::UtcNow -lt $deadline)
"""


def schedule_muse_email_autofill(browser: str, profile_dir: Path, email: str) -> None:
    if os.name != "nt" or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        return
    import base64
    command = base64.b64encode(_MUSE_EMAIL_AUTOFILL.encode("utf-16-le")).decode("ascii")
    try:
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", command],
            env={
                **os.environ,
                "QMG_AUTOFILL_BROWSER": browser,
                "QMG_AUTOFILL_PROFILE": str(profile_dir),
                "QMG_AUTOFILL_EMAIL": email,
            },
            creationflags=subprocess.CREATE_NO_WINDOW,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        add_log("WARN", "Tài Khoản", "Không khởi động được bộ điền email. Dùng nút sao chép email.")


@app.post("/api/accounts/{acc_id}/open-web")
def api_open_account_web(acc_id: str, payload: Dict[str, Any] = {}):
    """Open a clean, isolated visible browser profile window for the user to sign in manually."""
    db = load_db()
    acc = next((a for a in db.get("accounts", []) if a["id"] == acc_id), None)
    if not acc:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản.")

    prov = (acc.get("provider") or "").lower()
    default_url = "https://openrouter.ai/keys"
    if "gemini" in prov:
        default_url = "https://aistudio.google.com/apikey"
    elif "openai" in prov:
        default_url = "https://platform.openai.com/api-keys"
    elif "anthropic" in prov or "claude" in prov:
        default_url = "https://console.anthropic.com/"
    elif "eleven" in prov:
        default_url = "https://elevenlabs.io/"

    url = "https://muse.ai/" if prov == "muse web" else str(payload.get("url") or default_url).strip()
    webmail = payload.get("webmail")
    companion = payload.get("companion_webmail")
    mail_address = webmail or companion
    if mail_address:
        if prov != "muse web" or not isinstance(mail_address, str):
            raise HTTPException(422, "Chọn một hồ sơ Muse Web để mở hộp thư.")
        mail_address = mail_address.strip()
        try:
            address = urlsplit(mail_address)
            if (
                address.scheme != "https" or not address.hostname
                or address.username is not None or address.password is not None
                or address.query or address.fragment or re.search(r"\s", mail_address)
            ):
                raise ValueError()
        except ValueError:
            raise HTTPException(422, "Nhập địa chỉ HTTPS của trang đăng nhập hộp thư, không kèm mã hoặc khóa.") from None
        if webmail:
            url = mail_address
    browser_urls = [url, mail_address] if companion and not webmail else [url]
    proxy_args, proxy_auth = [], False
    if prov == "muse web":
        proxy_args, proxy_auth = muse_web_proxy_args(
            acc.get("proxy", ""), db["settings"].get("proxy_protocol", "auto")
        )
    profile_dir = BASE_DIR / "data" / "browser_profiles" / account_partition(acc["id"])
    profile_dir.mkdir(parents=True, exist_ok=True)

    browsers = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    preference = profile_dir / "qmg-browser.json"
    with _job_lock:
        try:
            pinned = json.loads(preference.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pinned = {}
        browser = pinned.get("browser")
        if browser and (browser not in browsers or not Path(browser).is_file()):
            raise HTTPException(409, "Trình duyệt của hồ sơ này không còn ở đường dẫn đã lưu.")
        if not browser:
            browser = next((candidate for candidate in browsers if Path(candidate).is_file()), None)
        if browser:
            profile = pinned.get("profile")
            if not profile:
                try:
                    state = json.loads((profile_dir / "Local State").read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    state = {}
                last_used = state.get("profile", {}).get("last_used", "Default")
                profile = last_used if re.fullmatch(r"Default|Profile [0-9]+", str(last_used)) else "Default"
            subprocess.Popen([
                browser,
                f"--user-data-dir={profile_dir}",
                f"--profile-directory={profile}",
                "--no-first-run",
                *proxy_args,
                *browser_urls,
            ])
            if prov == "muse web" and not webmail:
                schedule_muse_email_autofill(browser, profile_dir, (acc.get("uid") or acc.get("name") or "").split("|", 1)[0].strip())
            if not pinned:
                preference.write_text(json.dumps({"browser": browser, "profile": profile}), encoding="utf-8")
            add_log("INFO", "Tài Khoản", f"Đã mở {'hộp thư' if webmail else 'trình duyệt'} cho {acc['name']}")
            return {"ok": True, "url": url, "profile_dir": str(profile_dir), "proxy_auth": proxy_auth}

    raise HTTPException(status_code=500, detail="Không tìm thấy Edge hoặc Chrome trên máy.")


@app.post("/api/accounts/{acc_id}/swap-proxy")
def api_swap_account_proxy(acc_id: str):
    res = swap_account_proxy(acc_id, reason="manual_swap")
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Không thể đổi Proxy"))
    return res


@app.post("/api/proxies/bulk")
def api_bulk_add_proxies(payload: Dict[str, Any]):
    lines = [ln.strip() for ln in str(payload.get("lines") or "").splitlines() if ln.strip()]
    if not lines:
        raise HTTPException(status_code=400, detail="Vui lòng dán ít nhất 1 Proxy.")
    added = 0
    with _job_lock:
        db = load_db()
        proto = db["settings"].get("proxy_protocol", "auto")
        pool = db.setdefault("proxy_pool", [])
        existing_norms = {normalize_proxy(x.get("proxy"), proto) for x in pool}
        for ln in lines:
            norm = normalize_proxy(ln, proto)
            if norm and norm not in existing_norms:
                pool.append({"id": f"px_{uuid.uuid4().hex[:6]}", "proxy": ln, "status": "LIVE", "fail_count": 0, "cooldown_until": 0})
                existing_norms.add(norm)
                added += 1
        save_db(db)
    add_log("INFO", "Proxy Pool", f"Đã nạp {added} Proxy mới vào Kho Proxy.")
    return {"ok": True, "added": added}


@app.post("/api/proxies/auto-assign")
def api_auto_assign_proxies():
    """Automatically bind free proxies (< max_accounts_per_proxy & LIVE) to accounts without a proxy."""
    assigned = 0
    with _job_lock:
        db = load_db()
        proto = db["settings"].get("proxy_protocol", "auto")
        for a in db.get("accounts", []):
            if not normalize_proxy(a.get("proxy"), proto):
                px = pick_free_proxy_from_pool(db)
                if px:
                    a["proxy"] = px
                    assigned += 1
        save_db(db)
    add_log("INFO", "Proxy Pool", f"Đã tự gắn Proxy cho {assigned} tài khoản (tối đa {db['settings'].get('max_accounts_per_proxy', 2)} nick/proxy).")
    return {"ok": True, "assigned": assigned}


@app.delete("/api/proxies/{px_id}")
def api_delete_proxy(px_id: str):
    with _job_lock:
        db = load_db()
        db["proxy_pool"] = [x for x in db.get("proxy_pool", []) if x["id"] != px_id]
        save_db(db)
    return {"ok": True}


@app.delete("/api/accounts/{acc_id}")
def api_delete_account(acc_id: str):
    with _job_lock:
        db = load_db()
        db["accounts"] = [a for a in db["accounts"] if a["id"] != acc_id]
        save_db(db)
    return {"ok": True}


_update_lock = threading.Lock()


@app.get("/api/update/status")
def update_status():
    return JSONResponse({"version": app.version}, headers={"Cache-Control": "no-store"})


@app.post("/api/update")
def update_app(request: Request):
    origin = request.headers.get("origin")
    host = request.headers.get("host", "")
    if (
        not host.startswith("127.0.0.1:")
        or origin != f"http://{host}"
        or request.headers.get("sec-fetch-site") not in (None, "same-origin")
    ):
        raise HTTPException(403, "Chi cap nhat tu cua so QUÂN MUSE.")
    restart = getattr(app.state, "restart_after_update", None)
    if restart is None:
        raise HTTPException(409, "Hay mo QUÂN MUSE bang RUN_MUSE_STUDIO.bat.")
    if not _update_lock.acquire(blocking=False):
        raise HTTPException(409, "Dang cap nhat.")
    try:
        if getattr(app.state, "update_pending", False):
            raise HTTPException(409, "Ung dung dang khoi dong lai.")
        files = updater.stage_update()
        if files is None:
            return {"updated": False, "version": app.version}
        with _job_lock:
            db = load_db()
            if any(item.get("status") in {"RUNNING", "QUEUED", "PENDING"}
                   for key in ("jobs", "projects") for item in db.get(key, [])):
                raise HTTPException(409, "Hay doi cac tac vu hien tai chay xong.")
            updater.install(files)
            app.state.update_pending = True
        restart()
        version = ".".join(map(str, updater.read_version(files[updater.VERSION_FILE])))
        return {"updated": True, "version": version}
    except (OSError, ValueError, KeyError, SyntaxError, updater.zipfile.BadZipFile) as error:
        raise HTTPException(502, f"Cap nhat that bai: {error}") from error
    finally:
        _update_lock.release()
