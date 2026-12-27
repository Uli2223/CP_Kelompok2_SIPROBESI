"""Route khusus Admin untuk rekap, pencarian, verifikasi, dan impor Excel
buku penjualan fisik Toko Besi Fajar Baru (DATA_PENJUALAN_TB_FAJAR_BARU.xlsx)."""
from datetime import date

from flask import flash, redirect, render_template, request, url_for

import services_buku_penjualan as sb


def _tgl(v: str) -> str:
    try:
        date.fromisoformat(v)
        return v
    except (TypeError, ValueError):
        return ""


def buku_penjualan_daftar():
    q = request.args.get("q", "").strip()
    kb = request.args.get("keterbacaan", "").strip()
    cek = request.args.get("cek", "").strip()
    dari = _tgl(request.args.get("dari", "").strip())
    sampai = _tgl(request.args.get("sampai", "").strip())
    page = request.args.get("page", 1, type=int) or 1

    rows, pg = sb.daftar_buku(q=q, keterbacaan=kb, sudah_dicek=cek, dari=dari, sampai=sampai, page=page, per=25)
    ring = sb.ringkasan_buku()
    grafik = sb.grafik_harian_buku(limit_hari=66)
    return render_template(
        "buku_penjualan.html",
        rows=rows,
        pg=pg,
        ring=ring,
        grafik=grafik,
        q=q,
        kb=kb,
        cek=cek,
        dari=dari,
        sampai=sampai,
    )


def buku_penjualan_impor():
    berkas = request.files.get("berkas")
    if not berkas or not berkas.filename:
        flash("Pilih file Excel (.xlsx) terlebih dahulu.", "danger")
        return redirect(url_for("admin.buku_penjualan_daftar"))
    if not berkas.filename.lower().endswith(".xlsx"):
        flash("Format file harus .xlsx (Excel).", "danger")
        return redirect(url_for("admin.buku_penjualan_daftar"))

    hasil = sb.impor_file_buku_penjualan(berkas.read(), sumber_file=berkas.filename, dry_run=False)
    if hasil["errors"]:
        flash(f"Impor gagal: {hasil['log_errors'][0]}", "danger")
    elif hasil["inserted"] == 0:
        flash(
            f"Tidak ada baris baru ditambahkan — seluruh {hasil['skipped']:,} baris sudah pernah masuk sebelumnya "
            "(data yang sudah ada tidak digandakan).".replace(",", "."),
            "info",
        )
    else:
        flash(
            f"Impor selesai: {hasil['inserted']:,} baris baru ditambahkan, "
            f"{hasil['skipped']:,} baris duplikat dilewati "
            f"({hasil['nota_baru']:,} nota baru).".replace(",", "."),
            "success",
        )
    return redirect(url_for("admin.buku_penjualan_daftar"))


def buku_penjualan_cek(id_: int):
    baru = sb.ubah_status_cek(id_)
    if baru is None:
        flash("Data buku penjualan tidak ditemukan.", "danger")
    else:
        flash(f"Status verifikasi baris diperbarui menjadi '{baru}'.", "success")
    return redirect(request.referrer or url_for("admin.buku_penjualan_daftar"))


def daftarkan_buku_penjualan(bp):
    bp.add_url_rule("/penjualan/buku", "buku_penjualan_daftar", buku_penjualan_daftar)
    bp.add_url_rule("/penjualan/buku/impor", "buku_penjualan_impor", buku_penjualan_impor, methods=["POST"])
    bp.add_url_rule("/penjualan/buku/<int:id_>/cek", "buku_penjualan_cek", buku_penjualan_cek, methods=["POST"])
