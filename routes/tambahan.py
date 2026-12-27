"""Laporan + ekspor (PB-08), rekomendasi restock (PB-07), dan manajemen user (PB-01)."""
import math
from datetime import date
from io import BytesIO
from xml.sax.saxutils import escape

import bcrypt
import mysql.connector
import openpyxl
from openpyxl.styles import Font
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle
from flask import render_template, request, redirect, url_for, flash, session, send_file, abort

from db import query, execute

PERAN = ("admin", "kasir", "pemilik")
JUDUL = {"penjualan": "Laporan Penjualan", "persediaan": "Laporan Persediaan",
         "barang-masuk": "Laporan Barang Masuk"}


def _tanggal(teks, bawaan):
    try:
        return date.fromisoformat(teks)
    except (TypeError, ValueError):
        return bawaan


def _rp(v):
    return "Rp " + f"{v or 0:,.0f}".replace(",", ".")


def _data(jenis, dari, sampai):
    """Mengembalikan (kolom, baris, ringkasan, indeks_kolom_rupiah)."""
    if jenis == "penjualan":
        r = query("""SELECT p.tanggal_transaksi t, p.no_transaksi n, b.nama_barang nama, d.jumlah j,
                            d.subtotal s, d.subtotal - d.jumlah * b.harga_beli laba
                     FROM penjualan p JOIN detail_penjualan d ON d.no_transaksi = p.no_transaksi
                     JOIN barang b ON b.kode_barang = d.kode_barang
                     WHERE p.tanggal_transaksi BETWEEN %s AND %s ORDER BY t, n""", (dari, sampai))
        baris = [[x["t"].strftime("%d/%m/%Y"), x["n"], x["nama"], x["j"], x["s"], x["laba"]] for x in r]
        ring = [("Transaksi", len({x["n"] for x in r})), ("Omzet", _rp(sum(x["s"] for x in r))),
                ("Perkiraan laba kotor", _rp(sum(x["laba"] for x in r)))]
        return ["Tanggal", "No. Transaksi", "Barang", "Jumlah", "Subtotal", "Laba kotor"], baris, ring, (4, 5)
    if jenis == "persediaan":
        r = query("""SELECT kode_barang k, nama_barang n, stok, stok_minimum m, harga_beli h
                     FROM barang ORDER BY nama_barang""")
        baris = [[x["k"], x["n"], x["stok"], x["m"], x["stok"] * x["h"],
                  "Di bawah/sama minimum" if x["stok"] <= x["m"] else "Di atas minimum"] for x in r]
        ring = [("Jenis barang", len(r)), ("Nilai persediaan", _rp(sum(b[4] for b in baris))),
                ("Perlu restock", sum(x["stok"] <= x["m"] for x in r))]
        return ["Kode", "Barang", "Stok", "Minimum", "Nilai stok", "Status"], baris, ring, (4,)
    r = query("""SELECT m.tanggal_masuk t, m.id_barang_masuk i, s.nama_supplier sup, b.nama_barang n,
                        d.jumlah j, d.subtotal s
                 FROM barang_masuk m JOIN supplier s ON s.id_supplier = m.id_supplier
                 JOIN detail_barang_masuk d ON d.id_barang_masuk = m.id_barang_masuk
                 JOIN barang b ON b.kode_barang = d.kode_barang
                 WHERE m.tanggal_masuk BETWEEN %s AND %s ORDER BY t, i""", (dari, sampai))
    baris = [[x["t"].strftime("%d/%m/%Y"), f"BM-{x['i']:04d}", x["sup"], x["n"], x["j"], x["s"]] for x in r]
    ring = [("Faktur", len({x["i"] for x in r})), ("Total pembelian", _rp(sum(x["s"] for x in r)))]
    return ["Tanggal", "No. Masuk", "Supplier", "Barang", "Jumlah", "Subtotal"], baris, ring, (5,)


def laporan(jenis):
    if jenis not in JUDUL:
        abort(404)
    hari = date.today()
    dari = _tanggal(request.args.get("dari"), hari.replace(day=1))
    sampai = _tanggal(request.args.get("sampai"), hari)
    kolom, baris, ring, uang = _data(jenis, dari, sampai)
    periode = "" if jenis == "persediaan" else f"Periode {dari:%d/%m/%Y} - {sampai:%d/%m/%Y}"
    format_ = request.args.get("format")
    buf = BytesIO()
    if format_ == "xlsx":
        wb = openpyxl.Workbook()
        ws = wb.active
        for r in [[JUDUL[jenis]], [periode], *[list(x) for x in ring], [], kolom, *baris]:
            ws.append(r)
            for c in ws[ws.max_row]:          # teks dari database jangan dibaca sebagai rumus
                if isinstance(c.value, str):
                    c.data_type = "s"
        for c in ws[len(ring) + 4]:
            c.font = Font(bold=True)
        for i, lebar in enumerate((18, 18, 40, 30, 16, 24)):
            ws.column_dimensions["ABCDEF"[i]].width = lebar
        wb.save(buf)
    elif format_ == "pdf":
        gaya = getSampleStyleSheet()
        kecil = gaya["BodyText"]
        kecil.fontSize, kecil.leading = 8, 10
        isi = [kolom] + [[Paragraph(escape(_rp(v) if i in uang else str(v)), kecil)
                          for i, v in enumerate(r)] for r in baris]
        tabel = Table(isi, colWidths=[80, 90, 210, 180, 80, 90], repeatRows=1)
        tabel.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                                   ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                                   ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=30, rightMargin=30).build(
            [Paragraph(JUDUL[jenis], gaya["Title"]), Paragraph(periode, gaya["Normal"]),
             *[Paragraph(f"{a}: {b}", gaya["Normal"]) for a, b in ring], Paragraph("&nbsp;", kecil), tabel])
    else:
        return render_template("laporan.html", jenis=jenis, judul=JUDUL[jenis], kolom=kolom, baris=baris[:500],
                               total=len(baris), ring=ring, uang=uang, dari=dari, sampai=sampai)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f"laporan_{jenis}_{hari}.{format_}")


def rekomendasi():
    if request.method == "POST":
        if session["role"] != "admin":
            abort(403)
        try:
            idp, jml = int(request.form["id_prediksi"]), int(request.form["jumlah"])
        except (KeyError, ValueError):
            abort(400)
        if jml <= 0:
            abort(400)
        if not query("SELECT 1 x FROM rekomendasi_restok WHERE id_prediksi=%s", (idp,), one=True):
            execute("""INSERT INTO rekomendasi_restok (id_prediksi, tanggal_rekomendasi, jumlah_restok, status)
                       VALUES (%s, CURDATE(), %s, 'dipesan')""", (idp, jml))
        flash("Ditandai sudah dipesan. Catat Barang Masuk saat barang datang.", "success")
        return redirect(url_for("admin.rekomendasi"))
    r = query("""SELECT p.id_prediksi, p.tanggal_prediksi, p.jumlah_prediksi,
                        p.horizon_minggu, p.model_dipilih, p.akurasi,
                        b.kode_barang, b.nama_barang, b.stok, s.nama_satuan, rr.status
                 FROM prediksi_stok p
                 JOIN (SELECT kode_barang, MAX(tanggal_prediksi) t FROM prediksi_stok GROUP BY kode_barang) x
                   ON x.kode_barang = p.kode_barang AND x.t = p.tanggal_prediksi
                 JOIN barang b ON b.kode_barang = p.kode_barang
                 JOIN satuan s ON s.id_satuan = b.id_satuan
                 LEFT JOIN rekomendasi_restok rr ON rr.id_prediksi = p.id_prediksi""")
    try:
        komit_rows = query("""SELECT pi.kode_barang,
                                     COALESCE(SUM(GREATEST(pi.qty_diminta - pi.qty_dikirim, 0)), 0) AS qty
                              FROM proyek_item pi
                              JOIN proyek pr ON pr.id_proyek = pi.id_proyek
                              WHERE pr.status = 'Aktif' AND pi.qty_diminta > pi.qty_dikirim
                              GROUP BY pi.kode_barang""")
        komitmen = {k["kode_barang"]: int(k["qty"] or 0) for k in komit_rows}
    except Exception:
        komitmen = {}
    for x in r:
        x["komitmen_proyek"] = komitmen.get(x["kode_barang"], 0)
        x["stok_bebas"] = max(0, int(x["stok"]) - x["komitmen_proyek"])
        x["saran"] = math.ceil(x["jumlah_prediksi"] + x["komitmen_proyek"] - x["stok"])
    r = sorted([x for x in r if x["saran"] > 0], key=lambda x: -x["saran"])
    return render_template("rekomendasi.html", rows=r)


def users():
    """Daftar, tambah, ubah, hapus user. Hanya didaftarkan pada blueprint admin."""
    if request.method == "POST":
        f = request.form
        uid = int(f["id"]) if f.get("id", "").isdigit() else None
        if f.get("aksi") == "hapus":
            if uid == session["user_id"]:
                flash("Akun yang sedang dipakai tidak bisa dihapus.", "danger")
            else:
                try:
                    execute("DELETE FROM users WHERE id=%s", (uid,))
                    flash("User dihapus.", "success")
                except mysql.connector.errors.IntegrityError:
                    flash("User sudah punya riwayat transaksi, jadi tidak bisa dihapus. "
                          "Ganti password-nya untuk menutup akses.", "danger")
        else:
            nama, user = f.get("nama", "").strip(), f.get("username", "").strip()
            role, sandi = f.get("role"), f.get("password", "")
            if not nama or not user or len(nama) > 100 or len(user) > 50 or role not in PERAN:
                flash("Nama, username, dan peran wajib diisi dengan benar.", "danger")
            elif (not uid and not sandi) or (sandi and not 8 <= len(sandi.encode()) <= 72):
                flash("Password wajib 8 sampai 72 karakter.", "danger")
            elif uid == session["user_id"] and role != "admin":
                flash("Peran akun sendiri tidak bisa diturunkan.", "danger")
            else:
                hash_ = bcrypt.hashpw(sandi.encode(), bcrypt.gensalt()).decode() if sandi else None
                try:
                    if uid:
                        execute("UPDATE users SET nama=%s, username=%s, role=%s, password=COALESCE(%s, password) "
                                "WHERE id=%s", (nama, user, role, hash_, uid))
                    else:
                        execute("INSERT INTO users (nama, username, password, role) VALUES (%s,%s,%s,%s)",
                                (nama, user, hash_, role))
                    flash("Data user disimpan.", "success")
                except mysql.connector.errors.IntegrityError:
                    flash("Username sudah dipakai.", "danger")
        return redirect(url_for("admin.users"))
    return render_template("users.html", rows=query("SELECT id, nama, username, role FROM users ORDER BY id"),
                           peran=PERAN)


def daftarkan_tambahan(bp, kelola_user=False):
    bp.add_url_rule("/laporan/<jenis>", "laporan", laporan)
    bp.add_url_rule("/rekomendasi", "rekomendasi", rekomendasi, methods=["GET", "POST"])
    if kelola_user:
        bp.add_url_rule("/users", "users", users, methods=["GET", "POST"])
