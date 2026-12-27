"""Prediksi stok (F11). Dipakai bersama oleh Admin dan Pemilik."""
from datetime import date, timedelta

from flask import render_template, request

import services as s
import prediksi as pm
from db import query, transaksi

# ------------------------------------------------------------------ Sprint 3: Prediksi Stok (F11)
RIWAYAT_OPSI = [(8, "8 minggu"), (12, "12 minggu (3 bulan)"), (26, "26 minggu (6 bulan)"), (52, "52 minggu (1 tahun)")]
HORIZON_OPSI = [(1, "1 minggu"), (2, "2 minggu"), (4, "4 minggu (1 bulan)"), (8, "8 minggu (2 bulan)")]


def _pilih(nilai, opsi, bawaan):
    try:
        n = int(nilai)
    except (TypeError, ValueError):
        return bawaan
    return n if n in [o[0] for o in opsi] else bawaan


def _insight(ring, hasil, hor):
    if not hasil:
        return ("Belum ada barang dengan riwayat penjualan yang cukup untuk dianalisis. "
                "Prediksi membutuhkan penjualan di minimal 4 minggu berbeda untuk setiap barang.")
    teks = [f"Berdasarkan pola penjualan historis, dari {ring['dianalisis']} barang yang dianalisis: "
            f"{ring['meningkat']} diperkirakan meningkat, {ring['stabil']} stabil, dan {ring['menurun']} menurun "
            f"kebutuhannya dalam {hor} minggu ke depan."]
    if ring["perlu"]:
        t = hasil[0]
        teks.append(f"{ring['perlu']} barang perlu perhatian karena prediksi kebutuhannya melebihi stok saat ini. "
                    f"Paling mendesak: {t['nama']} (prediksi {t['total']} {t['satuan']}, stok {t['stok']}).")
    else:
        teks.append("Seluruh stok saat ini diperkirakan masih mencukupi untuk periode tersebut.")
    if ring["tidak_cukup"]:
        teks.append(f"{ring['tidak_cukup']} barang dilewati karena riwayat penjualannya terlalu sedikit.")
    return " ".join(teks)


def _simpan_prediksi(hasil, riw, hor):
    """Simpan hasil prediksi secara atomik (UPSERT per barang per hari) beserta metadata model & horizon."""
    with transaksi() as cur:
        for r in hasil:
            cur.execute("""
                INSERT INTO prediksi_stok
                    (kode_barang, tanggal_prediksi, jumlah_prediksi,
                     horizon_minggu, riwayat_minggu, model_dipilih, akurasi, mae)
                VALUES (%s, CURDATE(), %s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    jumlah_prediksi = VALUES(jumlah_prediksi),
                    horizon_minggu = VALUES(horizon_minggu),
                    riwayat_minggu = VALUES(riwayat_minggu),
                    model_dipilih = VALUES(model_dipilih),
                    akurasi = VALUES(akurasi),
                    mae = VALUES(mae)
            """, (
                r["kode"], r["total"],
                int(hor), int(riw), r["model"][:50], r["akurasi"], r["mae"],
            ))


def prediksi_stok():
    f = request.form if request.method == "POST" else {}
    riw = _pilih(f.get("riwayat"), RIWAYAT_OPSI, 26)
    hor = _pilih(f.get("horizon"), HORIZON_OPSI, 4)
    kat = f.get("kategori", "").strip()
    brg_teks = f.get("barang", "").strip()
    acuan_teks = f.get("acuan", "").strip()
    ctx = dict(riw=riw, hor=hor, kat=kat, brg_teks=brg_teks, acuan_teks=acuan_teks,
               riwayat_opsi=RIWAYAT_OPSI, horizon_opsi=HORIZON_OPSI,
               kategori=s.opsi_kategori(), barang_opsi=s.opsi_barang(), hasil=[], pesan=None, jenis_pesan="info",
               ring={"dianalisis": 0, "meningkat": 0, "stabil": 0, "menurun": 0, "perlu": 0, "tidak_cukup": 0, "minggu": 0},
               insight=None, anomali=None, jalan=False, tgl_maks=date.today().isoformat())
    if request.method == "GET":
        return render_template("prediksi.html", **ctx)

    ctx["jalan"] = True
    hari_acuan = date.today()
    if acuan_teks:
        try:
            d_acuan = date.fromisoformat(acuan_teks)
        except ValueError:
            ctx.update(pesan="Format Tanggal Acuan tidak valid.", jenis_pesan="danger")
            return render_template("prediksi.html", **ctx)
        if d_acuan > hari_acuan:
            ctx.update(pesan="Tanggal Acuan tidak boleh melebihi hari ini.", jenis_pesan="danger")
            return render_template("prediksi.html", **ctx)
        hari_acuan = d_acuan

    if kat:
        if not kat.isdigit() or not query("SELECT 1 FROM kategori WHERE id_kategori = %s", (int(kat),), one=True):
            ctx.update(pesan="Kategori yang dipilih tidak valid.", jenis_pesan="danger")
            return render_template("prediksi.html", **ctx)

    kode_filter = None
    if brg_teks:
        b = s.cari_barang_teks(brg_teks)
        if not b:
            ctx.update(pesan="Barang tidak ditemukan. Pilih dari daftar yang muncul saat mengetik, atau kosongkan kolom Barang.",
                       jenis_pesan="danger")
            return render_template("prediksi.html", **ctx)
        kode_filter = b["kode_barang"]

    pertama = query("SELECT MIN(tanggal_transaksi) AS t FROM penjualan", one=True)["t"]
    if pertama is None:
        ctx.update(pesan="Data historis belum cukup untuk diprediksi. Belum ada transaksi penjualan yang tercatat.")
        return render_template("prediksi.html", **ctx)
    akhir = pm.akhir_minggu_selesai(hari_acuan)
    minggu_ada = max(0, ((akhir - pm.senin(pertama)).days + 1) // 7)
    if minggu_ada < pm.MIN_MINGGU:
        ctx.update(pesan=f"Data historis belum cukup untuk diprediksi. Riwayat penjualan toko baru {minggu_ada} minggu "
                         f"yang lengkap, dibutuhkan minimal {pm.MIN_MINGGU} minggu.")
        return render_template("prediksi.html", **ctx)

    awal = pm.senin(akhir) - timedelta(weeks=riw - 1)
    sql = """SELECT p.tanggal_transaksi AS tgl, d.kode_barang AS kode, SUM(d.jumlah) AS qty
             FROM detail_penjualan d
             JOIN penjualan p ON p.no_transaksi = d.no_transaksi
             JOIN barang b ON b.kode_barang = d.kode_barang
             WHERE p.tanggal_transaksi >= %s AND p.tanggal_transaksi <= %s"""
    par = [awal, akhir]
    if kat:
        sql += " AND b.id_kategori = %s"
        par.append(int(kat))
    if kode_filter:
        sql += " AND d.kode_barang = %s"
        par.append(kode_filter)
    sql += " GROUP BY p.tanggal_transaksi, d.kode_barang"
    baris = [(r["tgl"], r["kode"], float(r["qty"])) for r in query(sql, par)]
    df = pm.deret_mingguan(baris, pertama, riw, hari=hari_acuan)
    anomali = pm.deteksi_anomali_data(df) if not kode_filter and not kat else None
    info = {r["kode_barang"]: {"nama": r["nama_barang"], "stok": r["stok"], "satuan": r["nama_satuan"]}
            for r in query("""SELECT b.kode_barang, b.nama_barang, b.stok, st.nama_satuan
                              FROM barang b JOIN satuan st ON st.id_satuan = b.id_satuan""")}
    hasil, ring = pm.jalankan(df, hor, info)
    if hasil and not acuan_teks:
        _simpan_prediksi(hasil, riw, hor)
    ctx.update(hasil=hasil, ring=ring, insight=_insight(ring, hasil, hor), anomali=anomali,
               pesan=None if hasil else "Belum ada barang dengan riwayat penjualan yang cukup untuk diprediksi.")
    return render_template("prediksi.html", **ctx)


def daftarkan_prediksi(bp):
    bp.add_url_rule("/prediksi", "prediksi_stok", prediksi_stok, methods=["GET", "POST"])
