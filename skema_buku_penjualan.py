"""Skema additive untuk arsip & rekap buku penjualan fisik Toko Besi Fajar Baru.
Aman dijalankan berulang kali tanpa mengubah tabel eksisting."""
from db import execute, query


def pastikan_skema_buku_penjualan():
    try:
        tabel = {list(r.values())[0] for r in query("SHOW TABLES")}
        if "buku_penjualan_fajar" not in tabel:
            execute("""
                CREATE TABLE buku_penjualan_fajar (
                    id_buku INT AUTO_INCREMENT PRIMARY KEY,
                    fingerprint CHAR(64) NOT NULL,
                    sumber_file VARCHAR(120) NOT NULL,
                    baris_excel INT NOT NULL,
                    tanggal_transaksi DATE NULL,
                    tanggal_teks VARCHAR(40) NULL,
                    no_nota VARCHAR(30) NULL,
                    ref_nota VARCHAR(45) NULL,
                    jumlah DECIMAL(12,3) NULL,
                    jumlah_teks VARCHAR(30) NULL,
                    satuan VARCHAR(30) NULL,
                    nama_barang_buku VARCHAR(255) NULL,
                    kode_barang_cocok VARCHAR(20) NULL,
                    total_rp DOUBLE NULL,
                    keterbacaan VARCHAR(30) NULL,
                    foto_sumber VARCHAR(180) NULL,
                    sudah_dicek VARCHAR(20) NOT NULL DEFAULT 'Tidak',
                    diimpor_pada DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE KEY uq_buku_fingerprint (fingerprint),
                    KEY idx_buku_tanggal (tanggal_transaksi),
                    KEY idx_buku_ref_nota (ref_nota),
                    KEY idx_buku_keterbacaan (keterbacaan),
                    KEY idx_buku_cek (sudah_dicek),
                    CONSTRAINT fk_buku_kode_barang
                        FOREIGN KEY (kode_barang_cocok) REFERENCES barang(kode_barang)
                        ON UPDATE CASCADE ON DELETE SET NULL
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)
            print("[skema_buku] Tabel buku_penjualan_fajar dibuat otomatis.")
    except Exception as e:
        print("[skema_buku] dilewati:", e)
