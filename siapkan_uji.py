"""Menyalin toko_fajar ke toko_fajar_uji lalu memasukkan data uji. Jalankan: python siapkan_uji.py
toko_fajar hanya dibaca. toko_fajar_uji dibuat ulang setiap kali dijalankan."""
import os
import subprocess
import sys
from pathlib import Path

from config import Config

BIN = Path(os.environ.get("MYSQL_BIN", r"C:\xampp\mysql\bin"))
db = Config.DB
ARG = ["-u", db["user"], "-h", db["host"], "-P", str(db["port"])]
ENV = dict(os.environ, MYSQL_PWD=db["password"])


def jalan(program, *arg, **opsi):
    try:
        return subprocess.run([str(BIN / program), *ARG, *arg], env=ENV, check=True, **opsi)
    except FileNotFoundError:
        sys.exit(f"{program} tidak ditemukan di {BIN}. Pastikan XAMPP terpasang di C:\\xampp.")
    except subprocess.CalledProcessError:
        sys.exit("Gagal. Pastikan MySQL di XAMPP menyala dan database toko_fajar ada.")


salinan = jalan("mysqldump", "--default-character-set=utf8mb4", "toko_fajar", stdout=subprocess.PIPE).stdout
jalan("mysql", "-e", "DROP DATABASE IF EXISTS toko_fajar_uji; CREATE DATABASE toko_fajar_uji")
jalan("mysql", "--default-character-set=utf8mb4", "toko_fajar_uji", input=salinan)
jalan("mysql", "--default-character-set=utf8mb4",
      input=Path(__file__).with_name("data_uji_lengkap.sql").read_bytes())
print("Selesai. Database toko_fajar_uji siap. Lanjutkan: python app.py")
