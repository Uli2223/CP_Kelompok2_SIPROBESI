from datetime import date, timedelta
from db import query


def fmt_rupiah(v):
    return "Rp" + "{:,.0f}".format(v or 0).replace(",", ".")


def fmt_tgl(v):
    return v.strftime("%d/%m/%Y") if v else "-"


def _i(v):
    return int(v or 0)


def _f(v):
    return float(v or 0)


# ---------- stok ----------
def ringkasan_stok():
    r = query("""
        SELECT COUNT(*) AS total,
               COALESCE(SUM(stok <= stok_minimum), 0) AS krisis,
               COALESCE(SUM(stok > stok_minimum AND stok <= stok_minimum * 1.5), 0) AS menipis,
               COALESCE(SUM(stok > stok_minimum * 1.5), 0) AS aman
        FROM barang
    """, one=True)
    return {k: _i(v) for k, v in r.items()}


def daftar_stok_minimum(limit=5):
    return query("""
        SELECT kode_barang, nama_barang, stok, stok_minimum
        FROM barang
        WHERE stok <= stok_minimum
        ORDER BY stok ASC, nama_barang ASC
        LIMIT %s
    """, (limit,))


# ---------- penjualan ----------
def penjualan_hari_ini():
    r = query("""
        SELECT COALESCE(SUM(total_harga), 0) AS total, COUNT(*) AS jumlah
        FROM penjualan WHERE tanggal_transaksi = CURDATE()
    """, one=True)
    q = query("""
        SELECT COALESCE(SUM(d.jumlah), 0) AS qty, COUNT(DISTINCT d.kode_barang) AS jenis
        FROM detail_penjualan d
        JOIN penjualan p ON p.no_transaksi = d.no_transaksi
        WHERE p.tanggal_transaksi = CURDATE()
    """, one=True)
    return {"total": _f(r["total"]), "jumlah": _i(r["jumlah"]),
            "qty": _i(q["qty"]), "jenis": _i(q["jenis"])}


def transaksi_terakhir(limit=5):
    return query("""
        SELECT no_transaksi, tanggal_transaksi, total_harga
        FROM penjualan
        ORDER BY tanggal_transaksi DESC, no_transaksi DESC
        LIMIT %s
    """, (limit,))


# ---------- barang masuk ----------
def barang_masuk_ringkas():
    r = query("""
        SELECT COUNT(*) AS total,
               COALESCE(SUM(tanggal_masuk = CURDATE()), 0) AS hari_ini
        FROM barang_masuk
    """, one=True)
    return {"total": _i(r["total"]), "hari_ini": _i(r["hari_ini"])}


def barang_diterima_bulan_ini():
    r = query("""
        SELECT COUNT(DISTINCT d.kode_barang) AS n
        FROM detail_barang_masuk d
        JOIN barang_masuk m ON m.id_barang_masuk = d.id_barang_masuk
        WHERE m.tanggal_masuk >= CURDATE() - INTERVAL (DAY(CURDATE()) - 1) DAY
    """, one=True)
    return _i(r["n"])


def barang_masuk_terakhir(limit=5):
    return query("""
        SELECT m.tanggal_masuk, s.nama_supplier, m.total_biaya
        FROM barang_masuk m
        JOIN supplier s ON s.id_supplier = m.id_supplier
        ORDER BY m.tanggal_masuk DESC, m.id_barang_masuk DESC
        LIMIT %s
    """, (limit,))


def total_supplier():
    return _i(query("SELECT COUNT(*) AS n FROM supplier", one=True)["n"])


# ---------- grafik tren ----------
def tren(hari=30):
    awal = hari - 1
    jual = query("""
        SELECT tanggal_transaksi AS tgl, COUNT(*) AS n, SUM(total_harga) AS total
        FROM penjualan WHERE tanggal_transaksi >= CURDATE() - INTERVAL %s DAY
        GROUP BY tanggal_transaksi
    """, (awal,))
    qty = query("""
        SELECT p.tanggal_transaksi AS tgl, SUM(d.jumlah) AS q
        FROM detail_penjualan d JOIN penjualan p ON p.no_transaksi = d.no_transaksi
        WHERE p.tanggal_transaksi >= CURDATE() - INTERVAL %s DAY
        GROUP BY p.tanggal_transaksi
    """, (awal,))
    masuk = query("""
        SELECT tanggal_masuk AS tgl, COUNT(*) AS n, SUM(total_biaya) AS biaya
        FROM barang_masuk WHERE tanggal_masuk >= CURDATE() - INTERVAL %s DAY
        GROUP BY tanggal_masuk
    """, (awal,))
    d_jual = {r["tgl"]: r for r in jual}
    d_qty = {r["tgl"]: _i(r["q"]) for r in qty}
    d_masuk = {r["tgl"]: r for r in masuk}
    hari_list = [date.today() - timedelta(days=i) for i in range(hari - 1, -1, -1)]
    return {
        "labels": [d.strftime("%d/%m") for d in hari_list],
        "transaksi": [_i(d_jual[d]["n"]) if d in d_jual else 0 for d in hari_list],
        "terjual": [d_qty.get(d, 0) for d in hari_list],
        "masuk": [_i(d_masuk[d]["n"]) if d in d_masuk else 0 for d in hari_list],
        "total_penjualan": sum(_f(r["total"]) for r in jual),
        "total_transaksi": sum(_i(r["n"]) for r in jual),
        "total_masuk": sum(_i(r["n"]) for r in masuk),
        "total_biaya": sum(_f(r["biaya"]) for r in masuk),
    }


SERI = {   # kunci: (nama legenda, warna, sumbu)
    "transaksi": ("Transaksi Penjualan", "#5b79e0", "y"),
    "terjual": ("Barang Terjual", "#9b86f3", "y2"),
    "masuk": ("Barang Masuk", "#e8b830", "y3"),
}


def konfigurasi_grafik(t, kunci):
    return {
        "labels": t["labels"],
        "datasets": [{"label": SERI[k][0], "data": t[k], "color": SERI[k][1], "axis": SERI[k][2]} for k in kunci],
    }


# =====================================================================
#  Langkah 12: query bersama untuk halaman Data Barang, Stok, Riwayat, dst.
# =====================================================================
STATUS_SELECT = ("CASE WHEN b.stok <= b.stok_minimum THEN 'krisis' "
                 "WHEN b.stok <= b.stok_minimum * 1.5 THEN 'menipis' ELSE 'aman' END AS status")

STATUS_WHERE = {
    "krisis": "b.stok <= b.stok_minimum",
    "menipis": "b.stok > b.stok_minimum AND b.stok <= b.stok_minimum * 1.5",
    "aman": "b.stok > b.stok_minimum * 1.5",
    "perlu": "b.stok <= b.stok_minimum * 1.5",      # krisis + menipis
}

URUTAN_BARANG = {
    "kode": "b.kode_barang ASC",
    "nama": "b.nama_barang ASC",
    "stok_asc": "b.stok ASC, b.nama_barang ASC",
    "stok_desc": "b.stok DESC, b.nama_barang ASC",
    "selisih": "(b.stok - b.stok_minimum) ASC, b.nama_barang ASC",
}


def like(teks):
    """Bungkus teks pencarian untuk LIKE (karakter % dan _ dianggap huruf biasa)."""
    t = teks.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{t}%"


def paginasi(total, page, per=15):
    pages = max(1, (total + per - 1) // per)
    page = min(max(1, page), pages)
    return {"page": page, "pages": pages, "total": total, "per": per, "offset": (page - 1) * per}


def opsi_kategori():
    return query("SELECT id_kategori AS id, nama_kategori AS nama, kode_kategori AS kode FROM kategori ORDER BY nama_kategori")


def generate_kode_barang(id_kategori, cur=None):
    """Hasilkan kode barang unik otomatis berdasarkan kode_kategori (format: KODE-001)."""
    if cur is not None:
        cur.execute("SELECT kode_kategori FROM kategori WHERE id_kategori = %s", (id_kategori,))
        kat = cur.fetchone()
    else:
        kat = query("SELECT kode_kategori FROM kategori WHERE id_kategori = %s", (id_kategori,), one=True)
    if not kat or not kat.get("kode_kategori"):
        return None
    pref = kat["kode_kategori"].strip().upper()
    prefix_dash = f"{pref}-"
    if cur is not None:
        cur.execute("SELECT kode_barang FROM barang WHERE kode_barang LIKE %s", (prefix_dash + "%",))
        rows = cur.fetchall()
    else:
        rows = query("SELECT kode_barang FROM barang WHERE kode_barang LIKE %s", (prefix_dash + "%",))
    maks_num = 0
    terpakai = set()
    for r in rows:
        kb = r["kode_barang"].upper()
        terpakai.add(kb)
        sisa = kb[len(prefix_dash):]
        if sisa.isdigit():
            maks_num = max(maks_num, int(sisa))
    nomor = maks_num + 1
    while True:
        kandidat = f"{pref}-{nomor:03d}"
        if len(kandidat) > 20:
            kandidat = f"{pref}-{nomor}"
        if kandidat not in terpakai:
            if cur is not None:
                cur.execute("SELECT 1 FROM barang WHERE kode_barang = %s", (kandidat,))
                ada = cur.fetchone()
            else:
                ada = query("SELECT 1 FROM barang WHERE kode_barang = %s", (kandidat,), one=True)
            if not ada:
                return kandidat
        nomor += 1


def opsi_satuan():
    return query("SELECT id_satuan AS id, nama_satuan AS nama FROM satuan ORDER BY nama_satuan")


def opsi_supplier(semua=True):
    """semua=False: hanya supplier aktif (untuk form Barang Masuk)."""
    where = "" if semua else " WHERE aktif = 1"
    return query("SELECT id_supplier AS id, nama_supplier AS nama FROM supplier" + where + " ORDER BY nama_supplier")


def opsi_barang():
    return query("""SELECT b.kode_barang, b.nama_barang, s.nama_satuan
                    FROM barang b JOIN satuan s ON s.id_satuan = b.id_satuan
                    ORDER BY b.nama_barang""")


def barang_daftar(q="", kat="", status="", urut="kode", page=1, per=15):
    where, p = [], []
    if q:
        where.append("(b.nama_barang LIKE %s OR b.kode_barang LIKE %s)")
        p += [like(q), like(q)]
    if kat:
        where.append("b.id_kategori = %s")
        p.append(kat)
    if status in STATUS_WHERE:
        where.append("(" + STATUS_WHERE[status] + ")")
    w = (" WHERE " + " AND ".join(where)) if where else ""
    total = _i(query("SELECT COUNT(*) AS n FROM barang b" + w, p, one=True)["n"])
    pg = paginasi(total, page, per)
    rows = query(f"""
        SELECT b.kode_barang, b.nama_barang, k.nama_kategori, st.nama_satuan,
               b.harga_beli, b.harga_jual, b.stok, b.stok_minimum, {STATUS_SELECT}
        FROM barang b
        JOIN kategori k ON k.id_kategori = b.id_kategori
        JOIN satuan st ON st.id_satuan = b.id_satuan
        {w}
        ORDER BY {URUTAN_BARANG.get(urut, URUTAN_BARANG['kode'])}
        LIMIT %s OFFSET %s
    """, p + [pg["per"], pg["offset"]])
    return rows, pg


def barang_satu(kode):
    return query("""SELECT b.*, k.nama_kategori, st.nama_satuan
                    FROM barang b
                    JOIN kategori k ON k.id_kategori = b.id_kategori
                    JOIN satuan st ON st.id_satuan = b.id_satuan
                    WHERE b.kode_barang = %s""", (kode,), one=True)


def riwayat_daftar(q="", jenis="", dari="", sampai="", page=1, per=15):
    where, p = [], []
    if q:
        where.append("(r.kode_barang LIKE %s OR b.nama_barang LIKE %s OR r.referensi LIKE %s)")
        p += [like(q)] * 3
    if jenis in ("masuk", "keluar"):
        where.append("r.jenis_perubahan = %s")
        p.append(jenis)
    if dari:
        where.append("DATE(r.tanggal) >= %s")
        p.append(dari)
    if sampai:
        where.append("DATE(r.tanggal) <= %s")
        p.append(sampai)
    w = (" WHERE " + " AND ".join(where)) if where else ""
    dasar = "FROM riwayat_stok r JOIN barang b ON b.kode_barang = r.kode_barang" + w
    total = _i(query("SELECT COUNT(*) AS n " + dasar, p, one=True)["n"])
    pg = paginasi(total, page, per)
    rows = query("""SELECT r.id_riwayat, r.tanggal, r.kode_barang, b.nama_barang, r.jenis_perubahan, r.jumlah,
                           r.stok_sebelum, r.stok_sesudah, r.referensi """ + dasar +
                 " ORDER BY r.tanggal DESC, r.id_riwayat DESC LIMIT %s OFFSET %s",
                 p + [pg["per"], pg["offset"]])
    return rows, pg


def riwayat_ringkas():
    r = query("""SELECT COUNT(*) AS total,
                        COALESCE(SUM(jenis_perubahan = 'masuk'), 0) AS masuk,
                        COALESCE(SUM(jenis_perubahan = 'keluar'), 0) AS keluar,
                        COALESCE(SUM(DATE(tanggal) = CURDATE()), 0) AS hari_ini
                 FROM riwayat_stok""", one=True)
    return {k: _i(v) for k, v in r.items()}


def barang_masuk_ringkas_lengkap():
    r = query("""SELECT COUNT(*) AS total,
                        COALESCE(SUM(tanggal_masuk = CURDATE()), 0) AS hari_ini,
                        COALESCE(SUM(tanggal_masuk >= CURDATE() - INTERVAL (DAY(CURDATE()) - 1) DAY), 0) AS bulan_ini
                 FROM barang_masuk""", one=True)
    unit = query("SELECT COALESCE(SUM(jumlah), 0) AS n FROM detail_barang_masuk", one=True)["n"]
    d = {k: _i(v) for k, v in r.items()}
    d["unit"] = _i(unit)
    return d


def barang_masuk_daftar(q="", id_supplier="", dari="", sampai="", page=1, per=15):
    where, p = [], []
    if q:
        where.append("(s.nama_supplier LIKE %s OR CONCAT('BM-', LPAD(m.id_barang_masuk, 4, '0')) LIKE %s)")
        p += [like(q)] * 2
    if id_supplier:
        where.append("m.id_supplier = %s")
        p.append(id_supplier)
    if dari:
        where.append("m.tanggal_masuk >= %s")
        p.append(dari)
    if sampai:
        where.append("m.tanggal_masuk <= %s")
        p.append(sampai)
    w = (" WHERE " + " AND ".join(where)) if where else ""
    total = _i(query("""SELECT COUNT(*) AS n FROM barang_masuk m
                        JOIN supplier s ON s.id_supplier = m.id_supplier""" + w, p, one=True)["n"])
    pg = paginasi(total, page, per)
    rows = query("""
        SELECT m.id_barang_masuk, m.tanggal_masuk, s.nama_supplier, u.nama AS pencatat,
               COUNT(d.id_detail_masuk) AS item, COALESCE(SUM(d.jumlah), 0) AS unit, m.total_biaya
        FROM barang_masuk m
        JOIN supplier s ON s.id_supplier = m.id_supplier
        LEFT JOIN users u ON u.id = m.id_pengguna
        LEFT JOIN detail_barang_masuk d ON d.id_barang_masuk = m.id_barang_masuk
        """ + w + """
        GROUP BY m.id_barang_masuk, m.tanggal_masuk, s.nama_supplier, u.nama, m.total_biaya
        ORDER BY m.tanggal_masuk DESC, m.id_barang_masuk DESC
        LIMIT %s OFFSET %s
    """, p + [pg["per"], pg["offset"]])
    return rows, pg


def daftar_notifikasi(limit=6):
    """Barang yang paling perlu diperhatikan (krisis dulu, lalu menipis) untuk lonceng notifikasi."""
    return query(f"""
        SELECT b.kode_barang, b.nama_barang, b.stok, b.stok_minimum, {STATUS_SELECT}
        FROM barang b
        WHERE b.stok <= b.stok_minimum * 1.5
        ORDER BY (b.stok <= b.stok_minimum) DESC, (b.stok - b.stok_minimum) ASC, b.nama_barang ASC
        LIMIT %s""", (limit,))


# =====================================================================
#  Sprint 2: Penjualan kasir (POS) dan struk
# =====================================================================
_BARANG_POS = ("SELECT b.kode_barang, b.nama_barang, b.harga_jual, b.stok, st.nama_satuan "
               "FROM barang b JOIN satuan st ON st.id_satuan = b.id_satuan WHERE ")


def barang_untuk_kasir():
    return query("SELECT b.kode_barang, b.nama_barang, b.harga_jual, b.stok, st.nama_satuan "
                 "FROM barang b JOIN satuan st ON st.id_satuan = b.id_satuan ORDER BY b.nama_barang")


def cari_barang_teks(teks):
    """Cari barang dari isian kasir: 'KODE | Nama', hanya kode, atau hanya nama persis."""
    teks = (teks or "").strip()
    if not teks:
        return None
    kode = teks.split("|")[0].strip()
    return (query(_BARANG_POS + "b.kode_barang = %s", (kode,), one=True)
            or query(_BARANG_POS + "b.nama_barang = %s", (teks,), one=True))


def opsi_kasir():
    return query("SELECT id, nama FROM users WHERE role = 'kasir' ORDER BY nama")


def penjualan_ringkas():
    r = query("""SELECT COALESCE(SUM(CASE WHEN tanggal_transaksi = CURDATE() THEN total_harga END), 0) AS hari_rp,
                        COALESCE(SUM(tanggal_transaksi = CURDATE()), 0) AS hari_n,
                        COALESCE(SUM(CASE WHEN tanggal_transaksi >= CURDATE() - INTERVAL (DAY(CURDATE()) - 1) DAY
                                          THEN total_harga END), 0) AS bulan_rp
                 FROM penjualan""", one=True)
    unit = query("SELECT COALESCE(SUM(jumlah), 0) AS n FROM detail_penjualan", one=True)["n"]
    return {"hari_rp": _f(r["hari_rp"]), "hari_n": _i(r["hari_n"]), "bulan_rp": _f(r["bulan_rp"]), "unit": _i(unit)}


def penjualan_daftar(q="", id_kasir="", dari="", sampai="", page=1, per=15):
    where, p = [], []
    if q:
        where.append("p.no_transaksi LIKE %s")
        p.append(like(q))
    if id_kasir:
        where.append("p.id_pengguna = %s")
        p.append(id_kasir)
    if dari:
        where.append("p.tanggal_transaksi >= %s")
        p.append(dari)
    if sampai:
        where.append("p.tanggal_transaksi <= %s")
        p.append(sampai)
    w = (" WHERE " + " AND ".join(where)) if where else ""
    total = _i(query("SELECT COUNT(*) AS n FROM penjualan p" + w, p, one=True)["n"])
    pg = paginasi(total, page, per)
    rows = query("""
        SELECT p.no_transaksi, p.tanggal_transaksi, u.nama AS kasir,
               COUNT(d.id_detail_penjualan) AS item, COALESCE(SUM(d.jumlah), 0) AS unit, p.total_harga
        FROM penjualan p
        LEFT JOIN users u ON u.id = p.id_pengguna
        LEFT JOIN detail_penjualan d ON d.no_transaksi = p.no_transaksi
        """ + w + """
        GROUP BY p.no_transaksi, p.tanggal_transaksi, u.nama, p.total_harga
        ORDER BY p.tanggal_transaksi DESC, p.no_transaksi DESC
        LIMIT %s OFFSET %s
    """, p + [pg["per"], pg["offset"]])
    return rows, pg


def penjualan_struk(no):
    h = query("""SELECT p.no_transaksi, p.tanggal_transaksi, p.total_harga, p.uang_bayar, p.kembalian, u.nama AS kasir,
                        (SELECT MIN(tanggal) FROM riwayat_stok WHERE referensi = p.no_transaksi) AS waktu
                 FROM penjualan p LEFT JOIN users u ON u.id = p.id_pengguna
                 WHERE p.no_transaksi = %s""", (no,), one=True)
    if not h:
        return None, []
    items = query("""SELECT d.kode_barang, b.nama_barang, st.nama_satuan, d.jumlah, d.harga_jual, d.subtotal
                     FROM detail_penjualan d
                     JOIN barang b ON b.kode_barang = d.kode_barang
                     JOIN satuan st ON st.id_satuan = b.id_satuan
                     WHERE d.no_transaksi = %s ORDER BY d.id_detail_penjualan""", (no,))
    return h, items


def prediksi_terbaru(limit=3):
    """Prediksi terakhir yang menunjukkan kebutuhan melebihi stok (untuk dashboard Pemilik)."""
    return query("""
        SELECT b.nama_barang, ps.jumlah_prediksi, ps.horizon_minggu, ps.model_dipilih, b.stok, st.nama_satuan
        FROM prediksi_stok ps
        JOIN (SELECT kode_barang, MAX(tanggal_prediksi) AS t FROM prediksi_stok GROUP BY kode_barang) m
             ON m.kode_barang = ps.kode_barang AND m.t = ps.tanggal_prediksi
        JOIN barang b ON b.kode_barang = ps.kode_barang
        JOIN satuan st ON st.id_satuan = b.id_satuan
        WHERE ps.jumlah_prediksi > b.stok
        ORDER BY (ps.jumlah_prediksi - b.stok) DESC, b.nama_barang ASC
        LIMIT %s""", (limit,))


# ------------------------------------------------------------------ Profil toko (kop struk)
PROFIL_BAWAAN = {"nama_toko": "TOKO BESI FAJAR BARU", "alamat": "Godean", "no_telepon": "",
                 "catatan_kaki": "Terima kasih atas kunjungan Anda"}


def profil_toko():
    try:
        r = query("SELECT nama_toko, alamat, no_telepon, catatan_kaki FROM profil_toko WHERE id = 1", one=True)
    except Exception:
        r = None
    return r or dict(PROFIL_BAWAAN)


# ------------------------------------------------------------------ Kartu stok
def kartu_stok(kode, dari="", sampai="", page=1, per=20):
    """Mutasi masuk/keluar satu barang berurutan waktu, lengkap dengan saldo setelah tiap mutasi."""
    where, p = ["r.kode_barang = %s"], [kode]
    if dari:
        where.append("DATE(r.tanggal) >= %s")
        p.append(dari)
    if sampai:
        where.append("DATE(r.tanggal) <= %s")
        p.append(sampai)
    w = " WHERE " + " AND ".join(where)
    dasar = "FROM riwayat_stok r" + w
    ring = query("""SELECT COUNT(*) AS n,
                           COALESCE(SUM(CASE WHEN r.jenis_perubahan = 'masuk' THEN r.jumlah END), 0) AS masuk,
                           COALESCE(SUM(CASE WHEN r.jenis_perubahan = 'keluar' THEN r.jumlah END), 0) AS keluar """
                 + dasar, p, one=True)
    pg = paginasi(_i(ring["n"]), page, per)
    rows = query("SELECT r.tanggal, r.jenis_perubahan, r.jumlah, r.stok_sebelum, r.stok_sesudah, r.referensi "
                 + dasar + " ORDER BY r.tanggal ASC, r.id_riwayat ASC LIMIT %s OFFSET %s",
                 p + [pg["per"], pg["offset"]])
    awal = query("SELECT r.stok_sebelum " + dasar + " ORDER BY r.tanggal ASC, r.id_riwayat ASC LIMIT 1", p, one=True)
    return rows, pg, {"masuk": _i(ring["masuk"]), "keluar": _i(ring["keluar"]),
                      "awal": _i(awal["stok_sebelum"]) if awal else None}


# ------------------------------------------------------------------ Halaman detail
def penjualan_detail(no):
    """Kepala transaksi + rincian barang (kategori dan mutasi stok per barang)."""
    h, _ = penjualan_struk(no)
    if not h:
        return None, []
    items = query("""
        SELECT d.kode_barang, b.nama_barang, k.nama_kategori, st.nama_satuan,
               d.jumlah, d.harga_jual, d.subtotal, r.stok_sebelum, r.stok_sesudah
        FROM detail_penjualan d
        JOIN barang b ON b.kode_barang = d.kode_barang
        JOIN kategori k ON k.id_kategori = b.id_kategori
        JOIN satuan st ON st.id_satuan = b.id_satuan
        LEFT JOIN riwayat_stok r ON r.referensi = d.no_transaksi AND r.kode_barang = d.kode_barang
        WHERE d.no_transaksi = %s ORDER BY d.id_detail_penjualan""", (no,))
    return h, items


def supplier_detail(id_supplier, page=1, per=10):
    """Profil supplier, ringkasan pasokan, riwayat penerimaan, dan barang yang pernah dipasok."""
    sp = query("SELECT id_supplier, nama_supplier, alamat, no_hp, aktif, status_diubah FROM supplier WHERE id_supplier = %s",
               (id_supplier,), one=True)
    if not sp:
        return None
    r = query("""SELECT COUNT(*) AS n, COALESCE(SUM(total_biaya), 0) AS biaya, MAX(tanggal_masuk) AS terakhir
                 FROM barang_masuk WHERE id_supplier = %s""", (id_supplier,), one=True)
    barang = query("""
        SELECT d.kode_barang, b.nama_barang, st.nama_satuan, SUM(d.jumlah) AS unit,
               SUM(d.subtotal) AS biaya, MAX(m.tanggal_masuk) AS terakhir
        FROM detail_barang_masuk d
        JOIN barang_masuk m ON m.id_barang_masuk = d.id_barang_masuk
        JOIN barang b ON b.kode_barang = d.kode_barang
        JOIN satuan st ON st.id_satuan = b.id_satuan
        WHERE m.id_supplier = %s
        GROUP BY d.kode_barang, b.nama_barang, st.nama_satuan
        ORDER BY terakhir DESC, b.nama_barang""", (id_supplier,))
    pg = paginasi(_i(r["n"]), page, per)
    masuk = query("""
        SELECT m.id_barang_masuk, m.tanggal_masuk, m.total_biaya, u.nama AS pencatat,
               COUNT(d.id_detail_masuk) AS item, COALESCE(SUM(d.jumlah), 0) AS unit
        FROM barang_masuk m
        LEFT JOIN users u ON u.id = m.id_pengguna
        LEFT JOIN detail_barang_masuk d ON d.id_barang_masuk = m.id_barang_masuk
        WHERE m.id_supplier = %s
        GROUP BY m.id_barang_masuk, m.tanggal_masuk, m.total_biaya, u.nama
        ORDER BY m.tanggal_masuk DESC, m.id_barang_masuk DESC
        LIMIT %s OFFSET %s""", (id_supplier, pg["per"], pg["offset"]))
    ring = {"transaksi": _i(r["n"]), "biaya": _f(r["biaya"]), "terakhir": r["terakhir"],
            "jenis": len(barang)}
    return {"sp": sp, "ring": ring, "barang": barang, "masuk": masuk, "pg": pg}


def riwayat_satu(id_riwayat):
    return query("""
        SELECT r.*, b.nama_barang, b.stok AS stok_kini, b.stok_minimum, k.nama_kategori, st.nama_satuan
        FROM riwayat_stok r
        JOIN barang b ON b.kode_barang = r.kode_barang
        JOIN kategori k ON k.id_kategori = b.id_kategori
        JOIN satuan st ON st.id_satuan = b.id_satuan
        WHERE r.id_riwayat = %s""", (id_riwayat,), one=True)
