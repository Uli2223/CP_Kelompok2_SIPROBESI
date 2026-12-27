"""Backup toko_fajar, masukkan data, lalu hapus toko_fajar_uji. Jalankan: python pasang_data.py"""
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from config import Config

BIN = Path(os.environ.get("MYSQL_BIN", r"C:\xampp\mysql\bin"))
db = Config.DB
ARG = ["-u", db["user"], "-h", db["host"], "-P", str(db["port"]), "--default-character-set=utf8mb4"]
ENV = dict(os.environ, MYSQL_PWD=db["password"])
DI_SINI = Path(__file__).parent


def jalan(program, *arg, **opsi):
    try:
        subprocess.run([str(BIN / program), *ARG, *arg], env=ENV, check=True, **opsi)
    except FileNotFoundError:
        sys.exit(f"{program} tidak ditemukan di {BIN}.")
    except subprocess.CalledProcessError:
        sys.exit("Gagal, proses dihentikan. toko_fajar_uji belum dihapus. Kirim pesan error di atas.")


backup = DI_SINI / f"backup_toko_fajar_{datetime.now():%Y%m%d_%H%M%S}.sql"
with backup.open("wb") as f:
    jalan("mysqldump", "toko_fajar", stdout=f)
print("Backup tersimpan:", backup.name)
jalan("mysql", "toko_fajar", input=(DI_SINI / "data_toko_fajar.sql").read_bytes())
print("Data masuk ke toko_fajar.")
jalan("mysql", "-e", "DROP DATABASE IF EXISTS toko_fajar_uji")
print("toko_fajar_uji dihapus. Lanjutkan: python app.py")
