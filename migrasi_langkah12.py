"""Migrasi untuk langkah 12: menambah kolom riwayat_stok.referensi.
Aman dijalankan berulang kali (hanya menambah kalau belum ada)."""
from db import query, execute

tabel = {list(r.values())[0] for r in query("SHOW TABLES")}
if "riwayat_stok" not in tabel:
    raise SystemExit("Tabel riwayat_stok belum ada. Jalankan dulu sql/schema_lengkap.sql, lalu python check_db.py.")

kolom = {r["Field"] for r in query("SHOW COLUMNS FROM riwayat_stok")}
if "referensi" in kolom:
    print("Sudah ada: riwayat_stok.referensi. Tidak ada yang diubah.")
else:
    execute("ALTER TABLE riwayat_stok ADD COLUMN referensi VARCHAR(30) NULL")
    print("Selesai: kolom riwayat_stok.referensi ditambahkan.")
