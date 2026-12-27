from urllib.parse import urlencode

import os

from flask import Flask, session, request, render_template, url_for
from markupsafe import Markup
from config import Config
from routes.auth import bp as auth_bp
from routes.admin import bp as admin_bp
from routes.kasir import bp as kasir_bp
from routes.pemilik import bp as pemilik_bp
from routes.proyek import daftarkan_proyek
from routes.buku_penjualan import daftarkan_buku_penjualan
from routes.tambahan import daftarkan_tambahan
from db import query
import services
import services_proyek
from skema import pastikan_skema
from skema_proyek import pastikan_skema_proyek
from skema_buku_penjualan import pastikan_skema_buku_penjualan
from security import csrf_token, periksa_csrf

# Daftarkan modul Proyek & Pengiriman secara additive (tanpa mengubah file route lama)
daftarkan_proyek(admin_bp, boleh_kelola=True, boleh_kirim=True)
daftarkan_proyek(kasir_bp, boleh_kelola=False, boleh_kirim=True)
daftarkan_proyek(pemilik_bp, boleh_kelola=False, boleh_kirim=False)
daftarkan_buku_penjualan(admin_bp)

daftarkan_tambahan(admin_bp, kelola_user=True)
daftarkan_tambahan(pemilik_bp)

app = Flask(__name__)
app.config.from_object(Config)
app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 * 1024      # batas unggahan 4 MB
for bp in (auth_bp, admin_bp, kasir_bp, pemilik_bp):
    app.register_blueprint(bp)

pastikan_skema()
pastikan_skema_proyek()
pastikan_skema_buku_penjualan()


def fa(nama):
    return Markup(f'<i class="fa-solid fa-{nama}"></i>')


IKON_STOK_MINIMUM = Markup(
    '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" '
    'stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round">'
    '<path d="M12 3.5 2.8 19.5h18.4z"/><path d="M12 10v4.5M12 17.2v.01"/></svg>'
)

# Menu dibuat bertingkat (induk > anak) supaya ringkas dan mudah dipahami.
# Urutan induk mengikuti Peta Navigasi (Gambar 5.1 SRS): Data Master, Transaksi, Persediaan, Laporan, Pengaturan.
# kunci: (label, ikon, alamat setelah /<role>/, keterangan singkat)
ITEM_MENU = {
    "dashboard":    ("Dashboard", "table-cells-large", "", "Ringkasan stok dan penjualan toko"),
    "barang":       ("Data Barang", "cubes", "barang", "Daftar semua barang beserta harga dan stok"),
    "kategori":     ("Kategori Barang", "shapes", "kategori", "Pengelompokan barang (semen, cat, pipa, dst.)"),
    "satuan":       ("Satuan", "cube", "satuan", "Satuan barang: sak, batang, kg, pcs, dst."),
    "supplier":     ("Supplier", "truck-ramp-box", "supplier", "Pemasok, status aktif/nonaktif, dan barangnya"),
    "barang-masuk": ("Barang Masuk", "dolly", "barang-masuk", "Catat barang yang diterima dari supplier (stok bertambah)"),
    "penjualan":    ("Penjualan", "basket-shopping", "penjualan", "Daftar nota penjualan dan cetak struk"),
    "buku-penjualan": ("Buku Penjualan Asli", "book", "penjualan/buku", "Arsip catatan buku penjualan tulis tangan dan impor Excel"),
    "riwayat":      ("Riwayat Mutasi Stok", "right-left", "riwayat", "Catatan keluar-masuk stok sejak sistem aktif digunakan"),
    "stok":         ("Stok Barang", "warehouse", "stok", "Sisa stok semua barang dan statusnya"),
    "kartu-stok":   ("Kartu Stok", "clipboard-list", "kartu-stok", "Catatan masuk, keluar, dan sisa saldo per barang"),
    "stok-minimum": ("Stok Minimum", IKON_STOK_MINIMUM, "stok-minimum", "Barang yang hampir habis dan perlu segera dibeli"),
    "prediksi":     ("Prediksi Stok", "square-poll-vertical", "prediksi", "Perkiraan jumlah barang yang perlu disiapkan minggu depan"),
    "lap-penjualan": ("Laporan Penjualan", "chart-line", "laporan/penjualan", "Rekap penjualan per periode"),
    "lap-persediaan": ("Laporan Persediaan", "cart-flatbed", "laporan/persediaan", "Rekap kondisi stok di toko"),
    "lap-masuk":    ("Laporan Barang Masuk", "boxes-packing", "laporan/barang-masuk", "Rekap pembelian barang dari supplier"),
    "proyek":       ("Daftar Proyek", "helmet-safety", "proyek", "Daftar proyek bangunan dan pengiriman barang bertahap"),
    "proyek-jadwal": ("Jadwal & Stok Proyek", "truck-fast", "proyek/jadwal", "Pantau pengiriman terlambat dan barang yang stoknya kurang"),
    "users":        ("Manajemen User", "users", "users", "Tambah, ubah, dan hapus akun pengguna"),
    "rekomendasi":  ("Rekomendasi Restock", "cart-plus", "rekomendasi", "Saran jumlah barang yang perlu dibeli lagi"),
    "profil-toko":  ("Profil Toko", "store", "profil-toko", "Nama, alamat, dan tulisan pada struk toko"),
}

# (nama induk, ikon, [kunci anak])
GRUP_MENU = [
    (None, None, ["dashboard"]),
    ("Proyek & Pengiriman", "helmet-safety", ["proyek", "proyek-jadwal"]),
    ("Data Master", "database", ["barang", "kategori", "satuan", "supplier"]),
    ("Transaksi", "right-left", ["barang-masuk", "penjualan", "buku-penjualan", "riwayat"]),
    ("Persediaan", "warehouse", ["stok", "kartu-stok", "stok-minimum", "prediksi", "rekomendasi"]),
    ("Laporan", "chart-line", ["lap-penjualan", "lap-persediaan", "lap-masuk"]),
    ("Pengaturan", "gear", ["users", "profil-toko"]),
]

# Hak akses menu per peran (Tabel 2.1 dan Bab III SRS).
AKSES = {
    # Pemilik hanya melihat hasil & laporan (kategori dikelola Admin, jadi tidak ditampilkan)
    "pemilik": ["dashboard", "proyek", "proyek-jadwal", "barang", "riwayat", "stok", "kartu-stok", "stok-minimum", "prediksi", "rekomendasi",
                "lap-penjualan", "lap-persediaan", "lap-masuk"],
    "admin": ["dashboard", "proyek", "proyek-jadwal", "barang", "kategori", "satuan", "supplier", "barang-masuk",
              "penjualan", "buku-penjualan", "riwayat", "stok", "kartu-stok", "stok-minimum", "prediksi", "rekomendasi",
              "lap-penjualan", "lap-persediaan", "lap-masuk", "users", "profil-toko"],
    "kasir": ["dashboard", "proyek", "proyek-jadwal", "penjualan", "riwayat", "stok", "kartu-stok", "stok-minimum"],
}

# Nama & keterangan yang berbeda per peran supaya fungsinya jelas
BEDA_PERAN = {
    ("admin", "penjualan"): ("Rekap Penjualan", "Memantau transaksi yang dibuat Kasir (hanya lihat)"),
    ("kasir", "penjualan"): ("Transaksi Penjualan", "Catat penjualan baru dan cetak struk"),
}


def _aktif(path, dasar):
    p = request.path.rstrip("/")
    return p == path.rstrip("/") if path.rstrip("/") == dasar else (p == path.rstrip("/") or p.startswith(path.rstrip("/") + "/"))


def _item(role, kunci):
    label, ikon, slug, info = ITEM_MENU[kunci]
    label, info = BEDA_PERAN.get((role, kunci), (label, info))
    ikon = ikon if not isinstance(ikon, str) else fa(ikon)
    path = f"/{role}/" + slug
    return {"kunci": kunci, "label": label, "icon": ikon, "path": path, "info": info,
            "aktif": _aktif(path, f"/{role}")}


def menu_untuk(role):
    """Menu bertingkat. Induk dengan satu anak ditampilkan sebagai tautan langsung."""
    hasil = []
    for nama, ikon, kunci_anak in GRUP_MENU:
        anak = [_item(role, k) for k in kunci_anak if k in AKSES.get(role, [])]
        if not anak:
            continue
        if nama is None or len(anak) == 1:
            hasil.append({"tipe": "tunggal", **anak[0]})
        else:
            hasil.append({"tipe": "grup", "nama": nama, "icon": fa(ikon), "anak": anak,
                          "aktif": any(a["aktif"] for a in anak),
                          "info": ", ".join(a["label"] for a in anak)})
    return hasil


def menu_datar(role):
    return [{"label": a["label"], "path": a["path"]} for m in menu_untuk(role)
            for a in (m["anak"] if m["tipe"] == "grup" else [m])]


def segarkan_sesi():
    """User yang dihapus atau diubah perannya langsung mengikuti data terbaru."""
    if "user_id" in session and request.endpoint != "static":
        u = query("SELECT nama, role FROM users WHERE id=%s", (session["user_id"],), one=True)
        if u:
            session["nama"], session["role"] = u["nama"], u["role"]
        else:
            session.clear()


app.before_request(segarkan_sesi)
app.before_request(periksa_csrf)
app.jinja_env.globals["csrf_token"] = csrf_token


@app.template_global()
def u(endpoint, **kw):
    """Alamat halaman pada blueprint yang sedang aktif (admin / kasir / pemilik)."""
    return url_for(f"{request.blueprint}.{endpoint}", **kw)


@app.template_global()
def qs(**ubah):
    """Alamat query string saat ini dengan beberapa nilai diganti (untuk filter & halaman)."""
    d = request.args.to_dict()
    d.update(ubah)
    d = {k: v for k, v in d.items() if v not in ("", None)}
    return ("?" + urlencode(d)) if d else ""


@app.template_global()
def id_pengiriman_sj(no_sj):
    """Ambil id_pengiriman dari nomor surat jalan untuk tautan detail di riwayat stok."""
    if not no_sj or not str(no_sj).startswith("SJ-"):
        return None
    try:
        from db import query as _q
        r = _q("SELECT id_pengiriman FROM pengiriman_proyek WHERE no_surat_jalan = %s", (no_sj,), one=True)
        return r["id_pengiriman"] if r else None
    except Exception:
        return None


@app.context_processor
def inject_layout():
    role = session.get("role")
    if not role:
        return {}
    menu = menu_untuk(role)
    try:
        s = services.ringkasan_stok()
        notif = s["krisis"] + s["menipis"]
        notif_daftar = services.daftar_notifikasi(6) if notif else []
    except Exception:
        notif, notif_daftar = 0, []
    try:
        proyek_ring = services_proyek.ringkasan_proyek()
        proyek_alert = proyek_ring["alert_total"]
        proyek_prioritas = []
        proyek_shortfall = []
        if request.endpoint and request.endpoint.endswith(".dashboard"):
            proyek_prioritas = services_proyek.jadwal_prioritas(limit=5, filter_status="prioritas")
            proyek_shortfall = services_proyek.shortfall_per_barang(dalam_hari=7, limit=5)
    except Exception:
        proyek_ring = {"total": 0, "aktif": 0, "terlambat": 0, "kurang_item": 0, "barang_shortfall": 0, "alert_total": 0, "minggu_ini": 0}
        proyek_alert, proyek_prioritas, proyek_shortfall = 0, [], []
    alamat_stok = next((m["path"] for m in menu_datar(role) if m["label"] == "Stok Minimum"), "#")
    alamat_cari = f"/{role}/barang" if role in ("admin", "pemilik") else f"/{role}/stok"
    baru_login = None
    if request.method == "GET" and request.endpoint and request.endpoint != "static":
        baru_login = session.pop("baru_login", None)
    return dict(
        menu=menu, notif=notif, notif_daftar=notif_daftar, alamat_notif=alamat_stok,
        proyek_ring=proyek_ring, proyek_alert=proyek_alert,
        proyek_prioritas=proyek_prioritas, proyek_shortfall=proyek_shortfall,
        alamat_cari=alamat_cari,
        baru_login=baru_login,
    )


@app.template_filter("rupiah")
def rupiah(v):
    return services.fmt_rupiah(v)


@app.template_filter("ribuan")
def ribuan(v):
    return "{:,.0f}".format(v or 0).replace(",", ".")


@app.template_filter("waktu")
def waktu(v):
    return v.strftime("%d/%m/%Y %H:%M") if v else "-"


@app.template_filter("tgl")
def tgl(v):
    return services.fmt_tgl(v)


@app.errorhandler(400)
def formulir_kedaluwarsa(e):
    return ("Formulir tidak valid atau sesi sudah kedaluwarsa. "
            "Kembali ke halaman sebelumnya, muat ulang (F5), lalu coba lagi."), 400


@app.errorhandler(413)
def berkas_terlalu_besar(e):
    return "Berkas terlalu besar (maksimal 4 MB).", 413


@app.errorhandler(404)
def halaman_belum_ada(e):
    if "role" not in session:
        return "Halaman tidak ditemukan", 404
    menu = menu_datar(session["role"])
    judul = next((m["label"] for m in menu if m["path"].rstrip("/") == request.path.rstrip("/")), "Halaman")
    return render_template("segera.html", judul=judul), 404


if __name__ == "__main__":
    app.run(debug=os.environ.get("DEBUG") == "1", port=5001)
