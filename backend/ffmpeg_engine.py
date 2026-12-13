"""Real FFmpeg engine: clip merging, -14 LUFS loudness norm, BGM ducking, Ken Burns I2V, silence trim."""
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .config import add_log, detect_ffmpeg, detect_nvenc


def _run_ffmpeg(args: List[str], timeout: int = 300) -> Tuple[bool, str]:
    ff = detect_ffmpeg()
    if not ff:
        return False, "Không tìm thấy FFmpeg trên hệ thống."
    cmd = [ff, "-y", *args]
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        if res.returncode != 0:
            err = (res.stderr or res.stdout or "FFmpeg error")[-600:]
            return False, err
        return True, (res.stderr or "")[-300:]
    except subprocess.TimeoutExpired:
        return False, "FFmpeg vượt quá thời gian chờ."
    except Exception as e:
        return False, str(e)


def probe_duration(media_path: Path) -> float:
    """Estimate media duration in seconds using ffmpeg stderr output."""
    ff = detect_ffmpeg()
    if not ff or not media_path.exists():
        return 0.0
    try:
        res = subprocess.run(
            [ff, "-i", str(media_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
        import re
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr or "")
        if m:
            h, mn, s = int(m.group(1)), int(m.group(2)), float(m.group(3))
            return round(h * 3600 + mn * 60 + s, 2)
    except Exception:
        pass
    return 0.0


def aspect_to_dimensions(aspect: str, resolution: str = "1080p") -> Tuple[int, int]:
    is_720 = "720" in str(resolution)
    mapping_1080 = {
        "16:9": (1920, 1080),
        "9:16": (1080, 1920),
        "1:1": (1080, 1080),
        "4:3": (1440, 1080),
        "3:4": (1080, 1440),
        "21:9": (1920, 822),
    }
    mapping_720 = {
        "16:9": (1280, 720),
        "9:16": (720, 1280),
        "1:1": (720, 720),
        "4:3": (960, 720),
        "3:4": (720, 960),
        "21:9": (1280, 548),
    }
    tbl = mapping_720 if is_720 else mapping_1080
    w, h = tbl.get(aspect, (1280, 720) if is_720 else (1920, 1080))
    return (w - (w % 2), h - (h % 2))


def image_to_video_clip(
    image_path: Path,
    output_mp4: Path,
    duration: float = 5.0,
    aspect: str = "16:9",
    resolution: str = "720p",
    motion: str = "zoom_in",
    audio_path: Optional[Path] = None,
    use_nvenc: bool = False,
) -> Tuple[bool, str]:
    """Create a smooth 30fps Ken Burns motion video clip from a still image (+ optional audio)."""
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    w, h = aspect_to_dimensions(aspect, resolution)
    fps = 30
    if audio_path and audio_path.exists():
        aud_dur = probe_duration(audio_path)
        if aud_dur > 0.5:
            duration = max(duration, aud_dur + 0.35)
    frames = max(30, int(round(duration * fps)))

    # Smooth zoompan expression
    if motion == "zoom_out":
        z_expr = f"max(1.0,1.16-0.16*on/{frames})"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"
    elif motion == "pan_right":
        z_expr = "1.12"
        x_expr = f"(iw-iw/zoom)*on/{frames}"
        y_expr = "ih/2-(ih/zoom/2)"
    elif motion == "pan_left":
        z_expr = "1.12"
        x_expr = f"(iw-iw/zoom)*(1-on/{frames})"
        y_expr = "ih/2-(ih/zoom/2)"
    else:
        z_expr = f"min(1.16,1.0+0.16*on/{frames})"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"

    vf = (
        f"scale={w*2}:{h*2}:force_original_aspect_ratio=increase,"
        f"crop={w*2}:{h*2},"
        f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={frames}:s={w}x{h}:fps={fps},"
        f"fade=t=in:st=0:d=0.35,fade=t=out:st={max(0.4, duration-0.35):.2f}:d=0.35,"
        f"format=yuv420p"
    )

    ff = detect_ffmpeg()
    vcodec = "h264_nvenc" if (use_nvenc and detect_nvenc(ff)) else "libx264"
    v_extra = ["-preset", "p4"] if vcodec == "h264_nvenc" else ["-preset", "veryfast", "-crf", "21"]

    args = ["-loop", "1", "-i", str(image_path)]
    if audio_path and audio_path.exists():
        args += ["-i", str(audio_path)]
        args += [
            "-vf", vf,
            "-t", f"{duration:.2f}",
            "-c:v", vcodec, *v_extra,
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-shortest",
            "-movflags", "+faststart",
            str(output_mp4),
        ]
    else:
        # Add silent stereo track so concat always has matching audio streams
        args += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
        args += [
            "-vf", vf,
            "-t", f"{duration:.2f}",
            "-c:v", vcodec, *v_extra,
            "-c:a", "aac", "-b:a", "128k",
            "-shortest",
            "-movflags", "+faststart",
            str(output_mp4),
        ]

    ok, msg = _run_ffmpeg(args, timeout=240)
    if ok:
        add_log("INFO", "FFmpeg", f"Đã dựng clip {output_mp4.name} ({duration:.1f}s, {w}x{h})")
    else:
        add_log("ERROR", "FFmpeg", f"Lỗi dựng clip {output_mp4.name}: {msg}")
    return ok, msg


def merge_videos(
    video_paths: List[Path],
    output_mp4: Path,
    aspect: str = "16:9",
    resolution: str = "1080p",
    normalize_lufs: bool = True,
    bgm_path: Optional[Path] = None,
    bgm_volume: float = 0.16,
    use_nvenc: bool = False,
) -> Tuple[bool, str]:
    """Normalize and merge multiple MP4 clips smoothly into one final MP4 with optional -14 LUFS & BGM."""
    valid = [p for p in video_paths if p.exists()]
    if not valid:
        return False, "Không có tệp video hợp lệ để ghép."
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    w, h = aspect_to_dimensions(aspect, resolution)
    ff = detect_ffmpeg()
    vcodec = "h264_nvenc" if (use_nvenc and detect_nvenc(ff)) else "libx264"
    v_extra = ["-preset", "p4"] if vcodec == "h264_nvenc" else ["-preset", "veryfast", "-crf", "20"]

    inputs: List[str] = []
    filter_parts: List[str] = []
    concat_inputs: List[str] = []

    for idx, vp in enumerate(valid):
        inputs += ["-i", str(vp)]
        filter_parts.append(
            f"[{idx}:v]scale={w}:{h}:force_original_aspect_ratio=decrease,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black,fps=30,setsar=1,format=yuv420p[v{idx}]"
        )
        filter_parts.append(
            f"[{idx}:a]aformat=sample_rates=48000:channel_layouts=stereo[a{idx}]"
        )
        concat_inputs.append(f"[v{idx}][a{idx}]")

    n = len(valid)
    filter_parts.append(f"{''.join(concat_inputs)}concat=n={n}:v=1:a=1[vcat][acat]")

    audio_label = "[acat]"
    if bgm_path and bgm_path.exists():
        bgm_idx = n
        inputs += ["-stream_loop", "-1", "-i", str(bgm_path)]
        filter_parts.append(
            f"[{bgm_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={bgm_volume:.2f}[bgm]"
        )
        # Sidechain auto-ducking: voice ducks BGM smoothly
        filter_parts.append(
            f"[acat]asplit=2[voice_main][voice_sc];"
            f"[bgm][voice_sc]sidechaincompress=threshold=0.03:ratio=6:attack=80:release=400[bgm_duck];"
            f"[voice_main][bgm_duck]amix=inputs=2:duration=first:dropout_transition=2[amix]"
        )
        audio_label = "[amix]"

    if normalize_lufs:
        filter_parts.append(f"{audio_label}loudnorm=I=-14:TP=-1.5:LRA=11[aout]")
        audio_label = "[aout]"

    filter_complex = ";".join(filter_parts)
    args = [
        *inputs,
        "-filter_complex", filter_complex,
        "-map", "[vcat]",
        "-map", audio_label,
        "-c:v", vcodec, *v_extra,
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        str(output_mp4),
    ]
    ok, msg = _run_ffmpeg(args, timeout=600)
    if ok:
        add_log("INFO", "FFmpeg", f"Đã ghép {n} clip thành {output_mp4.name} (-14 LUFS={normalize_lufs})")
    else:
        # Retry without assuming every input has audio stream (some external mp4 may lack audio)
        add_log("WARN", "FFmpeg", f"Thử lại ghép video chế độ tương thích (clip không có track audio)...")
        ok2, msg2 = _merge_videos_fallback(valid, output_mp4, w, h, vcodec, v_extra)
        return ok2, msg2
    return ok, msg


def _merge_videos_fallback(
    valid: List[Path], output_mp4: Path, w: int, h: int, vcodec: str, v_extra: List[str]
) -> Tuple[bool, str]:
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        norm_files = []
        for idx, vp in enumerate(valid):
            out_i = td_path / f"seg_{idx:03d}.mp4"
            args = [
                "-i", str(vp),
                "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
                "-vf", f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black,fps=30,format=yuv420p",
                "-map", "0:v:0",
                "-map", "0:a:0?",
                "-shortest",
                "-c:v", vcodec, *v_extra,
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                str(out_i),
            ]
            ok, msg = _run_ffmpeg(args, timeout=180)
            if not ok:
                return False, msg
            norm_files.append(out_i)

        list_file = td_path / "list.txt"
        list_file.write_text(
            "\n".join(f"file '{p.as_posix()}'" for p in norm_files),
            encoding="utf-8",
        )
        return _run_ffmpeg(
            ["-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", "-movflags", "+faststart", str(output_mp4)],
            timeout=300,
        )


def process_audio_tool(
    input_path: Path,
    output_path: Path,
    action: str = "lufs14",
    bgm_path: Optional[Path] = None,
    bgm_volume: float = 0.2,
    trim_silence: bool = False,
) -> Tuple[bool, str]:
    """Audio processing studio: lufs14, extract_mp3, extract_wav, mix_bgm, trim_silence."""
    if not input_path.exists():
        return False, f"Không tìm thấy tệp: {input_path}"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    af_chain: List[str] = []
    if trim_silence or action == "trim_silence":
        af_chain.append("silenceremove=start_periods=1:start_duration=0.3:start_threshold=-45dB")

    if action == "extract_mp3":
        args = ["-i", str(input_path), "-vn"]
        if af_chain:
            args += ["-af", ",".join(af_chain)]
        args += ["-c:a", "libmp3lame", "-b:a", "192k", str(output_path)]
        return _run_ffmpeg(args)

    if action == "extract_wav":
        args = ["-i", str(input_path), "-vn"]
        if af_chain:
            args += ["-af", ",".join(af_chain)]
        args += ["-c:a", "pcm_s16le", "-ar", "48000", str(output_path)]
        return _run_ffmpeg(args)

    if action == "mix_bgm" and bgm_path and bgm_path.exists():
        is_video = input_path.suffix.lower() in (".mp4", ".mov", ".mkv", ".webm")
        fc = (
            f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo,asplit=2[v1][vsc];"
            f"[1:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={bgm_volume:.2f}[bgm];"
            f"[bgm][vsc]sidechaincompress=threshold=0.03:ratio=6:attack=80:release=400[bduck];"
            f"[v1][bduck]amix=inputs=2:duration=first:dropout_transition=2,loudnorm=I=-14:TP=-1.5:LRA=11[aout]"
        )
        args = ["-i", str(input_path), "-stream_loop", "-1", "-i", str(bgm_path), "-filter_complex", fc]
        if is_video:
            args += ["-map", "0:v:0", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(output_path)]
        else:
            args += ["-map", "[aout]", "-c:a", "libmp3lame", "-b:a", "192k", str(output_path)]
        return _run_ffmpeg(args)

    # Default: YouTube -14 LUFS broadcast normalization
    af_chain.append("loudnorm=I=-14:TP=-1.5:LRA=11")
    is_video = input_path.suffix.lower() in (".mp4", ".mov", ".mkv", ".webm")
    if is_video:
        args = [
            "-i", str(input_path),
            "-c:v", "copy",
            "-af", ",".join(af_chain),
            "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart",
            str(output_path),
        ]
    else:
        args = [
            "-i", str(input_path),
            "-af", ",".join(af_chain),
            "-c:a", "libmp3lame", "-b:a", "192k",
            str(output_path),
        ]
    return _run_ffmpeg(args)
