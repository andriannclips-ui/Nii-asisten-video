import os
import tempfile
from pathlib import Path
from dotenv import load_dotenv
import streamlit as st
from google import genai

from brain import generate_storyboard, make_gemini_client
from media_engine import (
    upload_local_file,
    generate_free_image,
    generate_keyframe_image,
    generate_video_clip,
    generate_voiceover,
)
from video_editor import build_final_video

load_dotenv()
st.set_page_config(page_title="Asisten AI Pembuat Video", layout="wide")

def clean_api_key(raw: str) -> str:
    val = (raw or "").strip()
    if "=" in val and val.upper().startswith(("GEMINI_API_KEY", "GOOGLE_API_KEY", "FAL_KEY")):
        val = val.split("=", 1)[1].strip()
    return val.strip('"').strip("'").strip()

def resolve_key(input_val: str, key_names: tuple[str, ...]) -> tuple[str, str]:
    cleaned_in = clean_api_key(input_val)
    if cleaned_in:
        return cleaned_in, "Sidebar"
    try:
        for k in key_names:
            if k in st.secrets and str(st.secrets[k]).strip():
                return clean_api_key(str(st.secrets[k])), f"Secrets ({k})"
    except Exception:
        pass
    for k in key_names:
        if os.environ.get(k):
            return clean_api_key(os.environ[k]), f"Env ({k})"
    return "", "Kosong"

def mask_key(key: str) -> str:
    if not key:
        return "(kosong)"
    if len(key) <= 10:
        return f"{key[:2]}*** (panjang {len(key)})"
    return f"{key[:6]}***{key[-4:]} (panjang {len(key)})"

st.title("🎬 Asisten AI Pembuat Video")
st.caption("Mendukung Mode Gratis (Tanpa Saldo fal.ai) & Mode Pro")

with st.sidebar:
    st.header("⚙️ Pengaturan")
    tier_mode = st.radio(
        "Pilih Jalur Mesin",
        ["Mode Gratis (Rp 0 - Tanpa fal.ai)", "Mode Pro (fal.ai - Butuh Saldo)"],
    )
    is_free_mode = "Gratis" in tier_mode

    gemini_input = st.text_input("Gemini API Key (opsional jika sudah di Secrets)", type="password")
    active_gemini_key, gemini_source = resolve_key(gemini_input, ("GEMINI_API_KEY", "GOOGLE_API_KEY"))

    # Indikator diagnostik aman
    st.caption(f"Sumber: **{gemini_source}** | Key: `{mask_key(active_gemini_key)}`")
    if active_gemini_key:
        if not active_gemini_key.startswith("AIza"):
            st.warning("⚠️ Key tidak diawali `AIza`. Pastikan ini Gemini API Key dari aistudio.google.com.")
        elif len(active_gemini_key) < 35 or "..." in active_gemini_key:
            st.warning("⚠️ Panjang key tidak wajar atau masih berisi teks contoh.")

    if st.button("🔍 Tes Koneksi Gemini"):
        if not active_gemini_key:
            st.error("Key masih kosong!")
        else:
            try:
                test_client = genai.Client(api_key=active_gemini_key)
                res = test_client.models.generate_content(model="gemini-2.5-flash", contents="Balas dengan satu kata: Oke")
                st.success(f"✅ Terhubung! Balasan Gemini: {res.text.strip()}")
            except Exception as e:
                st.error(f"❌ Ditolak Google: {e}")

    fal_input = ""
    video_model = "bytedance/seedance-2.0/image-to-video"
    if not is_free_mode:
        fal_input = st.text_input("fal.ai API Key (opsional jika sudah di Secrets)", type="password")
        video_model = st.selectbox(
            "Model Video (fal.ai)",
            ["bytedance/seedance-2.0/image-to-video", "fal-ai/veo3.1/image-to-video"],
        )

    mode_label = st.selectbox("Pilih Mode Video", ["Konten TikTok", "Iklan Produk", "Animasi Cerita"])
    mode_map = {
        "Konten TikTok": "tiktok",
        "Iklan Produk": "iklan_produk",
        "Animasi Cerita": "animasi_cerita",
    }
    mode = mode_map[mode_label]
    aspect_ratio = st.radio("Rasio Layar", ["9:16", "16:9"], horizontal=True)

    st.divider()
    st.subheader("🎙️ Sulih Suara (Voiceover)")
    enable_vo = st.checkbox("Aktifkan Sulih Suara AI", value=True)
    if is_free_mode:
        vo_engine = "edge"
        st.caption("Mesin Suara: Edge TTS (Gratis)")
    else:
        vo_engine_label = st.selectbox(
            "Mesin Suara",
            ["Gratis (Edge TTS - Indonesia)", "Premium (ElevenLabs via fal.ai)"],
        )
        vo_engine = "edge" if "Edge" in vo_engine_label else "elevenlabs_fal"

    if vo_engine == "edge":
        edge_voices = {
            "Gadis (Wanita Indonesia)": "id-ID-GadisNeural",
            "Ardi (Pria Indonesia)": "id-ID-ArdiNeural",
        }
        vo_voice_label = st.selectbox("Pilih Suara", list(edge_voices.keys()))
        vo_voice = edge_voices[vo_voice_label]
    else:
        vo_voice = st.selectbox("Pilih Suara ElevenLabs", ["Aria", "Roger", "Sarah", "Charlie", "Rachel", "Liam"])

    mix_original_audio = False if is_free_mode else st.checkbox("Campur dengan efek suara bawaan video", value=True)

active_fal_key, _ = resolve_key(fal_input, ("FAL_KEY",))

for key in ["storyboard", "ref_url", "local_uploads", "keyframes", "voiceovers", "final_video"]:
    if key not in st.session_state:
        st.session_state[key] = [] if key == "local_uploads" else ({} if key in ("keyframes", "voiceovers") else None)

if "work_dir" not in st.session_state:
    st.session_state.work_dir = tempfile.mkdtemp(prefix="aivideo_work_")

col1, col2 = st.columns([2, 1])
with col1:
    idea = st.text_area(
        "Jelaskan ide video yang ingin dibuat:",
        placeholder="Contoh: Iklan produk elektronik yang menarik dan modern.",
        height=110,
    )
with col2:
    uploaded_refs = st.file_uploader(
        "Upload Foto Produk / Gambar Adegan (Bisa pilih lebih dari 1)",
        type=["png", "jpg", "jpeg", "webp"],
        accept_multiple_files=True,
        help="Di Mode Gratis, foto yang diunggah langsung dipakai & dianimasikan dengan gerak kamera FFmpeg.",
    )

if st.button("1️⃣ Buat Naskah & Storyboard", type="primary"):
    if not idea.strip():
        st.warning("Silakan tulis ide video terlebih dahulu.")
    elif not active_gemini_key:
        st.error("GEMINI_API_KEY belum terisi! Masukkan di Sidebar atau menu Secrets Streamlit Cloud.")
    elif (not is_free_mode) and uploaded_refs and not active_fal_key:
        st.error("FAL_KEY belum terisi untuk Mode Pro. Silakan pilih Mode Gratis di Sidebar.")
    else:
        try:
            with st.spinner("Sutradara AI sedang menyusun skenario..."):
                saved_paths = []
                for idx_u, uf in enumerate(uploaded_refs or []):
                    suffix = Path(uf.name).suffix or ".jpg"
                    dest = Path(st.session_state.work_dir) / f"upload_{idx_u}{suffix}"
                    dest.write_bytes(uf.getvalue())
                    saved_paths.append(str(dest))
                st.session_state.local_uploads = saved_paths

                if (not is_free_mode) and saved_paths:
                    st.session_state.ref_url = upload_local_file(saved_paths[0], api_key=active_fal_key)
                else:
                    st.session_state.ref_url = None

                sb = generate_storyboard(
                    user_idea=idea,
                    mode=mode,
                    aspect_ratio=aspect_ratio,
                    api_key=active_gemini_key,
                )
                st.session_state.storyboard = sb
                st.session_state.keyframes = {}
                st.session_state.voiceovers = {}
                st.session_state.final_video = None

                if is_free_mode and saved_paths:
                    for i in range(len(sb.scenes)):
                        st.session_state.keyframes[i] = saved_paths[i % len(saved_paths)]
        except Exception as e:
            st.error(f"Gagal memproses permintaan: {e}")

sb = st.session_state.storyboard
if sb:
    st.divider()
    st.subheader(f"📝 Storyboard: {sb.title}")
    if is_free_mode:
        st.info("Mode Gratis aktif: Gambar tiap adegan akan dianimasikan otomatis menggunakan efek gerak kamera FFmpeg + Sulih Suara Edge TTS.")

    for idx, scene in enumerate(sb.scenes):
        with st.expander(f"Adegan {scene.scene_number}", expanded=True):
            c_txt, c_img = st.columns([2, 1])
            with c_txt:
                scene.visual_prompt = st.text_area("Prompt Visual (Gambar)", scene.visual_prompt, key=f"vp_{idx}")
                scene.motion_prompt = st.text_area("Prompt Gerakan (Video)", scene.motion_prompt, key=f"mp_{idx}")
                scene.narration = st.text_input("Teks Sulih Suara & Subtitle", scene.narration, key=f"nar_{idx}")

                if enable_vo:
                    if idx in st.session_state.voiceovers:
                        st.audio(st.session_state.voiceovers[idx])
                    if st.button(f"🎙️ Buat/Ulang Suara {scene.scene_number}", key=f"btn_vo_{idx}"):
                        try:
                            with st.spinner("Membuat sulih suara..."):
                                out_mp3 = str(Path(st.session_state.work_dir) / f"vo_{idx}_{vo_engine}.mp3")
                                path = generate_voiceover(scene.narration, out_mp3, vo_engine, vo_voice, api_key=active_fal_key)
                                if path:
                                    st.session_state.voiceovers[idx] = path
                            st.rerun()
                        except Exception as e:
                            st.error(f"Gagal membuat sulih suara: {e}")

            with c_img:
                if idx in st.session_state.keyframes:
                    st.image(st.session_state.keyframes[idx])

                if is_free_mode:
                    custom_scene_img = st.file_uploader(
                        f"Ganti Foto Adegan {scene.scene_number}",
                        type=["png", "jpg", "jpeg", "webp"],
                        key=f"up_sc_{idx}",
                    )
                    if custom_scene_img:
                        suffix = Path(custom_scene_img.name).suffix or ".jpg"
                        dest = Path(st.session_state.work_dir) / f"scene_{idx}{suffix}"
                        dest.write_bytes(custom_scene_img.getvalue())
                        st.session_state.keyframes[idx] = str(dest)
                        st.rerun()

                    if st.button(f"🎨 Buat Gambar AI Gratis {scene.scene_number}", key=f"btn_free_img_{idx}"):
                        try:
                            with st.spinner("Membuat gambar AI gratis..."):
                                out_img = str(Path(st.session_state.work_dir) / f"free_img_{idx}.jpg")
                                path = generate_free_image(
                                    f"{sb.main_subject_description}. {scene.visual_prompt}",
                                    out_img,
                                    sb.aspect_ratio,
                                )
                                st.session_state.keyframes[idx] = path
                            st.rerun()
                        except Exception as e:
                            st.error(f"Info gambar gratis: {e}")
                else:
                    if st.button(f"Buat/Ulang Gambar {scene.scene_number}", key=f"btn_img_{idx}"):
                        try:
                            with st.spinner("Membuat gambar..."):
                                refs = [st.session_state.ref_url] if st.session_state.ref_url else None
                                if mode == "animasi_cerita" and not refs and 0 in st.session_state.keyframes and idx > 0:
                                    refs = [st.session_state.keyframes[0]]
                                img_url = generate_keyframe_image(
                                    prompt=f"{sb.main_subject_description}. {scene.visual_prompt}",
                                    aspect_ratio=sb.aspect_ratio,
                                    reference_urls=refs,
                                    api_key=active_fal_key,
                                )
                                st.session_state.keyframes[idx] = img_url
                            st.rerun()
                        except Exception as e:
                            st.error(f"Gagal membuat gambar: {e}")

    col_gen1, col_gen2 = st.columns(2)
    with col_gen1:
        btn_all_label = "2️⃣ Buat Semua Gambar AI Gratis" if is_free_mode else "2️⃣ Generate Semua Gambar Keyframe"
        if st.button(btn_all_label):
            try:
                with st.spinner("Menyiapkan gambar adegan..."):
                    for idx, scene in enumerate(sb.scenes):
                        if is_free_mode:
                            out_img = str(Path(st.session_state.work_dir) / f"free_img_{idx}.jpg")
                            st.session_state.keyframes[idx] = generate_free_image(
                                f"{sb.main_subject_description}. {scene.visual_prompt}",
                                out_img,
                                sb.aspect_ratio,
                            )
                        else:
                            refs = [st.session_state.ref_url] if st.session_state.ref_url else None
                            if mode == "animasi_cerita" and not refs and 0 in st.session_state.keyframes and idx > 0:
                                refs = [st.session_state.keyframes[0]]
                            st.session_state.keyframes[idx] = generate_keyframe_image(
                                prompt=f"{sb.main_subject_description}. {scene.visual_prompt}",
                                aspect_ratio=sb.aspect_ratio,
                                reference_urls=refs,
                                api_key=active_fal_key,
                            )
                st.rerun()
            except Exception as e:
                st.error(f"Gagal membuat gambar: {e}")

    with col_gen2:
        if enable_vo and st.button("🎙️ Generate Semua Sulih Suara"):
            try:
                with st.spinner("Merekam sulih suara AI untuk semua adegan..."):
                    for idx, scene in enumerate(sb.scenes):
                        out_mp3 = str(Path(st.session_state.work_dir) / f"vo_{idx}_{vo_engine}.mp3")
                        path = generate_voiceover(scene.narration, out_mp3, vo_engine, vo_voice, api_key=active_fal_key)
                        if path:
                            st.session_state.voiceovers[idx] = path
                st.rerun()
            except Exception as e:
                st.error(f"Gagal membuat sulih suara: {e}")

if sb and len(st.session_state.keyframes) == len(sb.scenes):
    st.divider()
    if st.button("3️⃣ Render Video & Gabungkan Otomatis", type="primary"):
        try:
            source_list = []
            narrations = []
            vo_list = []
            durations = []

            progress = st.progress(0, text="Memulai rendering...")
            total = len(sb.scenes)

            for idx, scene in enumerate(sb.scenes):
                if enable_vo and idx not in st.session_state.voiceovers and scene.narration.strip():
                    progress.progress(idx / total, text=f"Membuat sulih suara adegan {idx+1}...")
                    out_mp3 = str(Path(st.session_state.work_dir) / f"vo_{idx}_{vo_engine}.mp3")
                    path = generate_voiceover(scene.narration, out_mp3, vo_engine, vo_voice, api_key=active_fal_key)
                    if path:
                        st.session_state.voiceovers[idx] = path

                if is_free_mode:
                    source_list.append(st.session_state.keyframes[idx])
                else:
                    progress.progress(idx / total, text=f"Merender video adegan {idx+1} dari {total}...")
                    clip_url = generate_video_clip(
                        motion_prompt=scene.motion_prompt,
                        image_url=st.session_state.keyframes[idx],
                        model_endpoint=video_model,
                        aspect_ratio=sb.aspect_ratio,
                        api_key=active_fal_key,
                    )
                    source_list.append(clip_url)

                narrations.append(scene.narration)
                vo_list.append(st.session_state.voiceovers.get(idx) if enable_vo else None)
                durations.append(scene.duration_sec)

            progress.progress(0.85, text="Menganimasikan gambar, sulih suara & subtitle (FFmpeg)...")
            out_dir = tempfile.mkdtemp(prefix="aivideo_out_")
            final_path = build_final_video(
                source_list,
                narrations,
                out_dir,
                sb.aspect_ratio,
                voiceover_paths=vo_list,
                mix_original_audio=mix_original_audio,
                scene_durations=durations,
            )
            st.session_state.final_video = final_path
            progress.progress(1.0, text="Selesai!")
        except Exception as e:
            st.error(f"Gagal merender video: {e}")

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