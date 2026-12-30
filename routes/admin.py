"""Halaman Admin (langkah 5 dan 12): dashboard, data master (barang, kategori, satuan, supplier),
barang masuk, stok barang, stok minimum, dan riwayat transaksi. Semua terhubung ke database toko_fajar."""
import re
from datetime import date
from io import BytesIO

import mysql.connector
import openpyxl
from openpyxl.styles import Font, PatternFill
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, send_file, jsonify

import services as s
import services_buku_penjualan as sb
from db import query, transaksi

bp = Blueprint("admin", __name__, url_prefix="/admin")

KODE_RE = re.compile(r"^[A-Za-z0-9._-]{1,20}$")
HP_RE = re.compile(r"^\+?[0-9][0-9 \-]{5,14}$")


@bp.before_request
def hanya_admin():
    """Semua halaman di /admin/ hanya untuk peran admin."""
    if "role" not in session:
        return redirect(url_for("auth.login"))
    if session["role"] != "admin":
        flash("Anda tidak memiliki hak akses ke halaman tersebut.", "danger")
        return redirect(url_for("auth.home"))


# ------------------------------------------------------------------ util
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


def _hal():
    return request.args.get("page", 1, type=int) or 1


def _tgl(v):
    try:
        return date.fromisoformat(v) if v else None
    except ValueError:
        return None


# ------------------------------------------------------------------ dashboard
@bp.route("/")
def dashboard():
    t = s.tren(30)
    return render_template(
        "dashboard_admin.html",
        stok=s.ringkasan_stok(),
        minimum=s.daftar_stok_minimum(3),
        baru_bulan_ini=s.barang_diterima_bulan_ini(),
        supplier=s.total_supplier(),
        masuk=s.barang_masuk_ringkas(),
        t=t,
        grafik=s.konfigurasi_grafik(t, ["masuk", "transaksi", "terjual"]),
        terakhir=[(x["nama_supplier"], s.fmt_tgl(x["tanggal_masuk"]), s.fmt_rupiah(x["total_biaya"]))
                  for x in s.barang_masuk_terakhir(3)],
        buku_ring=sb.ringkasan_buku(),
        buku_grafik=sb.grafik_harian_buku(limit_hari=30),
    )


# ------------------------------------------------------------------ DATA BARANG (F02)
def _form_barang():
    f = request.form
    return {
        "kode_barang": f.get("kode_barang", "").strip().upper(),
        "nama_barang": f.get("nama_barang", "").strip(),
        "id_kategori": f.get("id_kategori", ""),
        "id_satuan": f.get("id_satuan", ""),
        "harga_beli": f.get("harga_beli", "").strip(),
        "harga_jual": f.get("harga_jual", "").strip(),
        "stok": f.get("stok", "0").strip() or "0",
        "stok_minimum": f.get("stok_minimum", "0").strip() or "0",
    }


def _validasi_barang(d, kode_lama=None):
    """Mengembalikan (daftar_error, nilai_bersih). Aturan bisnis 1, 2, 3 pada SRS."""
    err, v = [], {}
    nama = d["nama_barang"]
    if not nama:
        err.append("Nama barang wajib diisi.")
    elif len(nama) > 100:
        err.append("Nama barang maksimal 100 karakter.")
    elif query("SELECT 1 FROM barang WHERE nama_barang = %s AND kode_barang <> %s",
               (nama, kode_lama or ""), one=True):
        err.append("Error: Nama barang sudah terdaftar")
    v["nama_barang"] = nama

    kat, sat = _int(d["id_kategori"]), _int(d["id_satuan"])
    if kat is None or not query("SELECT 1 FROM kategori WHERE id_kategori = %s", (kat,), one=True):
        err.append("Kategori wajib dipilih.")
    if sat is None or not query("SELECT 1 FROM satuan WHERE id_satuan = %s", (sat,), one=True):
        err.append("Satuan wajib dipilih.")
    v["id_kategori"], v["id_satuan"] = kat, sat

    if kode_lama is None and kat is not None:
        kode = s.generate_kode_barang(kat)
        if not kode:
            err.append("Kategori belum memiliki kode kategori. Lengkapi kode kategori terlebih dahulu.")
        v["kode_barang"] = kode or ""

    hb, hj = _num(d["harga_beli"]), _num(d["harga_jual"])
    if hb is None or hb < 0:
        err.append("Harga beli wajib diisi dengan angka 0 atau lebih.")
    if hj is None or hj < 0:
        err.append("Harga jual wajib diisi dengan angka 0 atau lebih.")
    v["harga_beli"], v["harga_jual"] = hb, hj

    mn = _int(d["stok_minimum"])
    if mn is None or mn < 0:
        err.append("Stok minimum harus bilangan bulat 0 atau lebih.")
    v["stok_minimum"] = mn

    if kode_lama is None:
        stok = _int(d["stok"])
        if stok is None or stok < 0:
            err.append("Stok awal harus bilangan bulat 0 atau lebih (tidak boleh negatif).")
        v["stok"] = stok
    return err, v


def _form_barang_render(mode, d, err, b=None):
    return render_template("barang_form.html", mode=mode, d=d, err=err, b=b,
                           kategori=s.opsi_kategori(), satuan=s.opsi_satuan())


@bp.route("/barang")
def barang_daftar():
    q = request.args.get("q", "").strip()
    kat = request.args.get("kategori", "")
    status = request.args.get("status", "")
    rows, pg = s.barang_daftar(q, kat, status, "kode", _hal())
    return render_template("barang_daftar.html", rows=rows, pg=pg, stok=s.ringkasan_stok(),
                           kategori=s.opsi_kategori(), q=q, kat=kat, status=status)


@bp.route("/api/kode-barang")
def api_kode_barang():
    kat_id = _int(request.args.get("id_kategori", ""))
    if kat_id is None:
        return jsonify({"kode_barang": ""})
    return jsonify({"kode_barang": s.generate_kode_barang(kat_id) or ""})


@bp.route("/barang/tambah", methods=["GET", "POST"])
def barang_tambah():
    if request.method == "GET":
        return _form_barang_render("tambah", {"stok": "0", "stok_minimum": "0"}, [])
    d = _form_barang()
    err, v = _validasi_barang(d)
    if not err:
        try:
            with transaksi() as cur:
                kode_baru = s.generate_kode_barang(v["id_kategori"], cur=cur)
                if not kode_baru:
                    raise ValueError("Kode kategori tidak ditemukan.")
                v["kode_barang"] = kode_baru
                cur.execute(
                    """INSERT INTO barang (kode_barang, id_kategori, id_satuan, nama_barang,
                                           harga_beli, harga_jual, stok, stok_sesudah, stok_minimum)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (v["kode_barang"], v["id_kategori"], v["id_satuan"], v["nama_barang"],
                     v["harga_beli"], v["harga_jual"], v["stok"], v["stok"], v["stok_minimum"]))
                if v["stok"] > 0:
                    cur.execute(
                        """INSERT INTO riwayat_stok (kode_barang, tanggal, jenis_perubahan, jumlah,
                                                     stok_sebelum, stok_sesudah, referensi)
                           VALUES (%s, NOW(), 'masuk', %s, 0, %s, 'STOK-AWAL')""",
                        (v["kode_barang"], v["stok"], v["stok"]))
        except (mysql.connector.errors.IntegrityError, ValueError):
            err.append("Error: Kode/Data sudah terdaftar")
        else:
            flash(f"Data barang berhasil disimpan dengan kode {v['kode_barang']}.", "success")
            return redirect(url_for("admin.barang_daftar"))
    return _form_barang_render("tambah", d, err)


@bp.route("/barang/<kode>/ubah", methods=["GET", "POST"])
def barang_ubah(kode):
    b = s.barang_satu(kode)
    if not b:
        flash("Data barang tidak ditemukan.", "danger")
        return redirect(url_for("admin.barang_daftar"))
    if request.method == "GET":
        d = {"kode_barang": b["kode_barang"], "nama_barang": b["nama_barang"],
             "id_kategori": b["id_kategori"], "id_satuan": b["id_satuan"],
             "harga_beli": f"{b['harga_beli']:.0f}" if b["harga_beli"] == int(b["harga_beli"]) else b["harga_beli"],
             "harga_jual": f"{b['harga_jual']:.0f}" if b["harga_jual"] == int(b["harga_jual"]) else b["harga_jual"],
             "stok_minimum": b["stok_minimum"]}
        return _form_barang_render("ubah", d, [], b)
    d = _form_barang()
    d["kode_barang"] = b["kode_barang"]          # kode tidak dapat diubah
    err, v = _validasi_barang(d, kode_lama=b["kode_barang"])
    if not err:
        with transaksi() as cur:
            cur.execute(
                """UPDATE barang SET nama_barang=%s, id_kategori=%s, id_satuan=%s,
                          harga_beli=%s, harga_jual=%s, stok_minimum=%s
                   WHERE kode_barang=%s""",
                (v["nama_barang"], v["id_kategori"], v["id_satuan"], v["harga_beli"],
                 v["harga_jual"], v["stok_minimum"], b["kode_barang"]))
        flash("Data barang berhasil diperbarui.", "success")
        return redirect(url_for("admin.barang_daftar"))
    return _form_barang_render("ubah", d, err, b)


@bp.route("/barang/<kode>/hapus", methods=["POST"])
def barang_hapus(kode):
    b = s.barang_satu(kode)
    if not b:
        flash("Data barang tidak ditemukan.", "danger")
        return redirect(url_for("admin.barang_daftar"))
    dipakai = query("""SELECT (SELECT COUNT(*) FROM detail_penjualan WHERE kode_barang = %s) +
                              (SELECT COUNT(*) FROM detail_barang_masuk WHERE kode_barang = %s) +
                              (SELECT COUNT(*) FROM prediksi_stok WHERE kode_barang = %s) AS n""",
                    (kode, kode, kode), one=True)["n"]
    if dipakai:
        flash(f"Barang '{b['nama_barang']}' tidak dapat dihapus karena sudah dipakai pada transaksi, "
              "prediksi, atau barang masuk.", "danger")
    else:
        with transaksi() as cur:
            cur.execute("DELETE FROM riwayat_stok WHERE kode_barang = %s", (kode,))
            cur.execute("DELETE FROM barang WHERE kode_barang = %s", (kode,))
        flash(f"Barang '{b['nama_barang']}' berhasil dihapus.", "success")
    return redirect(url_for("admin.barang_daftar"))


# ------------------------------------------------------------------ IMPOR HARGA & STOK MINIMUM (Excel)
KOLOM_IMPOR = ["kode barang", "nama barang", "harga beli", "harga jual", "stok minimum"]


def _angka_excel(v):
    """Angka dari sel Excel. Sel kosong -> None. Teks seperti 'Rp 12.500' diterima. Selain itu ValueError."""
    if v is None:
        return None
    if isinstance(v, bool):
        raise ValueError
    if isinstance(v, (int, float)):
        return float(v)
    t = str(v).replace("Rp", "").replace("rp", "").replace("\xa0", " ").strip().replace(" ", "")
    if not t:
        return None
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", t):
        t = t.replace(".", "").replace(",", ".")
    else:
        t = t.replace(",", ".")
    x = float(t)
    if x != x or abs(x) == float("inf"):
        raise ValueError
    return x


@bp.route("/barang/template-harga.xlsx")
def barang_template():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Harga dan Stok Minimum"
    ws.append(["Kode Barang", "Nama Barang", "Harga Beli", "Harga Jual", "Stok Minimum"])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="14213D")
    for b in query("SELECT kode_barang, nama_barang, harga_beli, harga_jual, stok_minimum FROM barang ORDER BY kode_barang"):
        ws.append([b["kode_barang"], b["nama_barang"], b["harga_beli"] or None, b["harga_jual"] or None, b["stok_minimum"]])
    for kolom, lebar in zip("ABCDE", (14, 60, 14, 14, 15)):
        ws.column_dimensions[kolom].width = lebar
    ws.freeze_panes = "A2"
    ket = wb.create_sheet("Petunjuk")
    for baris in ["Isi kolom Harga Beli, Harga Jual, dan Stok Minimum pada sheet pertama.",
                  "Jangan mengubah Kode Barang. Nama Barang hanya untuk informasi (tidak ikut diimpor).",
                  "Sel yang dikosongkan tidak mengubah data yang ada.",
                  "Harga dalam Rupiah tanpa titik atau simbol (contoh: 15000). Stok minimum bilangan bulat.",
                  "Simpan sebagai .xlsx lalu unggah di halaman Impor Harga & Stok Minimum."]:
        ket.append([baris])
    ket.column_dimensions["A"].width = 100
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name="template_harga_stok_minimum.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@bp.route("/barang/impor", methods=["GET", "POST"])
def barang_impor():
    if request.method == "GET":
        return render_template("barang_impor.html", err=[], total_err=0)
    berkas = request.files.get("berkas")
    if not berkas or not berkas.filename:
        return render_template("barang_impor.html", err=["Pilih file Excel (.xlsx) terlebih dahulu."], total_err=1)
    if not berkas.filename.lower().endswith(".xlsx"):
        return render_template("barang_impor.html", err=["Format file harus .xlsx (Excel). Unduh template di atas."], total_err=1)
    try:
        ws = openpyxl.load_workbook(BytesIO(berkas.read()), data_only=True).worksheets[0]
        baris = list(ws.iter_rows(values_only=True))
    except Exception:
        return render_template("barang_impor.html", err=["File tidak dapat dibaca. Gunakan file .xlsx dari template."], total_err=1)
    if not baris:
        return render_template("barang_impor.html", err=["File kosong."], total_err=1)
    kepala = [str(c or "").strip().lower() for c in baris[0]]
    if any(k not in kepala for k in KOLOM_IMPOR):
        return render_template("barang_impor.html", total_err=1, err=[
            "Judul kolom tidak sesuai. Harus ada: Kode Barang, Nama Barang, Harga Beli, Harga Jual, Stok Minimum. "
            "Gunakan template yang diunduh dari halaman ini."])
    idx = {k: kepala.index(k) for k in KOLOM_IMPOR}
    ada = {r["kode_barang"].upper(): r["kode_barang"] for r in query("SELECT kode_barang FROM barang")}
    err, update, dilihat = [], [], set()
    for no, r in enumerate(baris[1:], start=2):
        sel = lambda k: r[idx[k]] if idx[k] < len(r) else None
        if all(v is None or str(v).strip() == "" for v in r):
            continue
        kode = str(sel("kode barang") or "").strip().upper()
        if not kode:
            err.append(f"Baris {no}: Kode Barang kosong.")
            continue
        if kode not in ada:
            err.append(f"Baris {no}: kode '{kode}' tidak ada di database.")
            continue
        if kode in dilihat:
            err.append(f"Baris {no}: kode '{kode}' muncul lebih dari satu kali.")
            continue
        dilihat.add(kode)
        nilai, salah = {}, False
        for kolom, kunci in (("harga beli", "harga_beli"), ("harga jual", "harga_jual"), ("stok minimum", "stok_minimum")):
            try:
                x = _angka_excel(sel(kolom))
            except ValueError:
                err.append(f"Baris {no} ({kode}): {kolom} '{sel(kolom)}' bukan angka.")
                salah = True
                continue
            if x is None:
                continue
            if x < 0:
                err.append(f"Baris {no} ({kode}): {kolom} tidak boleh negatif.")
                salah = True
            elif kunci == "stok_minimum" and x != int(x):
                err.append(f"Baris {no} ({kode}): stok minimum harus bilangan bulat.")
                salah = True
            else:
                nilai[kunci] = int(x) if kunci == "stok_minimum" else x
        if not salah and nilai:
            update.append((ada[kode], nilai))
    if err:
        return render_template("barang_impor.html", err=err[:25], total_err=len(err))
    if not update:
        return render_template("barang_impor.html", err=["Tidak ada angka yang diisi pada file. Tidak ada yang diubah."], total_err=1)
    with transaksi() as cur:
        for kode, nilai in update:
            cur.execute("UPDATE barang SET " + ", ".join(f"{k} = %s" for k in nilai) + " WHERE kode_barang = %s",
                        list(nilai.values()) + [kode])
    hb = sum("harga_beli" in n for _, n in update)
    hj = sum("harga_jual" in n for _, n in update)
    sm = sum("stok_minimum" in n for _, n in update)
    flash(f"Impor berhasil: {len(update)} barang diperbarui (harga beli {hb}, harga jual {hj}, stok minimum {sm}).", "success")
    return redirect(url_for("admin.barang_daftar"))


# ------------------------------------------------------------------ KATEGORI & SATUAN (F02)
MASTER = {
    "kategori": dict(tabel="kategori", id="id_kategori", nama="nama_kategori", maks=100,
                     kode="kode_kategori", kode_maks=10,
                     judul="Kategori Barang", tunggal="Kategori",
                     l_total="Total Kategori", l_aktif="Kategori Aktif", l_kosong="Kategori Tanpa Barang"),
    "satuan": dict(tabel="satuan", id="id_satuan", nama="nama_satuan", maks=50,
                   judul="Satuan Barang", tunggal="Satuan",
                   l_total="Total Satuan", l_aktif="Satuan Aktif", l_kosong="Satuan Belum Digunakan"),
}

KODE_KAT_RE = re.compile(r"^[A-Za-z0-9_-]{1,10}$")


def _master_daftar(jenis):
    c = MASTER[jenis]
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "")
    having = {"aktif": "HAVING COUNT(b.kode_barang) > 0", "kosong": "HAVING COUNT(b.kode_barang) = 0"}.get(status, "")
    kol_kode = f", t.{c['kode']} AS kode" if c.get("kode") else ""
    grp_kode = f", t.{c['kode']}" if c.get("kode") else ""
    where_q = f"(t.{c['nama']} LIKE %s OR t.{c['kode']} LIKE %s)" if c.get("kode") else f"t.{c['nama']} LIKE %s"
    params_q = (s.like(q), s.like(q)) if c.get("kode") else (s.like(q),)
    rows = query(f"""
        SELECT t.{c['id']} AS id, t.{c['nama']} AS nama{kol_kode}, COUNT(b.kode_barang) AS jumlah
        FROM {c['tabel']} t LEFT JOIN barang b ON b.{c['id']} = t.{c['id']}
        WHERE {where_q}
        GROUP BY t.{c['id']}, t.{c['nama']}{grp_kode} {having}
        ORDER BY t.{c['nama']}""", params_q)
    ring = query(f"""
        SELECT COUNT(*) AS total, COALESCE(SUM(n > 0), 0) AS aktif, COALESCE(SUM(n = 0), 0) AS kosong
        FROM (SELECT t.{c['id']}, COUNT(b.kode_barang) AS n
              FROM {c['tabel']} t LEFT JOIN barang b ON b.{c['id']} = t.{c['id']}
              GROUP BY t.{c['id']}) x""", one=True)
    pg = s.paginasi(len(rows), _hal())
    return render_template("master_daftar.html", jenis=jenis, c=c, rows=rows[pg["offset"]:pg["offset"] + pg["per"]],
                           pg=pg, ring={k: int(v or 0) for k, v in ring.items()}, q=q, status=status)


def _master_form(jenis, id_=None):
    c = MASTER[jenis]
    baris = None
    kol_kode = f", {c['kode']} AS kode" if c.get("kode") else ""
    if id_ is not None:
        baris = query(f"SELECT {c['id']} AS id, {c['nama']} AS nama{kol_kode} FROM {c['tabel']} WHERE {c['id']} = %s",
                      (id_,), one=True)
        if not baris:
            flash(f"Data {c['tunggal'].lower()} tidak ditemukan.", "danger")
            return redirect(url_for(f"admin.{jenis}_daftar"))
    if request.method == "GET":
        return render_template("master_form.html", jenis=jenis, c=c,
                               nama=baris["nama"] if baris else "",
                               kode=(baris.get("kode") or "") if baris else "",
                               err=[], ubah=baris is not None)
    nama = request.form.get("nama", "").strip()
    kode = request.form.get("kode", "").strip().upper() if c.get("kode") else ""
    err = []
    if not nama:
        err.append(f"Nama {c['tunggal'].lower()} wajib diisi.")
    elif len(nama) > c["maks"]:
        err.append(f"Nama {c['tunggal'].lower()} maksimal {c['maks']} karakter.")
    elif query(f"SELECT 1 FROM {c['tabel']} WHERE {c['nama']} = %s AND {c['id']} <> %s",
               (nama, id_ or 0), one=True):
        err.append("Error: Kode/Data sudah terdaftar")
    if c.get("kode"):
        if not kode:
            err.append(f"Kode {c['tunggal'].lower()} wajib diisi.")
        elif not KODE_KAT_RE.match(kode):
            err.append(f"Kode {c['tunggal'].lower()} hanya boleh huruf, angka, minus, atau garis bawah (maksimal {c['kode_maks']} karakter).")
        elif query(f"SELECT 1 FROM {c['tabel']} WHERE {c['kode']} = %s AND {c['id']} <> %s",
                   (kode, id_ or 0), one=True):
            err.append(f"Kode {c['tunggal'].lower()} '{kode}' sudah digunakan.")
    if err:
        return render_template("master_form.html", jenis=jenis, c=c, nama=nama, kode=kode, err=err, ubah=baris is not None)
    with transaksi() as cur:
        if baris:
            if c.get("kode"):
                cur.execute(f"UPDATE {c['tabel']} SET {c['nama']} = %s, {c['kode']} = %s WHERE {c['id']} = %s",
                            (nama, kode, id_))
            else:
                cur.execute(f"UPDATE {c['tabel']} SET {c['nama']} = %s WHERE {c['id']} = %s", (nama, id_))
        else:
            if c.get("kode"):
                cur.execute(f"INSERT INTO {c['tabel']} ({c['nama']}, {c['kode']}) VALUES (%s, %s)", (nama, kode))
            else:
                cur.execute(f"INSERT INTO {c['tabel']} ({c['nama']}) VALUES (%s)", (nama,))
    flash(f"Data {c['tunggal'].lower()} berhasil " + ("diperbarui." if baris else "disimpan."), "success")
    return redirect(url_for(f"admin.{jenis}_daftar"))


def _master_hapus(jenis, id_):
    c = MASTER[jenis]
    baris = query(f"SELECT {c['nama']} AS nama FROM {c['tabel']} WHERE {c['id']} = %s", (id_,), one=True)
    if not baris:
        flash(f"Data {c['tunggal'].lower()} tidak ditemukan.", "danger")
    elif query(f"SELECT COUNT(*) AS n FROM barang WHERE {c['id']} = %s", (id_,), one=True)["n"]:
        flash(f"{c['tunggal']} '{baris['nama']}' tidak dapat dihapus karena masih dipakai oleh data barang.", "danger")
    else:
        with transaksi() as cur:
            cur.execute(f"DELETE FROM {c['tabel']} WHERE {c['id']} = %s", (id_,))
        flash(f"{c['tunggal']} '{baris['nama']}' berhasil dihapus.", "success")
    return redirect(url_for(f"admin.{jenis}_daftar"))


@bp.route("/kategori")
def kategori_daftar():
    return _master_daftar("kategori")


@bp.route("/kategori/tambah", methods=["GET", "POST"])
def kategori_tambah():
    return _master_form("kategori")


@bp.route("/kategori/<int:id_>/ubah", methods=["GET", "POST"])
def kategori_ubah(id_):
    return _master_form("kategori", id_)


@bp.route("/kategori/<int:id_>/hapus", methods=["POST"])
def kategori_hapus(id_):
    return _master_hapus("kategori", id_)


@bp.route("/satuan")
def satuan_daftar():
    return _master_daftar("satuan")


@bp.route("/satuan/tambah", methods=["GET", "POST"])
def satuan_tambah():
    return _master_form("satuan")


@bp.route("/satuan/<int:id_>/ubah", methods=["GET", "POST"])
def satuan_ubah(id_):
    return _master_form("satuan", id_)


@bp.route("/satuan/<int:id_>/hapus", methods=["POST"])
def satuan_hapus(id_):
    return _master_hapus("satuan", id_)


# ------------------------------------------------------------------ SUPPLIER (F02)
@bp.route("/supplier")
def supplier_daftar():
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "")
    kondisi = {"aktif": "AND sp.aktif = 1", "nonaktif": "AND sp.aktif = 0"}.get(status, "")
    rows = query(f"""
        SELECT sp.id_supplier AS id, sp.nama_supplier, sp.alamat, sp.no_hp, sp.aktif, sp.status_diubah,
               COUNT(m.id_barang_masuk) AS transaksi, MAX(m.tanggal_masuk) AS terakhir
        FROM supplier sp LEFT JOIN barang_masuk m ON m.id_supplier = sp.id_supplier
        WHERE (sp.nama_supplier LIKE %s OR sp.alamat LIKE %s OR sp.no_hp LIKE %s) {kondisi}
        GROUP BY sp.id_supplier, sp.nama_supplier, sp.alamat, sp.no_hp, sp.aktif, sp.status_diubah
        ORDER BY sp.aktif DESC, sp.nama_supplier""", (s.like(q),) * 3)
    ring = query("""SELECT COUNT(*) AS total, COALESCE(SUM(aktif = 1), 0) AS aktif,
                           COALESCE(SUM(aktif = 0), 0) AS nonaktif FROM supplier""", one=True)
    pg = s.paginasi(len(rows), _hal())
    halaman = rows[pg["offset"]:pg["offset"] + pg["per"]]
    # barang apa saja yang pernah dipasok tiap supplier (yang terbaru dulu)
    barang = {}
    if halaman:
        tanda = ",".join(["%s"] * len(halaman))
        for b in query(f"""
                SELECT m.id_supplier AS sid, b.nama_barang, MAX(m.tanggal_masuk) AS t
                FROM detail_barang_masuk d
                JOIN barang_masuk m ON m.id_barang_masuk = d.id_barang_masuk
                JOIN barang b ON b.kode_barang = d.kode_barang
                WHERE m.id_supplier IN ({tanda})
                GROUP BY m.id_supplier, b.kode_barang, b.nama_barang
                ORDER BY t DESC, b.nama_barang""", [r["id"] for r in halaman]):
            barang.setdefault(b["sid"], []).append(b["nama_barang"])
    for r in halaman:
        r["barang"] = barang.get(r["id"], [])
    return render_template("supplier_daftar.html", rows=halaman, pg=pg,
                           ring={k: int(v or 0) for k, v in ring.items()}, q=q, status=status)


@bp.route("/supplier/<int:id_>/status", methods=["POST"])
def supplier_status(id_):
    """Aktifkan / nonaktifkan supplier (untuk supplier yang sempat vakum). Riwayatnya tetap tersimpan."""
    sp = query("SELECT nama_supplier, aktif FROM supplier WHERE id_supplier = %s", (id_,), one=True)
    baru = 1 if request.form.get("aktif") == "1" else 0
    if not sp:
        flash("Data supplier tidak ditemukan.", "danger")
    elif int(sp["aktif"]) == baru:
        flash(f"Supplier '{sp['nama_supplier']}' sudah berstatus {'aktif' if baru else 'nonaktif'}.", "success")
    else:
        with transaksi() as cur:
            cur.execute("UPDATE supplier SET aktif = %s, status_diubah = NOW() WHERE id_supplier = %s", (baru, id_))
        if baru:
            flash(f"Supplier '{sp['nama_supplier']}' diaktifkan kembali dan bisa dipilih di form Barang Masuk.", "success")
        else:
            flash(f"Supplier '{sp['nama_supplier']}' dinonaktifkan. Riwayat transaksinya tetap tersimpan.", "success")
    kembali = request.form.get("kembali", "")
    if not kembali.startswith("/admin/supplier"):
        kembali = url_for("admin.supplier_daftar")
    return redirect(kembali)


def _supplier_form(id_=None):
    baris = None
    if id_ is not None:
        baris = query("SELECT * FROM supplier WHERE id_supplier = %s", (id_,), one=True)
        if not baris:
            flash("Data supplier tidak ditemukan.", "danger")
            return redirect(url_for("admin.supplier_daftar"))
    if request.method == "GET":
        d = baris or {"nama_supplier": "", "alamat": "", "no_hp": ""}
        return render_template("supplier_form.html", d=d, err=[], ubah=baris is not None)
    d = {"nama_supplier": request.form.get("nama_supplier", "").strip(),
         "alamat": request.form.get("alamat", "").strip(),
         "no_hp": request.form.get("no_hp", "").strip()}
    err = []
    if not d["nama_supplier"]:
        err.append("Nama supplier wajib diisi.")
    elif len(d["nama_supplier"]) > 100:
        err.append("Nama supplier maksimal 100 karakter.")
    elif query("SELECT 1 FROM supplier WHERE nama_supplier = %s AND id_supplier <> %s",
               (d["nama_supplier"], id_ or 0), one=True):
        err.append("Error: Kode/Data sudah terdaftar")
    if not d["no_hp"]:
        err.append("Kontak (nomor telepon) supplier wajib diisi.")
    elif not HP_RE.match(d["no_hp"]):
        err.append("Nomor telepon tidak valid (6 sampai 15 karakter, hanya angka, spasi, minus, atau awalan +).")
    if len(d["alamat"]) > 255:
        err.append("Alamat maksimal 255 karakter.")
    if err:
        return render_template("supplier_form.html", d=d, err=err, ubah=baris is not None)
    with transaksi() as cur:
        if baris:
            cur.execute("UPDATE supplier SET nama_supplier=%s, alamat=%s, no_hp=%s WHERE id_supplier=%s",
                        (d["nama_supplier"], d["alamat"] or None, d["no_hp"], id_))
        else:
            cur.execute("INSERT INTO supplier (nama_supplier, alamat, no_hp) VALUES (%s,%s,%s)",
                        (d["nama_supplier"], d["alamat"] or None, d["no_hp"]))
    flash("Data supplier berhasil " + ("diperbarui." if baris else "disimpan."), "success")
    return redirect(url_for("admin.supplier_daftar"))


@bp.route("/supplier/tambah", methods=["GET", "POST"])
def supplier_tambah():
    return _supplier_form()


@bp.route("/supplier/<int:id_>/ubah", methods=["GET", "POST"])
def supplier_ubah(id_):
    return _supplier_form(id_)


@bp.route("/supplier/<int:id_>/hapus", methods=["POST"])
def supplier_hapus(id_):
    sp = query("SELECT nama_supplier FROM supplier WHERE id_supplier = %s", (id_,), one=True)
    if not sp:
        flash("Data supplier tidak ditemukan.", "danger")
    elif query("SELECT COUNT(*) AS n FROM barang_masuk WHERE id_supplier = %s", (id_,), one=True)["n"]:
        flash(f"Supplier '{sp['nama_supplier']}' tidak dapat dihapus karena sudah memiliki riwayat barang masuk.", "danger")
    else:
        with transaksi() as cur:
            cur.execute("DELETE FROM supplier WHERE id_supplier = %s", (id_,))
        flash(f"Supplier '{sp['nama_supplier']}' berhasil dihapus.", "success")
    return redirect(url_for("admin.supplier_daftar"))


@bp.route("/supplier/<int:id_>")
def supplier_detail(id_):
    data = s.supplier_detail(id_, _hal())
    if not data:
        flash("Data supplier tidak ditemukan.", "danger")
        return redirect(url_for("admin.supplier_daftar"))
    return render_template("supplier_detail.html", **data)


# ------------------------------------------------------------------ BARANG MASUK (F06)
def _cari_barang(teks):
    teks = (teks or "").strip()
    if not teks:
        return None
    kode = teks.split("|")[0].strip()
    return (query("SELECT kode_barang, nama_barang FROM barang WHERE kode_barang = %s", (kode,), one=True)
            or query("SELECT kode_barang, nama_barang FROM barang WHERE nama_barang = %s", (teks,), one=True))


@bp.route("/barang-masuk")
def masuk_daftar():
    q = request.args.get("q", "").strip()
    sup = request.args.get("supplier", "")
    dari, sampai = request.args.get("dari", ""), request.args.get("sampai", "")
    rows, pg = s.barang_masuk_daftar(q, sup, dari if _tgl(dari) else "", sampai if _tgl(sampai) else "", _hal())
    return render_template("masuk_daftar.html", rows=rows, pg=pg, ring=s.barang_masuk_ringkas_lengkap(),
                           supplier=s.opsi_supplier(), q=q, sup=sup, dari=dari, sampai=sampai)


def _masuk_form(tanggal, id_supplier, baris, err):
    return render_template("masuk_form.html", tanggal=tanggal, id_supplier=id_supplier, baris=baris, err=err,
                           hari_ini=date.today().isoformat(),
                           supplier=s.opsi_supplier(semua=False), barang=s.opsi_barang())


@bp.route("/barang-masuk/tambah", methods=["GET", "POST"])
def masuk_tambah():
    if request.method == "GET":
        awal = request.args.get("barang")
        baris = [{"barang": awal, "jumlah": request.args.get("jumlah", ""), "harga": ""}] if awal else []
        return _masuk_form(date.today().isoformat(), "", baris, [])
    tanggal = request.form.get("tanggal", "")
    id_sup = request.form.get("id_supplier", "")
    mentah = [r for r in zip(request.form.getlist("barang"), request.form.getlist("jumlah"),
                             request.form.getlist("harga")) if any(x.strip() for x in r)]
    baris = [{"barang": b, "jumlah": j, "harga": h} for b, j, h in mentah]
    err, items, dilihat = [], [], set()

    tgl = _tgl(tanggal)
    if not tgl:
        err.append("Tanggal barang masuk wajib diisi dengan benar.")
    elif tgl > date.today():
        err.append("Tanggal barang masuk tidak boleh lebih dari hari ini.")
    sup_id = _int(id_sup)
    sup_row = query("SELECT aktif FROM supplier WHERE id_supplier = %s", (sup_id,), one=True) if sup_id is not None else None
    if not sup_row:
        err.append("Supplier wajib dipilih.")
    elif not sup_row["aktif"]:
        err.append("Supplier tersebut nonaktif. Aktifkan dulu di menu Supplier sebelum mencatat barang masuk.")
    if not mentah:
        err.append("Tambahkan minimal satu barang yang diterima.")
    for no, (b, j, h) in enumerate(mentah, start=1):
        brg = _cari_barang(b)
        jml, hrg = _int(j), _num(h)
        if not brg:
            err.append(f"Baris {no}: barang tidak ditemukan. Pilih dari daftar yang muncul saat mengetik.")
            continue
        if brg["kode_barang"] in dilihat:
            err.append(f"Baris {no}: barang '{brg['nama_barang']}' diinput lebih dari satu kali.")
            continue
        dilihat.add(brg["kode_barang"])
        if jml is None or jml <= 0 or hrg is None or hrg <= 0:
            err.append(f"Baris {no}: format tidak valid. Jumlah dan harga beli harus lebih dari nol.")
            continue
        items.append((brg["kode_barang"], jml, hrg))

    if not err:
        items.sort(key=lambda x: x[0])          # urutan tetap agar tidak saling mengunci (deadlock)
        total = sum(j * h for _, j, h in items)
        with transaksi() as cur:
            cur.execute("""INSERT INTO barang_masuk (id_supplier, id_pengguna, tanggal_masuk, total_biaya)
                           VALUES (%s,%s,%s,%s)""", (sup_id, session["user_id"], tgl, total))
            id_bm = cur.lastrowid
            ref = f"BM-{id_bm:04d}"
            for kode, jml, hrg in items:
                cur.execute("SELECT stok FROM barang WHERE kode_barang = %s FOR UPDATE", (kode,))
                sebelum = cur.fetchone()["stok"]
                sesudah = sebelum + jml
                cur.execute("""INSERT INTO detail_barang_masuk (id_barang_masuk, kode_barang, jumlah, harga_beli, subtotal)
                               VALUES (%s,%s,%s,%s,%s)""", (id_bm, kode, jml, hrg, jml * hrg))
                cur.execute("UPDATE barang SET stok = %s, stok_sesudah = %s WHERE kode_barang = %s",
                            (sesudah, sesudah, kode))
                cur.execute("""INSERT INTO riwayat_stok (kode_barang, tanggal, jenis_perubahan, jumlah,
                                                         stok_sebelum, stok_sesudah, referensi)
                               VALUES (%s, NOW(), 'masuk', %s, %s, %s, %s)""", (kode, jml, sebelum, sesudah, ref))
        flash(f"Data barang masuk berhasil disimpan dan stok berhasil diperbarui ({ref}).", "success")
        return redirect(url_for("admin.masuk_detail", id_=id_bm))
    return _masuk_form(tanggal, id_sup, baris, err)


@bp.route("/barang-masuk/<int:id_>")
def masuk_detail(id_):
    h = query("""SELECT m.id_barang_masuk, m.tanggal_masuk, m.total_biaya, sp.id_supplier, sp.nama_supplier, sp.alamat,
                        sp.no_hp, u.nama AS pencatat
                 FROM barang_masuk m JOIN supplier sp ON sp.id_supplier = m.id_supplier
                 LEFT JOIN users u ON u.id = m.id_pengguna WHERE m.id_barang_masuk = %s""", (id_,), one=True)
    if not h:
        flash("Data barang masuk tidak ditemukan.", "danger")
        return redirect(url_for(f"{request.blueprint}.masuk_daftar"))
    items = query("""SELECT d.kode_barang, b.nama_barang, st.nama_satuan, d.jumlah, d.harga_beli, d.subtotal,
                            r.stok_sebelum, r.stok_sesudah
                     FROM detail_barang_masuk d JOIN barang b ON b.kode_barang = d.kode_barang
                     LEFT JOIN riwayat_stok r ON r.kode_barang = d.kode_barang
                          AND r.referensi = CONCAT('BM-', LPAD(d.id_barang_masuk, GREATEST(4, CHAR_LENGTH(d.id_barang_masuk)), '0'))
                     JOIN satuan st ON st.id_satuan = b.id_satuan
                     WHERE d.id_barang_masuk = %s ORDER BY b.nama_barang""", (id_,))
    return render_template("masuk_detail.html", h=h, items=items,
                           total_unit=sum(int(i["jumlah"]) for i in items))


# ------------------------------------------------------------------ STOK, STOK MINIMUM, RIWAYAT (F07, F08)
@bp.route("/stok")
def stok_daftar():
    q = request.args.get("q", "").strip()
    kat = request.args.get("kategori", "")
    status = request.args.get("status", "")
    urut = request.args.get("urut", "kode")
    rows, pg = s.barang_daftar(q, kat, status, urut, _hal())
    return render_template("stok_daftar.html", rows=rows, pg=pg, stok=s.ringkasan_stok(),
                           kategori=s.opsi_kategori(), q=q, kat=kat, status=status, urut=urut)


@bp.route("/stok-minimum")
def stok_minimum():
    q = request.args.get("q", "").strip()
    kat = request.args.get("kategori", "")
    status = request.args.get("status", "")
    urut = request.args.get("urut", "selisih")
    rows, pg = s.barang_daftar(q, kat, status, urut, _hal())
    return render_template("stok_minimum.html", rows=rows, pg=pg, stok=s.ringkasan_stok(),
                           kategori=s.opsi_kategori(), q=q, kat=kat, status=status, urut=urut)


@bp.route("/riwayat")
def riwayat():
    q = request.args.get("q", "").strip()
    jenis = request.args.get("jenis", "")
    dari, sampai = request.args.get("dari", ""), request.args.get("sampai", "")
    rows, pg = s.riwayat_daftar(q, jenis, dari if _tgl(dari) else "", sampai if _tgl(sampai) else "", _hal())
    return render_template("riwayat.html", rows=rows, pg=pg, ring=s.riwayat_ringkas(),
                           q=q, jenis=jenis, dari=dari, sampai=sampai)


@bp.route("/riwayat/<int:id_>")
def riwayat_detail(id_):
    r = s.riwayat_satu(id_)
    if not r:
        flash("Data riwayat tidak ditemukan.", "danger")
        return redirect(url_for(f"{request.blueprint}.riwayat"))
    ref = r["referensi"] or ""
    sumber, tautan = "Tidak tercatat", None
    if ref == "STOK-AWAL":
        sumber = "Stok awal barang"
    elif ref.startswith("TRX"):
        sumber = "Penjualan"
        if session["role"] in ("admin", "kasir"):
            tautan = url_for(f"{request.blueprint}.penjualan_detail", no=ref)
    elif ref.startswith("BM-"):
        sumber = "Barang masuk"
        if session["role"] == "admin" and ref[3:].isdigit():
            tautan = url_for("admin.masuk_detail", id_=int(ref[3:]))
    return render_template("riwayat_detail.html", r=r, sumber=sumber, tautan=tautan)


# ------------------------------------------------------------------ KARTU STOK
@bp.route("/kartu-stok")
def kartu_stok():
    """Kartu stok per barang: barang masuk, barang keluar, dan saldo setelah tiap mutasi."""
    teks = request.args.get("barang", "").strip()
    dari, sampai = request.args.get("dari", ""), request.args.get("sampai", "")
    dari, sampai = (dari if _tgl(dari) else ""), (sampai if _tgl(sampai) else "")
    ctx = dict(barang_opsi=s.opsi_barang(), teks=teks, dari=dari, sampai=sampai,
               b=None, rows=[], pg=None, ring=None, galat=None)
    if teks:
        b = s.barang_satu(teks.split("|")[0].strip())
        if not b:
            ctx["galat"] = "Barang tidak ditemukan. Pilih dari daftar yang muncul saat mengetik."
        else:
            rows, pg, ring = s.kartu_stok(b["kode_barang"], dari, sampai, _hal())
            ctx.update(b=b, rows=rows, pg=pg, ring=ring)
    return render_template("kartu_stok.html", **ctx)


# ------------------------------------------------------------------ PROFIL TOKO (kop struk belanja)
@bp.route("/profil-toko", methods=["GET", "POST"])
def profil_toko():
    d = s.profil_toko()
    err = []
    if request.method == "POST":
        d = {k: request.form.get(k, "").strip() for k in ("nama_toko", "alamat", "no_telepon", "catatan_kaki")}
        if not d["nama_toko"]:
            err.append("Nama toko wajib diisi.")
        if len(d["nama_toko"]) > 100:
            err.append("Nama toko maksimal 100 karakter.")
        if len(d["alamat"]) > 255:
            err.append("Alamat maksimal 255 karakter.")
        if d["no_telepon"] and not HP_RE.match(d["no_telepon"]):
            err.append("No. telepon tidak valid (angka, boleh diawali +, 6-15 karakter).")
        if len(d["catatan_kaki"]) > 150:
            err.append("Catatan kaki maksimal 150 karakter.")
        if not err:
            with transaksi() as cur:
                cur.execute("""INSERT INTO profil_toko (id, nama_toko, alamat, no_telepon, catatan_kaki)
                               VALUES (1, %s, %s, %s, %s)
                               ON DUPLICATE KEY UPDATE nama_toko = VALUES(nama_toko), alamat = VALUES(alamat),
                                   no_telepon = VALUES(no_telepon), catatan_kaki = VALUES(catatan_kaki)""",
                            (d["nama_toko"], d["alamat"] or None, d["no_telepon"] or None, d["catatan_kaki"] or None))
            flash("Profil toko berhasil disimpan. Perubahan langsung dipakai pada kop struk.", "success")
            return redirect(url_for("admin.profil_toko"))
    return render_template("profil_toko.html", d=d, err=err)


# Admin juga memantau penjualan (hanya-lihat: daftar & struk) dan memakai Prediksi Stok
from routes.penjualan import daftarkan_penjualan      # noqa: E402
from routes.prediksi_web import daftarkan_prediksi    # noqa: E402
daftarkan_penjualan(bp, boleh_menulis=False)
daftarkan_prediksi(bp)

