"""Cek apakah database toko_fajar sudah punya tabel & kolom yang dibutuhkan aplikasi."""
from db import query
from config import Config

REQUIRED = {
    "users": ["id", "nama", "username", "password", "role"],
    "kategori": ["id_kategori", "nama_kategori"],
    "satuan": ["id_satuan", "nama_satuan"],
    "supplier": ["id_supplier", "nama_supplier", "alamat", "no_hp"],
    "barang": ["kode_barang", "id_kategori", "id_satuan", "nama_barang",
               "harga_beli", "harga_jual", "stok", "stok_minimum"],
    "penjualan": ["no_transaksi", "id_pengguna", "tanggal_transaksi", "total_harga"],
    "detail_penjualan": ["id_detail_penjualan", "no_transaksi", "kode_barang",
                         "jumlah", "harga_jual", "subtotal"],
    "barang_masuk": ["id_barang_masuk", "id_supplier", "id_pengguna",
                     "tanggal_masuk", "total_biaya"],
    "detail_barang_masuk": ["id_detail_masuk", "id_barang_masuk", "kode_barang",
                            "jumlah", "harga_beli", "subtotal"],
    "prediksi_stok": ["id_prediksi", "kode_barang", "tanggal_prediksi", "jumlah_prediksi"],
    "rekomendasi_restok": ["id_rekomendasi", "id_prediksi", "tanggal_rekomendasi",
                           "jumlah_restok", "status"],
    "riwayat_stok": ["id_riwayat", "kode_barang", "tanggal", "jenis_perubahan",
                     "jumlah", "stok_sebelum", "stok_sesudah", "referensi"],
}

ada = {list(r.values())[0] for r in query("SHOW TABLES")}
masalah = 0
print(f"Database: {Config.DB['database']}\n")
for tabel, kolom in REQUIRED.items():
    if tabel not in ada:
        print(f"[KURANG] tabel '{tabel}' belum ada")
        masalah += 1
        continue
    punya = {r["Field"] for r in query(f"SHOW COLUMNS FROM `{tabel}`")}
    hilang = [k for k in kolom if k not in punya]
    if hilang:
        print(f"[KURANG] tabel '{tabel}' belum punya kolom: {', '.join(hilang)}")
        masalah += 1
    else:
        print(f"[OK]     {tabel}")
print()
print("Semua sesuai, lanjut ke langkah berikutnya." if masalah == 0
      else f"{masalah} tabel perlu disesuaikan (lihat sql/tambahan.sql). Kirim hasil ini ke Claude.")
