"""
Impor dataset barang Toko Besi Fajar Baru Godean ke database toko_fajar.

Kolom Excel yang dipakai:
  Kategori Barang -> tabel kategori
  Satuan Barang   -> tabel satuan
  Nama Barang     -> barang.nama_barang
  Jumlah Barang   -> barang.stok (dan stok_sesudah)

Yang TIDAK ada di dataset dan diisi sementara:
  kode_barang   : dibuat otomatis (BB-001, LS-001, AP-001, ...)
  harga_beli    : 0  -> Admin wajib melengkapi lewat halaman Data Barang
  harga_jual    : 0  -> Admin wajib melengkapi lewat halaman Data Barang
  stok_minimum  : STOK_MINIMUM_PERSEN x stok awal (sementara, TBD no. 2 di SRS
                  harus ditentukan bersama pemilik toko). Isi 0 untuk menonaktifkan.

Pemakaian:
  python import_dataset.py --cek        # simulasi, tidak ada yang tersimpan
  python import_dataset.py              # impor sungguhan
  python import_dataset.py --bersihkan  # impor + hapus kategori/satuan yang tidak dipakai barang
Aman dijalankan ulang: barang dengan nama yang sudah ada dilewati.
"""
import math
import re
import sys

import openpyxl

from db import get_db

FILE = "data/DATASET_TOKO_BESI_FAJAR_BARU_GODEAN.xlsx"
STOK_MINIMUM_PERSEN = 0.20
PREFIX = {
    "Bahan Bangunan": "BB",
    "Perlengkapan Listrik & Sanitasi": "LS",
    "Alat Pertukangan": "AP",
}
HEADER = ["kategori barang", "nama barang", "jumlah barang", "satuan barang"]


def prefix_untuk(kategori):
    if kategori in PREFIX:
        return PREFIX[kategori]
    huruf = re.findall(r"[A-Za-z]", "".join(w[0] for w in kategori.split()))
    return ("".join(huruf)[:3] or "XX").upper()


def baca_excel(path):
    ws = openpyxl.load_workbook(path, data_only=True).active
    baris = list(ws.iter_rows(min_row=1, max_col=4, values_only=True))
    head = [str(c or "").strip().lower() for c in baris[0]]
    if head != HEADER:
        sys.exit(f"Header Excel tidak sesuai.\nDitemukan: {head}\nSeharusnya: {HEADER}")
    data, galat = [], []
    for no, (kat, nama, jml, sat) in enumerate(baris[1:], start=2):
        if all(v is None or str(v).strip() == "" for v in (kat, nama, jml, sat)):
            continue
        kat, nama, sat = (str(v or "").strip() for v in (kat, nama, sat))
        if not kat or not nama or not sat:
            galat.append(f"baris {no}: kategori/nama/satuan ada yang kosong")
            continue
        if len(nama) > 100:
            galat.append(f"baris {no}: nama lebih dari 100 karakter")
        try:
            jml_f = float(jml)
            if jml_f != int(jml_f) or jml_f < 0:
                raise ValueError
            jml = int(jml_f)
        except (TypeError, ValueError):
            galat.append(f"baris {no}: jumlah '{jml}' bukan bilangan bulat >= 0")
            continue
        data.append((kat, nama, jml, sat))
    if galat:
        sys.exit("Data Excel bermasalah, tidak ada yang diimpor:\n  " + "\n  ".join(galat))
    return data


def ambil_atau_buat(cur, tabel, kolom_id, kolom_nama, daftar):
    hasil, baru = {}, 0
    for nama in daftar:
        cur.execute(f"SELECT {kolom_id} FROM {tabel} WHERE {kolom_nama}=%s", (nama,))
        r = cur.fetchone()
        if r:
            hasil[nama] = r[0]
        else:
            cur.execute(f"INSERT INTO {tabel} ({kolom_nama}) VALUES (%s)", (nama,))
            hasil[nama] = cur.lastrowid
            baru += 1
    return hasil, baru


def main():
    args = sys.argv[1:]
    cek, bersihkan = "--cek" in args, "--bersihkan" in args
    path = next((a for a in args if not a.startswith("--")), FILE)
    data = baca_excel(path)
    print(f"Excel terbaca: {len(data)} barang dari {path}")

    conn = get_db()
    cur = conn.cursor()
    try:
        kat_id, kat_baru = ambil_atau_buat(cur, "kategori", "id_kategori", "nama_kategori",
                                           sorted({d[0] for d in data}))
        sat_id, sat_baru = ambil_atau_buat(cur, "satuan", "id_satuan", "nama_satuan",
                                           sorted({d[3] for d in data}))

        cur.execute("SELECT LOWER(nama_barang) FROM barang")
        sudah = {r[0] for r in cur.fetchall()}

        urut = {}
        def kode_berikut(pfx):
            if pfx not in urut:
                cur.execute("SELECT kode_barang FROM barang WHERE kode_barang LIKE %s", (pfx + "-%",))
                angka = [int(m.group(1)) for (k,) in cur.fetchall()
                         if (m := re.fullmatch(re.escape(pfx) + r"-(\d+)", k))]
                urut[pfx] = max(angka, default=0)
            urut[pfx] += 1
            return f"{pfx}-{urut[pfx]:03d}"

        masuk = lewat = total_stok = 0
        for kat, nama, jml, sat in data:
            if nama.lower() in sudah:
                lewat += 1
                continue
            minimum = max(1, math.ceil(jml * STOK_MINIMUM_PERSEN)) if STOK_MINIMUM_PERSEN > 0 else 0
            cur.execute(
                """INSERT INTO barang (kode_barang, id_kategori, id_satuan, nama_barang,
                                       harga_beli, harga_jual, stok, stok_sesudah, stok_minimum)
                   VALUES (%s,%s,%s,%s,0,0,%s,%s,%s)""",
                (kode_berikut(prefix_untuk(kat)), kat_id[kat], sat_id[sat], nama, jml, jml, minimum))
            sudah.add(nama.lower())
            masuk += 1
            total_stok += jml

        hapus = (0, 0)
        if bersihkan:
            cur.execute("DELETE FROM kategori WHERE id_kategori NOT IN (SELECT DISTINCT id_kategori FROM barang)")
            k = cur.rowcount
            cur.execute("DELETE FROM satuan WHERE id_satuan NOT IN (SELECT DISTINCT id_satuan FROM barang)")
            hapus = (k, cur.rowcount)

        if cek:
            conn.rollback()
            print("\n[MODE CEK] tidak ada yang disimpan. Hasil simulasi:")
        else:
            conn.commit()
            print("\nSelesai disimpan:")
        print(f"  Kategori baru : {kat_baru}")
        print(f"  Satuan baru   : {sat_baru}")
        print(f"  Barang masuk  : {masuk} (total stok {total_stok})")
        print(f"  Barang dilewati (nama sudah ada): {lewat}")
        if bersihkan:
            print(f"  Dibersihkan   : {hapus[0]} kategori & {hapus[1]} satuan tidak terpakai")
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    main()
