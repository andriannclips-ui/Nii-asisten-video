import tempfile
from dotenv import load_dotenv
import streamlit as st

from brain import generate_storyboard
from media_engine import (
    set_fal_key,
    upload_local_file,
    generate_keyframe_image,
    generate_video_clip,
)
from video_editor import build_final_video

load_dotenv()
st.set_page_config(page_title="Asisten AI Pembuat Video", layout="wide")

st.title("🎬 Asisten AI Pembuat Video")
st.caption("Mendukung Konten TikTok, Iklan Produk, dan Animasi Cerita")

with st.sidebar:
    st.header("⚙️ Pengaturan")
    gemini_key = st.text_input("Gemini API Key (opsional jika sudah di Secrets)", type="password")
    fal_key = st.text_input("fal.ai API Key (opsional jika sudah di Secrets)", type="password")

    mode_label = st.selectbox(
        "Pilih Mode Video",
        ["Konten TikTok", "Iklan Produk", "Animasi Cerita"]
    )
    mode_map = {
        "Konten TikTok": "tiktok",
        "Iklan Produk": "iklan_produk",
        "Animasi Cerita": "animasi_cerita",
    }
    mode = mode_map[mode_label]

    aspect_ratio = st.radio("Rasio Layar", ["9:16", "16:9"], horizontal=True)
    video_model = st.selectbox(
        "Model Video (fal.ai)",
        [
            "bytedance/seedance-2.0/image-to-video",
            "fal-ai/veo3.1/image-to-video",
        ]
    )

for key in ["storyboard", "ref_url", "keyframes", "clip_urls", "final_video"]:
    if key not in st.session_state:
        st.session_state[key] = None if key not in ("keyframes", "clip_urls") else {}

col1, col2 = st.columns([2, 1])
with col1:
    idea = st.text_area(
        "Jelaskan ide video yang ingin dibuat:",
        placeholder="Contoh: Iklan parfum mewah di atas meja marmer dengan cahaya keemasan, atau cerita anak kucing mencari bintang jatuh gaya 3D Pixar.",
        height=110,
    )
with col2:
    uploaded_ref = st.file_uploader(
        "Upload Foto Produk / Referensi Karakter (Opsional)",
        type=["png", "jpg", "jpeg", "webp"],
        help="Wajib untuk Iklan Produk agar bentuk kemasan tetap akurat."
    )

if st.button("1️⃣ Buat Naskah & Storyboard", type="primary"):
    if not idea.strip():
        st.warning("Silakan tulis ide video terlebih dahulu.")
    else:
        set_fal_key(fal_key or None)
        with st.spinner("Sutradara AI sedang menyusun skenario..."):
            if uploaded_ref:
                with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as tmp:
                    tmp.write(uploaded_ref.read())
                    st.session_state.ref_url = upload_local_file(tmp.name)
            else:
                st.session_state.ref_url = None

            sb = generate_storyboard(
                user_idea=idea,
                mode=mode,
                aspect_ratio=aspect_ratio,
                api_key=gemini_key or None,
            )
            st.session_state.storyboard = sb
            st.session_state.keyframes = {}
            st.session_state.clip_urls = {}
            st.session_state.final_video = None

sb = st.session_state.storyboard
if sb:
    st.divider()
    st.subheader(f"📝 Storyboard: {sb.title}")
    if st.session_state.ref_url:
        st.image(st.session_state.ref_url, caption="Gambar Referensi Utama", width=180)

    for idx, scene in enumerate(sb.scenes):
        with st.expander(f"Adegan {scene.scene_number}", expanded=True):
            c_txt, c_img = st.columns([2, 1])
            with c_txt:
                scene.visual_prompt = st.text_area(
                    "Prompt Visual (Gambar)", scene.visual_prompt, key=f"vp_{idx}"
                )
                scene.motion_prompt = st.text_area(
                    "Prompt Gerakan & Suara (Video)", scene.motion_prompt, key=f"mp_{idx}"
                )
                scene.narration = st.text_input(
                    "Subtitle / Narasi", scene.narration, key=f"nar_{idx}"
                )
            with c_img:
                if idx in st.session_state.keyframes:
                    st.image(st.session_state.keyframes[idx])
                if st.button(f"Buat/Ulang Gambar {scene.scene_number}", key=f"btn_img_{idx}"):
                    set_fal_key(fal_key or None)
                    with st.spinner("Membuat gambar..."):
                        refs = [st.session_state.ref_url] if st.session_state.ref_url else None
                        if mode == "animasi_cerita" and not refs and 0 in st.session_state.keyframes and idx > 0:
                            refs = [st.session_state.keyframes[0]]

                        img_url = generate_keyframe_image(
                            prompt=f"{sb.main_subject_description}. {scene.visual_prompt}",
                            aspect_ratio=sb.aspect_ratio,
                            reference_urls=refs,
                        )
                        st.session_state.keyframes[idx] = img_url
                        st.rerun()

    if st.button("2️⃣ Generate Semua Gambar Keyframe"):
        set_fal_key(fal_key or None)
        with st.spinner("Membuat seluruh gambar adegan..."):
            for idx, scene in enumerate(sb.scenes):
                refs = [st.session_state.ref_url] if st.session_state.ref_url else None
                if mode == "animasi_cerita" and not refs and 0 in st.session_state.keyframes and idx > 0:
                    refs = [st.session_state.keyframes[0]]

                st.session_state.keyframes[idx] = generate_keyframe_image(
                    prompt=f"{sb.main_subject_description}. {scene.visual_prompt}",
                    aspect_ratio=sb.aspect_ratio,
                    reference_urls=refs,
                )
        st.rerun()

if sb and len(st.session_state.keyframes) == len(sb.scenes):
    st.divider()
    if st.button("3️⃣ Render Video & Gabungkan Otomatis", type="primary"):
        set_fal_key(fal_key or None)
        clip_list = []
        narrations = []

        progress = st.progress(0, text="Memulai rendering klip video...")
        total = len(sb.scenes)

        for idx, scene in enumerate(sb.scenes):
            progress.progress(idx / total, text=f"Merender adegan {idx+1} dari {total}...")
            clip_url = generate_video_clip(
                motion_prompt=scene.motion_prompt,
                image_url=st.session_state.keyframes[idx],
                model_endpoint=video_model,
                aspect_ratio=sb.aspect_ratio,
            )
            st.session_state.clip_urls[idx] = clip_url
            clip_list.append(clip_url)
            narrations.append(scene.narration)

        progress.progress(0.9, text="Menggabungkan klip & menanam subtitle (FFmpeg)...")
        out_dir = tempfile.mkdtemp(prefix="aivideo_")
        final_path = build_final_video(clip_list, narrations, out_dir, sb.aspect_ratio)
        st.session_state.final_video = final_path
        progress.progress(1.0, text="Selesai!")

if st.session_state.final_video:
    st.success("🎉 Video Anda siap!")
    st.video(st.session_state.final_video)
    with open(st.session_state.final_video, "rb") as f:
        st.download_button(
            "⬇️ Download Video MP4",
            data=f,
            file_name="hasil_asisten_ai.mp4",
            mime="video/mp4",
        )