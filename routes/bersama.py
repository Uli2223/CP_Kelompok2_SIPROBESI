"""Halaman yang sama dipakai ulang oleh beberapa peran (hanya-lihat untuk Kasir dan Pemilik).
Tombol tambah/ubah/hapus hanya muncul untuk Admin (lihat templates)."""
from routes import admin as _admin

HALAMAN_LIHAT = [
    ("/barang", "barang_daftar"),
    ("/kategori", "kategori_daftar"),
    ("/satuan", "satuan_daftar"),
    ("/supplier", "supplier_daftar"),
    ("/barang-masuk", "masuk_daftar"),
    ("/barang-masuk/<int:id_>", "masuk_detail"),
    ("/stok", "stok_daftar"),
    ("/stok-minimum", "stok_minimum"),
    ("/kartu-stok", "kartu_stok"),
    ("/riwayat", "riwayat"),
    ("/riwayat/<int:id_>", "riwayat_detail"),
]


def daftarkan(bp, hanya=None):
    for rule, endpoint in HALAMAN_LIHAT:
        if hanya is None or endpoint in hanya:
            bp.add_url_rule(rule, endpoint, getattr(_admin, endpoint))
