import sqlite3, re, os, requests
from datetime import datetime, timedelta
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes

# ===== CONFIG - ISI DI SINI / DI ENV KOYEB =====
TOKEN = os.getenv("8677309280:AAG5Rwcduj_EBYBywCiByp912YxRQNJ3uJ0")  # Token dari BotFather
OCR_API_KEY = os.getenv("K8959552444906388957")  # Key gratis dari ocr.space
DB = "duit.db"

# ===== DATABASE =====
def init_db():
    conn = sqlite3.connect(DB)
    conn.execute("""CREATE TABLE IF NOT EXISTS transaksi (
        id INTEGER PRIMARY KEY,
        jenis TEXT,
        nominal INTEGER,
        keterangan TEXT,
        kategori TEXT,
        tanggal TEXT,
        sumber TEXT DEFAULT 'manual'
    )""")
    # Tabel log revisi biar ketauan kalau ada yang diubah
    conn.execute("""CREATE TABLE IF NOT EXISTS log_revisi (
        id INTEGER PRIMARY KEY,
        transaksi_id INTEGER,
        nominal_lama INTEGER,
        nominal_baru INTEGER,
        keterangan_lama TEXT,
        keterangan_baru TEXT,
        waktu TEXT
    )""")
    conn.commit(); conn.close()

def kategori_otomatis(keterangan):
    k = keterangan.lower()
    if any(x in k for x in ["toge", "kacang", "sayur", "kedelai", "tauge"]): return "Toge"
    if any(x in k for x in ["bensin", "ojek", "parkir", "bengkel", "solar", "pertamax"]): return "Transport"
    if any(x in k for x in ["makan", "jajan", "kopi", "rokok", "sembako", "beras", "indomaret", "alfamart", "warung"]): return "Makan"
    if any(x in k for x in ["pulsa", "kuota", "token", "listrik", "wifi"]): return "Pulsa"
    if any(x in k for x in ["jual", "gaji", "untung", "dagang", "transfer", "bayar"]): return "Usaha"
    return "Lainnya"

def simpan(jenis, nominal, keterangan, sumber="manual"):
    conn = sqlite3.connect(DB)
    kat = kategori_otomatis(keterangan)
    cur = conn.cursor()
    cur.execute("INSERT INTO transaksi (jenis, nominal, keterangan, kategori, tanggal, sumber) VALUES (?,?,?,?,?,?)",
                 (jenis, nominal, keterangan, kat, datetime.now().strftime("%Y-%m-%d %H:%M"), sumber))
    conn.commit()
    last_id = cur.lastrowid
    conn.close()
    return kat, last_id

# ===== START =====
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Halo Bang! 👋 Bot Catat Duit siap.\n\n"
        "=== 1. KETIK MANUAL ===\n"
        "keluar 20000 toge\n"
        "masuk 600000 jual toge\n"
        "keluar 20k bensin\n\n"
        "=== 2. FOTO NOTA ===\n"
        "Kirim foto nota aja, saya bacain.\n"
        "Kalau bener ketik: ya\n"
        "Kalau salah ketik: tidak 45000\n\n"
        "=== 3. REVISI NOTA ===\n"
        "revisi list\n"
        "revisi 45000 (revisi terakhir)\n"
        "revisi 1 45000 toge\n"
        "revisi kategori 1 Makan\n\n"
        "=== 4. LAPORAN ===\n"
        "laporan / laporan minggu / laporan bulan\n"
        "saldo / hapus terakhir"
    )

# ===== REVISI NOTA =====
async def revisi_nota(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.lower().strip()
    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    # Liat list
    if text == "revisi list" or text == "revisi":
        cur.execute("SELECT id, nominal, keterangan, tanggal, sumber FROM transaksi ORDER BY id DESC LIMIT 5")
        rows = cur.fetchall()
        conn.close()
        if not rows:
            await update.message.reply_text("Belum ada transaksi Bang.")
            return
        pesan = "📝 5 TRANSAKSI TERAKHIR:\n\n"
        for i, (idnya, nominal, ket, tgl, sumber) in enumerate(rows, 1):
            icon = "📸" if sumber == "nota" else "⌨️"
            pesan += f"{i}. {icon} Rp {nominal:,} - {ket[:30]} ({tgl})\n"
        pesan += "\nCara revisi:\n"
        pesan += "revisi 45000 -> revisi terakhir jadi 45rb\n"
        pesan += "revisi 1 45000 toge -> revisi nomer 1\n"
        pesan += "revisi kategori 1 Makan"
        await update.message.reply_text(pesan)
        context.user_data["revisi_map"] = {i+1: r[0] for i, r in enumerate(rows)}
        return

    # Revisi kategori
    m_kat = re.match(r"revisi kategori (\d+) (.+)", text)
    if m_kat:
        nomor, kat_baru = m_kat.groups()
        nomor = int(nomor)
        if "revisi_map" not in context.user_data:
            await update.message.reply_text("Ketik 'revisi list' dulu Bang biar tau nomernya.")
            conn.close(); return
        id_beneran = context.user_data["revisi_map"].get(nomor)
        if not id_beneran:
            await update.message.reply_text("Nomernya nggak ada Bang.")
            conn.close(); return
        cur.execute("UPDATE transaksi SET kategori=? WHERE id=?", (kat_baru.capitalize(), id_beneran))
        conn.commit(); conn.close()
        await update.message.reply_text(f"✅ Kategori nota nomer {nomor} udah diganti jadi {kat_baru.capitalize()}")
        return

    # Revisi total + keterangan
    m = re.match(r"revisi(?: (\d+))? (\d+(?:k|000)?)\s*(.*)", text)
    if m:
        nomor_str, nominal_str, ket_baru = m.groups()
        nominal = int(nominal_str.lower().replace("k","000").replace("rb","000"))
        if nomor_str:
            if "revisi_map" not in context.user_data:
                await update.message.reply_text("Ketik 'revisi list' dulu Bang.")
                conn.close(); return
            id_beneran = context.user_data["revisi_map"].get(int(nomor_str))
            label = f"nomer {nomor_str}"
        else:
            cur.execute("SELECT MAX(id) FROM transaksi")
            id_beneran = cur.fetchone()[0]
            label = "terakhir"
        if not id_beneran:
            await update.message.reply_text("Belum ada nota Bang.")
            conn.close(); return
        cur.execute("SELECT nominal, keterangan FROM transaksi WHERE id=?", (id_beneran,))
        lama = cur.fetchone()
        # Simpen log revisi
        cur.execute("INSERT INTO log_revisi (transaksi_id, nominal_lama, nominal_baru, keterangan_lama, keterangan_baru, waktu) VALUES (?,?,?,?,?,?)",
                    (id_beneran, lama[0], nominal, lama[1], ket_baru if ket_baru else lama[1], datetime.now().strftime("%Y-%m-%d %H:%M")))
        if ket_baru:
            cur.execute("UPDATE transaksi SET nominal=?, keterangan=?, kategori=? WHERE id=?", (nominal, ket_baru, kategori_otomatis(ket_baru), id_beneran))
        else:
            cur.execute("UPDATE transaksi SET nominal=? WHERE id=?", (nominal, id_beneran))
        conn.commit(); conn.close()
        await update.message.reply_text(
            f"✅ REVISI BERHASIL!\n\n"
            f"Nota {label}:\n"
            f"Sebelum: Rp {lama[0]:,} - {lama[1][:40]}\n"
            f"Sesudah: Rp {nominal:,} - {ket_baru if ket_baru else lama[1][:40]}"
        )
        return
    conn.close()

# ===== KETIK MANUAL + KONFIRMASI NOTA =====
async def catat_manual(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.lower().strip()

    # Cek revisi dulu
    if text.startswith("revisi"):
        return await revisi_nota(update, context)

    # Cek konfirmasi nota (ya / tidak)
    if "nota_pending" in context.user_data:
        if text == "ya":
            total, hasil = context.user_data["nota_pending"]
            kat, _ = simpan("keluar", total, f"Nota: {hasil[:80]}", sumber="nota")
            await update.message.reply_text(f"✅ Disimpen! Keluar Rp {total:,} - {kat}\nKalau salah, ketik: revisi 45000")
            del context.user_data["nota_pending"]
            return
        if text.startswith("tidak"):
            angka = re.findall(r"\d+", text)
            if angka:
                total_bener = int(angka[0])
                _, hasil = context.user_data["nota_pending"]
                kat, _ = simpan("keluar", total_bener, f"Nota (koreksi): {hasil[:80]}", sumber="nota")
                await update.message.reply_text(f"✅ Oke, simpen yang bener: Rp {total_bener:,} - {kat}")
                del context.user_data["nota_pending"]
                return
            else:
                await update.message.reply_text("Ketiknya: tidak 45000 (isi total yang bener)")
                return

    if text in ["laporan", "laporan minggu", "laporan bulan", "saldo", "hapus terakhir"]:
        return await laporan(update, text)

    m = re.match(r"(keluar|masuk)\s+([\d\.,kK]+)\s*(.*)", text)
    if not m:
        await update.message.reply_text("Format salah Bang. Contoh:\nkeluar 20000 toge\nmasuk 600000 jual toge\nrevisi list")
        return
    jenis, nominal_str, ket = m.groups()
    nominal_str = nominal_str.replace(".", "").replace(",", "").lower().replace("k", "000").replace("rb", "000")
    try:
        nominal = int(nominal_str)
    except:
        await update.message.reply_text("Nominal salah Bang, contoh: 20000 atau 20k")
        return
    if not ket: ket = "tanpa keterangan"
    kat, _ = simpan(jenis, nominal, ket, sumber="manual")
    emoji = "💸" if jenis == "keluar" else "💰"
    await update.message.reply_text(f"{emoji} Berhasil!\n{jenis.upper()}: Rp {nominal:,}\nKeterangan: {ket}\nKategori: {kat}")

# ===== FOTO NOTA AUTO OCR =====
async def foto_nota(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("📸 Lagi baca nota... tunggu bentar ya Bang")
    try:
        photo = await update.message.photo[-1].get_file()
        await photo.download_to_drive("nota.jpg")
        with open("nota.jpg", "rb") as f:
            r = requests.post("https://api.ocr.space/parse/image",
                files={"file": f},
                data={"apikey": OCR_API_KEY, "language": "ind", "isTable": True, "scale": True, "OCREngine": 2}
            )
        hasil = r.json()["ParsedResults"][0]["ParsedText"]
        angka = re.findall(r"(\d{1,3}(?:[.,]\d{3})+)", hasil)
        angka_bersih = [int(a.replace(".", "").replace(",", "")) for a in angka if 1000 <= int(a.replace(".", "").replace(",", "")) <= 10000000]
        total = max(angka_bersih) if angka_bersih else 0
        context.user_data["nota_pending"] = (total, hasil)
        await update.message.reply_text(
            f"📝 Saya baca notanya gini:\n\n{hasil[:400]}\n\n"
            f"Perkiraan TOTAL: Rp {total:,}\n"
            f"Kategori: {kategori_otomatis(hasil)}\n\n"
            f"Kalau bener ketik: ya\n"
            f"Kalau salah ketik: tidak 45000"
        )
    except Exception as e:
        await update.message.reply_text(f"Gagal baca nota Bang, foto agak blur / gelap. Coba foto ulang dari atas, yang terang.\nError: {e}")

# ===== LAPORAN =====
async def laporan(update: Update, text):
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    if text == "saldo":
        cur.execute("SELECT SUM(CASE WHEN jenis='masuk' THEN nominal ELSE -nominal END) FROM transaksi")
        saldo = cur.fetchone()[0] or 0
        await update.message.reply_text(f"💰 Total Saldo: Rp {saldo:,}")
        conn.close(); return
    if text == "hapus terakhir":
        cur.execute("DELETE FROM transaksi WHERE id=(SELECT MAX(id) FROM transaksi)")
        conn.commit()
        await update.message.reply_text("Terakhir udah dihapus Bang.")
        conn.close(); return
    if text == "laporan":
        tanggal = datetime.now().strftime("%Y-%m-%d")
        where = f"tanggal LIKE '{tanggal}%'"
        judul = "HARI INI"
    elif text == "laporan minggu":
        tanggal = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
        where = f"tanggal >= '{tanggal}'"
        judul = "7 HARI TERAKHIR"
    else:
        tanggal = datetime.now().strftime("%Y-%m")
        where = f"tanggal LIKE '{tanggal}%'"
        judul = "BULAN INI"
    cur.execute(f"SELECT SUM(nominal) FROM transaksi WHERE jenis='masuk' AND {where}")
    masuk = cur.fetchone()[0] or 0
    cur.execute(f"SELECT SUM(nominal) FROM transaksi WHERE jenis='keluar' AND {where}")
    keluar = cur.fetchone()[0] or 0
    cur.execute(f"SELECT kategori, SUM(nominal) FROM transaksi WHERE jenis='keluar' AND {where} GROUP BY kategori")
    rincian = cur.fetchall()
    conn.close()
    pesan = f"📊 LAPORAN {judul}\n\nMasuk: Rp {masuk:,}\nKeluar: Rp {keluar:,}\nSisa: Rp {masuk-keluar:,}\n\nRincian Keluar:\n"
    for kat, total in rincian:
        pesan += f"- {kat}: Rp {total:,}\n"
    await update.message.reply_text(pesan)

# ===== JALANIN BOT =====
init_db()
app = ApplicationBuilder().token(TOKEN).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(MessageHandler(filters.PHOTO, foto_nota))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, catat_manual))
print("Bot jalan... manual + nota + revisi aktif")
app.run_polling()
