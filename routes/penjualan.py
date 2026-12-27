"""Sprint 2: transaksi penjualan kasir (F04), cetak struk (F05), dan daftar transaksi.
Kasir dapat membuat transaksi; Pemilik hanya melihat daftar dan struk."""
from datetime import date

import mysql.connector
from flask import render_template, request, redirect, url_for, flash, session

import services as s
from db import transaksi


class Tolak(Exception):
    """Transaksi ditolak (stok kurang, harga kosong, dll.) dan dibatalkan seluruhnya."""


def _int(v):
    try:
        f = float(str(v).strip().replace(",", "."))
        return int(f) if f == int(f) else None
    except (ValueError, TypeError, OverflowError):
        return None


def _uang(v):
    """Uang bayar dari isian kasir: angka >= 0, atau None bila kosong/tidak valid."""
    try:
        f = float(str(v).strip().replace(",", "."))
    except (ValueError, TypeError):
        return None
    return f if f >= 0 and f < 1e12 else None


def _tgl(v):
    try:
        return date.fromisoformat(v) if v else None
    except ValueError:
        return None


def penjualan_daftar():
    q = request.args.get("q", "").strip()
    kasir = request.args.get("kasir", "")
    dari, sampai = request.args.get("dari", ""), request.args.get("sampai", "")
    rows, pg = s.penjualan_daftar(q, kasir, dari if _tgl(dari) else "", sampai if _tgl(sampai) else "",
                                  request.args.get("page", 1, type=int) or 1)
    return render_template("penjualan_daftar.html", rows=rows, pg=pg, ring=s.penjualan_ringkas(),
                           kasir_opsi=s.opsi_kasir(), q=q, kasir=kasir, dari=dari, sampai=sampai)


def _form_baru(baris, err, bayar=""):
    barang = s.barang_untuk_kasir()
    peta = {b["kode_barang"]: {"nama": b["nama_barang"], "harga": float(b["harga_jual"]),
                               "stok": int(b["stok"]), "satuan": b["nama_satuan"]} for b in barang}
    return render_template("penjualan_baru.html", baris=baris, err=err, barang=barang, peta=peta, bayar=bayar)


def _simpan(items, id_pengguna, uang_bayar):
    """Menyimpan transaksi: kunci baris barang, cek stok, kurangi stok, catat riwayat. Semua atau tidak sama sekali."""
    hari = date.today()
    for _ in range(5):
        try:
            with transaksi() as cur:
                awalan = f"TRX{hari:%Y%m%d}"
                cur.execute("SELECT MAX(no_transaksi) AS m FROM penjualan WHERE no_transaksi LIKE %s FOR UPDATE",
                            (awalan + "%",))
                terakhir = cur.fetchone()["m"]
                no = f"{awalan}{(int(terakhir[len(awalan):]) + 1) if terakhir else 1:04d}"
                cur.execute("INSERT INTO penjualan (no_transaksi, id_pengguna, tanggal_transaksi, total_harga) "
                            "VALUES (%s,%s,%s,0)", (no, id_pengguna, hari))
                total = 0.0
                for kode in sorted(items):
                    jml = items[kode]
                    cur.execute("SELECT nama_barang, stok, harga_jual FROM barang WHERE kode_barang = %s FOR UPDATE",
                                (kode,))
                    b = cur.fetchone()
                    if b["harga_jual"] <= 0:
                        raise Tolak(f"Barang '{b['nama_barang']}' belum punya harga jual. Hubungi Admin untuk mengisinya.")
                    if b["stok"] < jml:
                        raise Tolak(f"Stok '{b['nama_barang']}' tidak mencukupi (diminta {jml}, tersedia {b['stok']}).")
                    sub = jml * b["harga_jual"]
                    total += sub
                    sesudah = b["stok"] - jml
                    cur.execute("""INSERT INTO detail_penjualan (no_transaksi, kode_barang, jumlah, harga_jual, subtotal)
                                   VALUES (%s,%s,%s,%s,%s)""", (no, kode, jml, b["harga_jual"], sub))
                    cur.execute("UPDATE barang SET stok = %s, stok_sesudah = %s WHERE kode_barang = %s",
                                (sesudah, sesudah, kode))
                    cur.execute("""INSERT INTO riwayat_stok (kode_barang, tanggal, jenis_perubahan, jumlah,
                                                             stok_sebelum, stok_sesudah, referensi)
                                   VALUES (%s, NOW(), 'keluar', %s, %s, %s, %s)""",
                                (kode, jml, b["stok"], sesudah, no))
                if uang_bayar < total:
                    raise Tolak(f"Uang diterima kurang {s.fmt_rupiah(total - uang_bayar)} dari total belanja "
                                f"{s.fmt_rupiah(total)}.")
                cur.execute("UPDATE penjualan SET total_harga = %s, uang_bayar = %s, kembalian = %s "
                            "WHERE no_transaksi = %s", (total, uang_bayar, uang_bayar - total, no))
            return no
        except mysql.connector.errors.IntegrityError:
            continue                                   # nomor transaksi bentrok dengan kasir lain, ulangi
    raise Tolak("Gagal membuat nomor transaksi. Silakan coba lagi.")


def penjualan_baru():
    if request.method == "GET":
        return _form_baru([], [])
    mentah = [r for r in zip(request.form.getlist("barang"), request.form.getlist("jumlah"))
              if r[0].strip() or r[1].strip()]
    baris = [{"barang": b, "jumlah": j} for b, j in mentah]
    bayar_teks = request.form.get("uang_bayar", "").strip()
    bayar = _uang(bayar_teks)
    err, gabung, info = [], {}, {}
    if bayar is None:
        err.append("Isi uang yang diterima dari pelanggan (angka, minimal sebesar total belanja).")
    if not mentah:
        err.append("Tambahkan minimal satu barang yang dibeli.")
    for no, (b, j) in enumerate(mentah, start=1):
        brg = s.cari_barang_teks(b)
        if not brg:
            err.append(f"Baris {no}: Barang tidak ditemukan.")
            continue
        jml = _int(j)
        if jml is None or jml <= 0:
            err.append(f"Baris {no}: jumlah '{brg['nama_barang']}' harus bilangan bulat lebih dari nol.")
            continue
        if brg["harga_jual"] <= 0:
            err.append(f"Barang '{brg['nama_barang']}' belum punya harga jual. Hubungi Admin untuk mengisinya.")
            continue
        gabung[brg["kode_barang"]] = gabung.get(brg["kode_barang"], 0) + jml      # barang sama digabung
        info[brg["kode_barang"]] = brg
    for kode, jml in gabung.items():
        if jml > info[kode]["stok"]:
            err.append(f"Stok '{info[kode]['nama_barang']}' tidak mencukupi (diminta {jml}, tersedia {info[kode]['stok']}). "
                       "Sesuaikan jumlah bersama pelanggan atau batalkan transaksi.")
    if not err:
        try:
            no = _simpan(gabung, session["user_id"], bayar)
        except Tolak as e:
            err.append(str(e))
        else:
            flash(f"Transaksi {no} berhasil disimpan. Stok barang sudah berkurang otomatis.", "success")
            return redirect(url_for("kasir.penjualan_struk", no=no))
    return _form_baru(baris, err, bayar_teks)


def penjualan_detail(no):
    h, items = s.penjualan_detail(no)
    if not h:
        flash("Transaksi tidak ditemukan.", "danger")
        return redirect(url_for(f"{request.blueprint}.penjualan_daftar"))
    return render_template("penjualan_detail.html", h=h, items=items,
                           total_unit=sum(int(i["jumlah"]) for i in items))


def penjualan_struk(no):
    h, items = s.penjualan_struk(no)
    if not h:
        flash("Transaksi tidak ditemukan.", "danger")
        return redirect(url_for(f"{request.blueprint}.penjualan_daftar"))
    return render_template("struk.html", h=h, items=items, profil=s.profil_toko())


def daftarkan_penjualan(bp, boleh_menulis):
    bp.add_url_rule("/penjualan", "penjualan_daftar", penjualan_daftar)
    bp.add_url_rule("/penjualan/<no>", "penjualan_detail", penjualan_detail)
    bp.add_url_rule("/penjualan/<no>/struk", "penjualan_struk", penjualan_struk)
    if boleh_menulis:
        bp.add_url_rule("/penjualan/baru", "penjualan_baru", penjualan_baru, methods=["GET", "POST"])
