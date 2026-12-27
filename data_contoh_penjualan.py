"""DATA CONTOH untuk mencoba Prediksi Stok SEBELUM data penjualan asli dari toko ada.

  python data_contoh_penjualan.py            -> membuat riwayat penjualan contoh (26 minggu)
  python data_contoh_penjualan.py --hapus    -> menghapus SEMUA data contoh (nomor berawalan DEMO-)

Aman: tidak mengubah stok maupun harga barang. Transaksi contoh bernomor DEMO-... sehingga mudah dikenali.
Jika sudah ada transaksi asli, skrip menolak kecuali ditambah --paksa (data contoh akan bercampur dengan data asli).
JANGAN dipakai untuk laporan resmi: angkanya karangan."""
import math
import random
import sys
from datetime import date, timedelta

from db import get_db


def main():
    args = sys.argv[1:]
    conn = get_db()
    cur = conn.cursor()
    try:
        if "--hapus" in args:
            cur.execute("DELETE FROM detail_penjualan WHERE no_transaksi LIKE 'DEMO-%'")
            d = cur.rowcount
            cur.execute("DELETE FROM penjualan WHERE no_transaksi LIKE 'DEMO-%'")
            conn.commit()
            print(f"Data contoh dihapus: {cur.rowcount} transaksi, {d} baris detail.")
            return
        cur.execute("SELECT COUNT(*) FROM penjualan WHERE no_transaksi NOT LIKE 'DEMO-%'")
        asli = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM penjualan WHERE no_transaksi LIKE 'DEMO-%'")
        demo = cur.fetchone()[0]
        if asli and "--paksa" not in args:
            sys.exit(f"Ditolak: sudah ada {asli} transaksi asli. Data contoh akan bercampur dengan data asli. "
                     "Tambahkan --paksa jika benar-benar ingin.")
        if demo:
            sys.exit(f"Data contoh sudah ada ({demo} transaksi). Hapus dulu: python data_contoh_penjualan.py --hapus")

        minggu = 26
        for a in args:
            if a.startswith("--minggu="):
                minggu = max(9, int(a.split("=")[1]))
        rng = random.Random(2026)
        cur.execute("SELECT kode_barang, harga_jual FROM barang ORDER BY kode_barang")
        semua = cur.fetchall()
        pilih = rng.sample(semua, min(36, len(semua)))
        pola = ["naik", "stabil", "musiman", "turun", "jarang", "stabil"]
        senin_ini = date.today() - timedelta(days=date.today().weekday())
        awal = senin_ini - timedelta(weeks=minggu)
        per_hari = {}                                  # tanggal -> daftar (kode, jumlah, harga)
        for idx, (kode, harga) in enumerate(pilih):
            p = pola[idx % len(pola)]
            dasar = rng.choice([4, 6, 8, 12])
            harga_pakai = float(harga) if harga and float(harga) > 0 else float(rng.choice([8000, 15000, 45000, 85000, 120000]))
            for w in range(minggu):
                t = w
                if p == "naik":
                    mu = dasar * 0.6 + 0.28 * t
                elif p == "turun":
                    mu = dasar * 1.8 - 0.22 * t
                elif p == "musiman":
                    mu = dasar + dasar * 0.6 * math.sin(2 * math.pi * t / 8)
                elif p == "jarang":
                    mu = 1.0
                else:
                    mu = dasar
                jumlah = max(0, int(round(rng.gauss(max(mu, 0.2), max(mu, 1) ** 0.5))))
                if p == "jarang" and rng.random() < 0.6:
                    jumlah = 0
                sisa, hari_ke = jumlah, 0
                while sisa > 0:
                    ambil = min(sisa, rng.randint(1, max(1, jumlah // 2 + 1)))
                    tgl = awal + timedelta(weeks=w, days=rng.randint(0, 5))
                    per_hari.setdefault(tgl, []).append((kode, ambil, harga_pakai))
                    sisa -= ambil
        cur.execute("SELECT id FROM users WHERE role = 'kasir' ORDER BY id LIMIT 1")
        kasir = cur.fetchone()[0]
        n_trx = 0
        for tgl in sorted(per_hari):
            daftar = per_hari[tgl]
            rng.shuffle(daftar)
            i = 0
            while i < len(daftar):
                grup, cuplik = {}, rng.randint(1, 3)
                for kode, jml, harga in daftar[i:i + cuplik]:
                    g = grup.setdefault(kode, [0, harga])
                    g[0] += jml
                i += cuplik
                n_trx += 1
                no = f"DEMO-{tgl:%Y%m%d}-{n_trx:04d}"[:20]
                total = sum(j * h for j, h in grup.values())
                cur.execute("INSERT INTO penjualan (no_transaksi, id_pengguna, tanggal_transaksi, total_harga) VALUES (%s,%s,%s,%s)",
                            (no, kasir, tgl, total))
                for kode, (j, h) in grup.items():
                    cur.execute("INSERT INTO detail_penjualan (no_transaksi, kode_barang, jumlah, harga_jual, subtotal) "
                                "VALUES (%s,%s,%s,%s,%s)", (no, kode, j, h, j * h))
        conn.commit()
        print(f"DATA CONTOH dibuat: {n_trx} transaksi untuk {len(pilih)} barang selama {minggu} minggu.")
        print("Stok dan harga barang TIDAK diubah. Hapus kapan saja dengan: python data_contoh_penjualan.py --hapus")
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    main()
