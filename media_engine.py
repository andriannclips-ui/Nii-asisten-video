import os
import fal_client

def set_fal_key(api_key: str | None = None):
    if api_key:
        os.environ["FAL_KEY"] = api_key

def upload_local_file(file_path: str) -> str:
    """Mengunggah foto produk/karakter lokal ke server fal.ai dan mengembalikan URL."""
    return fal_client.upload_file(file_path)

def generate_keyframe_image(
    prompt: str,
    aspect_ratio: str = "9:16",
    reference_urls: list[str] | None = None,
) -> str:
    """Membuat gambar keyframe. Jika ada gambar referensi, gunakan mode edit agar konsisten."""
    if reference_urls:
        result = fal_client.subscribe(
            "google/nano-banana-2.1/edit",
            arguments={
                "prompt": prompt,
                "image_urls": reference_urls,
                "aspect_ratio": aspect_ratio,
                "resolution": "1K",
            },
        )
    else:
        result = fal_client.subscribe(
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
) -> str:
    """Mengubah gambar keyframe menjadi klip video dengan audio bawaan."""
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

    result = fal_client.subscribe(model_endpoint, arguments=arguments)
    video_info = result.get("video") or result.get("data", {}).get("video", {})
    return video_info["url"]