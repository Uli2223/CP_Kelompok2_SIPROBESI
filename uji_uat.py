"""Uji UAT otomatis (skenario docs/UAT.md) pada SALINAN database, data asli tidak disentuh.
Jalankan: python uji_uat.py   (MySQL harus menyala). Hasil: docs/UAT_hasil.md"""
import os
import secrets
from datetime import date

ASAL = os.environ.get("DB_NAME", "toko_fajar")
UJI = ASAL + "_uji_uat"
os.environ["DB_NAME"] = UJI          # harus diatur sebelum config diimpor

import bcrypt
import mysql.connector
from config import Config


def salin_database():
    conn = mysql.connector.connect(**{k: v for k, v in Config.DB.items() if k != "database"})
    cur = conn.cursor()
    cur.execute(f"DROP DATABASE IF EXISTS `{UJI}`")
    cur.execute(f"CREATE DATABASE `{UJI}`")
    cur.execute(f"SHOW FULL TABLES FROM `{ASAL}` WHERE Table_type = 'BASE TABLE'")
    for tabel in [r[0] for r in cur.fetchall()]:
        cur.execute(f"CREATE TABLE `{UJI}`.`{tabel}` LIKE `{ASAL}`.`{tabel}`")
        cur.execute(f"INSERT INTO `{UJI}`.`{tabel}` SELECT * FROM `{ASAL}`.`{tabel}`")
    conn.commit()
    conn.close()


salin_database()

from app import app                  # noqa: E402
from db import query, execute        # noqa: E402

app.config["TESTING"] = True
SANDI = secrets.token_hex(8)
for peran in ("admin", "kasir", "pemilik"):
    execute("INSERT INTO users (nama, username, password, role) VALUES (%s,%s,%s,%s)",
            (f"Uji {peran}", f"uat_{peran}", bcrypt.hashpw(SANDI.encode(), bcrypt.gensalt()).decode(), peran))


def token(c):
    with c.session_transaction() as s:
        s.setdefault("_csrf", secrets.token_hex(16))
        return s["_csrf"]


def post(c, url, **data):
    data["csrf_token"] = token(c)
    return c.post(url, data=data)


def masuk(username, sandi=SANDI):
    c = app.test_client()
    r = post(c, "/login", username=username, password=sandi)
    return c, r


def stok(kode):
    return query("SELECT stok FROM barang WHERE kode_barang=%s", (kode,), one=True)["stok"]


admin, kasir, pemilik = (masuk(f"uat_{p}")[0] for p in ("admin", "kasir", "pemilik"))
barang = query("SELECT kode_barang k FROM barang WHERE harga_jual > 0 AND stok > 0 LIMIT 1", one=True)["k"]


def u1():
    return all(masuk(f"uat_{p}")[1].headers.get("Location", "").rstrip("/").endswith("/" + p)
               for p in ("admin", "kasir", "pemilik"))


def u2():
    r = kasir.get("/admin/users")
    return r.status_code == 302


def u3():
    post(admin, "/admin/users", nama="Uji Baru", username="uat_baru", role="kasir", password=SANDI)
    return masuk("uat_baru")[1].status_code == 302


def u4():
    awal = stok(barang)
    r = post(kasir, "/kasir/penjualan/baru", barang=barang, jumlah=str(awal + 1), uang_bayar="999999999")
    return r.status_code == 200 and stok(barang) == awal


def u5():
    awal = stok(barang)
    r = post(kasir, "/kasir/penjualan/baru", barang=barang, jumlah="1", uang_bayar="999999999")
    return r.status_code == 302 and stok(barang) == awal - 1 and kasir.get(r.headers["Location"]).status_code == 200


def u6():
    awal = stok(barang)
    sup = query("SELECT id_supplier i FROM supplier WHERE aktif = 1 LIMIT 1", one=True)["i"]
    post(admin, "/admin/barang-masuk/tambah", tanggal=date.today().isoformat(), id_supplier=str(sup),
         barang=barang, jumlah="5", harga="1000")
    return stok(barang) == awal + 5


def u7():
    r = post(pemilik, "/pemilik/prediksi", riwayat="26", horizon="4")
    n = query("SELECT COUNT(*) n FROM prediksi_stok WHERE tanggal_prediksi = CURDATE()", one=True)["n"]
    return r.status_code == 200 and n > 0


def u8():
    p = query("SELECT id_prediksi i FROM prediksi_stok WHERE id_prediksi NOT IN "
              "(SELECT id_prediksi FROM rekomendasi_restok) LIMIT 1", one=True)
    if not p:
        return False
    post(admin, "/admin/rekomendasi", id_prediksi=str(p["i"]), jumlah="1")
    s = query("SELECT status FROM rekomendasi_restok WHERE id_prediksi=%s", (p["i"],), one=True)
    return bool(s) and s["status"] == "dipesan"


def u9():
    return all(pemilik.get(f"/pemilik/laporan/{j}?format={f}").status_code == 200
               for j in ("penjualan", "persediaan", "barang-masuk") for f in ("pdf", "xlsx"))


SKENARIO = ["Login tiap peran", "Kasir membuka /admin/users ditolak", "Admin tambah user lalu login",
            "Penjualan melebihi stok ditolak", "Penjualan normal, stok berkurang, struk terbuka",
            "Barang masuk menambah stok", "Prediksi tersimpan", "Rekomendasi ditandai dipesan",
            "Unduh laporan PDF dan Excel"]

baris = [f"# Hasil UAT otomatis ({date.today()})", "",
         "Database salinan. Isi file PDF/Excel dan tampilan struk tetap perlu dicek manual.", "",
         "| No | Skenario | Hasil | Catatan |", "|---|---|---|---|"]
for no, (nama, fn) in enumerate(zip(SKENARIO, [u1, u2, u3, u4, u5, u6, u7, u8, u9]), 1):
    try:
        hasil, catatan = ("Lulus" if fn() else "Gagal"), ""
    except Exception as e:
        hasil, catatan = "Gagal", f"{type(e).__name__}: {e}".replace("|", "/").replace("\n", " ")
    print(no, nama, "->", hasil, catatan)
    baris.append(f"| {no} | {nama} | {hasil} | {catatan} |")
with open("docs/UAT_hasil.md", "w", encoding="utf-8") as f:
    f.write("\n".join(baris) + "\n")
