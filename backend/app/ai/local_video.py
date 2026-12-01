import re
import shutil
import subprocess
import tempfile
import textwrap
from pathlib import Path
from typing import Dict, List

from PIL import Image, ImageDraw, ImageFont

from ..schemas.response import GenerateOutputItem


def _load_font(size: int, bold: bool = False):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
    ]
    for path in candidates:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _parse_scenes(output: GenerateOutputItem) -> List[Dict[str, str]]:
    pattern = re.compile(r"(?im)^\s*SCENE\s+\d+\s*:\s*(.+)$")
    matches = list(pattern.finditer(output.body or ""))
    scenes: List[Dict[str, str]] = []
    if not matches:
        points = [p for p in output.key_points if p] or [output.summary]
        for idx, pt in enumerate(points[:4], 1):
            scenes.append(
                {
                    "heading": f"Scene {idx}: {output.title[:48]}",
                    "visual": output.summary[:160],
                    "subtitle": pt[:140],
                }
            )
        return scenes

    for i, match in enumerate(matches[:6]):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(output.body)
        block = output.body[match.end():end]
        visual_m = re.search(r"(?im)^(?:Visual Recommendation|Storyboard)\s*:\s*(.+)$", block)
        sub_m = re.search(r"(?im)^(?:Subtitles(?:\s*\(SRT\))?|Narration(?:\s*\(Voiceover\))?)\s*:\s*(.+)$", block)
        scenes.append(
            {
                "heading": match.group(1).strip(),
                "visual": visual_m.group(1).strip() if visual_m else output.summary[:160],
                "subtitle": sub_m.group(1).strip() if sub_m else output.title[:140],
            }
        )
    return scenes


def _format_srt_timestamp(total_seconds: float) -> str:
    millis = max(0, int(round(total_seconds * 1000)))
    hours = millis // 3_600_000
    millis %= 3_600_000
    minutes = millis // 60_000
    millis %= 60_000
    seconds = millis // 1000
    millis %= 1000
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def build_srt_subtitles(output: GenerateOutputItem) -> str:
    scenes = _parse_scenes(output)
    scene_count = max(1, len(scenes))
    seconds_per_scene = max(2.0, round(8.0 / scene_count, 2))
    blocks: List[str] = []

    for idx, scene in enumerate(scenes):
        start_sec = idx * seconds_per_scene
        end_sec = (idx + 1) * seconds_per_scene
        subtitle_text = (scene.get("subtitle") or scene.get("heading") or output.title).strip()
        wrapped = "\n".join(textwrap.wrap(subtitle_text, width=54)[:2])
        blocks.append(
            f"{idx + 1}\n"
            f"{_format_srt_timestamp(start_sec)} --> {_format_srt_timestamp(end_sec)}\n"
            f"{wrapped}\n"
        )

    return "\n".join(blocks)


def _synthesize_offline_narration(scenes: List[Dict[str, str]], output_wav: Path) -> bool:
    tts_bin = shutil.which("espeak-ng") or shutil.which("espeak")
    if not tts_bin:
        return False
    narration_text = ". ".join(
        (scene.get("subtitle") or scene.get("heading") or "").strip()
        for scene in scenes
        if (scene.get("subtitle") or scene.get("heading"))
    ).strip()
    if not narration_text:
        return False
    try:
        proc = subprocess.run(
            [tts_bin, "-w", str(output_wav), narration_text[:1500]],
            capture_output=True,
            text=True,
            timeout=20,
        )
        return proc.returncode == 0 and output_wav.is_file() and output_wav.stat().st_size > 44
    except Exception:
        return False


def render_local_mp4(output: GenerateOutputItem, destination: Path) -> None:
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("FFmpeg is not installed on this machine.")

    scenes = _parse_scenes(output)
    scene_count = max(1, len(scenes))
    seconds_per_scene = max(2.0, round(8.0 / scene_count, 2))

    title_font = _load_font(40, bold=True)
    body_font = _load_font(26, bold=False)
    sub_font = _load_font(24, bold=True)
    meta_font = _load_font(18, bold=False)

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = destination.with_name(f"{destination.stem}.partial.mp4")

    with tempfile.TemporaryDirectory(prefix="formax_vid_") as tmpdir:
        tmp = Path(tmpdir)
        concat_lines: List[str] = []

        for idx, scene in enumerate(scenes):
            img = Image.new("RGB", (1280, 720), color=(24, 38, 52))
            draw = ImageDraw.Draw(img)

            # Top accent bar & header
            draw.rectangle([(0, 0), (1280, 12)], fill=(38, 101, 72))
            draw.text((64, 42), "FORMAX AI · VERIFIED VIDEO BRIEF", font=meta_font, fill=(143, 211, 162))
            draw.text(
                (64, 80),
                textwrap.shorten(output.title, width=62, placeholder="..."),
                font=title_font,
                fill=(255, 255, 255),
            )

            # Storyboard card
            draw.rounded_rectangle([(64, 165), (1216, 520)], radius=18, fill=(34, 51, 68), outline=(72, 98, 122), width=2)
            draw.text((96, 195), scene["heading"][:72], font=sub_font, fill=(143, 211, 162))

            wrapped_visual = textwrap.wrap(scene["visual"], width=68)[:6]
            y = 255
            for line in wrapped_visual:
                draw.text((96, y), line, font=body_font, fill=(230, 236, 242))
                y += 38

            # Subtitle banner
            draw.rounded_rectangle([(64, 555), (1216, 668)], radius=12, fill=(15, 23, 32))
            wrapped_sub = textwrap.wrap(scene["subtitle"], width=74)[:2]
            sy = 576
            for line in wrapped_sub:
                draw.text((96, sy), line, font=sub_font, fill=(255, 255, 255))
                sy += 36

            frame_path = tmp / f"scene_{idx:02d}.png"
            img.save(frame_path, format="PNG")
            concat_lines.append(f"file '{frame_path.as_posix()}'")
            concat_lines.append(f"duration {seconds_per_scene}")

        # Repeat last file entry per ffmpeg concat demuxer requirement
        last_frame = tmp / f"scene_{len(scenes) - 1:02d}.png"
        concat_lines.append(f"file '{last_frame.as_posix()}'")

        concat_file = tmp / "frames.txt"
        concat_file.write_text("\n".join(concat_lines), encoding="utf-8")

        voice_wav = tmp / "voiceover.wav"
        has_voice = _synthesize_offline_narration(scenes, voice_wav)

        cmd = [
            ffmpeg_bin,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_file),
        ]
        if has_voice:
            cmd.extend(["-i", str(voice_wav)])
        else:
            cmd.extend(["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"])

        cmd.extend(
            [
                "-shortest",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-r",
                "24",
                "-c:a",
                "aac",
                "-movflags",
                "+faststart",
                str(temporary_path),
            ]
        )
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if proc.returncode != 0 or not temporary_path.is_file() or temporary_path.stat().st_size == 0:
            temporary_path.unlink(missing_ok=True)
            raise RuntimeError(f"Offline FFmpeg render failed: {proc.stderr[-300:]}")

        temporary_path.replace(destination)
