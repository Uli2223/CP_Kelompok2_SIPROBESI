-- Jalankan HANYA bagian yang dilaporkan [KURANG] oleh check_db.py.
-- Database: toko_fajar

USE toko_fajar;

-- (1) Jika kolom stok_minimum belum ada di tabel barang:
ALTER TABLE barang ADD COLUMN stok_minimum INT NOT NULL DEFAULT 0;

-- (2) Jika tabel kategori belum ada:
CREATE TABLE kategori (
  id_kategori INT AUTO_INCREMENT PRIMARY KEY,
  nama_kategori VARCHAR(100) NOT NULL
);

-- (3) Jika tabel satuan belum ada:
CREATE TABLE satuan (
  id_satuan INT AUTO_INCREMENT PRIMARY KEY,
  nama_satuan VARCHAR(50) NOT NULL
);

-- (4) Jika tabel riwayat_stok belum ada (log mutasi stok, F08):
CREATE TABLE riwayat_stok (
  id_riwayat INT AUTO_INCREMENT PRIMARY KEY,
  kode_barang VARCHAR(20) NOT NULL,
  tanggal DATETIME NOT NULL,
  jenis_perubahan VARCHAR(10) NOT NULL,   -- 'masuk' / 'keluar'
  jumlah INT NOT NULL,
  stok_sebelum INT NOT NULL,
  stok_sesudah INT NOT NULL,
  FOREIGN KEY (kode_barang) REFERENCES barang(kode_barang)
);
