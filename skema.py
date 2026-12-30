"""Memastikan struktur tabel sesuai kebutuhan aplikasi. Dipanggil otomatis saat aplikasi mulai,
jadi tidak perlu menjalankan migrasi manual. Aman dijalankan berulang kali."""
from db import query, execute


def _kolom(tabel):
    return {r["Field"] for r in query(f"SHOW COLUMNS FROM {tabel}")}


def pastikan_skema():
    try:
        tabel = {list(r.values())[0] for r in query("SHOW TABLES")}
        if "riwayat_stok" not in tabel:
            print("[skema] Tabel riwayat_stok belum ada. Jalankan sql/schema_lengkap.sql lalu python check_db.py.")
            return
        if "referensi" not in _kolom("riwayat_stok"):
            execute("ALTER TABLE riwayat_stok ADD COLUMN referensi VARCHAR(30) NULL")
            print("[skema] Kolom riwayat_stok.referensi ditambahkan otomatis.")

        # Status supplier (aktif / nonaktif) untuk supplier yang sempat vakum
        if "supplier" in tabel:
            ks = _kolom("supplier")
            if "aktif" not in ks:
                execute("ALTER TABLE supplier ADD COLUMN aktif TINYINT(1) NOT NULL DEFAULT 1")
                print("[skema] Kolom supplier.aktif ditambahkan otomatis (semua supplier lama = aktif).")
            if "status_diubah" not in ks:
                execute("ALTER TABLE supplier ADD COLUMN status_diubah DATETIME NULL")
                print("[skema] Kolom supplier.status_diubah ditambahkan otomatis.")

        # Profil toko (satu baris, id = 1) untuk kop struk belanja
        if "profil_toko" not in tabel:
            execute("""CREATE TABLE profil_toko (
                         id INT PRIMARY KEY,
                         nama_toko VARCHAR(100) NOT NULL,
                         alamat VARCHAR(255) NULL,
                         no_telepon VARCHAR(20) NULL,
                         catatan_kaki VARCHAR(150) NULL
                       ) ENGINE=InnoDB""")
            print("[skema] Tabel profil_toko dibuat otomatis.")
        if not query("SELECT id FROM profil_toko WHERE id = 1", one=True):
            execute("INSERT INTO profil_toko (id, nama_toko, alamat, no_telepon, catatan_kaki) "
                    "VALUES (1, 'TOKO BESI FAJAR BARU', 'Godean', NULL, 'Terima kasih atas kunjungan Anda')")

        # Uang bayar & kembalian pada transaksi penjualan
        kol = _kolom("penjualan")
        if "uang_bayar" not in kol:
            execute("ALTER TABLE penjualan ADD COLUMN uang_bayar DOUBLE NULL")
            print("[skema] Kolom penjualan.uang_bayar ditambahkan otomatis.")
        if "kembalian" not in kol:
            execute("ALTER TABLE penjualan ADD COLUMN kembalian DOUBLE NULL")
            print("[skema] Kolom penjualan.kembalian ditambahkan otomatis.")

        # Metadata prediksi_stok & UNIQUE KEY agar horizon/model/akurasi konsisten dan bebas duplikat
        if "prediksi_stok" in tabel:
            kp = _kolom("prediksi_stok")
            tambahan_kol = [
                ("horizon_minggu", "INT NULL"),
                ("riwayat_minggu", "INT NULL"),
                ("model_dipilih", "VARCHAR(50) NULL"),
                ("akurasi", "DOUBLE NULL"),
                ("mae", "DOUBLE NULL"),
            ]
            for nama_kol, tipe_kol in tambahan_kol:
                if nama_kol not in kp:
                    execute(f"ALTER TABLE prediksi_stok ADD COLUMN {nama_kol} {tipe_kol}")
                    print(f"[skema] Kolom prediksi_stok.{nama_kol} ditambahkan otomatis.")
            idx_names = {r["Key_name"] for r in query("SHOW INDEX FROM prediksi_stok")}
            if "uq_prediksi_kode_tanggal" not in idx_names:
                dup = query(
                    "SELECT 1 FROM prediksi_stok GROUP BY kode_barang, tanggal_prediksi HAVING COUNT(*) > 1 LIMIT 1",
                    one=True,
                )
                if not dup:
                    execute(
                        "ALTER TABLE prediksi_stok "
                        "ADD UNIQUE KEY uq_prediksi_kode_tanggal (kode_barang, tanggal_prediksi)"
                    )
                    print("[skema] UNIQUE KEY uq_prediksi_kode_tanggal ditambahkan pada prediksi_stok.")

        # Kode kategori untuk generate kode barang otomatis
        if "kategori" in tabel:
            kk = _kolom("kategori")
            if "kode_kategori" not in kk:
                execute("ALTER TABLE kategori ADD COLUMN kode_kategori VARCHAR(10) NULL")
                print("[skema] Kolom kategori.kode_kategori ditambahkan otomatis.")
            kosong_kat = query(
                "SELECT id_kategori, nama_kategori FROM kategori WHERE kode_kategori IS NULL OR kode_kategori = ''"
            )
            if kosong_kat:
                kode_terpakai = {
                    r["kode_kategori"].upper()
                    for r in query(
                        "SELECT kode_kategori FROM kategori WHERE kode_kategori IS NOT NULL AND kode_kategori <> ''"
                    )
                }
                for kat in kosong_kat:
                    b_row = query(
                        """SELECT SUBSTRING_INDEX(kode_barang, '-', 1) AS pref, COUNT(*) AS n
                           FROM barang
                           WHERE id_kategori = %s AND kode_barang LIKE '%%-%%'
                           GROUP BY pref ORDER BY n DESC LIMIT 1""",
                        (kat["id_kategori"],),
                        one=True,
                    )
                    kandidat = (b_row["pref"] if b_row and b_row["pref"] else "".join(
                        w[0] for w in kat["nama_kategori"].upper().split() if w and w[0].isalnum()
                    )[:3] or f"K{kat['id_kategori']}")[:10].upper()
                    dasar = kandidat
                    idx_u = 1
                    while kandidat in kode_terpakai:
                        suf = str(idx_u)
                        kandidat = dasar[: 10 - len(suf)] + suf
                        idx_u += 1
                    kode_terpakai.add(kandidat)
                    execute("UPDATE kategori SET kode_kategori = %s WHERE id_kategori = %s",
                            (kandidat, kat["id_kategori"]))
                print("[skema] Kode kategori lama diisi otomatis.")
            idx_kat = {r["Key_name"] for r in query("SHOW INDEX FROM kategori")}
            if "uq_kategori_kode" not in idx_kat:
                dup_k = query(
                    "SELECT 1 FROM kategori WHERE kode_kategori IS NOT NULL GROUP BY kode_kategori HAVING COUNT(*) > 1 LIMIT 1",
                    one=True,
                )
                if not dup_k:
                    execute("ALTER TABLE kategori ADD UNIQUE KEY uq_kategori_kode (kode_kategori)")
                    print("[skema] UNIQUE KEY uq_kategori_kode ditambahkan pada kategori.")
    except Exception as e:                       # database belum menyala / belum siap
        print("[skema] dilewati:", e)
