"""DATA CONTOH (karangan) untuk melihat tampilan: supplier, harga, barang masuk, penjualan, riwayat.

  python data_demo.py           -> isi data contoh
  python data_demo.py --hapus   -> hapus data contoh, stok & harga dikembalikan

Penanda: nama supplier berakhiran "(Contoh)", nomor penjualan berawalan TRXC-.
Barang diambil dari database (hasil import_dataset.py). JANGAN dipakai untuk laporan resmi."""
import json
import os
import random
import sys
from datetime import date, datetime, timedelta

from db import query, transaksi
from skema import pastikan_skema

CATATAN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "demo_catatan.json")
SUPPLIER = [
    ("CV Sumber Bangunan (Contoh)", "Jl. Godean Km 7, Sleman", "081200000001"),
    ("UD Mitra Teknik (Contoh)", "Jl. Magelang Km 5, Sleman", "081200000002"),
    ("PT Listrik Jaya (Contoh)", "Jl. Wates Km 4, Bantul", "081200000003"),
    ("Toko Grosir Alat Tukang (Contoh)", "Jl. Kaliurang Km 6, Sleman", "081200000004"),
]
# supplier ke-4 hanya mengirim di awal lalu vakum (dinonaktifkan) agar terlihat contoh status nonaktif
URUT_SUP = [3, 0, 1, 2, 0, 1, 2, 0]
HARGA_SATUAN = {"sak": 55000, "batang": 68000, "lembar": 62000, "buah": 18000, "pcs": 15000,
                "roll": 185000, "kg": 22000, "meter": 9000, "set": 85000, "unit": 250000,
                "dus": 95000, "kaleng": 65000}


def harga_contoh(satuan, rng):
    dasar = HARGA_SATUAN.get(satuan.strip().lower(), 30000)
    beli = round(dasar * rng.uniform(0.8, 1.2) / 500) * 500
    jual = round(beli * 1.18 / 500) * 500
    return float(beli), float(jual)


def isi():
    if os.path.exists(CATATAN):
        sys.exit("Data contoh sudah ada. Hapus dulu: python data_demo.py --hapus")
    kasir = query("SELECT id FROM users WHERE role='kasir' ORDER BY id LIMIT 1", one=True)
    admin = query("SELECT id FROM users WHERE role='admin' ORDER BY id LIMIT 1", one=True)
    if not kasir or not admin:
        sys.exit("Akun admin dan kasir belum ada. Jalankan dulu: python seed_users.py")
    semua = query("""SELECT b.kode_barang, b.stok, b.harga_beli, b.harga_jual, s.nama_satuan
                     FROM barang b JOIN satuan s ON s.id_satuan = b.id_satuan ORDER BY b.kode_barang""")
    if not semua:
        sys.exit("Barang masih kosong. Jalankan dulu: python import_dataset.py")

    rng = random.Random(2026)
    pilih = rng.sample(semua, min(32, len(semua)))
    harga, stok, lama = {}, {}, {}
    for b in pilih:
        k = b["kode_barang"]
        hb, hj = harga_contoh(b["nama_satuan"], rng)
        hb_pakai, hj_pakai = b["harga_beli"] or hb, b["harga_jual"] or hj
        harga[k], stok[k] = (hb_pakai, hj_pakai), b["stok"]
        lama[k] = {"beli": [b["harga_beli"], hb_pakai], "jual": [b["harga_jual"], hj_pakai], "delta": 0}

    sekarang = datetime.now().replace(microsecond=0)

    def waktu(hari_lalu, jam):
        t = datetime.combine(date.today() - timedelta(days=hari_lalu), datetime.min.time()) + timedelta(hours=jam)
        return min(t, sekarang)

    # jadwal kejadian: 8 kali barang masuk + penjualan 30 hari terakhir, diproses urut waktu
    jadwal = [(waktu(h, 8), "masuk", i) for i, h in enumerate([28, 24, 20, 16, 11, 7, 3, 0])]
    for h in range(29, -1, -1):
        for n in range(rng.randint(1, 3) if h else 3):
            jadwal.append((waktu(h, 9 + n * 3 + rng.random()), "jual", n))
    jadwal.sort(key=lambda x: (x[0], x[1] != "masuk"))

    def mutasi(cur, kode, t, jenis, jml, ref):
        sebelum = stok[kode]
        sesudah = sebelum + jml if jenis == "masuk" else sebelum - jml
        stok[kode] = sesudah
        lama[kode]["delta"] += sesudah - sebelum
        cur.execute("""INSERT INTO riwayat_stok (kode_barang, tanggal, jenis_perubahan, jumlah,
                       stok_sebelum, stok_sesudah, referensi) VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                    (kode, t, jenis, jml, sebelum, sesudah, ref))

    with transaksi() as cur:
        id_sup = []
        for s in SUPPLIER:
            cur.execute("INSERT INTO supplier (nama_supplier, alamat, no_hp) VALUES (%s,%s,%s)", s)
            id_sup.append(cur.lastrowid)
        for k, (hb, hj) in harga.items():
            cur.execute("UPDATE barang SET harga_beli=%s, harga_jual=%s WHERE kode_barang=%s", (hb, hj, k))
        urut, n_masuk, n_jual = {}, 0, 0
        for t, jenis, i in jadwal:
            if jenis == "masuk":
                items = [(b["kode_barang"], rng.randint(10, 40)) for b in rng.sample(pilih, 4)]
                total = sum(j * harga[k][0] for k, j in items)
                cur.execute("""INSERT INTO barang_masuk (id_supplier, id_pengguna, tanggal_masuk, total_biaya)
                               VALUES (%s,%s,%s,%s)""", (id_sup[URUT_SUP[i % len(URUT_SUP)]], admin["id"], t.date(), total))
                id_bm = cur.lastrowid
                for k, j in items:
                    cur.execute("""INSERT INTO detail_barang_masuk (id_barang_masuk, kode_barang, jumlah,
                                   harga_beli, subtotal) VALUES (%s,%s,%s,%s,%s)""",
                                (id_bm, k, j, harga[k][0], j * harga[k][0]))
                    mutasi(cur, k, t, "masuk", j, f"BM-{id_bm:04d}")
                n_masuk += 1
                continue
            tersedia = [b["kode_barang"] for b in pilih if stok[b["kode_barang"]] > 0]
            if not tersedia:
                continue
            items = [(k, min(stok[k], rng.randint(1, 4)))
                     for k in rng.sample(tersedia, min(len(tersedia), rng.randint(1, 3)))]
            urut[t.date()] = urut.get(t.date(), 0) + 1
            no = f"TRXC-{t:%Y%m%d}-{urut[t.date()]:03d}"
            total = sum(j * harga[k][1] for k, j in items)
            bayar = float(-(-total // 50000) * 50000)
            cur.execute("""INSERT INTO penjualan (no_transaksi, id_pengguna, tanggal_transaksi, total_harga,
                           uang_bayar, kembalian) VALUES (%s,%s,%s,%s,%s,%s)""",
                        (no, kasir["id"], t.date(), total, bayar, bayar - total))
            for k, j in items:
                cur.execute("""INSERT INTO detail_penjualan (no_transaksi, kode_barang, jumlah, harga_jual, subtotal)
                               VALUES (%s,%s,%s,%s,%s)""", (no, k, j, harga[k][1], j * harga[k][1]))
                mutasi(cur, k, t, "keluar", j, no)
            n_jual += 1
        cur.execute("UPDATE supplier SET aktif=0, status_diubah=%s WHERE id_supplier=%s",
                    (sekarang - timedelta(days=14), id_sup[3]))
        for k, v in stok.items():
            cur.execute("UPDATE barang SET stok=%s, stok_sesudah=%s WHERE kode_barang=%s", (v, v, k))
        with open(CATATAN, "w", encoding="utf-8") as f:
            json.dump({"supplier": id_sup, "barang": lama}, f)
    print(f"Selesai: {len(SUPPLIER)} supplier, {n_masuk} barang masuk, {n_jual} penjualan, {len(pilih)} barang berharga.")


def hapus():
    if not os.path.exists(CATATAN):
        sys.exit("Tidak ada data contoh yang tercatat.")
    with open(CATATAN, encoding="utf-8") as f:
        c = json.load(f)
    tanda = ",".join(["%s"] * len(c["supplier"]))
    with transaksi() as cur:
        cur.execute(f"SELECT id_barang_masuk AS i FROM barang_masuk WHERE id_supplier IN ({tanda})", c["supplier"])
        for i in [r["i"] for r in cur.fetchall()]:
            cur.execute("DELETE FROM riwayat_stok WHERE referensi=%s", (f"BM-{i:04d}",))
            cur.execute("DELETE FROM detail_barang_masuk WHERE id_barang_masuk=%s", (i,))
            cur.execute("DELETE FROM barang_masuk WHERE id_barang_masuk=%s", (i,))
        cur.execute("DELETE FROM riwayat_stok WHERE referensi LIKE 'TRXC-%'")
        cur.execute("DELETE FROM detail_penjualan WHERE no_transaksi LIKE 'TRXC-%'")
        cur.execute("DELETE FROM penjualan WHERE no_transaksi LIKE 'TRXC-%'")
        cur.execute(f"DELETE FROM supplier WHERE id_supplier IN ({tanda})", c["supplier"])
        for k, v in c["barang"].items():
            cur.execute("UPDATE barang SET stok=stok-%s, stok_sesudah=stok WHERE kode_barang=%s", (v["delta"], k))
            for kolom, kunci in (("harga_beli", "beli"), ("harga_jual", "jual")):
                awal, contoh = v[kunci]      # harga yang sudah kamu ubah sendiri dibiarkan
                cur.execute(f"UPDATE barang SET {kolom}=%s WHERE kode_barang=%s AND {kolom}=%s", (awal, k, contoh))
    os.remove(CATATAN)
    print("Data contoh sudah dihapus.")


if __name__ == "__main__":
    pastikan_skema()                 # pastikan kolom tambahan sudah ada
    hapus() if "--hapus" in sys.argv else isi()
