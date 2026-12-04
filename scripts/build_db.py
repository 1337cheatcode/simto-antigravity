#!/usr/bin/env python3
"""
Ekstrak soal CPNS (TWK, TIU, TKP) dan kunci jawaban dari PDF
"BANK SOAL + PEMBAHASAN HOTS SKD CPNS.pdf" ke database SQLite (sql.js compatible).

Skema tabel `soal`:
  uuid, jenis_soal (twk|tiu|tkp), jenis_subtes, soal,
  jawaban_a, jawaban_b, jawaban_c, jawaban_d, jawaban_e, kunci_jawaban (a|b|c|d|e)

Plus tabel `tkp_skor` untuk bobot TKP 5..1 (dengan `soal.kunci_jawaban` == `skor_5`).
"""

import argparse
import os
import re
import sqlite3
import sys
import urllib.request
import uuid
from pathlib import Path

import pymupdf

DEFAULT_PDF_URL = "https://drive.google.com/uc?export=download&id=1T6JS0CIxz5DCYww0-D4PpgWRb6C34i5l"
UUID_NAMESPACE = uuid.UUID("7f3b6a2c-4c8d-4e9b-9b6e-2d9f8d2c1a01")

SIMULASI_FILES = [
    ("19uPliZK4gKCCW2a9AqiLIaISz1wiGsiF", "1_SIMULASI_CPNS_2024.pdf", 1),
    ("1XlsgF1ol1SdIRKveHsCbbj2C-5vkF8AD", "2_SIMULASI_CPNS_2024.pdf", 2),
    ("19o3t1M-OEj3gXvQyc9pn5cER7uUOoUk1", "3_SIMULASI_CPNS_2024.pdf", 3),
    ("1fWcbo6VCPmY7CA0LWQgVqVp6WnygtGpX", "4_SIMULASI_CPNS_2024.pdf", 4),
    ("1wXYFfB11j2hBiWFBKMzHGS_VmLw_slLo", "5_SIMULASI_CPNS_2024.pdf", 5),
    ("1fiFpP4PWiNAG0tFvrMxBjWqsWp_IHnFs", "6_SIMULASI_CPNS_2024.pdf", 6),
    ("10oKXb3lO6e228PPz1y2WJ5HgOyIgRzFt", "7_SIMULASI_CPNS_2024.pdf", 7),
    ("1djGYoJGGj3NuO1ItZDo4e6gyf0W40nA0", "8_SIMULASI_CPNS_2024.pdf", 8),
    ("1BgRsg8tQUdwczcBRvyJkpnDOFl5lDIV1", "9_SIMULASI_CPNS_2024.pdf", 9),
    ("1ai6oD79eKaANQzdSaOvZjS3S73QMhnxW", "10_SIMULASI_CPNS_2024.pdf", 10),
]

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ekstra_bonus_data import EKSTRA_BONUS_QUESTIONS

# Normalisasi nama subtes agar konsisten antara Bagian 1 (Soal) dan Bagian 2 (Kunci)
SUBTES_CANON = {
    "PANCASILA": ("twk", "Pancasila"),
    "SEJARAH INDONESIA": ("twk", "Sejarah Indonesia"),
    "NKRI": ("twk", "NKRI"),
    "UUD 1945 DAN TATA PERUNDANG-UNDANGAN RI": ("twk", "UUD 1945 dan Tata Perundang-undangan RI"),
    "KONSTITUSI RI": ("twk", "Konstitusi RI"),
    "BHINNEKA TUNGGAL IKA": ("twk", "Bhinneka Tunggal Ika"),
    "BHINEKA TUNGGAL IKA": ("twk", "Bhinneka Tunggal Ika"),
    "OTONOMI DAERAH": ("twk", "Otonomi Daerah"),
    "SINONIM": ("tiu", "Sinonim"),
    "ANTONIM": ("tiu", "Antonim"),
    "ANALOGI": ("tiu", "Analogi"),
    "DERET BILANGAN": ("tiu", "Deret Bilangan"),
    "DERET HURUF": ("tiu", "Deret Huruf"),
    "ARITMETIKA SOSIAL": ("tiu", "Aritmetika Sosial"),
    "ARITMATIKA SOSIAL": ("tiu", "Aritmetika Sosial"),
    "TES PEMAHAMAN WACANA": ("tiu", "Pemahaman Wacana"),
    "PEMAHAMAN WACANA": ("tiu", "Pemahaman Wacana"),
    "TES SKALA KEMATANGAN PRIBADI": ("tkp", "Skala Kematangan Pribadi"),
    "SKALA KEMATANGAN PRIBADI": ("tkp", "Skala Kematangan Pribadi"),
}

# Hanya prefiks bahasa Indonesia/serapan yang selalu mempertahankan tanda hubung
HYPHEN_KEEP_PREFIXES = {"non", "e"}

# Pemetaan perbaikan spasi/tanda-hubung akibat layout PDF (case-sensitive/word-boundary aman)
BROKEN_SPACE_REPLACEMENTS = [
    (r"\bKe-bhinneka-an\b", "Kebhinnekaan"),
    (r"\bke-bhinneka-an\b", "kebhinnekaan"),
    (r"\bKo-eksistensi\b", "Koeksistensi"),
    (r"\bko-eksistensi\b", "koeksistensi"),
    (r"\bperundangundangan\b", "perundang-undangan"),
    (r"\bPerundangundangan\b", "Perundang-undangan"),
    (r"\bnilai–nilai\b", "nilai-nilai"),
    (r"\bwe-we\s*nang\s*nya\b", "wewenangnya"),
    (r"\bwe\s+nang\s+nya\b", "wewenangnya"),
    (r"\bwe\s+nang\b", "wewenang"),
    (r"\b(?:se-ba|seba)\s*lik\s*nya\b", "sebaliknya"),
    (r"\bba\s+lik\s+nya\b", "baliknya"),
    (r"\b(?:ke-pa|kepa)\s*da\b", "kepada"),
    (r"\b(?:se-su|sesu)\s*ai\b", "sesuai"),
    (r"\b(?:se-ge|sege)\s*ra\b", "segera"),
    (r"\b(?:se-ka|seka)\s*mar\b", "sekamar"),
    (r"\b(?:pro-vin|provin)\s*si\b", "provinsi"),
    (r"\b(?:ke-bi|kebi)\s*jaksanaan\b", "kebijaksanaan"),
    (r"\bmengeta\s+hui\b", "mengetahui"),
    (r"\bbi\s+jaksanaan\b", "bijaksanaan"),
    (r"\bpe-rang\s+da-gang\b", "perang dagang"),
    (r"\bKe-jam\b", "Kejam"),
    (r"\bKe-manusiaan\b", "Kemanusiaan"),
    (r"\bKe-merdekaan\b", "Kemerdekaan"),
    (r"\bKe-putusan\b", "Keputusan"),
    (r"\bKe-rajaan\b", "Kerajaan"),
    (r"\bKe-satuan\b", "Kesatuan"),
    (r"\bPanca-sila\b", "Pancasila"),
    (r"\bSe-mentara\b", "Sementara"),
    (r"\bmulti-kultural\b", "multikultural"),
    (r"\beks-por\b", "ekspor"),
    (r"\beks-presi\b", "ekspresi"),
    (r"\bpro-duk\b", "produk"),
    (r"\bpro-gram\b", "program"),
    (r"\bpro-sedur\b", "prosedur"),
    (r"\btrans-portasi\b", "transportasi"),
    # Kata terpecah spasi di dalam baris PDF
    (r"\bmema\s+kan\b", "memakan"),
    (r"\bmenye\s+nangkan\b", "menyenangkan"),
    (r"\bmenye\s+lesaikan\b", "menyelesaikan"),
    (r"\bmenye\s+lenggarakan\b", "menyelenggarakan"),
    (r"\bme\s+mahami\b", "memahami"),
    (r"\bme\s+mungkinkan\b", "memungkinkan"),
    (r"\bmenge\s+nai\b", "mengenai"),
    (r"\bmeng\s+ikuti\b", "mengikuti"),
    (r"\bmeng\s+untungkan\b", "menguntungkan"),
    (r"\bmenga\s+takan\b", "mengatakan"),
    (r"\bmengembang\s+kan\b", "mengembangkan"),
    (r"\bmening\s+katkan\b", "meningkatkan"),
    (r"\bmenyebab\s+kan\b", "menyebabkan"),
    (r"\bmendapat\s+kan\b", "mendapatkan"),
    (r"\bmende\s+ngarkan\b", "mendengarkan"),
    (r"\bmene\s+rima\b", "menerima"),
    (r"\bmenja\s+di\b", "menjadi"),
    (r"\bmenja\s+lankan\b", "menjalankan"),
    (r"\bmenar\s+getkan\b", "menargetkan"),
    (r"\bMenen\s+tang\b", "Menentang"),
    (r"\bmenen\s+tang\b", "menentang"),
    (r"\bmeno\s+longnya\b", "menolongnya"),
    (r"\bmemim\s+pin\b", "memimpin"),
    (r"\bmemper\s+tahankan\b", "mempertahankan"),
    (r"\bmemper\s+timbangkan\b", "mempertimbangkan"),
    (r"\bmemper\s+ba\s*iki\b", "memperbaiki"),
    (r"\bdiper\s+baiki\b", "diperbaiki"),
    (r"\bmelak\s+sanakan\b", "melaksanakan"),
    (r"\bmelang\s+gar\b", "melanggar"),
    (r"\bmeru\s+pakan\b", "merupakan"),
    (r"\bmenurun\s+nya\b", "menurunnya"),
    (r"\bmemin\s+ta\b", "meminta"),
    (r"\bber\s+bangsa\b", "berbangsa"),
    (r"\bber\s+masyarakat\b", "bermasyarakat"),
    (r"\bberbe\s+da\b", "berbeda"),
    (r"\bberda\s+sarkan\b", "berdasarkan"),
    (r"\bber\s+dasar\b", "berdasar"),
    (r"\bdibeban\s+kan\b", "dibebankan"),
    (r"\bdila\s+kukan\b", "dilakukan"),
    (r"\bter\s+jadi\b", "terjadi"),
    (r"\bter\s+jadinya\b", "terjadinya"),
    (r"\bma\s+syarakat\b", "masyarakat"),
    (r"\bpe\s+ring\s+kat\b", "peringkat"),
    (r"\bpe\s+merintahan\b", "pemerintahan"),
    (r"\bpemerin\s+tahan\b", "pemerintahan"),
    (r"\bpe\s+madaman\b", "pemadaman"),
    (r"\bpe\s+gawai\b", "pegawai"),
    (r"\bpela\s+ku\b", "pelaku"),
    (r"\bpendi\s+dikan\b", "pendidikan"),
    (r"\bpendu\s+duk\b", "penduduk"),
    (r"\bpeng\s+gunaan\b", "penggunaan"),
    (r"\bpenge\s+cekan\b", "pengecekan"),
    (r"\bpengerjaan\s+nya\b", "pengerjaannya"),
    (r"\bpenurun\s+an\b", "penurunan"),
    (r"\bper\s+dagangan\b", "perdagangan"),
    (r"\bperen\s+canaan\b", "perencanaan"),
    (r"\bpernya\s+taan\b", "pernyataan"),
    (r"\bperta\s+hanan\b", "pertahanan"),
    (r"\bpertemu\s+an\b", "pertemuan"),
    (r"\bperwa\s+kilan\b", "perwakilan"),
    (r"\bkebi\s+jakan\b", "kebijakan"),
    (r"\bke\s+sempatan\b", "kesempatan"),
    (r"\bkegi\s+atan\b", "kegiatan"),
    (r"\bkemu\s+dian\b", "kemudian"),
    (r"\bkenda\s+raan\b", "kendaraan"),
    (r"\bkesa\s+tuan\b", "kesatuan"),
    (r"\bKemerde\s+kaan\b", "Kemerdekaan"),
    (r"\bkemerde\s+kaan\b", "kemerdekaan"),
    (r"\bkrono\s+logi\b", "kronologi"),
    (r"\blapor\s+an\b", "laporan"),
    (r"\bmeski\s+pun\b", "meskipun"),
    (r"\bolim\s+piade\b", "olimpiade"),
    (r"\bpa\s+da\b", "pada"),
    (r"\bpab\s+rik\b", "pabrik"),
    (r"\bpu\s+sat\b", "pusat"),
    (r"\bra\s+pat\b", "rapat"),
    (r"\bse\s+gera\b", "segera"),
    (r"\bse\s+perti\b", "seperti"),
    (r"\bseba\s+gai\b", "sebagai"),
    (r"\bseko\s+lah\b", "sekolah"),
    (r"\bselanjut\s+nya\b", "selanjutnya"),
    (r"\bsembo\s+yan\b", "semboyan"),
    (r"\btran\s+saksi\b", "transaksi"),
    (r"\bwila\s+yah\b", "wilayah"),
    (r"\banggo\s+ta\b", "anggota"),
    (r"\batas\s+an\b", "atasan"),
    (r"\bba\s+ik\b", "baik"),
    (r"\bba\s+iki\b", "baiki"),
    (r"\bba\s+las\s+an\b", "balasan"),
    (r"\bba\s+las\b", "balas"),
    (r"\bbo\s+leh\b", "boleh"),
    (r"\bburuk\s+nya\b", "buruknya"),
    (r"\bde\s+fisit\b", "defisit"),
    (r"\bde\s+ngan\b", "dengan"),
    (r"\bdomes\s+tik\b", "domestik"),
    (r"\bka\s+mar\b", "kamar"),
    (r"\bka\s+wasan\b", "kawasan"),
    (r"\bOlah\s+raga\b", "Olahraga"),
    (r"\bolah\s+raga\b", "olahraga"),
    (r"\bPanca\s+sila\b", "Pancasila"),
    (r"\bPeker\s+jaan\b", "Pekerjaan"),
    (r"\bpeker\s+jaan\b", "pekerjaan"),
    (r"\bbagaima\s+na\b", "bagaimana"),
    (r"\btem\s+pur\b", "tempur"),
    (r"\bBo\s+di\b", "Bodi"),
    (r"\bRodrí\s+guez\b", "Rodríguez"),
    (r"\bselma\b", "selama"),
]
_COMPILED_SPACE_FIXES = [(re.compile(pat), repl) for pat, repl in BROKEN_SPACE_REPLACEMENTS]
# Kata-kata berimbuhan ke-/se- yang bukan kata ulang dan bukan bilangan/kapital harus digabung
_STRAY_PREFIX_HYPHEN_RE = re.compile(
    r"\b(ke|se)-([a-zà-öø-ÿ]{3,})\b",
    re.I,
)
# Pengecualian ke-/se- yang sah memakai tanda hubung
_VALID_KE_SE_HYPHEN = {
    "ke-1", "ke-2", "ke-3", "ke-4", "ke-5", "ke-10", "ke-17",
    "se-dki", "se-indonesia", "se-asia", "se-jawa", "se-nusantara",
}


def download_pdf(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"Mengunduh PDF dari {url} -> {dest} ...")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as resp, open(dest, "wb") as f:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            f.write(chunk)
    print(f"Selesai unduh ({dest.stat().st_size:,} bytes).")


def format_line_spans(spans: list[dict]) -> str:
    """Gabungkan spans dalam satu baris, ubah superscript '0' sebelum C/F jadi '°'."""
    parts = []
    for i, s in enumerate(spans):
        txt = s["text"].replace("\xa0", " ")
        # Cek superscript derajat: size < 7.5 dan flags & 1 (superscript) dan teks '0'
        if (s.get("flags", 0) & 1 or s.get("size", 10.0) < 7.5) and txt.strip() == "0":
            next_txt = spans[i + 1]["text"].lstrip() if i + 1 < len(spans) else ""
            if next_txt.startswith(("C", "F", "K", "R")):
                txt = "°"
        parts.append(txt)
    return "".join(parts)


def extract_column_lines(page: pymupdf.Page) -> list[str]:
    """
    Ekstrak baris teks secara sadar-kolom (2 kolom), tetap menjaga urutan blok
    di dalam tiap kolom agar opsi berdampingan (A-C di kiri, D-E di kanan) tidak teracak.
    - Abaikan nomor halaman di margin bawah (y0 >= 675).
    - Gabungkan pecahan bertingkat (numerator kecil tepat di atas denominator).
    """
    mid_x = page.rect.width * 0.48
    pdict = page.get_text("dict")
    col_blocks = {0: [], 1: [], 2: []}

    for b in pdict.get("blocks", []):
        if b.get("type") != 0:
            continue
        bx0, by0, bx1, by1 = b["bbox"]
        # Nomor halaman di bagian bawah halaman
        if by0 >= 675:
            btxt = "".join(s["text"] for l in b.get("lines", []) for s in l.get("spans", [])).strip()
            if btxt.isdigit():
                continue

        # Klasifikasi blok: 0 = full-width header, 1 = kolom kiri, 2 = kolom kanan
        if bx0 < mid_x - 30 and bx1 > mid_x + 30 and (bx1 - bx0) > 150:
            col = 0
        elif bx0 < mid_x:
            col = 1
        else:
            col = 2

        lines_in_block = []
        for l in b.get("lines", []):
            lx0, ly0, lx1, ly1 = l["bbox"]
            txt = format_line_spans(l["spans"]).strip()
            if not txt:
                continue
            lines_in_block.append({
                "x0": lx0,
                "y0": ly0,
                "x1": lx1,
                "y1": ly1,
                "text": txt,
            })
        if lines_in_block:
            col_blocks[col].append((round(by0, 1), round(bx0, 1), lines_in_block))

    ordered = []
    for col in (0, 1, 2):
        blocks_sorted = sorted(col_blocks[col], key=lambda item: (item[0], item[1]))
        # Gabungkan baris berurutan dalam blok; untuk pecahan bertingkat, cek antar-baris berdekatan
        flat = []
        for _, _, blines in blocks_sorted:
            flat.extend(blines)
        i = 0
        while i < len(flat):
            cur = flat[i]
            if (
                i + 1 < len(flat)
                and re.fullmatch(r"\d{1,2}", cur["text"])
                and 0 < (flat[i + 1]["y0"] - cur["y0"]) <= 10.0
                and flat[i + 1]["x1"] >= cur["x0"] - 3.0
                and cur["x0"] >= flat[i + 1]["x0"] - 3.0
            ):
                nxt = flat[i + 1]["text"]
                m_mixed = re.match(r"^(\d+)\s+(\d+)(.*)$", nxt)
                m_simple = re.match(r"^(\d+)(.*)$", nxt)
                if m_mixed:
                    ordered.append(f"{m_mixed.group(1)} {cur['text']}/{m_mixed.group(2)}{m_mixed.group(3)}")
                    i += 2
                    continue
                elif m_simple:
                    ordered.append(f"{cur['text']}/{m_simple.group(1)}{m_simple.group(2)}")
                    i += 2
                    continue
            ordered.append(cur["text"])
            i += 1
    return ordered


def _is_reduplication(w1_l: str, w2_l: str) -> bool:
    """Deteksi kata ulang murni maupun kata ulang berimbuhan (mis. perundang-undangan, sehari-hari, bersatu-padu tidak)."""
    if w1_l == w2_l:
        return True
    # Kupas awalan umum dari kata pertama & akhiran umum dari kata kedua
    s1 = re.sub(r"^(?:meng|meny|mem|men|me|ber|ter|per|pe|di|ke|se)", "", w1_l)
    s2 = re.sub(r"(?:nya|kan|an|i)$", "", w2_l)
    if len(s1) >= 3 and s1 == s2:
        return True
    if len(w1_l) >= 4 and w1_l == s2:
        return True
    if len(s1) >= 4 and s1 == w2_l:
        return True
    # Kasus khusus reduplikasi konsonan luluh: menutup-nutupi, membesar-besarkan, dll.
    if len(s1) >= 3 and len(s2) >= 3 and s1 in s2 and s2.startswith(s1):
        return True
    return False


def join_lines_clean(lines: list[str]) -> str:
    """Gabungkan baris-baris menjadi teks bersih dengan de-hyphenation cerdas."""
    if not lines:
        return ""
    out = []
    for raw in lines:
        line = re.sub(r"[ \t]+", " ", raw).strip()
        if not line:
            continue
        if not out:
            out.append(line)
            continue
        prev = out[-1]
        # Cek apakah baris sebelumnya berakhir dengan tanda hubung pemenggalan kata
        m_prev = re.search(r"([A-Za-zÀ-ÖØ-öø-ÿ]+)-$", prev)
        m_next = re.match(r"^([A-Za-zÀ-ÖØ-öø-ÿ0-9]+)(.*)$", line)
        if m_prev and m_next:
            w1 = m_prev.group(1)
            w2 = m_next.group(1)
            w1_l = w1.lower()
            w2_l = w2.lower()
            keep_hyphen = (
                _is_reduplication(w1_l, w2_l)
                or w1_l in HYPHEN_KEEP_PREFIXES
                or w2[0].isdigit()
                or (w2[0].isupper() and not w1.isupper())
            )
            if keep_hyphen:
                out[-1] = prev + line
            else:
                out[-1] = prev[:-1] + line
        else:
            out.append(line)
    text = " ".join(out)
    text = re.sub(r"[ \t]+", " ", text).strip()
    return text


def clean_text_artifacts(text: str) -> str:
    """Rapikan sisa spasi terpecah dan tanda hubung nyasar akibat PDF typesetting."""
    if not text:
        return text
    for rx, repl in _COMPILED_SPACE_FIXES:
        text = rx.sub(repl, text)

    def _fix_ke_se(m: re.Match) -> str:
        full = m.group(0)
        if full.lower() in _VALID_KE_SE_HYPHEN:
            return full
        # Pertahankan jika kata kedua dimulai huruf kapital (mis. se-DKI, se-Indonesia)
        if m.group(2)[0].isupper():
            return full
        return m.group(1) + m.group(2)

    text = _STRAY_PREFIX_HYPHEN_RE.sub(_fix_ke_se, text)
    text = re.sub(r"[ \t]+", " ", text).strip()
    return text


def normalize_subtes_header(line: str):
    """Kembalikan (jenis_soal, jenis_subtes) jika baris merupakan header subtes, else None."""
    clean = re.sub(r"\s+", " ", line).strip().upper()
    clean = re.sub(r"\s*1\.\s*$", "", clean).strip()
    # Wajib diawali SUBTES <angka/romawi>: kecuali untuk Tes Pemahaman Wacana & Tes Skala Kematangan Pribadi
    m = re.match(r"^SUBTES\s+(?:[IVX]+|\d+)\s*:\s*(.+)$", clean)
    if m:
        key = m.group(1).strip()
        if key in SUBTES_CANON:
            return SUBTES_CANON[key]
        if key.startswith("UUD 1945 DAN TATA"):
            return SUBTES_CANON["UUD 1945 DAN TATA PERUNDANG-UNDANGAN RI"]
        return None
    if clean in ("TES PEMAHAMAN WACANA", "TES SKALA KEMATANGAN PRIBADI"):
        return SUBTES_CANON[clean]
    return None


def extract_all_lines(doc: pymupdf.Document, start_page_1idx: int, end_page_1idx: int) -> list[str]:
    lines = []
    for pno in range(start_page_1idx - 1, end_page_1idx):
        page_lines = extract_column_lines(doc[pno])
        lines.extend(page_lines)
    return lines


def split_into_subtests(lines: list[str]) -> list[tuple[str, str, list[str]]]:
    """Kelompokkan baris berdasarkan (jenis_soal, jenis_subtes)."""
    sections = []
    cur_jenis = None
    cur_subtes = None
    cur_lines = []

    i = 0
    while i < len(lines):
        line = lines[i]
        upper = re.sub(r"\s+", " ", line).strip().upper()

        # Lewati judul bagian utama
        if re.fullmatch(r"(TES WAWASAN KEBANGSAAN(?:\s*\(TWK\))?|TES INTELEGENSI UMUM(?:\s*\(TIU\))?|BAGIAN\s*\d|KUMPULAN SOAL|TES CPNS|KUNCI JAWABAN &|PEMBAHASAN)", upper):
            i += 1
            continue

        # Tangani header 2 baris: "SUBTES 4: UUD 1945 DAN TATA" + "PERUNDANG-UNDANGAN RI"
        if upper.startswith("SUBTES 4:") and i + 1 < len(lines) and "PERUNDANG" in lines[i + 1].upper():
            if cur_jenis:
                sections.append((cur_jenis, cur_subtes, cur_lines))
            cur_jenis, cur_subtes = SUBTES_CANON["UUD 1945 DAN TATA PERUNDANG-UNDANGAN RI"]
            cur_lines = []
            i += 2
            continue

        # Tangani kasus langka seperti "SUBTES VI: ARITMETIKA SOSIAL 1." di satu baris
        m_inline_q1 = re.match(r"^(SUBTES\s+(?:[IVX]+|\d+)\s*:\s*.+?)\s+(1\.\s*.*)$", line, re.I)
        if m_inline_q1:
            sub_hit = normalize_subtes_header(m_inline_q1.group(1))
            if sub_hit:
                if cur_jenis:
                    sections.append((cur_jenis, cur_subtes, cur_lines))
                cur_jenis, cur_subtes = sub_hit
                cur_lines = [m_inline_q1.group(2)]
                i += 1
                continue

        sub_hit = normalize_subtes_header(line)
        if sub_hit:
            if cur_jenis:
                sections.append((cur_jenis, cur_subtes, cur_lines))
            cur_jenis, cur_subtes = sub_hit
            cur_lines = []
            i += 1
            continue

        if cur_jenis:
            # Bersihkan sisa baris "PERUNDANG-UNDANGAN RI" jika terpecah
            if upper == "PERUNDANG-UNDANGAN RI":
                i += 1
                continue
            cur_lines.append(line)
        i += 1

    if cur_jenis:
        sections.append((cur_jenis, cur_subtes, cur_lines))
    return sections


def parse_wacana_passages(lines: list[str]) -> tuple[dict[int, str], list[str]]:
    """
    Untuk subtes Pemahaman Wacana: pisahkan teks bacaan pengantar
    ("Wacana berikut ini untuk menjawab soal nomor 1-4!" atau "Teks berikut untuk menjawab soal nomor 44 dan 45!")
    dari baris soal bernomor, lalu kembalikan (map nomor_soal -> teks_wacana, sisa_baris_soal).
    """
    passage_re = re.compile(
        r"^(?:Wacana|Teks|Bacaan)\s+berikut(?:\s+ini)?\s+untuk\s+menjawab\s+soal\s+nomor\s+(\d+)\s*(?:-|–|s\.?d\.?|sampai|dan)\s*(\d+)\s*[!.:]?\s*$",
        re.I,
    )
    # Pertama gabungkan baris header wacana yang terpecah dua baris
    merged = []
    i = 0
    while i < len(lines):
        l = lines[i].strip()
        if re.match(r"^(?:Wacana|Teks|Bacaan)\s+berikut", l, re.I) and i + 1 < len(lines):
            if not re.search(r"\d+\s*(?:-|–|dan|sampai)\s*\d+", l, re.I):
                combined = l + " " + lines[i + 1].strip()
                if passage_re.match(combined):
                    merged.append(combined)
                    i += 2
                    continue
        merged.append(l)
        i += 1

    passage_map: dict[int, str] = {}
    out_lines: list[str] = []

    i = 0
    while i < len(merged):
        m = passage_re.match(merged[i])
        if m:
            start_no = int(m.group(1))
            end_no = int(m.group(2))
            p_lines = []
            i += 1
            # Kumpulkan paragraf wacana sampai ketemu "<start_no>."
            start_q_re = re.compile(rf"^{start_no}\.\s*(.*)$")
            while i < len(merged):
                if start_q_re.match(merged[i]):
                    break
                p_lines.append(merged[i])
                i += 1
            passage_text = clean_text_artifacts(join_lines_clean(p_lines))
            for qno in range(start_no, end_no + 1):
                passage_map[qno] = passage_text
            continue
        out_lines.append(merged[i])
        i += 1

    return passage_map, out_lines


def split_numbered_blocks(lines: list[str]) -> list[tuple[int, list[str]]]:
    """Pecah daftar baris menjadi blok soal bernomor berurutan (1, 2, 3, ...)."""
    # Kumpulkan nomor yang benar-benar muncul agar angka di tengah rumus (mis. "40." dalam "40.000")
    # tidak menyebabkan loncatan melewati nomor berikutnya yang memang ada.
    items = []
    cur_no = None
    cur_lines = []
    expected_no = 1

    for idx, line in enumerate(lines):
        m = re.match(r"^(\d{1,2})\.\s*(.*)$", line)
        if m:
            num = int(m.group(1))
            rest = m.group(2).strip()
            # Abaikan jika terlihat seperti pecahan angka ribuan yang terpotong ("40." lalu "000")
            if rest.isdigit() and len(rest) == 3:
                if cur_no is not None:
                    cur_lines.append(line)
                continue
            if num == expected_no:
                if cur_no is not None:
                    items.append((cur_no, cur_lines))
                cur_no = num
                expected_no = num + 1
                cur_lines = [rest] if rest else []
                continue
            elif cur_no is not None and cur_no < num <= cur_no + 3 and num <= 60:
                # Hanya izinkan loncatan jika `expected_no.` memang tidak ada lagi di sisa baris
                has_expected = any(
                    re.match(rf"^{expected_no}\.(?:\s|$)", lines[j])
                    for j in range(idx + 1, min(len(lines), idx + 120))
                )
                if not has_expected:
                    items.append((cur_no, cur_lines))
                    cur_no = num
                    expected_no = num + 1
                    cur_lines = [rest] if rest else []
                    continue
        if cur_no is not None:
            cur_lines.append(line)

    if cur_no is not None:
        items.append((cur_no, cur_lines))
    return items


def split_embedded_unnumbered(lines: list[str]) -> list[list[str]]:
    """
    Jika ada soal tanpa nomor yang menempel di bawah jawaban E soal sebelumnya
    (seperti TKP #25 + 'Atasan yang saya sukai...' atau Konstitusi RI #3 + 'Berdasarkan UUD 1945 Pasal 13 ayat 3...'),
    pisahkan menjadi 2 blok baris soal agar tidak ikut terbawa ke jawaban_e.
    """
    # Cari posisi pertama urutan A..E; jika setelah 'E.' terdapat lagi urutan A..E baru,
    # cari baris stem di antara akhir opsi E pertama dan 'A.' kedua.
    markers_found = []
    expected = "A"
    for idx, line in enumerate(lines):
        s = line.strip()
        m = re.match(r"^([A-E])\.\s*(.*)$", s)
        if m and m.group(1) == expected:
            markers_found.append((idx, expected))
            if expected == "E":
                # Cek apakah sisa baris masih memuat set A..E penuh lagi
                rest_has_second_a = any(re.match(r"^A\.\s*", lines[j].strip()) for j in range(idx + 1, len(lines)))
                rest_has_second_e = any(re.match(r"^E\.\s*", lines[j].strip()) for j in range(idx + 1, len(lines)))
                if rest_has_second_a and rest_has_second_e:
                    # Cari index 'A.' kedua setelah E pertama
                    second_a_idx = next(j for j in range(idx + 1, len(lines)) if re.match(r"^A\.\s*", lines[j].strip()))
                    # Cari awal stem soal kedua: mundur dari second_a_idx sampai akhir jawaban E pertama
                    # Ciri awal stem: baris setelah E pertama yang memulai kalimat baru (mis. "Atasan yang..." / "Berdasarkan UUD...")
                    split_idx = None
                    for j in range(idx + 1, second_a_idx):
                        st = lines[j].strip()
                        if st and (st.startswith("Atasan yang") or st.startswith("Berdasarkan UUD")):
                            split_idx = j
                            break
                    if split_idx is None and second_a_idx > idx + 2:
                        # Fallback: ambil baris tepat setelah baris opsi E pertama berakhir (kalimat berakhiran … atau ?)
                        for j in range(second_a_idx - 1, idx, -1):
                            if re.search(r"(?:…|\.\.\.|\?)\s*$", lines[j].strip()):
                                # Mundur ke awal kalimat stem (huruf kapital)
                                k = j
                                while k > idx + 1 and not lines[k - 1].strip()[0:1].isupper():
                                    k -= 1
                                split_idx = k
                                break
                    if split_idx is not None and split_idx > idx:
                        return [lines[:split_idx], lines[split_idx:]]
                break
            expected = chr(ord(expected) + 1)
    return [lines]


def parse_question_block(lines: list[str]) -> dict | None:
    """
    Pisahkan blok satu soal menjadi stem `soal` dan opsi `a..e`.
    Mendukung opsi A. ... B. ... C. ... D. ... E. ... baik pada baris sendiri maupun inline.
    """
    # Normalisasi tiap baris; pisah jika ada opsi inline seperti "A. ... B. ..."
    expanded = []
    opt_inline_re = re.compile(r"(?:^|\s)([A-E]\.)\s+")
    for line in lines:
        # Jangan pecah singkatan umum seperti "M. Yamin", "H. Agus", "S.E.", "A.H. Nasution", "P.B."
        # Hanya pecah di awal baris atau setelah spasi jika huruf adalah A..E diikuti titik dan spasi
        stripped = line.strip()
        if re.match(r"^[A-E]\.\s*", stripped):
            expanded.append(stripped)
        else:
            expanded.append(stripped)

    # Cari posisi kemunculan marker opsi A., B., C., D., E. di awal baris
    # atau di tengah baris jika didahului opsi sebelumnya (untuk deret/pilihan pendek inline)
    markers = []
    next_expected = "A"
    for idx, line in enumerate(expanded):
        # Cek di awal baris: "A." atau "A. teks"
        m_start = re.match(r"^([A-E])\.\s*(.*)$", line)
        if m_start and m_start.group(1) == next_expected:
            markers.append((idx, 0, m_start.group(1)))
            next_expected = chr(ord(next_expected) + 1) if next_expected < "E" else None
            if next_expected is None:
                continue
            # Cek apakah di baris yang sama ada opsi berikutnya
            rest_offset = m_start.start(2)
            while next_expected:
                sub = line[rest_offset:]
                m_mid = re.search(rf"\s+({next_expected})\.\s+", sub)
                if not m_mid:
                    break
                abs_pos = rest_offset + m_mid.start(1)
                markers.append((idx, abs_pos, next_expected))
                rest_offset = abs_pos + 2
                next_expected = chr(ord(next_expected) + 1) if next_expected < "E" else None
            continue

        # Jika tidak di awal baris, tapi sudah berada di tengah opsi atau teks berakhir
        if next_expected and next_expected != "A":
            pos = 0
            while next_expected:
                sub = line[pos:]
                m_mid = re.search(rf"\s+({next_expected})\.\s+", sub)
                if not m_mid:
                    break
                abs_pos = pos + m_mid.start(1)
                markers.append((idx, abs_pos, next_expected))
                pos = abs_pos + 2
                next_expected = chr(ord(next_expected) + 1) if next_expected < "E" else None

    if len(markers) != 5 or [m[2] for m in markers] != ["A", "B", "C", "D", "E"]:
        return None

    # Bangun potongan baris per segmen (stem, a, b, c, d, e)
    # Konversi seluruh `expanded` menjadi string berbaris dengan offset agar pemotongan presisi
    joined_with_nl = "\n".join(expanded)
    line_starts = []
    cur = 0
    for l in expanded:
        line_starts.append(cur)
        cur += len(l) + 1

    abs_positions = [line_starts[idx] + offset for idx, offset, _ in markers]

    stem_raw = joined_with_nl[: abs_positions[0]].splitlines()
    opts_raw = {}
    for k, letter in enumerate(["a", "b", "c", "d", "e"]):
        start = abs_positions[k] + 2  # lewati "X."
        end = abs_positions[k + 1] if k + 1 < 5 else len(joined_with_nl)
        seg_lines = joined_with_nl[start:end].splitlines()
        opts_raw[letter] = clean_text_artifacts(join_lines_clean(seg_lines))

    # Pertahankan baris baru untuk daftar pernyataan bernomor seperti "1) ... 2) ..."
    stem_lines_clean = []
    buf = []
    for sl in stem_raw:
        s = sl.strip()
        if not s:
            continue
        if re.match(r"^\d+\)\s+", s) or re.match(r"^(?:Pertanyaan|Dari pernyataan)\b", s, re.I):
            if buf:
                stem_lines_clean.append(clean_text_artifacts(join_lines_clean(buf)))
                buf = []
        buf.append(s)
    if buf:
        stem_lines_clean.append(clean_text_artifacts(join_lines_clean(buf)))

    stem = "\n".join(stem_lines_clean).strip()
    if not stem or any(not opts_raw[c] for c in ("a", "b", "c", "d", "e")):
        return None

    return {
        "soal": stem,
        "a": opts_raw["a"],
        "b": opts_raw["b"],
        "c": opts_raw["c"],
        "d": opts_raw["d"],
        "e": opts_raw["e"],
    }


def parse_answer_keys(sections: list[tuple[str, str, list[str]]]) -> tuple[dict, dict]:
    """
    Parse kunci jawaban Bagian 2.
    Mengembalikan:
      - keys: dict[(jenis_soal, jenis_subtes, nomor)] = 'a'..'e'
      - tkp_weights: dict[nomor] = {'5': 'c', '4': 'e', ...}
    """
    keys: dict[tuple[str, str, int], str] = {}
    tkp_weights: dict[int, dict[str, str]] = {}

    for jenis, subtes, lines in sections:
        if jenis == "tkp":
            # Format tabel TKP: "1." lalu 5 huruf skor 5,4,3,2,1 (bisa satu baris atau beberapa baris)
            tokens = []
            for l in lines:
                tokens.extend(l.split())
            i = 0
            while i < len(tokens):
                m_num = re.fullmatch(r"(\d{1,2})\.", tokens[i])
                if m_num and i + 5 < len(tokens):
                    no = int(m_num.group(1))
                    letters = [tokens[i + k].upper() for k in range(1, 6)]
                    if all(lt in {"A", "B", "C", "D", "E"} for lt in letters) and len(set(letters)) == 5:
                        tkp_weights[no] = {
                            "5": letters[0].lower(),
                            "4": letters[1].lower(),
                            "3": letters[2].lower(),
                            "2": letters[3].lower(),
                            "1": letters[4].lower(),
                        }
                        keys[(jenis, subtes, no)] = letters[0].lower()
                        i += 6
                        continue
                i += 1
            continue

        blocks = split_numbered_blocks(lines)
        for no, blines in blocks:
            joined = " ".join(blines)
            # Cari "JAWABAN: X" (termasuk typo PDF "AWABAN: X") atau "Jawaban: X"
            m = re.search(r"\bJ?AWABAN\s*:\s*([A-E])\b", joined, re.I)
            if not m:
                m = re.search(r"\bJawaban\s*:?\s*([A-E])\b", joined)
            if m:
                keys[(jenis, subtes, no)] = m.group(1).lower()
            else:
                # Simpan teks pembahasan untuk fallback pencocokan opsi jika label "Jawaban:" terlewat di PDF
                keys[(jenis, subtes, no)] = ("__TEXT__", joined)

    return keys, tkp_weights


def join_simulasi_lines(lines: list[str]) -> str:
    """Gabungkan baris teks dari PDF Simulasi 2024 (pertahankan tanda hubung di akhir baris)."""
    if not lines:
        return ""
    out = []
    for raw in lines:
        line = re.sub(r"[ \t]+", " ", raw.replace("\xa0", " ")).strip()
        if not line:
            continue
        if not out:
            out.append(line)
            continue
        prev = out[-1]
        if prev.endswith("-"):
            # Tangani kasus "laki -\nlaki" -> "laki-laki" serta pemenggalan "perundang-\nundangan"
            if prev.endswith(" -"):
                out[-1] = prev[:-2] + "-" + line
            else:
                out[-1] = prev + line
        else:
            out.append(line)
    text = " ".join(out)
    text = re.sub(r"\blaki\s*-\s*laki\b", "laki-laki", text, flags=re.I)
    return clean_text_artifacts(text)


def parse_simulasi_question_block(lines: list[str]) -> dict | None:
    """Pisahkan satu soal Simulasi 2024 menjadi stem `soal` dan opsi `a..e` (huruf kecil/besar)."""
    markers = []
    next_expected = "a"
    for idx, line in enumerate(lines):
        stripped = line.strip()
        m = re.match(r"^([a-eA-E])\.\s*(.*)$", stripped)
        if m and m.group(1).lower() == next_expected:
            markers.append((idx, next_expected))
            if next_expected == "e":
                next_expected = None
            else:
                next_expected = chr(ord(next_expected) + 1)

    if len(markers) != 5 or [m[1] for m in markers] != ["a", "b", "c", "d", "e"]:
        return None

    stem_lines = lines[: markers[0][0]]
    stem = join_simulasi_lines(stem_lines)

    opts = {}
    for k, letter in enumerate(["a", "b", "c", "d", "e"]):
        start_idx = markers[k][0]
        end_idx = markers[k + 1][0] if k + 1 < 5 else len(lines)
        first_line = re.sub(r"^[a-eA-E]\.\s*", "", lines[start_idx].strip(), count=1)
        seg = [first_line] + lines[start_idx + 1 : end_idx]
        opts[letter] = join_simulasi_lines(seg)

    if not stem or any(not opts[c] for c in ("a", "b", "c", "d", "e")):
        return None
    return {
        "soal": stem,
        "a": opts["a"],
        "b": opts["b"],
        "c": opts["c"],
        "d": opts["d"],
        "e": opts["e"],
    }


def parse_simulasi_pdf(pdf_path: Path, sim_number: int) -> tuple[list[tuple], dict]:
    """Ekstrak seluruh soal & kunci dari 1 file `SIMULASI CPNS 2024.pdf`."""
    doc = pymupdf.open(str(pdf_path))
    lines = []
    for p in doc:
        mid = p.rect.width * 0.48
        blks = [b for b in p.get_text("blocks") if b[6] == 0]
        left = sorted([b for b in blks if b[0] < mid], key=lambda b: (round(b[1], 1), b[0]))
        right = sorted([b for b in blks if b[0] >= mid], key=lambda b: (round(b[1], 1), b[0]))
        for b in left + right:
            for l in b[4].splitlines():
                s = l.strip()
                if s:
                    lines.append(s)

    pemb_idx = next((idx for idx, l in enumerate(lines) if l.strip().lower() == "pembahasan"), -1)
    if pemb_idx == -1:
        raise RuntimeError(f"Header 'Pembahasan' tidak ditemukan di {pdf_path.name}")

    q_lines = lines[:pemb_idx]
    k_lines = lines[pemb_idx + 1 :]

    expected = 1
    q_blocks = []
    cur_no, cur_buf = None, []
    for l in q_lines:
        m = re.match(r"^(\d{1,3})\.\s*(.*)$", l)
        if m and int(m.group(1)) == expected:
            if cur_no is not None:
                q_blocks.append((cur_no, cur_buf))
            cur_no = expected
            expected += 1
            rest = m.group(2).strip()
            cur_buf = [rest] if rest else []
            continue
        if cur_no is not None:
            cur_buf.append(l)
    if cur_no is not None:
        q_blocks.append((cur_no, cur_buf))

    k_map = {}
    for l in k_lines:
        m = re.match(r"^(\d{1,3})\.\s*Jawaban\s*:\s*([a-eA-E])\b", l)
        if m:
            k_map[int(m.group(1))] = m.group(2).lower()
    # Typo PDF Simulasi #6 nomor 12 ("12. Jawaban : I" padahal pembahasan menyebut alinea II -> opsi b)
    if sim_number == 6 and 12 not in k_map:
        k_map[12] = "b"

    subtes = f"Simulasi CPNS 2024 #{sim_number}"
    out_rows = []
    skipped_parse = []
    skipped_key = []

    for no, buf in q_blocks:
        parsed = parse_simulasi_question_block(buf)
        if not parsed:
            skipped_parse.append(no)
            continue
        kunci = k_map.get(no)
        if not kunci:
            skipped_key.append(no)
            continue
        if no <= 30:
            jenis = "twk"
        elif no <= 65:
            jenis = "tiu"
        else:
            jenis = "tkp"

        row_uuid = str(uuid.uuid5(UUID_NAMESPACE, f"sim2024|{sim_number}|{no}"))
        out_rows.append((
            row_uuid,
            jenis,
            subtes,
            parsed["soal"],
            parsed["a"],
            parsed["b"],
            parsed["c"],
            parsed["d"],
            parsed["e"],
            kunci,
        ))

    stat = {
        "blocks": len(q_blocks),
        "matched": len(out_rows),
        "skipped_parse": skipped_parse,
        "skipped_key": skipped_key,
    }
    return out_rows, stat


def build_database(pdf_path: Path, db_path: Path, simulasi_dir: Path | None = None) -> None:
    doc = pymupdf.open(str(pdf_path))
    print(f"Membuka PDF: {pdf_path} ({len(doc)} halaman)")

    # Bagian 1 (Soal): halaman 3..134
    # Bagian 2 (Kunci & Pembahasan): halaman 136..262
    q_lines = extract_all_lines(doc, 3, 134)
    k_lines = extract_all_lines(doc, 136, len(doc))

    q_sections = split_into_subtests(q_lines)
    k_sections = split_into_subtests(k_lines)

    keys, tkp_weights = parse_answer_keys(k_sections)

    rows = []
    tkp_rows = []
    stats = {}

    for jenis, subtes, slines in q_sections:
        passage_map = {}
        if subtes == "Pemahaman Wacana":
            passage_map, slines = parse_wacana_passages(slines)

        blocks = split_numbered_blocks(slines)
        # Pisahkan soal tanpa nomor yang terbawa di akhir opsi E (seperti TKP #25 & Konstitusi RI #3)
        expanded_blocks: list[tuple[str, int | str, list[str]]] = []
        for no, blines in blocks:
            parts = split_embedded_unnumbered(blines)
            expanded_blocks.append((f"{no}", no, parts[0]))
            for extra_idx, extra_lines in enumerate(parts[1:], start=1):
                suffix = chr(ord("a") + extra_idx)  # 'b', 'c', ...
                expanded_blocks.append((f"{no}{suffix}", f"{no}{suffix}", extra_lines))

        parsed_count = 0
        matched_count = 0
        skipped_parse = []
        skipped_key = []

        for q_id, raw_no, blines in expanded_blocks:
            parsed = parse_question_block(blines)
            if not parsed:
                skipped_parse.append(q_id)
                continue
            parsed_count += 1

            # Pemetaan kunci jawaban (menangani pergeseran nomor PDF di Konstitusi RI & soal tanpa nomor TKP #25b)
            if subtes == "Konstitusi RI":
                if raw_no == "3b":
                    kunci = keys.get((jenis, subtes, 4))
                elif isinstance(raw_no, int) and 4 <= raw_no <= 12:
                    kunci = keys.get((jenis, subtes, raw_no + 1))
                elif raw_no == 13:
                    # Soal #13 ('wewenang Presiden pembentukan perundang-undangan, kecuali'): C (pembahasan DPR+Presiden bukan sepihak)
                    kunci = "c"
                else:
                    kunci = keys.get((jenis, subtes, raw_no))
            elif jenis == "tkp" and raw_no == "25b":
                # Soal tanpa nomor 'Atasan yang saya sukai...': E (selalu menanyakan pendapat & ide bawahan -> 5, B -> 4, C -> 3, A -> 2, D -> 1)
                kunci = "e"
            else:
                kunci = keys.get((jenis, subtes, raw_no))

            if isinstance(kunci, tuple) and kunci[0] == "__TEXT__":
                pembahasan = kunci[1].upper()
                resolved = None
                for opt_letter in ("a", "b", "c", "d", "e"):
                    opt_val = parsed[opt_letter].strip().upper()
                    if opt_val and re.search(rf"\b{re.escape(opt_val)}\b", pembahasan):
                        resolved = opt_letter
                        break
                kunci = resolved
            if not kunci:
                skipped_key.append(q_id)
                continue
            matched_count += 1

            soal_text = parsed["soal"]
            if isinstance(raw_no, int) and raw_no in passage_map and passage_map[raw_no]:
                soal_text = f"Wacana:\n{passage_map[raw_no]}\n\nPertanyaan:\n{soal_text}"

            row_uuid = str(uuid.uuid5(UUID_NAMESPACE, f"{jenis}|{subtes}|{q_id}"))
            row_tuple = (
                row_uuid,
                jenis,
                subtes,
                soal_text,
                parsed["a"],
                parsed["b"],
                parsed["c"],
                parsed["d"],
                parsed["e"],
                kunci,
            )
            # Validasi ketat: pastikan tidak ada opsi ganda A. ... B. ... yang masih terbawa di dalam kolom
            for col_val in row_tuple[3:9]:
                if re.search(r"\bA\.\s.+\bB\.\s", col_val):
                    raise RuntimeError(f"Terdeteksi soal menempel pada [{jenis}/{subtes} #{q_id}]: {col_val[:120]}")
            rows.append(row_tuple)

            if jenis == "tkp":
                if raw_no == "25b":
                    w = {"5": "e", "4": "b", "3": "c", "2": "a", "1": "d"}
                else:
                    w = tkp_weights.get(raw_no)
                if not w or w["5"] != kunci:
                    raise RuntimeError(f"Bobot TKP tidak cocok pada nomor {q_id}: {w} vs {kunci}")
                tkp_rows.append((row_uuid, w["5"], w["4"], w["3"], w["2"], w["1"]))

        stats[(jenis, subtes)] = {
            "blocks": len(expanded_blocks),
            "parsed": parsed_count,
            "matched": matched_count,
            "skipped_parse": skipped_parse,
            "skipped_key": skipped_key,
        }

    # Tambahkan 10 PDF Simulasi CPNS 2024 & Ekstra Bonus dengan deduplikasi persis
    seen_sigs = set()
    dedup_rows = []
    dup_count = 0

    def _row_sig(r: tuple) -> tuple:
        norm = lambda s: re.sub(r"\s+", " ", s).strip().lower()
        return (r[1], norm(r[3]), norm(r[4]), norm(r[5]), norm(r[6]), norm(r[7]), norm(r[8]))

    for r in rows:
        sig = _row_sig(r)
        if sig in seen_sigs:
            dup_count += 1
            continue
        seen_sigs.add(sig)
        dedup_rows.append(r)

    sim_stats = []
    if simulasi_dir is not None:
        simulasi_dir.mkdir(parents=True, exist_ok=True)
        for fid, fname, sim_no in SIMULASI_FILES:
            sp = simulasi_dir / fname
            if not sp.exists():
                download_pdf(f"https://drive.google.com/uc?export=download&id={fid}", sp)
            s_rows, s_stat = parse_simulasi_pdf(sp, sim_no)
            added = 0
            dups = 0
            for r in s_rows:
                for col_val in r[3:9]:
                    if re.search(r"\bA\.\s.+\bB\.\s", col_val):
                        raise RuntimeError(f"Terdeteksi soal menempel pada [{r[2]}]: {col_val[:120]}")
                sig = _row_sig(r)
                if sig in seen_sigs:
                    dups += 1
                    dup_count += 1
                    continue
                seen_sigs.add(sig)
                dedup_rows.append(r)
                added += 1
            sim_stats.append((f"Simulasi CPNS 2024 #{sim_no}", s_stat, added, dups))

    # Tambahkan 58 soal teks dari Ekstra Bonus Simulasi SKD CPNS1.pdf
    ekstra_added = 0
    ekstra_dups = 0
    for q in EKSTRA_BONUS_QUESTIONS:
        row_uuid = str(uuid.uuid5(UUID_NAMESPACE, f"ekstra_bonus|{q['id']}"))
        r = (
            row_uuid,
            q["jenis_soal"],
            q["jenis_subtes"],
            clean_text_artifacts(q["soal"]),
            clean_text_artifacts(q["a"]),
            clean_text_artifacts(q["b"]),
            clean_text_artifacts(q["c"]),
            clean_text_artifacts(q["d"]),
            clean_text_artifacts(q["e"]),
            q["kunci"].lower(),
        )
        sig = _row_sig(r)
        if sig in seen_sigs:
            ekstra_dups += 1
            dup_count += 1
            continue
        seen_sigs.add(sig)
        dedup_rows.append(r)
        ekstra_added += 1

    rows = dedup_rows

    # Tulis database SQLite
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    cur.execute("PRAGMA page_size = 4096;")
    cur.execute("PRAGMA journal_mode = DELETE;")

    cur.execute("""
        CREATE TABLE soal (
            uuid TEXT PRIMARY KEY,
            jenis_soal TEXT NOT NULL CHECK (jenis_soal IN ('twk', 'tiu', 'tkp')),
            jenis_subtes TEXT NOT NULL,
            soal TEXT NOT NULL,
            jawaban_a TEXT NOT NULL,
            jawaban_b TEXT NOT NULL,
            jawaban_c TEXT NOT NULL,
            jawaban_d TEXT NOT NULL,
            jawaban_e TEXT NOT NULL,
            kunci_jawaban TEXT NOT NULL CHECK (kunci_jawaban IN ('a', 'b', 'c', 'd', 'e'))
        );
    """)
    cur.execute("CREATE INDEX idx_soal_jenis ON soal(jenis_soal);")
    cur.execute("CREATE INDEX idx_soal_subtes ON soal(jenis_soal, jenis_subtes);")

    cur.execute("""
        CREATE TABLE tkp_skor (
            soal_uuid TEXT PRIMARY KEY REFERENCES soal(uuid),
            skor_5 TEXT NOT NULL CHECK (skor_5 IN ('a', 'b', 'c', 'd', 'e')),
            skor_4 TEXT NOT NULL CHECK (skor_4 IN ('a', 'b', 'c', 'd', 'e')),
            skor_3 TEXT NOT NULL CHECK (skor_3 IN ('a', 'b', 'c', 'd', 'e')),
            skor_2 TEXT NOT NULL CHECK (skor_2 IN ('a', 'b', 'c', 'd', 'e')),
            skor_1 TEXT NOT NULL CHECK (skor_1 IN ('a', 'b', 'c', 'd', 'e'))
        );
    """)

    cur.executemany(
        "INSERT INTO soal (uuid, jenis_soal, jenis_subtes, soal, jawaban_a, jawaban_b, jawaban_c, jawaban_d, jawaban_e, kunci_jawaban) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);",
        rows,
    )
    cur.executemany(
        "INSERT INTO tkp_skor (soal_uuid, skor_5, skor_4, skor_3, skor_2, skor_1) VALUES (?, ?, ?, ?, ?, ?);",
        tkp_rows,
    )
    conn.commit()
    conn.close()

    # Ringkasan & validasi
    print("\n=== Ringkasan Ekstraksi Bank Soal HOTS ===")
    for (jenis, subtes), st in stats.items():
        warn = ""
        if st["skipped_parse"] or st["skipped_key"]:
            warn = f" | skip_parse={st['skipped_parse']} skip_key={st['skipped_key']}"
        print(f"  [{jenis.upper()}] {subtes:<40} : {st['matched']:>3}/{st['blocks']:<3}{warn}")

    if sim_stats:
        print("\n=== Ringkasan Ekstraksi 10 Simulasi CPNS 2024 ===")
        for label, st, added, dups in sim_stats:
            warn = ""
            if st["skipped_parse"] or st["skipped_key"]:
                warn = f" | skip_parse={st['skipped_parse']} skip_key={st['skipped_key']}"
            print(f"  {label:<40} : {st['matched']:>3}/{st['blocks']:<3} (masuk={added}, duplikat={dups}){warn}")

    print(f"\n=== Ringkasan Ekstra Bonus ===")
    print(f"  Ekstra Bonus Simulasi SKD CPNS           : {ekstra_added:>3}/{len(EKSTRA_BONUS_QUESTIONS)} (duplikat={ekstra_dups})")

    totals = {"twk": 0, "tiu": 0, "tkp": 0}
    for r in rows:
        totals[r[1]] += 1
    print(f"\nTotal unik tersimpan (duplikat dilewati={dup_count}) -> TWK: {totals['twk']} | TIU: {totals['tiu']} | TKP: {totals['tkp']} | Total: {sum(totals.values())}")
    print("Database ditulis ke:", db_path)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build SQLite CPNS question bank from PDF.")
    parser.add_argument("--pdf", type=str, default="", help="Path ke file PDF Bank Soal HOTS.")
    parser.add_argument("--simulasi-dir", type=str, default="", help="Folder berisi 10 PDF SIMULASI CPNS 2024.")
    parser.add_argument("--out", type=str, default="data/soal_cpns.sqlite", help="Path output database SQLite.")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    pdf_path = Path(args.pdf) if args.pdf else repo_root / "data" / "bank_soal.pdf"
    simulasi_dir = Path(args.simulasi_dir) if args.simulasi_dir else repo_root / "data" / "simulasi_pdfs"
    db_path = Path(args.out)
    if not db_path.is_absolute():
        db_path = repo_root / db_path

    if not pdf_path.exists():
        download_pdf(DEFAULT_PDF_URL, pdf_path)

    build_database(pdf_path, db_path, simulasi_dir=simulasi_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
