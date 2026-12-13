"""AI Script, Prompt Optimizer, Image Generator (Gemini / OpenAI / Pollinations / Glass Motion Card), & Thumbnail Generator."""
import base64
import hashlib
import io
import json
import math
import random
import re
import textwrap
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .config import add_log, get_active_proxy, get_api_key, load_db, mark_proxy_cooldown, pick_account_for_provider, reserve_muse_api_account, is_muse_account_quota_error
from .ffmpeg_engine import aspect_to_dimensions
from .skills_22 import get_skill_by_id


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = (
        [
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            r"C:\Windows\Fonts\tahomabd.ttf",
        ]
        if bold
        else [
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\arial.ttf",
            r"C:\Windows\Fonts\tahoma.ttf",
        ]
    )
    for fp in candidates:
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def expand_character_tags(prompt: str) -> Tuple[str, List[str], List[Path], Optional[int]]:
    """Expand @tag references in prompt using saved Character Packs.
    Returns (expanded_prompt, matched_tags, ref_images, locked_seed).
    """
    db = load_db()
    chars = db.get("characters", [])
    matched_tags: List[str] = []
    ref_images: List[Path] = []
    locked_seed: Optional[int] = None
    expanded = prompt
    for c in chars:
        tag = c.get("tag") or f"@{c.get('name', '')}"
        if tag and tag.lower() in prompt.lower():
            matched_tags.append(tag)
            desc = (c.get("description") or "").strip()
            if desc:
                expanded = re.sub(
                    re.escape(tag),
                    f"{c.get('name')} ({desc}, consistent character appearance, same face and outfit)",
                    expanded,
                    flags=re.IGNORECASE,
                )
            if locked_seed is None:
                c_seed = c.get("consistency_seed")
                if not c_seed:
                    c_seed = int(hashlib.md5(tag.lower().encode("utf-8")).hexdigest()[:6], 16)
                locked_seed = int(c_seed)
            for img in c.get("images", []):
                p = Path(img)
                if p.exists():
                    ref_images.append(p)
    return expanded, matched_tags, ref_images, locked_seed


def _hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return (59, 130, 246)
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore


def render_glass_motion_card(
    prompt: str,
    output_png: Path,
    aspect: str = "16:9",
    resolution: str = "1080p",
    title: str = "",
    subtitle: str = "",
    accent_hex: str = "#3b82f6",
    scene_index: int = 1,
    ref_image: Optional[Path] = None,
) -> Path:
    """Render a crisp 2K/HD glassmorphism editorial/cinematic card locally (100% offline capable)."""
    output_png.parent.mkdir(parents=True, exist_ok=True)
    w, h = aspect_to_dimensions(aspect, resolution)
    ar, ag, ab = _hex_to_rgb(accent_hex)

    # Deterministic vibrant dark cinematic gradient based on prompt hash
    seed = int(hashlib.md5(f"{prompt}_{scene_index}".encode("utf-8")).hexdigest()[:8], 16)
    rng = random.Random(seed)

    base = Image.new("RGB", (w, h), (10, 14, 24))
    draw = ImageDraw.Draw(base)

    # Vertical deep gradient
    top_c = (10 + (seed % 14), 15 + ((seed >> 4) % 16), 28 + ((seed >> 8) % 24))
    bot_c = (6, 9, 18)
    for y in range(h):
        t = y / max(1, h - 1)
        r = int(top_c[0] * (1 - t) + bot_c[0] * t)
        g = int(top_c[1] * (1 - t) + bot_c[1] * t)
        b = int(top_c[2] * (1 - t) + bot_c[2] * t)
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    # Glowing ambient orbs
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    for _ in range(3):
        cx = rng.randint(int(w * 0.1), int(w * 0.9))
        cy = rng.randint(int(h * 0.1), int(h * 0.85))
        rad = rng.randint(int(min(w, h) * 0.22), int(min(w, h) * 0.45))
        gdraw.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=(ar, ag, ab, 68))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=max(24, min(w, h) // 14)))
    base = Image.alpha_composite(base.convert("RGBA"), glow)

    # Subtle tech grid overlay
    grid = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gr = ImageDraw.Draw(grid)
    step = max(48, min(w, h) // 16)
    for x in range(0, w, step):
        gr.line([(x, 0), (x, h)], fill=(255, 255, 255, 11), width=1)
    for y in range(0, h, step):
        gr.line([(0, y), (w, y)], fill=(255, 255, 255, 11), width=1)
    base = Image.alpha_composite(base, grid)

    # Optional reference image blended in right/top area
    if ref_image and ref_image.exists():
        try:
            ref = Image.open(ref_image).convert("RGBA")
            box_w = int(w * 0.36) if w >= h else int(w * 0.72)
            box_h = int(h * 0.62) if w >= h else int(h * 0.36)
            ref.thumbnail((box_w, box_h), Image.Resampling.LANCZOS)
            rx = w - ref.width - int(w * 0.06) if w >= h else (w - ref.width) // 2
            ry = (h - ref.height) // 2 if w >= h else int(h * 0.10)
            base.alpha_composite(ref, (rx, ry))
        except Exception:
            pass

    # Glassmorphism floating card
    card_margin_x = int(w * 0.07)
    card_w = int(w * 0.52) if (ref_image and ref_image.exists() and w >= h) else (w - card_margin_x * 2)
    card_h = int(h * 0.56) if w >= h else int(h * 0.44)
    card_x = card_margin_x
    card_y = (h - card_h) // 2 if w >= h else int(h * 0.48)

    card_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cdraw = ImageDraw.Draw(card_layer)
    radius = max(20, min(w, h) // 36)
    cdraw.rounded_rectangle(
        [card_x, card_y, card_x + card_w, card_y + card_h],
        radius=radius,
        fill=(18, 25, 42, 188),
        outline=(ar, ag, ab, 155),
        width=3,
    )
    # Top accent pill
    pill_w = min(280, card_w // 2)
    pill_h = max(36, int(h * 0.042))
    cdraw.rounded_rectangle(
        [card_x + 36, card_y + 32, card_x + 36 + pill_w, card_y + 32 + pill_h],
        radius=pill_h // 2,
        fill=(ar, ag, ab, 225),
    )
    base = Image.alpha_composite(base, card_layer)

    tdraw = ImageDraw.Draw(base)
    badge_font = _load_font(max(18, int(pill_h * 0.52)), bold=True)
    title_font = _load_font(max(30, int(min(w, h) * 0.048)), bold=True)
    body_font = _load_font(max(20, int(min(w, h) * 0.027)), bold=False)

    badge_txt = f"SCENE {scene_index:02d} · MUSE STUDIO"
    tdraw.text((card_x + 54, card_y + 32 + int(pill_h * 0.2)), badge_txt, font=badge_font, fill=(255, 255, 255, 255))

    main_title = (title or prompt).strip()
    wrap_chars = max(18, int(card_w / max(18, title_font.size * 0.56)))
    title_lines = textwrap.wrap(main_title, width=wrap_chars)[:3]
    ty = card_y + 32 + pill_h + 28
    for line in title_lines:
        tdraw.text((card_x + 36, ty), line, font=title_font, fill=(248, 250, 252, 255))
        ty += int(title_font.size * 1.28)

    sub_txt = (subtitle or prompt).strip()
    if sub_txt and sub_txt != main_title:
        sub_wrap = max(24, int(card_w / max(14, body_font.size * 0.52)))
        sub_lines = textwrap.wrap(sub_txt, width=sub_wrap)[:4]
        ty += 16
        for line in sub_lines:
            tdraw.text((card_x + 36, ty), line, font=body_font, fill=(203, 213, 225, 235))
            ty += int(body_font.size * 1.35)

    # Bottom progress bar decoration
    bar_y = card_y + card_h - 26
    tdraw.rounded_rectangle([card_x + 36, bar_y, card_x + card_w - 36, bar_y + 6], radius=3, fill=(255, 255, 255, 35))
    tdraw.rounded_rectangle([card_x + 36, bar_y, card_x + 36 + int((card_w - 72) * min(1.0, 0.25 + scene_index * 0.14)), bar_y + 6], radius=3, fill=(ar, ag, ab, 240))

    base.convert("RGB").save(output_png, format="PNG")
    return output_png


def generate_image(
    prompt: str,
    output_png: Path,
    aspect: str = "16:9",
    quality: str = "2K",
    provider: str = "auto",
    accent_hex: str = "#3b82f6",
    scene_index: int = 1,
    card_title: str = "",
    card_subtitle: str = "",
    ref_images: Optional[List[Path]] = None,
) -> Dict[str, Any]:
    """Generate a real image via Gemini / OpenAI / Pollinations, with automatic Glass Motion Card fallback."""
    output_png.parent.mkdir(parents=True, exist_ok=True)
    expanded_prompt, tags, char_refs, locked_seed = expand_character_tags(prompt)
    all_refs = list(ref_images or []) + char_refs
    first_ref = all_refs[0] if all_refs else None

    w, h = aspect_to_dimensions(aspect, "1080p" if quality in ("2K", "4K", "1080p") else "720p")
    db = load_db()
    pref = provider if provider and provider != "auto" else db["settings"].get("image_provider", "auto")

    # 1. Explicit Motion Card mode
    if pref == "motion-card":
        render_glass_motion_card(
            prompt=prompt,
            output_png=output_png,
            aspect=aspect,
            resolution="1080p",
            title=card_title or prompt[:70],
            subtitle=card_subtitle or expanded_prompt[:140],
            accent_hex=accent_hex,
            scene_index=scene_index,
            ref_image=first_ref,
        )
        return {"path": str(output_png), "provider": "Motion Card 2D", "width": w, "height": h, "tags": tags}

    # 1.5. Muse / Seedream 4.0 (Official OpenAI-compatible Gateway: Meta API / OpenRouter / BytePlus)
    if pref in ("auto", "muse", "seedream"):
        attempted_keys = set()
        while True:
            with reserve_muse_api_account(attempted_keys) as reservation:
                muse_key, muse_acc, muse_px = (reservation[k] for k in ("key", "name", "proxy"))
                if not muse_key:
                    break
                if muse_key:
                    try:
                        base_url = (db["settings"].get("muse_api_base_url") or "https://openrouter.ai/api/v1").rstrip("/")
                        size_str = "1920x1080" if aspect == "16:9" else ("1080x1920" if aspect == "9:16" else "1024x1024")
                        with httpx.Client(proxy=muse_px, timeout=60.0) as client:
                            r = client.post(
                                f"{base_url}/images/generations",
                                headers={"Authorization": f"Bearer {muse_key}", "Content-Type": "application/json"},
                                json={"model": "seedream-4-0", "prompt": expanded_prompt, "n": 1, "size": size_str},
                            )
                            if r.status_code in (403, 429) and muse_px:
                                mark_proxy_cooldown(muse_px, reason=f"HTTP {r.status_code}")
                            if db["settings"].get("auto_switch_on_quota", True) and is_muse_account_quota_error(r):
                                attempted_keys.add(muse_key)
                                continue
                            if r.status_code == 200:
                                item = r.json()["data"][0]
                                if item.get("b64_json"):
                                    img = Image.open(io.BytesIO(base64.b64decode(item["b64_json"]))).convert("RGB")
                                elif item.get("url"):
                                    img_r = client.get(item["url"])
                                    img = Image.open(io.BytesIO(img_r.content)).convert("RGB")
                                else:
                                    raise RuntimeError("No image data returned")
                                img.save(output_png, format="PNG")
                                reservation["saved"] = True
                                return {"path": str(output_png), "provider": "Muse / Seedream 4.0 API", "account_name": muse_acc, "proxy_used": "Proxy" if muse_px else "Direct IP", "width": img.width, "height": img.height, "tags": tags}
                    except Exception as e:
                        if muse_px:
                            mark_proxy_cooldown(muse_px, reason="network_error")
                        add_log("WARN", "ImageAI", f"Muse/Seedream 4.0 API fallback: {e}")
            break

    # 2. Gemini Multimodal Image Generation (with reference image lock!) or Imagen 3
    gemini_key, gem_acc, gem_px = pick_account_for_provider("gemini_api_key", "GEMINI_API_KEY")
    if pref in ("auto", "gemini") and gemini_key:
        if first_ref and first_ref.exists():
            try:
                ref_b64 = base64.b64encode(first_ref.read_bytes()).decode("ascii")
                mime = "image/jpeg" if first_ref.suffix.lower() in (".jpg", ".jpeg") else "image/png"
                url_mm = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash-exp-image-generation:generateContent?key={gemini_key}"
                payload_mm = {
                    "contents": [{
                        "parts": [
                            {"inlineData": {"mimeType": mime, "data": ref_b64}},
                            {"text": f"Keep the EXACT same character face, hair, and outfit from the reference image. Generate a {aspect} cinematic scene: {expanded_prompt}"},
                        ]
                    }],
                    "generationConfig": {"responseModalities": ["IMAGE", "TEXT"]},
                }
                with httpx.Client(proxy=gem_px, timeout=55.0) as client:
                    r = client.post(url_mm, json=payload_mm)
                    if r.status_code in (403, 429) and gem_px:
                        mark_proxy_cooldown(gem_px, reason=f"HTTP {r.status_code}")
                    if r.status_code == 200:
                        for part in r.json().get("candidates", [{}])[0].get("content", {}).get("parts", []):
                            if "inlineData" in part:
                                b64 = part["inlineData"]["data"]
                                img = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")
                                img.save(output_png, format="PNG")
                                return {"path": str(output_png), "provider": "Gemini Ref-Lock (@tag)", "account_name": gem_acc, "proxy_used": "Proxy" if gem_px else "Direct IP", "width": img.width, "height": img.height, "tags": tags}
            except Exception as e:
                add_log("WARN", "ImageAI", f"Gemini Ref-Lock fallback: {e}")

        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/imagen-3.0-generate-002:predict?key={gemini_key}"
            payload = {
                "instances": [{"prompt": expanded_prompt}],
                "parameters": {"sampleCount": 1, "aspectRatio": aspect if aspect in ("16:9", "9:16", "1:1", "4:3", "3:4") else "16:9"},
            }
            with httpx.Client(proxy=gem_px, timeout=45.0) as client:
                r = client.post(url, json=payload)
                if r.status_code == 200:
                    b64 = r.json()["predictions"][0]["bytesBase64Encoded"]
                    img = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")
                    img.save(output_png, format="PNG")
                    return {"path": str(output_png), "provider": "Gemini Imagen 3", "account_name": gem_acc, "proxy_used": "Proxy" if gem_px else "Direct IP", "width": img.width, "height": img.height, "tags": tags}
        except Exception as e:
            add_log("WARN", "ImageAI", f"Gemini Imagen fallback: {e}")

    # 3. OpenAI DALL-E 3 (if key set)
    openai_key = get_api_key("openai_api_key", "OPENAI_API_KEY")
    if pref in ("auto", "openai") and openai_key:
        try:
            size_str = "1792x1024" if aspect in ("16:9", "21:9", "4:3") else ("1024x1792" if aspect in ("9:16", "3:4") else "1024x1024")
            with httpx.Client(proxy=get_active_proxy(), timeout=45.0) as client:
                r = client.post(
                    "https://api.openai.com/v1/images/generations",
                    headers={"Authorization": f"Bearer {openai_key}"},
                    json={"model": "dall-e-3", "prompt": expanded_prompt, "n": 1, "size": size_str, "response_format": "b64_json"},
                )
                if r.status_code == 200:
                    b64 = r.json()["data"][0]["b64_json"]
                    img = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")
                    img.save(output_png, format="PNG")
                    return {"path": str(output_png), "provider": "OpenAI DALL-E 3", "width": img.width, "height": img.height, "tags": tags}
        except Exception as e:
            add_log("WARN", "ImageAI", f"OpenAI DALL-E fallback: {e}")

    # 4. Pollinations AI (free, 0 API key) — uses deterministic @tag seed for character consistency!
    if pref in ("auto", "pollinations"):
        try:
            pw = min(1280, w)
            ph = min(1280, h)
            seed = locked_seed if locked_seed is not None else random.randint(1, 999999)
            q = urllib.parse.quote(expanded_prompt[:450], safe="")
            url = f"https://image.pollinations.ai/prompt/{q}?width={pw}&height={ph}&seed={seed}&nologo=true"
            with httpx.Client(proxy=get_active_proxy(), timeout=35.0, follow_redirects=True) as client:
                r = client.get(url)
                if r.status_code == 200 and r.headers.get("content-type", "").startswith("image"):
                    img = Image.open(io.BytesIO(r.content)).convert("RGB")
                    img.save(output_png, format="PNG")
                    prov_lbl = f"Pollinations AI (Lock #{seed})" if locked_seed is not None else "Pollinations AI (Free)"
                    return {"path": str(output_png), "provider": prov_lbl, "width": img.width, "height": img.height, "tags": tags}
        except Exception as e:
            add_log("WARN", "ImageAI", f"Pollinations không khả dụng, chuyển sang Glass Motion Card: {e}")

    # 5. Built-in Offline Glass Motion Card fallback (always succeeds!)
    render_glass_motion_card(
        prompt=prompt,
        output_png=output_png,
        aspect=aspect,
        resolution="1080p",
        title=card_title or prompt[:70],
        subtitle=card_subtitle or expanded_prompt[:140],
        accent_hex=accent_hex,
        scene_index=scene_index,
        ref_image=first_ref,
    )
    return {"path": str(output_png), "provider": "Glass Motion Card 2D", "width": w, "height": h, "tags": tags}


def generate_thumbnails_3(
    title: str,
    skill_name: str,
    accent_hex: str,
    output_dir: Path,
    base_image: Optional[Path] = None,
) -> List[str]:
    """Generate 3 distinct 1920x1080 YouTube Thumbnail variants."""
    output_dir.mkdir(parents=True, exist_ok=True)
    variants = [
        ("thumb_1_bold.png", "#f59e0b", "BÍ MẬT ÍT AI BIẾT"),
        ("thumb_2_neon.png", accent_hex, skill_name.upper()[:24]),
        ("thumb_3_clean.png", "#ef4444", "XEM NGAY TRƯỚC KHI QUÁ MUỘN"),
    ]
    paths: List[str] = []
    for idx, (fname, color, badge) in enumerate(variants, start=1):
        out = output_dir / fname
        render_glass_motion_card(
            prompt=title,
            output_png=out,
            aspect="16:9",
            resolution="1080p",
            title=title.upper()[:64],
            subtitle=badge,
            accent_hex=color,
            scene_index=idx,
            ref_image=base_image,
        )
        paths.append(str(out))
    return paths


def call_llm(system_prompt: str, user_prompt: str) -> Tuple[Optional[str], str]:
    """Call configured LLM (Gemini / OpenAI / Anthropic / Ollama). Returns (text_or_None, provider_name)."""
    db = load_db()
    pref = db["settings"].get("llm_provider", "auto")

    # 0. Muse Spark (Official Meta Model API / OpenRouter Gateway)
    muse_key = get_api_key("muse_api_key", "MUSE_API_KEY")
    if pref in ("auto", "muse") and muse_key:
        try:
            base_url = (db["settings"].get("muse_api_base_url") or "https://api.meta.ai/v1").rstrip("/")
            with httpx.Client(proxy=get_active_proxy(), timeout=45.0) as client:
                r = client.post(
                    f"{base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {muse_key}"},
                    json={
                        "model": "meta/muse-spark-open",
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    },
                )
                if r.status_code == 200:
                    return r.json()["choices"][0]["message"]["content"], "Muse Spark API"
        except Exception as e:
            add_log("WARN", "LLM", f"Muse Spark API lỗi: {e}")

    gemini_key = get_api_key("gemini_api_key", "GEMINI_API_KEY")
    if pref in ("auto", "gemini") and gemini_key:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={gemini_key}"
            body = {
                "system_instruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                "generationConfig": {"temperature": 0.7},
            }
            with httpx.Client(proxy=get_active_proxy(), timeout=45.0) as client:
                r = client.post(url, json=body)
                if r.status_code == 200:
                    text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                    return text, "Gemini 2.0 Flash"
        except Exception as e:
            add_log("WARN", "LLM", f"Gemini API lỗi: {e}")

    openai_key = get_api_key("openai_api_key", "OPENAI_API_KEY")
    if pref in ("auto", "openai") and openai_key:
        try:
            with httpx.Client(proxy=get_active_proxy(), timeout=45.0) as client:
                r = client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {openai_key}"},
                    json={
                        "model": "gpt-4o-mini",
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    },
                )
                if r.status_code == 200:
                    return r.json()["choices"][0]["message"]["content"], "OpenAI GPT-4o-mini"
        except Exception as e:
            add_log("WARN", "LLM", f"OpenAI API lỗi: {e}")

    anthropic_key = get_api_key("anthropic_api_key", "ANTHROPIC_API_KEY")
    if pref in ("auto", "anthropic") and anthropic_key:
        try:
            with httpx.Client(proxy=get_active_proxy(), timeout=45.0) as client:
                r = client.post(
                    "https://api.anthropic.com/v1/messages",
                    headers={
                        "x-api-key": anthropic_key,
                        "anthropic-version": "2023-06-01",
                        "content-type": "application/json",
                    },
                    json={
                        "model": "claude-3-5-haiku-latest",
                        "max_tokens": 2048,
                        "system": system_prompt,
                        "messages": [{"role": "user", "content": user_prompt}],
                    },
                )
                if r.status_code == 200:
                    return r.json()["content"][0]["text"], "Claude 3.5 Haiku"
        except Exception as e:
            add_log("WARN", "LLM", f"Anthropic API lỗi: {e}")

    if pref == "ollama":
        try:
            base_url = db["settings"].get("ollama_url", "http://127.0.0.1:11434").rstrip("/")
            model = db["settings"].get("ollama_model", "qwen2.5:7b")
            with httpx.Client(timeout=45.0) as client:
                r = client.post(
                    f"{base_url}/api/chat",
                    json={
                        "model": model,
                        "stream": False,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    },
                )
                if r.status_code == 200:
                    return r.json()["message"]["content"], f"Ollama ({model})"
        except Exception as e:
            add_log("WARN", "LLM", f"Ollama lỗi: {e}")

    return None, "Offline Skill Engine"


def generate_skill_blueprint(
    skill_id: str,
    topic: str,
    num_scenes: int = 5,
    language: str = "vi",
    character_tag: str = "",
) -> Dict[str, Any]:
    """Generate structured Title, Description, 20 SEO Tags, and N scenes (narration + visual prompt)."""
    skill = get_skill_by_id(skill_id)
    topic_clean = (topic or "").strip() or random.choice(skill["sample_topics"])
    num_scenes = max(3, min(12, int(num_scenes)))

    sys_prompt = (
        "Bạn là biên kịch & đạo diễn video YouTube chuyên nghiệp. "
        "Hãy trả về DUY NHẤT JSON hợp lệ (không bọc markdown) với cấu trúc:\n"
        '{"title":"...","description":"...","tags":["tag1",...],"scenes":[{"index":1,"heading":"...","narration":"...","visual_prompt":"...","motion":"zoom_in"}]}\n'
        "Mỗi cảnh có narration tự nhiên giàu cảm xúc (2-3 câu), visual_prompt bằng tiếng Anh giàu chi tiết điện ảnh."
    )
    user_prompt = (
        f"Skill: {skill['name']} ({skill['category']})\n"
        f"Phong cách hình ảnh: {skill['visual_style']}\n"
        f"Chủ đề: {topic_clean}\n"
        f"Số cảnh: {num_scenes}\n"
        f"Ngôn ngữ lời thoại: {language}\n"
        f"Nhân vật @tag (nếu có): {character_tag or 'Không bắt buộc'}\n"
        "Hãy viết 20 thẻ tag SEO và đủ số cảnh với cấu trúc Hook -> Phát triển -> Cao trào -> Kết & CTA."
    )

    raw, provider = call_llm(sys_prompt, user_prompt)
    if raw:
        try:
            m = re.search(r"\{.*\}", raw, flags=re.DOTALL)
            data = json.loads(m.group(0) if m else raw)
            if isinstance(data.get("scenes"), list) and len(data["scenes"]) >= 2:
                data["provider"] = provider
                data["skill"] = skill
                return data
        except Exception:
            pass

    # Instant Built-in Offline Skill Engine ("Chuẩn Skill Tức Thì" — 0 API key needed!)
    motions = ["zoom_in", "pan_right", "zoom_out", "pan_left"]
    tag_prefix = f"{character_tag}, " if character_tag else ""
    scene_templates_vi = [
        (
            "Hook Mở Đầu Gây Tò Mò",
            f"Bạn có bao giờ tự hỏi sự thật đằng sau {topic_clean} là gì không? Phần lớn mọi người đều bỏ qua chi tiết quan trọng nhất ngay trong 10 giây đầu tiên.",
            f"{tag_prefix}dramatic opening shot illustrating {topic_clean}, {skill['visual_style']}",
        ),
        (
            "Bối Cảnh & Vấn Đề Cốt Lõi",
            f"Khi nhìn sâu vào {topic_clean}, chúng ta nhận ra một quy luật lặp đi lặp lại. Những người thành công nhất luôn quan sát góc nhìn mà số đông ít để ý.",
            f"{tag_prefix}wide cinematic establishing frame exploring the core insight of {topic_clean}, {skill['visual_style']}",
        ),
        (
            "Phân Tích Chuyên Sâu",
            f"Điểm mấu chốt nằm ở cách tư duy và hành động nhất quán mỗi ngày. Chỉ một thay đổi nhỏ trong chiến lược có thể tạo ra kết quả hoàn toàn khác biệt.",
            f"{tag_prefix}detailed symbolic visual metaphor showing transformation and clarity, {skill['visual_style']}",
        ),
        (
            "Bước Ngoặt & Bài Học Đắt Giá",
            f"Thực tế đã chứng minh: khi bạn áp dụng đúng nguyên tắc này vào đời sống, mọi rào cản tưởng chừng bất khả thi đều dần mở ra hướng đi mới.",
            f"{tag_prefix}powerful climax scene with golden volumetric light breakthrough, {skill['visual_style']}",
        ),
        (
            "Tổng Kết & Kêu Gọi Hành Động",
            f"Đó là toàn bộ góc nhìn quan trọng nhất về {topic_clean}. Hãy lưu lại video này, đăng ký kênh và để lại bình luận về chủ đề bạn muốn khám phá tiếp theo!",
            f"{tag_prefix}inspiring finale cinematic frame with clean minimal space, {skill['visual_style']}",
        ),
    ]

    scenes = []
    for i in range(num_scenes):
        tpl = scene_templates_vi[i % len(scene_templates_vi)]
        heading = tpl[0] if i < len(scene_templates_vi) else f"Góc Nhìn Mở Rộng #{i + 1}"
        narration = tpl[1]
        if i >= len(scene_templates_vi):
            narration = f"Ở góc độ thứ {i + 1} của {topic_clean}, điều tạo nên khác biệt lâu dài chính là sự kiên trì kiểm chứng và tối ưu từng chi tiết nhỏ."
        scenes.append({
            "index": i + 1,
            "heading": heading,
            "narration": narration,
            "visual_prompt": tpl[2],
            "motion": motions[i % len(motions)],
        })

    base_tags = [
        topic_clean[:30],
        skill["category"],
        skill["name"][:28],
        "YouTube Faceless",
        "Kiến Thức Hay",
        "Phân Tích Chuyên Sâu",
        "Bài Học Cuộc Sống",
        "Phát Triển Bản Thân",
        "Xu Hướng 2026",
        "Muse Studio Pro",
        "Video AI",
        "Kể Chuyện Điện Ảnh",
        "Tư Duy Đột Phá",
        "Bí Mật Thành Công",
        "Góc Nhìn Mới",
        "Tóm Tắt Nhanh",
        "Tri Thức Mỗi Ngày",
        "Cảm Hứng Sống",
        "Chiến Lược Thực Chiến",
        "Viral Video",
    ]
    return {
        "title": topic_clean,
        "description": f"{topic_clean}\n\nVideo được sản xuất tự động 7 bước bằng Muse Studio Pro theo chuẩn Skill {skill['code']} - {skill['name']}.\n\nĐăng ký kênh để xem thêm nhiều nội dung chất lượng cao!",
        "tags": base_tags[:20],
        "scenes": scenes,
        "provider": "Chuẩn Skill Tức Thì (Offline)",
        "skill": skill,
    }


def translate_or_optimize_prompt(text: str, mode: str = "translate") -> Dict[str, str]:
    """Translate VI->EN or optimize prompt for AI Image/Video generation."""
    clean = (text or "").strip()
    if not clean:
        return {"result": "", "provider": "none"}

    if mode == "optimize":
        sys_p = "You are an expert AI image/video prompt engineer. Rewrite the user's prompt into a rich, cinematic English prompt preserving any @tag tokens exactly. Return only the improved prompt."
    else:
        sys_p = "Translate the following Vietnamese image/video prompt into natural, descriptive English while preserving any @tag tokens exactly. Return only the translation."

    out, prov = call_llm(sys_p, clean)
    if out:
        return {"result": out.strip().strip('"'), "provider": prov}

    # Instant offline enhancer fallback
    if mode == "optimize":
        return {
            "result": f"{clean}, cinematic 8k composition, dramatic volumetric lighting, ultra sharp focus, smooth camera movement, photorealistic color grading",
            "provider": "Offline Prompt Enhancer",
        }
    return {
        "result": f"Cinematic scene: {clean}, detailed environment, natural film lighting, 8k",
        "provider": "Offline Helper (thêm Gemini/OpenAI Key để dịch chuẩn AI)",
    }
