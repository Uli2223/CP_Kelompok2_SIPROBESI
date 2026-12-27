"""Migrasi additive untuk modul Proyek & Pengiriman.
Aman dipanggil berulang kali saat aplikasi dijalankan tanpa menyentuh skema lama."""
from db import query, execute


def pastikan_skema_proyek():
    try:
        tabel = {list(r.values())[0] for r in query("SHOW TABLES")}
        if "barang" not in tabel or "users" not in tabel:
            print("[skema_proyek] Tabel inti barang/users belum siap, migrasi dilewati.")
            return

        if "proyek" not in tabel:
            execute("""
                CREATE TABLE proyek (
                  id_proyek INT AUTO_INCREMENT PRIMARY KEY,
                  kode_proyek VARCHAR(20) NOT NULL UNIQUE,
                  nama_proyek VARCHAR(150) NOT NULL,
                  nama_pic VARCHAR(100) NOT NULL,
                  no_hp VARCHAR(25) NOT NULL,
                  alamat_lokasi VARCHAR(255) NOT NULL,
                  tanggal_mulai DATE NOT NULL,
                  target_selesai DATE NULL,
                  catatan TEXT NULL,
                  status VARCHAR(20) NOT NULL DEFAULT 'Aktif',
                  id_pengguna INT NULL,
                  dibuat_pada DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                  diubah_pada DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                  INDEX idx_proyek_status (status),
                  FOREIGN KEY (id_pengguna) REFERENCES users(id) ON DELETE SET NULL
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci
            """)
            print("[skema_proyek] Tabel proyek dibuat.")

        if "proyek_item" not in tabel:
            execute("""
                CREATE TABLE proyek_item (
                  id_item INT AUTO_INCREMENT PRIMARY KEY,
                  id_proyek INT NOT NULL,
                  kode_barang VARCHAR(20) NOT NULL,
                  qty_diminta INT NOT NULL,
                  qty_dikirim INT NOT NULL DEFAULT 0,
                  tanggal_target DATE NOT NULL,
                  harga_satuan DOUBLE NOT NULL DEFAULT 0,
                  catatan VARCHAR(255) NULL,
                  dibuat_pada DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                  INDEX idx_proyek_item_proyek (id_proyek),
                  INDEX idx_proyek_item_target (tanggal_target),
                  INDEX idx_proyek_item_barang (kode_barang),
                  FOREIGN KEY (id_proyek) REFERENCES proyek(id_proyek) ON DELETE CASCADE,
                  FOREIGN KEY (kode_barang) REFERENCES barang(kode_barang)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci
            """)
            print("[skema_proyek] Tabel proyek_item dibuat.")

        if "pengiriman_proyek" not in tabel:
            execute("""
                CREATE TABLE pengiriman_proyek (
                  id_pengiriman INT AUTO_INCREMENT PRIMARY KEY,
                  no_surat_jalan VARCHAR(30) NOT NULL UNIQUE,
                  id_proyek INT NOT NULL,
                  tanggal_kirim DATE NOT NULL,
                  id_pengguna INT NULL,
                  penerima VARCHAR(100) NULL,
                  catatan VARCHAR(255) NULL,
                  dibuat_pada DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                  INDEX idx_pengiriman_proyek (id_proyek),
                  INDEX idx_pengiriman_tgl (tanggal_kirim),
                  FOREIGN KEY (id_proyek) REFERENCES proyek(id_proyek) ON DELETE CASCADE,
                  FOREIGN KEY (id_pengguna) REFERENCES users(id) ON DELETE SET NULL
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci
            """)
            print("[skema_proyek] Tabel pengiriman_proyek dibuat.")

        if "detail_pengiriman_proyek" not in tabel:
            execute("""
                CREATE TABLE detail_pengiriman_proyek (
                  id_detail INT AUTO_INCREMENT PRIMARY KEY,
                  id_pengiriman INT NOT NULL,
                  id_item INT NOT NULL,
                  kode_barang VARCHAR(20) NOT NULL,
                  qty_kirim INT NOT NULL,
                  INDEX idx_det_pengiriman (id_pengiriman),
                  INDEX idx_det_item (id_item),
                  FOREIGN KEY (id_pengiriman) REFERENCES pengiriman_proyek(id_pengiriman) ON DELETE CASCADE,
                  FOREIGN KEY (id_item) REFERENCES proyek_item(id_item) ON DELETE CASCADE,
                  FOREIGN KEY (kode_barang) REFERENCES barang(kode_barang)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci
            """)
            print("[skema_proyek] Tabel detail_pengiriman_proyek dibuat.")
    except Exception as e:
        print("[skema_proyek] dilewati:", e)
