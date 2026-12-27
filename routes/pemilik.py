import math
from datetime import timedelta

from flask import Blueprint, render_template, request, flash, redirect, url_for
from security import login_required, batasi_peran
from routes.bersama import daftarkan
from routes.prediksi_web import daftarkan_prediksi
import services as s
import prediksi as pm
from db import query, transaksi

bp = Blueprint("pemilik", __name__, url_prefix="/pemilik")
batasi_peran(bp, "pemilik")
# Pemilik hanya menerima hasil & laporan (hanya-lihat): barang, stok, kartu stok, riwayat, prediksi.
# Satuan, supplier, barang masuk, dan penjualan dikelola Admin/Kasir sehingga tidak tersedia untuk Pemilik.
daftarkan(bp, hanya={"barang_daftar", "stok_daftar", "stok_minimum", "kartu_stok", "riwayat", "riwayat_detail"})
daftarkan_prediksi(bp)


def _laba_hari_ini():
    """Perkiraan laba kotor hari ini (PB-08), rumus sama dengan Laporan Penjualan."""
    r = query("""SELECT COALESCE(SUM(d.subtotal - d.jumlah * b.harga_beli), 0) AS laba
                 FROM penjualan p JOIN detail_penjualan d ON d.no_transaksi = p.no_transaksi
                 JOIN barang b ON b.kode_barang = d.kode_barang
                 WHERE p.tanggal_transaksi = CURDATE()""", one=True)
    return r["laba"]


@bp.route("/")
@login_required("pemilik")
def dashboard():
    t = s.tren(30)
    pred = [(r["nama_barang"],
             f"{math.ceil(r['jumlah_prediksi']):,}".replace(",", ".") + " " + r["nama_satuan"]
             + (f" ({r['horizon_minggu']} mgg)" if r.get("horizon_minggu") else ""),
             r["stok"])
            for r in s.prediksi_terbaru(3)]
    return render_template(
        "dashboard_pemilik.html",
        stok=s.ringkasan_stok(),
        minimum=s.daftar_stok_minimum(3),
        hari_ini=s.penjualan_hari_ini(),
        laba_hari_ini=_laba_hari_ini(),
        baru_bulan_ini=s.barang_diterima_bulan_ini(),
        masuk=s.barang_masuk_ringkas(),
        t=t,
        grafik=s.konfigurasi_grafik(t, ["transaksi", "terjual", "masuk"]),
        prediksi=pred,
    )
