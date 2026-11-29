import os
import json
import asyncio
import subprocess
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
import requests
import edge_tts
from google import genai

GEMINI_API_KEY = "".join((os.environ.get("GEMINI_API_KEY") or "").split())
TELEGRAM_TOKEN = "".join((os.environ.get("TELEGRAM_TOKEN") or "").split())
TELEGRAM_CHAT_ID = "".join((os.environ.get("TELEGRAM_CHAT_ID") or "").split())

JUDUL_CERITA = (os.environ.get("JUDUL_INPUT") or "Kebangkitan di usia 18 tahun dengan kekuatan tukang sapu yang menghapus para dewa").strip()
DURASI_PILIHAN = (os.environ.get("DURASI_INPUT") or "30_detik").strip()

client = genai.Client(api_key=GEMINI_API_KEY)
MODEL_GEMINI = "gemini-3.0-flash"

SETTING_DURASI = {
    "30_detik": {"bab": 1, "adegan": 4, "kata": "65-80 kata"},
    "50_detik": {"bab": 1, "adegan": 5, "kata": "110-135 kata"},
    "1_menit":  {"bab": 1, "adegan": 6, "kata": "140-160 kata"},
    "5_menit":  {"bab": 1, "adegan": 12, "kata": "600-700 kata"},
    "25_menit": {"bab": 5, "adegan": 10, "kata": "600-700 kata"},
    "45_menit": {"bab": 9, "adegan": 10, "kata": "600-700 kata"},
    "1_jam":    {"bab": 12, "adegan": 10, "kata": "600-700 kata"},
    "2_jam":    {"bab": 24, "adegan": 10, "kata": "600-700 kata"},
}

PROFIL_SUARA = {
    "narator": {"voice": "id-ID-ArdiNeural", "rate": "+12%", "pitch": "+0Hz"},
    "tokoh_pria": {"voice": "id-ID-ArdiNeural", "rate": "+14%", "pitch": "+4Hz"},
    "tokoh_wanita": {"voice": "id-ID-GadisNeural", "rate": "+12%", "pitch": "+2Hz"},
    "musuh": {"voice": "id-ID-ArdiNeural", "rate": "+8%", "pitch": "-8Hz"},
    "sistem_dewa": {"voice": "id-ID-GadisNeural", "rate": "+16%", "pitch": "-6Hz"}
}

BASE_TG = "https://" + "api.telegram.org" + "/bot" + TELEGRAM_TOKEN

def kirim_pesan_telegram(teks):
    url = BASE_TG + "/sendMessage"
    requests.post(url, data={"chat_id": TELEGRAM_CHAT_ID, "text": teks})

def kirim_video_telegram(file_path, caption):
    url = BASE_TG + "/sendVideo"
    with open(file_path, "rb") as video_file:
        requests.post(url, data={"chat_id": TELEGRAM_CHAT_ID, "caption": caption}, files={"video": video_file})

def buat_konsep_utama(judul, total_bab):
    print("1. Merancang konsep karakter & alur cerita...")
    prompt = f"""
    Kamu adalah penulis utama cerita anime/donghua.
    Buat konsep cerita ORISINAL berdasarkan judul: "{judul}" yang dibagi menjadi {total_bab} bab.
    Dilarang meniru nama karakter/anime yang sudah ada.
    Keluarkan HANYA JSON murni tanpa markdown:
    {{
      "deskripsi_karakter_tetap": "deskripsi fisik detail tokoh utama dalam bahasa Inggris (warna rambut, mata, pakaian) agar konsisten",
      "sinopsis_keseluruhan": "ringkasan alur dari awal sampai akhir cerita dalam bahasa Indonesia"
    }}
    """
    res = client.models.generate_content(model=MODEL_GEMINI, contents=prompt)
    return json.loads(res.text.replace("```json", "").replace("```", "").strip())

def buat_naskah_bab(judul, sinopsis, nomor_bab, total_bab, ringkasan_sebelumnya, jml_adegan, target_kata):
    print(f"2. Menulis naskah Bab {nomor_bab}/{total_bab}...")
    prompt = f"""
    Lanjutkan cerita anime berjudul "{judul}".
    Sinopsis utama: {sinopsis}
    Ringkasan kejadian sebelumnya: {ringkasan_sebelumnya}
    
    Tugas: Tulis naskah untuk BAB {nomor_bab} dari {total_bab} (total {target_kata} bahasa Indonesia, dibagi menjadi tepat {jml_adegan} adegan).
    Gunakan bahasa Indonesia yang dramatis, seru, dan natural gaya recap anime.
    Tentukan "tipe_suara" tiap adegan dari: "narator", "tokoh_pria", "tokoh_wanita", "musuh", atau "sistem_dewa".
    Keluarkan HANYA JSON murni tanpa markdown:
    {{
      "ringkasan_bab_ini": "ringkasan 2 kalimat kejadian di bab ini untuk menyambung ke bab berikutnya",
      "adegan": [
        {{
          "tipe_suara": "narator",
          "teks_ucapan": "teks narasi/dialog bahasa Indonesia",
          "prompt_gambar": "deskripsi adegan bahasa Inggris, modern dark fantasy anime art, dramatic lighting"
        }}
      ]
    }}
    """
    res = client.models.generate_content(model=MODEL_GEMINI, contents=prompt)
    return json.loads(res.text.replace("```json", "").replace("```", "").strip())

def unduh_satu_gambar(args):
    prompt_gambar, karakter_tetap, nama_file = args
    prompt_lengkap = f"{karakter_tetap}, {prompt_gambar}, high quality anime key visual, vertical 9:16, no text, no watermark"
    encoded = urllib.parse.quote(prompt_lengkap)
    url = "https://" + "image.pollinations.ai" + "/prompt/" + encoded + "?width=720&height=1280&nologo=true&model=turbo"
    for _ in range(3):
        try:
            r = requests.get(url, timeout=15)
            if r.status_code == 200 and len(r.content) > 1500:
                with open(nama_file, "wb") as f:
                    f.write(r.content)
                return
        except Exception:
            pass
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=black:s=720x1280:d=1", "-frames:v", "1", nama_file], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

async def buat_suara(teks, tipe_suara, nama_file):
    profil = PROFIL_SUARA.get(tipe_suara, PROFIL_SUARA["narator"])
    komunikasi = edge_tts.Communicate(teks, profil["voice"], rate=profil["rate"], pitch=profil["pitch"])
    await komunikasi.save(nama_file)

def rakit_klip_cepat(gambar, audio, output_mp4):
    cmd = [
        "ffmpeg", "-y", "-loop", "1", "-i", gambar, "-i", audio,
        "-vf", "scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280",
        "-c:v", "libx264", "-preset", "ultrafast", "-tune", "stillimage",
        "-c:a", "aac", "-b:a", "128k", "-shortest", output_mp4
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

async def proses_utama():
    os.makedirs("temp", exist_ok=True)
    cfg = SETTING_DURASI.get(DURASI_PILIHAN, SETTING_DURASI["30_detik"])
    total_bab = cfg["bab"]
    jml_adegan = cfg["adegan"]
    target_kata = cfg["kata"]

    kirim_pesan_telegram(f"⚡ Memulai proses cepat ({DURASI_PILIHAN}): {JUDUL_CERITA}")

    konsep = buat_konsep_utama(JUDUL_CERITA, total_bab)
    karakter = konsep["deskripsi_karakter_tetap"]
    sinopsis = konsep["sinopsis_keseluruhan"]
    ringkasan_lalu = "Cerita baru dimulai."

    daftar_file_klip = []
    urutan_global = 0

    for bab in range(1, total_bab + 1):
        data_bab = buat_naskah_bab(JUDUL_CERITA, sinopsis, bab, total_bab, ringkasan_lalu, jml_adegan, target_kata)
        ringkasan_lalu = data_bab.get("ringkasan_bab_ini", "")
        adegan_list = data_bab["adegan"]

        tugas_gambar = []
        info_klip_bab = []

        for item in adegan_list:
            urutan_global += 1
            f_img = f"temp/img_{urutan_global:04d}.jpg"
            f_aud = f"temp/aud_{urutan_global:04d}.mp3"
            f_vid = f"temp/vid_{urutan_global:04d}.mp4"
            tugas_gambar.append((item["prompt_gambar"], karakter, f_img))
            info_klip_bab.append((item["teks_ucapan"], item["tipe_suara"], f_img, f_aud, f_vid))

        print(f"3. Mengunduh {len(tugas_gambar)} gambar anime secara paralel...")
        with ThreadPoolExecutor(max_workers=5) as executor:
            executor.map(unduh_satu_gambar, tugas_gambar)

        print(f"4. Membuat suara & merakit video Bab {bab}/{total_bab}...")
        for teks, suara, f_img, f_aud, f_vid in info_klip_bab:
            await buat_suara(teks, suara, f_aud)
            rakit_klip_cepat(f_img, f_aud, f_vid)
            if os.path.exists(f_vid):
                daftar_file_klip.append(f_vid)

    print("5. Menggabungkan seluruh klip menjadi video final...")
    with open("temp/daftar.txt", "w") as f:
        for klip in daftar_file_klip:
            f.write(f"file '{os.path.abspath(klip)}'\n")

    output_final = "hasil_anime_final.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0",
        "-i", "temp/daftar.txt", "-c", "copy", output_final
    ])

    ukuran_mb = os.path.getsize(output_final) / (1024 * 1024)
    print(f"Selesai! Ukuran video: {ukuran_mb:.2f} MB")

    if ukuran_mb < 48:
        kirim_video_telegram(output_final, f"🎬 Video Anime Selesai ({DURASI_PILIHAN}): {JUDUL_CERITA}")
    else:
        url_srv = "https://" + "api.gofile.io" + "/servers"
        server_res = requests.get(url_srv).json()
        server_name = server_res["data"]["servers"]["name"]
        url_up = "https://" + server_name + ".gofile.io/contents/uploadfile"
        with open(output_final, "rb") as f_up:
            upload_res = requests.post(url_up, files={"file": f_up}).json()
        link_download = upload_res["data"]["downloadPage"]
        kirim_pesan_telegram(f"✅ Video Panjang Selesai ({DURASI_PILIHAN} | {ukuran_mb:.1f} MB)!\n\nJudul: {JUDUL_CERITA}\n📥 Link Download:\n{link_download}")

if __name__ == "__main__":
    asyncio.run(proses_utama())
