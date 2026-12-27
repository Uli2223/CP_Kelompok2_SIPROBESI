from flask import Blueprint, render_template
from security import login_required, batasi_peran
from routes.bersama import daftarkan
from routes.penjualan import daftarkan_penjualan
import services as s

bp = Blueprint("kasir", __name__, url_prefix="/kasir")
batasi_peran(bp, "kasir")
# Kasir: memantau stok (F07) dan melihat riwayat mutasi (F08), hanya-lihat
daftarkan(bp, hanya={"stok_daftar", "stok_minimum", "riwayat", "riwayat_detail", "kartu_stok"})
# Sprint 2: transaksi penjualan (POS), daftar transaksi, dan struk
daftarkan_penjualan(bp, boleh_menulis=True)


@bp.route("/")
@login_required("kasir")
def dashboard():
    t = s.tren(30)
    return render_template(
        "dashboard_kasir.html",
        stok=s.ringkasan_stok(),
        minimum=s.daftar_stok_minimum(3),
        hari_ini=s.penjualan_hari_ini(),
        t=t,
        grafik=s.konfigurasi_grafik(t, ["transaksi", "terjual"]),
        terakhir=[(x["no_transaksi"], s.fmt_tgl(x["tanggal_transaksi"]), s.fmt_rupiah(x["total_harga"]))
                  for x in s.transaksi_terakhir(3)],
    )
