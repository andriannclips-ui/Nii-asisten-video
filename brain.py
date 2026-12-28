import os
from typing import Literal, List
from pydantic import BaseModel, Field
from google import genai
from google.genai import types

class Scene(BaseModel):
    scene_number: int
    visual_prompt: str = Field(
        description="Prompt detail dalam bahasa Inggris untuk membuat gambar keyframe adegan ini."
    )
    motion_prompt: str = Field(
        description="Prompt detail dalam bahasa Inggris untuk menggerakkan kamera/objek menjadi video, termasuk suara/dialog jika ada."
    )
    narration: str = Field(
        description="Teks narasi/voiceover atau subtitle singkat dalam Bahasa Indonesia untuk adegan ini."
    )
    duration_sec: int = Field(default=5, description="Estimasi durasi klip (4-8 detik).")

class Storyboard(BaseModel):
    title: str
    mode: Literal["tiktok", "iklan_produk", "animasi_cerita"]
    aspect_ratio: Literal["9:16", "16:9"]
    main_subject_description: str = Field(
        description="Deskripsi visual sangat detail (wajah, pakaian, warna, atau bentuk produk) dalam bahasa Inggris untuk menjaga konsistensi antar adegan."
    )
    scenes: List[Scene]

SYSTEM_INSTRUCTIONS = {
    "tiktok": """Kamu adalah Kreator Konten TikTok profesional. 
Buat storyboard video vertikal (9:16) terdiri dari 3-4 adegan. 
Adegan 1 WAJIB menjadi Hook yang sangat menarik perhatian dalam 3 detik pertama. 
Narasi Bahasa Indonesia harus singkat, santai, dan mengundang interaksi.""",

    "iklan_produk": """Kamu adalah Sutradara Iklan Komersial. 
Pengguna menyertakan foto produk referensi. Buat storyboard 3 adegan untuk memamerkan produk tersebut.
PENTING: Pada setiap visual_prompt, tekankan untuk mempertahankan bentuk, warna, dan label produk asli dari gambar referensi, lalu tempatkan di latar studio/lifestyle yang mewah.
Gunakan motion_prompt bertema gerakan kamera sinematik (slow push-in, lighting sweep, product showcase).""",

    "animasi_cerita": """Kamu adalah Sutradara Film Animasi.
Buat alur cerita utuh terdiri dari 4 adegan (awal, konflik, klimaks, penutup).
PENTING: Definisikan karakter utama secara sangat spesifik di 'main_subject_description', lalu ulangi ciri khas karakter tersebut di setiap 'visual_prompt' agar karakter tetap konsisten di semua adegan."""
}

def make_gemini_client(api_key: str) -> genai.Client:
    key = api_key.strip()
    if key.startswith("AQ."):
        return genai.Client(vertexai=True, api_key=key)
    return genai.Client(api_key=key)

def generate_storyboard(
    user_idea: str,
    mode: Literal["tiktok", "iklan_produk", "animasi_cerita"],
    aspect_ratio: Literal["9:16", "16:9"],
    api_key: str | None = None,
) -> Storyboard:
    key = (api_key or os.environ.get("GEMINI_API_KEY") or "").strip()
    client = make_gemini_client(key)

    prompt = (
        f"Mode: {mode}\n"
        f"Rasio Video: {aspect_ratio}\n"
        f"Permintaan Pengguna: {user_idea}\n\n"
        "Buatlah storyboard lengkap sesuai aturan mode di atas."
    )

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTIONS[mode],
            response_mime_type="application/json",
            response_schema=Storyboard,
        ),
    )

    if response.parsed:
        return response.parsed
    return Storyboard.model_validate_json(response.text)