# Panduan Pengguna SIPRO-BESI

## Menjalankan
1. Start MySQL di XAMPP, pastikan port sama dengan `config.py`.
2. `python -m pip install -r requirements.txt`
3. `python app.py`, lalu buka http://127.0.0.1:5001

## Admin
- **Data Master:** tambah/ubah barang, kategori, satuan, supplier.
- **Barang Masuk:** pilih supplier, isi barang, jumlah, harga beli, lalu Simpan. Stok bertambah otomatis.
- **Prediksi Stok:** pilih riwayat dan horizon, lalu jalankan.
- **Rekomendasi Restock:** lihat saran beli, Tandai dipesan, lalu Catat Barang Masuk saat barang datang.
- **Laporan:** pilih periode, lalu Unduh PDF atau Excel.
- **Manajemen User:** tambah, ubah peran atau password, hapus (user yang punya transaksi tidak bisa dihapus).

## Kasir
- **Transaksi Penjualan:** pilih barang dan jumlah, isi uang diterima, simpan, lalu Cetak Struk.

## Pemilik
- Melihat stok, prediksi, rekomendasi, dan laporan.

Laba kotor adalah perkiraan: harga jual dikurangi harga beli **saat ini**.
