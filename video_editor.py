import subprocess
import requests
from pathlib import Path

def download_file(url: str, dest_path: Path) -> Path:
    resp = requests.get(url, timeout=120)
    resp.raise_for_status()
    dest_path.write_bytes(resp.content)
    return dest_path

def get_video_duration(video_path: Path) -> float:
    cmd = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)
    ]
    out = subprocess.check_output(cmd).decode().strip()
    return float(out)

def format_srt_time(seconds: float) -> str:
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int((seconds - int(seconds)) * 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{millis:03d}"

def build_final_video(
    clip_urls: list[str],
    narrations: list[str],
    work_dir: str,
    aspect_ratio: str = "9:16",
) -> str:
    work_path = Path(work_dir)
    work_path.mkdir(parents=True, exist_ok=True)

    target_w, target_h = (720, 1280) if aspect_ratio == "9:16" else (1280, 720)
    normalized_files = []
    srt_lines = []
    current_time = 0.0

    for idx, (url, text) in enumerate(zip(clip_urls, narrations), start=1):
        raw_clip = download_file(url, work_path / f"raw_{idx}.mp4")
        norm_clip = work_path / f"norm_{idx}.mp4"

        subprocess.run([
            "ffmpeg", "-y", "-i", str(raw_clip),
            "-vf", f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase,crop={target_w}:{target_h},setsar=1",
            "-r", "30", "-c:v", "libx264", "-c:a", "aac", "-ar", "44100",
            str(norm_clip)
        ], check=True)
        normalized_files.append(norm_clip)

        dur = get_video_duration(norm_clip)
        start_ts = format_srt_time(current_time)
        end_ts = format_srt_time(current_time + dur - 0.1)
        srt_lines.append(f"{idx}\n{start_ts} --> {end_ts}\n{text}\n")
        current_time += dur

    concat_txt = work_path / "concat.txt"
    concat_txt.write_text(
        "\n".join([f"file '{f.name}'" for f in normalized_files]),
        encoding="utf-8"
    )
    srt_file = work_path / "subs.srt"
    srt_file.write_text("\n".join(srt_lines), encoding="utf-8")

    merged_file = work_path / "merged.mp4"
    final_file = work_path / "final_video.mp4"

    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0",
        "-i", "concat.txt", "-c", "copy", str(merged_file.name)
    ], cwd=work_path, check=True)

    style = "FontSize=18,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=2,Alignment=2,MarginV=45"
    subprocess.run([
        "ffmpeg", "-y", "-i", "merged.mp4",
        "-vf", f"subtitles=subs.srt:force_style='{style}'",
        "-c:a", "copy", "final_video.mp4"
    ], cwd=work_path, check=True)

    return str(final_file)