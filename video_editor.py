import subprocess
import requests
from pathlib import Path

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}

def download_file(url: str, dest_path: Path) -> Path:
    resp = requests.get(url, timeout=120)
    resp.raise_for_status()
    dest_path.write_bytes(resp.content)
    return dest_path

def get_media_duration(media_path: Path) -> float:
    cmd = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(media_path)
    ]
    out = subprocess.check_output(cmd).decode().strip()
    return float(out)

def has_audio_stream(media_path: Path) -> bool:
    cmd = [
        "ffprobe", "-v", "error", "-select_streams", "a",
        "-show_entries", "stream=codec_type",
        "-of", "default=noprint_wrappers=1:nokey=1", str(media_path)
    ]
    out = subprocess.check_output(cmd).decode().strip()
    return bool(out)

def format_srt_time(seconds: float) -> str:
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int((seconds - int(seconds)) * 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{millis:03d}"

def build_final_video(
    scene_sources: list[str],
    narrations: list[str],
    work_dir: str,
    aspect_ratio: str = "9:16",
    voiceover_paths: list[str | None] | None = None,
    mix_original_audio: bool = True,
    scene_durations: list[int] | None = None,
) -> str:
    work_path = Path(work_dir)
    work_path.mkdir(parents=True, exist_ok=True)

    target_w, target_h = (720, 1280) if aspect_ratio == "9:16" else (1280, 720)
    normalized_files = []
    srt_lines = []
    current_time = 0.0

    if voiceover_paths is None:
        voiceover_paths = [None] * len(scene_sources)
    if scene_durations is None:
        scene_durations = [5] * len(scene_sources)

    for idx, (src, text, vo_file, default_dur) in enumerate(
        zip(scene_sources, narrations, voiceover_paths, scene_durations), start=1
    ):
        norm_clip = work_path / f"norm_{idx}.mp4"
        vo_path = Path(vo_file) if vo_file and Path(vo_file).exists() else None
        vo_dur = get_media_duration(vo_path) if vo_path else 0.0

        is_local_image = (not src.startswith("http")) and (Path(src).suffix.lower() in IMAGE_EXTS)

        if is_local_image:
            # Mode Gratis: Animasikan gambar statis dengan efek kamera (Ken Burns)
            target_dur = max(vo_dur + 0.3, float(default_dur)) if vo_path else float(default_dur)
            frames = max(int(round(target_dur * 30)), 30)
            hi_w, hi_h = target_w * 2, target_h * 2
            motion = (idx - 1) % 4

            if motion == 0:  # Zoom In
                zp = f"zoompan=z='1.0+0.22*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={target_w}x{target_h}:fps=30"
            elif motion == 1:  # Geser ke Kanan
                zp = f"zoompan=z='1.18':x='(iw-iw/zoom)*(on/{frames})':y='ih/2-(ih/zoom/2)':d={frames}:s={target_w}x{target_h}:fps=30"
            elif motion == 2:  # Zoom Out
                zp = f"zoompan=z='1.22-0.22*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={target_w}x{target_h}:fps=30"
            else:  # Geser ke Kiri
                zp = f"zoompan=z='1.18':x='(iw-iw/zoom)*(1-(on/{frames}))':y='ih/2-(ih/zoom/2)':d={frames}:s={target_w}x{target_h}:fps=30"

            vf_img = f"scale={hi_w}:{hi_h}:force_original_aspect_ratio=increase,crop={hi_w}:{hi_h},{zp},setsar=1,format=yuv420p"

            if vo_path:
                cmd = [
                    "ffmpeg", "-y", "-i", src, "-i", str(vo_path),
                    "-vf", vf_img,
                    "-af", f"aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,apad=whole_dur={target_dur:.3f}",
                    "-map", "0:v", "-map", "1:a",
                ]
            else:
                cmd = [
                    "ffmpeg", "-y", "-i", src,
                    "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                    "-vf", vf_img, "-map", "0:v", "-map", "1:a",
                ]

            cmd += ["-t", f"{target_dur:.3f}", "-c:v", "libx264", "-c:a", "aac", "-ar", "44100", str(norm_clip)]
            subprocess.run(cmd, check=True)

        else:
            # Mode Pro: Unduh & proses klip video dari fal.ai
            raw_clip = download_file(src, work_path / f"raw_{idx}.mp4") if src.startswith("http") else Path(src)
            video_dur = get_media_duration(raw_clip)
            clip_has_audio = has_audio_stream(raw_clip)
            target_dur = max(video_dur, vo_dur)

            vf = f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase,crop={target_w}:{target_h},setsar=1,fps=30,format=yuv420p"
            if vo_path and vo_dur > video_dur + 0.05:
                pts_factor = vo_dur / video_dur
                vf += f",setpts={pts_factor:.5f}*PTS"

            cmd = ["ffmpeg", "-y", "-i", str(raw_clip)]
            if vo_path:
                cmd += ["-i", str(vo_path)]
                if mix_original_audio and clip_has_audio:
                    af = (
                        f"[0:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,volume=0.22,apad=whole_dur={target_dur:.3f}[bg];"
                        f"[1:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,apad=whole_dur={target_dur:.3f}[vo];"
                        f"[bg][vo]amix=inputs=2:duration=first:dropout_transition=0[aout]"
                    )
                else:
                    af = f"[1:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,apad=whole_dur={target_dur:.3f}[aout]"
                cmd += ["-filter_complex", f"[0:v]{vf}[vout];{af}", "-map", "[vout]", "-map", "[aout]"]
            else:
                if clip_has_audio:
                    cmd += [
                        "-vf", vf,
                        "-af", f"aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,apad=whole_dur={target_dur:.3f}",
                    ]
                else:
                    cmd += [
                        "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                        "-vf", vf, "-map", "0:v", "-map", "1:a",
                    ]

            cmd += ["-t", f"{target_dur:.3f}", "-c:v", "libx264", "-c:a", "aac", "-ar", "44100", str(norm_clip)]
            subprocess.run(cmd, check=True)

        normalized_files.append(norm_clip)
        actual_dur = get_media_duration(norm_clip)
        start_ts = format_srt_time(current_time)
        end_ts = format_srt_time(current_time + max(actual_dur - 0.1, 0.2))
        srt_lines.append(f"{idx}\n{start_ts} --> {end_ts}\n{text}\n")
        current_time += actual_dur

    concat_txt = work_path / "concat.txt"
    concat_txt.write_text("\n".join([f"file '{f.name}'" for f in normalized_files]), encoding="utf-8")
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