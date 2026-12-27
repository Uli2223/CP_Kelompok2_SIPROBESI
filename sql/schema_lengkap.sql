CREATE DATABASE IF NOT EXISTS toko_fajar CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
USE toko_fajar;

CREATE TABLE users (
  id INT AUTO_INCREMENT PRIMARY KEY,
  nama VARCHAR(100) NOT NULL,
  username VARCHAR(50) NOT NULL UNIQUE,
  password VARCHAR(255) NOT NULL,
  role VARCHAR(20) NOT NULL
) ENGINE=InnoDB;

CREATE TABLE kategori (
  id_kategori INT AUTO_INCREMENT PRIMARY KEY,
  nama_kategori VARCHAR(100) NOT NULL
) ENGINE=InnoDB;

CREATE TABLE satuan (
  id_satuan INT AUTO_INCREMENT PRIMARY KEY,
  nama_satuan VARCHAR(50) NOT NULL
) ENGINE=InnoDB;

CREATE TABLE supplier (
  id_supplier INT AUTO_INCREMENT PRIMARY KEY,
  nama_supplier VARCHAR(100) NOT NULL,
  alamat VARCHAR(255),
  no_hp VARCHAR(15),
  aktif TINYINT(1) NOT NULL DEFAULT 1,
  status_diubah DATETIME NULL
) ENGINE=InnoDB;

CREATE TABLE barang (
  kode_barang VARCHAR(20) PRIMARY KEY,
  id_kategori INT NOT NULL,
  id_satuan INT NOT NULL,
  nama_barang VARCHAR(100) NOT NULL,
  harga_beli DOUBLE NOT NULL DEFAULT 0,
  harga_jual DOUBLE NOT NULL DEFAULT 0,
  stok INT NOT NULL DEFAULT 0,
  stok_sesudah INT NULL,
  stok_minimum INT NOT NULL DEFAULT 0,
  FOREIGN KEY (id_kategori) REFERENCES kategori(id_kategori),
  FOREIGN KEY (id_satuan) REFERENCES satuan(id_satuan)
) ENGINE=InnoDB;

CREATE TABLE penjualan (
  no_transaksi VARCHAR(20) PRIMARY KEY,
  id_pengguna INT NOT NULL,
  tanggal_transaksi DATE NOT NULL,
  total_harga DOUBLE NOT NULL DEFAULT 0,
  uang_bayar DOUBLE NULL,
  kembalian DOUBLE NULL,
  FOREIGN KEY (id_pengguna) REFERENCES users(id)
) ENGINE=InnoDB;

CREATE TABLE detail_penjualan (
  id_detail_penjualan INT AUTO_INCREMENT PRIMARY KEY,
  no_transaksi VARCHAR(20) NOT NULL,
  kode_barang VARCHAR(20) NOT NULL,
  jumlah INT NOT NULL,
  harga_jual DOUBLE NOT NULL,
  subtotal DOUBLE NOT NULL,
  FOREIGN KEY (no_transaksi) REFERENCES penjualan(no_transaksi),
  FOREIGN KEY (kode_barang) REFERENCES barang(kode_barang)
) ENGINE=InnoDB;

CREATE TABLE barang_masuk (
  id_barang_masuk INT AUTO_INCREMENT PRIMARY KEY,
  id_supplier INT NOT NULL,
  id_pengguna INT NOT NULL,
  tanggal_masuk DATE NOT NULL,
  total_biaya DOUBLE NOT NULL DEFAULT 0,
  FOREIGN KEY (id_supplier) REFERENCES supplier(id_supplier),
  FOREIGN KEY (id_pengguna) REFERENCES users(id)
) ENGINE=InnoDB;

CREATE TABLE detail_barang_masuk (
  id_detail_masuk INT AUTO_INCREMENT PRIMARY KEY,
  id_barang_masuk INT NOT NULL,
  kode_barang VARCHAR(20) NOT NULL,
  jumlah INT NOT NULL,
  harga_beli DOUBLE NOT NULL,
  subtotal DOUBLE NOT NULL,
  FOREIGN KEY (id_barang_masuk) REFERENCES barang_masuk(id_barang_masuk),
  FOREIGN KEY (kode_barang) REFERENCES barang(kode_barang)
) ENGINE=InnoDB;

CREATE TABLE prediksi_stok (
  id_prediksi INT AUTO_INCREMENT PRIMARY KEY,
  kode_barang VARCHAR(20) NOT NULL,
  tanggal_prediksi DATE NOT NULL,
  jumlah_prediksi DOUBLE NOT NULL,
  FOREIGN KEY (kode_barang) REFERENCES barang(kode_barang)
) ENGINE=InnoDB;

CREATE TABLE rekomendasi_restok (
  id_rekomendasi INT AUTO_INCREMENT PRIMARY KEY,
  id_prediksi INT NOT NULL,
  tanggal_rekomendasi DATE NOT NULL,
  jumlah_restok INT NOT NULL,
  status VARCHAR(20) NOT NULL,          -- 'Diproses' / 'Diarsipkan'
  FOREIGN KEY (id_prediksi) REFERENCES prediksi_stok(id_prediksi)
) ENGINE=InnoDB;

CREATE TABLE riwayat_stok (
  id_riwayat INT AUTO_INCREMENT PRIMARY KEY,
  kode_barang VARCHAR(20) NOT NULL,
  tanggal DATETIME NOT NULL,
  jenis_perubahan VARCHAR(10) NOT NULL, -- 'masuk' / 'keluar'
  jumlah INT NOT NULL,
  stok_sebelum INT NOT NULL,
  stok_sesudah INT NOT NULL,
  FOREIGN KEY (kode_barang) REFERENCES barang(kode_barang)
) ENGINE=InnoDB;

CREATE TABLE profil_toko (
  id INT PRIMARY KEY,
  nama_toko VARCHAR(100) NOT NULL,
  alamat VARCHAR(255) NULL,
  no_telepon VARCHAR(20) NULL,
  catatan_kaki VARCHAR(150) NULL
) ENGINE=InnoDB;
INSERT INTO profil_toko (id, nama_toko, alamat, catatan_kaki)
VALUES (1, 'TOKO BESI FAJAR BARU', 'Godean', 'Terima kasih atas kunjungan Anda');

-- Data kategori, satuan, dan barang diisi lewat: python import_dataset.py
