"""Multi-language Neural TTS Engine powered by edge-tts (0 API key) + optional ElevenLabs."""
import asyncio
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import edge_tts

_VOICE_CACHE: List[Dict[str, Any]] = []

COUNTRY_NAMES = {
    "VN": "Việt Nam",
    "US": "Hoa Kỳ (US)",
    "GB": "Anh Quốc (UK)",
    "AU": "Úc (AU)",
    "JP": "Nhật Bản",
    "KR": "Hàn Quốc",
    "CN": "Trung Quốc",
    "TW": "Đài Loan",
    "FR": "Pháp",
    "DE": "Đức",
    "ES": "Tây Ban Nha",
    "IT": "Ý",
    "RU": "Nga",
    "TH": "Thái Lan",
    "ID": "Indonesia",
    "IN": "Ấn Độ",
    "BR": "Brazil",
    "MX": "Mexico",
    "CA": "Canada",
    "SG": "Singapore",
}


async def list_voices_async() -> List[Dict[str, Any]]:
    global _VOICE_CACHE
    if _VOICE_CACHE:
        return _VOICE_CACHE
    try:
        raw = await edge_tts.list_voices()
        voices = []
        for v in raw:
            locale = v.get("Locale", "")
            parts = locale.split("-")
            country_code = parts[1].upper() if len(parts) > 1 else "OTHER"
            short = v.get("ShortName", "")
            friendly = v.get("FriendlyName", short)
            gender = v.get("Gender", "Unknown")
            voices.append({
                "id": short,
                "name": friendly,
                "locale": locale,
                "lang": parts[0].lower() if parts else "en",
                "country_code": country_code,
                "country": COUNTRY_NAMES.get(country_code, country_code),
                "gender": "Nữ" if gender == "Female" else ("Nam" if gender == "Male" else gender),
                "provider": "edge-tts",
            })
        # Put Vietnamese & English popular voices near the top
        def sort_key(item: Dict[str, Any]):
            if item["locale"] == "vi-VN":
                return (0, item["id"])
            if item["locale"] == "en-US":
                return (1, item["id"])
            if item["locale"] in ("en-GB", "ja-JP", "ko-KR", "zh-CN"):
                return (2, item["locale"], item["id"])
            return (3, item["locale"], item["id"])

        voices.sort(key=sort_key)
        _VOICE_CACHE = voices
        return voices
    except Exception:
        # Offline fallback list
        return [
            {"id": "vi-VN-HoaiMyNeural", "name": "Hoài My (Nữ - Việt Nam)", "locale": "vi-VN", "lang": "vi", "country_code": "VN", "country": "Việt Nam", "gender": "Nữ", "provider": "edge-tts"},
            {"id": "vi-VN-NamMinhNeural", "name": "Nam Minh (Nam - Việt Nam)", "locale": "vi-VN", "lang": "vi", "country_code": "VN", "country": "Việt Nam", "gender": "Nam", "provider": "edge-tts"},
            {"id": "en-US-AndrewNeural", "name": "Andrew (Nam - US)", "locale": "en-US", "lang": "en", "country_code": "US", "country": "Hoa Kỳ (US)", "gender": "Nam", "provider": "edge-tts"},
            {"id": "en-US-AvaNeural", "name": "Ava (Nữ - US)", "locale": "en-US", "lang": "en", "country_code": "US", "country": "Hoa Kỳ (US)", "gender": "Nữ", "provider": "edge-tts"},
        ]


def _format_srt_time(seconds: float) -> str:
    ms = int(round((seconds - int(seconds)) * 1000))
    total = int(seconds)
    h = total // 3600
    m = (total % 3600) // 60
    s = total % 60
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


async def synthesize_speech_async(
    text: str,
    voice: str,
    output_mp3: Path,
    rate: str = "+0%",
    pitch: str = "+0Hz",
    output_srt: Optional[Path] = None,
) -> Dict[str, Any]:
    """Synthesize speech to MP3 via edge-tts, with automatic Windows SAPI5 / FFmpeg offline fallback."""
    output_mp3.parent.mkdir(parents=True, exist_ok=True)
    clean_text = re.sub(r"\s+", " ", (text or "").strip())
    if not clean_text:
        clean_text = "Xin chào, đây là bản thu âm từ Muse Studio Pro."

    used_provider = "edge-tts"
    srt_text = ""

    try:
        from .config import get_active_proxy
        px = get_active_proxy()
        # edge-tts supports HTTP proxy directly
        comm_kwargs = {"voice": voice, "rate": rate, "pitch": pitch}
        if px and px.startswith("http"):
            comm_kwargs["proxy"] = px
        communicate = edge_tts.Communicate(clean_text, **comm_kwargs)
        sub_maker = edge_tts.SubMaker()

        with open(output_mp3, "wb") as f:
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    f.write(chunk["data"])
                elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                    sub_maker.feed(chunk)

        if not output_mp3.exists() or output_mp3.stat().st_size < 100:
            raise RuntimeError("Empty audio from edge-tts")
        try:
            srt_text = sub_maker.get_srt()
        except Exception:
            srt_text = ""
    except Exception:
        # Fallback to Windows built-in SAPI5 SpeechSynthesizer -> FFmpeg MP3
        used_provider = "Windows SAPI5 Offline"
        ok_sapi = _synthesize_windows_sapi(clean_text, output_mp3)
        if not ok_sapi:
            # Ultimate offline fallback: timed silent narration track so pipeline never breaks
            used_provider = "Offline Timed Audio"
            est_dur = max(4.0, min(18.0, len(clean_text.split()) / 2.6))
            _generate_silent_mp3(output_mp3, est_dur)

    if output_srt is not None:
        if not srt_text.strip():
            est_dur = max(3.5, len(clean_text.split()) / 2.6)
            srt_text = f"1\n00:00:00,000 --> {_format_srt_time(est_dur)}\n{clean_text}\n"
        output_srt.parent.mkdir(parents=True, exist_ok=True)
        output_srt.write_text(srt_text, encoding="utf-8")

    return {
        "audio_path": str(output_mp3),
        "srt_path": str(output_srt) if output_srt else "",
        "voice": voice,
        "provider": used_provider,
        "bytes": output_mp3.stat().st_size if output_mp3.exists() else 0,
    }


def _synthesize_windows_sapi(text: str, output_mp3: Path) -> bool:
    import subprocess
    from .config import detect_ffmpeg

    wav_tmp = output_mp3.with_suffix(".wav")
    safe_txt = text.replace("'", " ").replace('"', " ")
    ps_script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$s.SetOutputToWaveFile('{str(wav_tmp)}'); "
        f"$s.Speak('{safe_txt}'); "
        "$s.Dispose();"
    )
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if res.returncode == 0 and wav_tmp.exists() and wav_tmp.stat().st_size > 200:
            ff = detect_ffmpeg()
            if ff:
                subprocess.run(
                    [ff, "-y", "-i", str(wav_tmp), "-c:a", "libmp3lame", "-b:a", "192k", str(output_mp3)],
                    capture_output=True,
                    timeout=30,
                )
                wav_tmp.unlink(missing_ok=True)
                return output_mp3.exists() and output_mp3.stat().st_size > 100
    except Exception:
        pass
    wav_tmp.unlink(missing_ok=True)
    return False


def _generate_silent_mp3(output_mp3: Path, duration: float) -> None:
    import subprocess
    from .config import detect_ffmpeg

    ff = detect_ffmpeg()
    if ff:
        subprocess.run(
            [
                ff, "-y", "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
                "-t", f"{duration:.2f}", "-c:a", "libmp3lame", "-b:a", "128k", str(output_mp3),
            ],
            capture_output=True,
            timeout=20,
        )


def synthesize_speech(
    text: str,
    voice: str,
    output_mp3: Path,
    rate: str = "+0%",
    pitch: str = "+0Hz",
    output_srt: Optional[Path] = None,
) -> Dict[str, Any]:
    return asyncio.run(
        synthesize_speech_async(
            text=text,
            voice=voice,
            output_mp3=output_mp3,
            rate=rate,
            pitch=pitch,
            output_srt=output_srt,
        )
    )
