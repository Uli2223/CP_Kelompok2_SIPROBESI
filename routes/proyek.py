"""Route modul Proyek & Pengiriman (SIPRO-BESI).
Didaftarkan ke blueprint admin, kasir, dan pemilik tanpa mengubah file route lama."""
import re
from datetime import date

from flask import render_template, request, redirect, url_for, flash, session

import services as s
import services_proyek as sp
from db import query, transaksi

HP_RE = re.compile(r"^\+?[0-9][0-9 \-]{5,20}$")


def _int(v):
    try:
        f = float(str(v).strip().replace(",", "."))
        return int(f) if f == int(f) else None
    except (ValueError, TypeError, OverflowError):
        return None


def _num(v):
    try:
        x = float(str(v).strip().replace(",", "."))
        return x if x == x and abs(x) != float("inf") else None
    except (ValueError, TypeError):
        return None


def _tgl(v):
    try:
        return date.fromisoformat(v) if v else None
    except ValueError:
        return None


def _hal():
    return request.args.get("page", 1, type=int) or 1


def _u(endpoint, **kw):
    return url_for(f"{request.blueprint}.{endpoint}", **kw)


def proyek_daftar():
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "").strip()
    kondisi = request.args.get("kondisi", "").strip()
    rows, pg = sp.proyek_daftar(q, status, kondisi, _hal())
    ring = sp.ringkasan_proyek()
    shortfall = sp.shortfall_per_barang(dalam_hari=7, limit=5)
    prioritas = sp.jadwal_prioritas(limit=8, filter_status="prioritas")
    return render_template(
        "proyek_daftar.html",
        rows=rows, pg=pg, ring=ring, shortfall=shortfall, prioritas=prioritas,
        q=q, status=status, kondisi=kondisi, status_opsi=sp.STATUS_PROYEK,
    )


def proyek_jadwal():
    q = request.args.get("q", "").strip()
    flt = request.args.get("filter", "prioritas").strip() or "prioritas"
    rows = sp.jadwal_prioritas(limit=None, filter_status=flt, q=q)
    ring = sp.ringkasan_proyek()
    shortfall = sp.shortfall_per_barang(dalam_hari=7, limit=None)
    return render_template(
        "proyek_jadwal.html",
        rows=rows, ring=ring, shortfall=shortfall, q=q, flt=flt,
    )


def _validasi_proyek(d):
    err = []
    if not d["nama_proyek"]:
        err.append("Nama proyek wajib diisi.")
    elif len(d["nama_proyek"]) > 150:
        err.append("Nama proyek maksimal 150 karakter.")
    if not d["nama_pic"]:
        err.append("Nama PIC / kontraktor wajib diisi.")
    elif len(d["nama_pic"]) > 100:
        err.append("Nama PIC maksimal 100 karakter.")
    if not d["no_hp"]:
        err.append("No. HP / WhatsApp wajib diisi.")
    elif not HP_RE.match(d["no_hp"]):
        err.append("No. HP / WhatsApp tidak valid (angka, boleh diawali +, 6-20 karakter).")
    if not d["alamat_lokasi"]:
        err.append("Alamat lokasi proyek wajib diisi.")
    elif len(d["alamat_lokasi"]) > 255:
        err.append("Alamat lokasi maksimal 255 karakter.")
    tm = _tgl(d["tanggal_mulai"])
    ts = _tgl(d["target_selesai"]) if d["target_selesai"] else None
    if not tm:
        err.append("Tanggal mulai wajib diisi dengan benar.")
    if d["target_selesai"] and not ts:
        err.append("Target selesai tidak valid.")
    if tm and ts and ts < tm:
        err.append("Target selesai tidak boleh lebih awal dari tanggal mulai.")
    if d["status"] not in sp.STATUS_PROYEK:
        err.append("Status proyek tidak valid.")
    return err, tm, ts


def proyek_tambah():
    if request.method == "GET":
        d = {
            "nama_proyek": "", "nama_pic": "", "no_hp": "", "alamat_lokasi": "",
            "tanggal_mulai": date.today().isoformat(), "target_selesai": "",
            "catatan": "", "status": "Aktif",
        }
        return render_template("proyek_form.html", mode="tambah", d=d, err=[], status_opsi=sp.STATUS_PROYEK)

    d = {k: request.form.get(k, "").strip() for k in (
        "nama_proyek", "nama_pic", "no_hp", "alamat_lokasi",
        "tanggal_mulai", "target_selesai", "catatan", "status",
    )}
    if not d["status"]:
        d["status"] = "Aktif"
    err, tm, ts = _validasi_proyek(d)
    if not err:
        kode = sp.buat_kode_proyek()
        with transaksi() as cur:
            cur.execute("""
                INSERT INTO proyek (kode_proyek, nama_proyek, nama_pic, no_hp, alamat_lokasi,
                                    tanggal_mulai, target_selesai, catatan, status, id_pengguna)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """, (kode, d["nama_proyek"], d["nama_pic"], d["no_hp"], d["alamat_lokasi"],
                  tm, ts, d["catatan"] or None, d["status"], session["user_id"]))
            id_proyek = cur.lastrowid
        flash(f"Proyek {kode} ({d['nama_proyek']}) berhasil ditambahkan.", "success")
        return redirect(_u("proyek_detail", id_=id_proyek))
    return render_template("proyek_form.html", mode="tambah", d=d, err=err, status_opsi=sp.STATUS_PROYEK)


def proyek_ubah(id_):
    p = query("SELECT * FROM proyek WHERE id_proyek = %s", (id_,), one=True)
    if not p:
        flash("Data proyek tidak ditemukan.", "danger")
        return redirect(_u("proyek_daftar"))
    if request.method == "GET":
        d = {
            "nama_proyek": p["nama_proyek"], "nama_pic": p["nama_pic"], "no_hp": p["no_hp"],
            "alamat_lokasi": p["alamat_lokasi"],
            "tanggal_mulai": p["tanggal_mulai"].isoformat() if p["tanggal_mulai"] else "",
            "target_selesai": p["target_selesai"].isoformat() if p["target_selesai"] else "",
            "catatan": p["catatan"] or "", "status": p["status"],
        }
        return render_template("proyek_form.html", mode="ubah", p=p, d=d, err=[], status_opsi=sp.STATUS_PROYEK)

    d = {k: request.form.get(k, "").strip() for k in (
        "nama_proyek", "nama_pic", "no_hp", "alamat_lokasi",
        "tanggal_mulai", "target_selesai", "catatan", "status",
    )}
    err, tm, ts = _validasi_proyek(d)
    if not err:
        with transaksi() as cur:
            cur.execute("""
                UPDATE proyek SET nama_proyek=%s, nama_pic=%s, no_hp=%s, alamat_lokasi=%s,
                                  tanggal_mulai=%s, target_selesai=%s, catatan=%s, status=%s
                WHERE id_proyek=%s
            """, (d["nama_proyek"], d["nama_pic"], d["no_hp"], d["alamat_lokasi"],
                  tm, ts, d["catatan"] or None, d["status"], id_))
        flash("Data proyek berhasil diperbarui.", "success")
        return redirect(_u("proyek_detail", id_=id_))
    return render_template("proyek_form.html", mode="ubah", p=p, d=d, err=err, status_opsi=sp.STATUS_PROYEK)


def proyek_status(id_):
    p = query("SELECT kode_proyek, nama_proyek FROM proyek WHERE id_proyek = %s", (id_,), one=True)
    baru = request.form.get("status", "").strip()
    if not p:
        flash("Data proyek tidak ditemukan.", "danger")
    elif baru not in sp.STATUS_PROYEK:
        flash("Status proyek tidak valid.", "danger")
    else:
        with transaksi() as cur:
            cur.execute("UPDATE proyek SET status = %s WHERE id_proyek = %s", (baru, id_))
        flash(f"Status proyek {p['kode_proyek']} diubah menjadi '{baru}'.", "success")
    return redirect(_u("proyek_detail", id_=id_))


def proyek_hapus(id_):
    p = query("SELECT kode_proyek, nama_proyek FROM proyek WHERE id_proyek = %s", (id_,), one=True)
    if not p:
        flash("Data proyek tidak ditemukan.", "danger")
    elif query("SELECT COUNT(*) AS n FROM pengiriman_proyek WHERE id_proyek = %s", (id_,), one=True)["n"]:
        flash(f"Proyek '{p['nama_proyek']}' tidak dapat dihapus karena sudah memiliki histori pengiriman.", "danger")
        return redirect(_u("proyek_detail", id_=id_))
    else:
        with transaksi() as cur:
            cur.execute("DELETE FROM proyek WHERE id_proyek = %s", (id_,))
        flash(f"Proyek '{p['nama_proyek']}' berhasil dihapus.", "success")
    return redirect(_u("proyek_daftar"))


def proyek_detail(id_):
    data = sp.proyek_satu(id_)
    if not data:
        flash("Data proyek tidak ditemukan.", "danger")
        return redirect(_u("proyek_daftar"))
    barang = s.barang_untuk_kasir()
    peta = {b["kode_barang"]: {"nama": b["nama_barang"], "harga": float(b["harga_jual"]),
                               "stok": int(b["stok"]), "satuan": b["nama_satuan"]} for b in barang}
    return render_template(
        "proyek_detail.html",
        **data,
        barang=barang,
        peta=peta,
        hari_ini=date.today().isoformat(),
        status_opsi=sp.STATUS_PROYEK,
    )


def proyek_item_tambah(id_):
    p = query("SELECT id_proyek, kode_proyek, status FROM proyek WHERE id_proyek = %s", (id_,), one=True)
    if not p:
        flash("Data proyek tidak ditemukan.", "danger")
        return redirect(_u("proyek_daftar"))
    brg = s.cari_barang_teks(request.form.get("barang", ""))
    qty = _int(request.form.get("qty_diminta", ""))
    tgl = _tgl(request.form.get("tanggal_target", ""))
    hrg_raw = request.form.get("harga_satuan", "").strip()
    catatan = request.form.get("catatan", "").strip()

    err = []
    if not brg:
        err.append("Barang tidak ditemukan. Pilih barang dari daftar yang tersedia.")
    if qty is None or qty <= 0:
        err.append("Kuantitas diminta harus bilangan bulat lebih dari 0.")
    if not tgl:
        err.append("Tanggal target kirim wajib diisi dengan benar.")
    hrg = _num(hrg_raw) if hrg_raw else (float(brg["harga_jual"]) if brg else 0.0)
    if hrg is None or hrg < 0:
        err.append("Harga satuan harus berupa angka 0 atau lebih.")
    if err:
        for e in err:
            flash(e, "danger")
        return redirect(_u("proyek_detail", id_=id_))

    with transaksi() as cur:
        cur.execute("""
            INSERT INTO proyek_item (id_proyek, kode_barang, qty_diminta, qty_dikirim,
                                     tanggal_target, harga_satuan, catatan)
            VALUES (%s, %s, %s, 0, %s, %s, %s)
        """, (id_, brg["kode_barang"], qty, tgl, hrg, catatan or None))
    if brg["stok"] < qty:
        kurang = qty - int(brg["stok"])
        flash(f"Jadwal '{brg['nama_barang']}' ({qty} {brg['nama_satuan']}) ditambahkan. "
              f"Peringatan: stok fisik saat ini hanya {brg['stok']} {brg['nama_satuan']} (kurang {kurang}).", "danger")
    else:
        flash(f"Jadwal '{brg['nama_barang']}' ({qty} {brg['nama_satuan']}, target {s.fmt_tgl(tgl)}) ditambahkan.", "success")
    return redirect(_u("proyek_detail", id_=id_))


def proyek_item_ubah(id_, id_item):
    it = query("SELECT * FROM proyek_item WHERE id_item = %s AND id_proyek = %s", (id_item, id_), one=True)
    if not it:
        flash("Item kebutuhan proyek tidak ditemukan.", "danger")
        return redirect(_u("proyek_detail", id_=id_))
    qty = _int(request.form.get("qty_diminta", ""))
    tgl = _tgl(request.form.get("tanggal_target", ""))
    catatan = request.form.get("catatan", "").strip()
    if qty is None or qty < int(it["qty_dikirim"]) or qty <= 0:
        flash(f"Kuantitas diminta minimal {max(1, int(it['qty_dikirim']))} (tidak boleh kurang dari jumlah sudah dikirim).", "danger")
        return redirect(_u("proyek_detail", id_=id_))
    if not tgl:
        flash("Tanggal target kirim tidak valid.", "danger")
        return redirect(_u("proyek_detail", id_=id_))
    with transaksi() as cur:
        cur.execute("""
            UPDATE proyek_item SET qty_diminta=%s, tanggal_target=%s, catatan=%s
            WHERE id_item=%s AND id_proyek=%s
        """, (qty, tgl, catatan or None, id_item, id_))
    flash("Jadwal pengiriman item berhasil diperbarui.", "success")
    return redirect(_u("proyek_detail", id_=id_))


def proyek_item_hapus(id_, id_item):
    it = query("""SELECT i.qty_dikirim, b.nama_barang
                  FROM proyek_item i JOIN barang b ON b.kode_barang = i.kode_barang
                  WHERE i.id_item = %s AND i.id_proyek = %s""", (id_item, id_), one=True)
    if not it:
        flash("Item proyek tidak ditemukan.", "danger")
    elif int(it["qty_dikirim"]) > 0:
        flash(f"Item '{it['nama_barang']}' tidak dapat dihapus karena sebagian/seluruhnya sudah dikirim.", "danger")
    else:
        with transaksi() as cur:
            cur.execute("DELETE FROM proyek_item WHERE id_item = %s AND id_proyek = %s", (id_item, id_))
        flash(f"Item '{it['nama_barang']}' dihapus dari jadwal proyek.", "success")
    return redirect(_u("proyek_detail", id_=id_))


def proyek_kirim(id_):
    data = sp.proyek_satu(id_)
    if not data:
        flash("Data proyek tidak ditemukan.", "danger")
        return redirect(_u("proyek_daftar"))
    p = data["p"]
    if p["status"] != "Aktif":
        flash(f"Pengiriman baru hanya dapat dicatat untuk proyek berstatus Aktif (saat ini: {p['status']}).", "danger")
        return redirect(_u("proyek_detail", id_=id_))
    sisa_items = [i for i in data["items"] if i["sisa"] > 0]
    if not sisa_items:
        flash("Semua barang pada proyek ini sudah selesai dikirim.", "success")
        return redirect(_u("proyek_detail", id_=id_))

    if request.method == "GET":
        return render_template(
            "proyek_kirim.html",
            p=p, items=sisa_items, err=[],
            tanggal_kirim=date.today().isoformat(),
            penerima=p["nama_pic"],
            catatan="",
            nilai={},
        )

    tanggal_raw = request.form.get("tanggal_kirim", "").strip()
    tgl_kirim = _tgl(tanggal_raw)
    penerima = request.form.get("penerima", "").strip()
    catatan = request.form.get("catatan", "").strip()
    err = []
    if not tgl_kirim:
        err.append("Tanggal pengiriman wajib diisi dengan benar.")

    daftar = []
    nilai = {}
    for it in sisa_items:
        kunci = f"qty_{it['id_item']}"
        raw = request.form.get(kunci, "").strip()
        nilai[it["id_item"]] = raw
        if not raw or raw == "0":
            continue
        q = _int(raw)
        if q is None or q < 0:
            err.append(f"Jumlah kirim untuk '{it['nama_barang']}' harus berupa bilangan bulat 0 atau lebih.")
            continue
        if q > 0:
            daftar.append((it["id_item"], q))

    if not err:
        try:
            id_pg, no_sj, semua_selesai = sp.simpan_pengiriman_bertahap(
                id_, tgl_kirim, penerima, catatan, daftar, session["user_id"]
            )
        except sp.TolakProyek as e:
            err.append(str(e))
        else:
            msg = f"Pengiriman {no_sj} berhasil dicatat dan stok barang otomatis berkurang."
            if semua_selesai:
                msg += " Seluruh jadwal barang pada proyek ini sudah terkirim — Anda dapat mengubah status proyek menjadi Selesai."
            flash(msg, "success")
            return redirect(_u("proyek_surat_jalan", id_pengiriman=id_pg))

    return render_template(
        "proyek_kirim.html",
        p=p, items=sisa_items, err=err,
        tanggal_kirim=tanggal_raw or date.today().isoformat(),
        penerima=penerima,
        catatan=catatan,
        nilai=nilai,
    )


def proyek_surat_jalan(id_pengiriman):
    h, items = sp.surat_jalan_detail(id_pengiriman)
    if not h:
        flash("Surat jalan tidak ditemukan.", "danger")
        return redirect(_u("proyek_daftar"))
    return render_template(
        "proyek_surat_jalan.html",
        h=h, items=items, profil=s.profil_toko(),
        total_unit=sum(int(i["qty_kirim"]) for i in items),
    )


def daftarkan_proyek(bp, boleh_kelola=False, boleh_kirim=False):
    bp.add_url_rule("/proyek", "proyek_daftar", proyek_daftar)
    bp.add_url_rule("/proyek/jadwal", "proyek_jadwal", proyek_jadwal)
    bp.add_url_rule("/proyek/<int:id_>", "proyek_detail", proyek_detail)
    bp.add_url_rule("/proyek/pengiriman/<int:id_pengiriman>", "proyek_surat_jalan", proyek_surat_jalan)
    if boleh_kelola:
        bp.add_url_rule("/proyek/tambah", "proyek_tambah", proyek_tambah, methods=["GET", "POST"])
        bp.add_url_rule("/proyek/<int:id_>/ubah", "proyek_ubah", proyek_ubah, methods=["GET", "POST"])
        bp.add_url_rule("/proyek/<int:id_>/status", "proyek_status", proyek_status, methods=["POST"])
        bp.add_url_rule("/proyek/<int:id_>/hapus", "proyek_hapus", proyek_hapus, methods=["POST"])
        bp.add_url_rule("/proyek/<int:id_>/item", "proyek_item_tambah", proyek_item_tambah, methods=["POST"])
        bp.add_url_rule("/proyek/<int:id_>/item/<int:id_item>/ubah", "proyek_item_ubah", proyek_item_ubah, methods=["POST"])
        bp.add_url_rule("/proyek/<int:id_>/item/<int:id_item>/hapus", "proyek_item_hapus", proyek_item_hapus, methods=["POST"])
    if boleh_kirim:
        bp.add_url_rule("/proyek/<int:id_>/kirim", "proyek_kirim", proyek_kirim, methods=["GET", "POST"])
