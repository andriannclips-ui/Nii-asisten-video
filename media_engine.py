import os
import asyncio
from urllib.parse import quote
import requests
import fal_client
import edge_tts

def _get_fal_client(api_key: str | None = None) -> fal_client.SyncClient:
    key = (api_key or os.environ.get("FAL_KEY") or "").strip()
    if not key:
        raise ValueError("FAL_KEY masih kosong. Gunakan Mode Gratis di Sidebar atau isi FAL_KEY.")
    return fal_client.SyncClient(key=key)

def upload_local_file(file_path: str, api_key: str | None = None) -> str:
    """Mengunggah foto lokal ke server fal.ai (hanya dipakai di Mode Pro)."""
    client = _get_fal_client(api_key)
    return client.upload_file(file_path)

def generate_free_image(prompt: str, output_path: str, aspect_ratio: str = "9:16") -> str:
    """Membuat gambar AI gratis via Pollinations Classic (tanpa API Key)."""
    width, height = (576, 1024) if aspect_ratio == "9:16" else (1024, 576)
    encoded_prompt = quote(prompt.strip()[:450])
    url = f"https://image.pollinations.ai/prompt/{encoded_prompt}?width={width}&height={height}&nologo=true"

    resp = requests.get(url, timeout=90)
    if resp.status_code == 429:
        raise RuntimeError("Server gambar gratis sedang antre/kena batas 45 detik per IP. Tunggu sebentar atau unggah foto sendiri.")
    resp.raise_for_status()

    with open(output_path, "wb") as f:
        f.write(resp.content)
    return output_path

def generate_keyframe_image(
    prompt: str,
    aspect_ratio: str = "9:16",
    reference_urls: list[str] | None = None,
    api_key: str | None = None,
) -> str:
    """Membuat gambar keyframe berbayar via fal.ai (Mode Pro)."""
    client = _get_fal_client(api_key)
    if reference_urls:
        result = client.subscribe(
            "google/nano-banana-2.1/edit",
            arguments={
                "prompt": prompt,
                "image_urls": reference_urls,
                "aspect_ratio": aspect_ratio,
                "resolution": "1K",
            },
        )
    else:
        result = client.subscribe(
            "google/nano-banana-2.1",
            arguments={
                "prompt": prompt,
                "aspect_ratio": aspect_ratio,
                "resolution": "1K",
            },
        )

    images = result.get("images") or result.get("data", {}).get("images", [])
    return images[0]["url"]

def generate_video_clip(
    motion_prompt: str,
    image_url: str,
    model_endpoint: str = "bytedance/seedance-2.0/image-to-video",
    aspect_ratio: str = "9:16",
    api_key: str | None = None,
) -> str:
    """Mengubah gambar keyframe menjadi klip video via fal.ai (Mode Pro)."""
    client = _get_fal_client(api_key)
    arguments = {
        "prompt": motion_prompt,
        "image_url": image_url,
    }

    if "seedance" in model_endpoint:
        arguments["resolution"] = "720p"
        arguments["generate_audio"] = True
    elif "veo3.1" in model_endpoint:
        arguments["aspect_ratio"] = aspect_ratio
        arguments["generate_audio"] = True

    result = client.subscribe(model_endpoint, arguments=arguments)
    video_info = result.get("video") or result.get("data", {}).get("video", {})
    return video_info["url"]

async def _run_edge_tts(text: str, voice: str, output_path: str):
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(output_path)

def generate_voiceover(
    text: str,
    output_path: str,
    engine: str = "edge",
    voice: str = "id-ID-GadisNeural",
    api_key: str | None = None,
) -> str:
    """Membuat file audio sulih suara (.mp3) dari teks narasi."""
    clean_text = text.strip()
    if not clean_text:
        return ""

    if engine == "edge":
        asyncio.run(_run_edge_tts(clean_text, voice, output_path))
        return output_path

    client = _get_fal_client(api_key)
    result = client.subscribe(
        "fal-ai/elevenlabs/tts/multilingual-v2",
        arguments={
            "text": clean_text,
            "voice": voice,
            "stability": 0.5,
            "similarity_boost": 0.75,
        },
    )
    audio_info = result.get("audio") or result.get("data", {}).get("audio", {})
    audio_url = audio_info["url"]

    resp = requests.get(audio_url, timeout=60)
    resp.raise_for_status()
    with open(output_path, "wb") as f:
        f.write(resp.content)
    return output_path