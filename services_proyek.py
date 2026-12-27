"""Logika & query modul Proyek & Pengiriman (SIPRO-BESI).
Additive: tidak mengubah services.py atau alur transaksi kasir lama."""
from datetime import date, timedelta

import mysql.connector

from db import query, transaksi
import services as s

STATUS_PROYEK = ("Aktif", "Selesai", "Ditunda", "Dibatalkan")


class TolakProyek(Exception):
    """Error validasi bisnis saat memproses proyek atau pengiriman bertahap."""


def _i(v):
    return int(v or 0)


def _f(v):
    return float(v or 0)


def hitung_status_item(item, status_proyek="Aktif", hari_ini=None):
    """Lengkapi satu baris proyek_item dengan status pengiriman & kesiapan stok."""
    hari_ini = hari_ini or date.today()
    diminta = _i(item["qty_diminta"])
    dikirim = _i(item["qty_dikirim"])
    sisa = max(0, diminta - dikirim)
    stok = _i(item.get("stok"))
    target = item["tanggal_target"]

    persen = int(round((dikirim / diminta) * 100)) if diminta > 0 else 0
    hari_selisih = (target - hari_ini).days if target else 0
    terlambat_hari = max(0, -hari_selisih) if (sisa > 0 and status_proyek == "Aktif" and target) else 0

    if sisa == 0:
        status_kirim = "selesai"
        label_kirim = "Selesai"
    elif status_proyek == "Aktif" and target and target < hari_ini:
        status_kirim = "terlambat"
        label_kirim = "Terlambat"
    elif dikirim > 0:
        status_kirim = "sebagian"
        label_kirim = "Sebagian Dikirim"
    else:
        status_kirim = "terjadwal"
        label_kirim = "Terjadwal"

    if sisa == 0:
        status_stok = "selesai"
        label_stok = "Terkirim"
        kurang = 0
    elif stok >= sisa:
        status_stok = "aman"
        label_stok = "Aman"
        kurang = 0
    else:
        status_stok = "kurang"
        label_stok = "Stok Kurang"
        kurang = sisa - stok

    item["sisa"] = sisa
    item["persen"] = min(100, persen)
    item["hari_selisih"] = hari_selisih
    item["terlambat_hari"] = terlambat_hari
    item["status_kirim"] = status_kirim
    item["label_kirim"] = label_kirim
    item["status_stok"] = status_stok
    item["label_stok"] = label_stok
    item["kurang"] = kurang
    return item


def kebutuhan_agregat_aktif(dalam_hari=None):
    """Total sisa kebutuhan per kode_barang pada seluruh proyek Aktif.
    Jika dalam_hari diisi (mis. 7), hanya hitung jadwal <= hari_ini + dalam_hari."""
    where = "WHERE p.status = 'Aktif' AND i.qty_dikirim < i.qty_diminta"
    params = []
    if dalam_hari is not None:
        where += " AND i.tanggal_target <= %s"
        params.append(date.today() + timedelta(days=dalam_hari))
    rows = query(f"""
        SELECT i.kode_barang,
               SUM(i.qty_diminta - i.qty_dikirim) AS total_sisa,
               COUNT(DISTINCT i.id_proyek) AS jumlah_proyek
        FROM proyek_item i
        JOIN proyek p ON p.id_proyek = i.id_proyek
        {where}
        GROUP BY i.kode_barang
    """, params)
    return {r["kode_barang"]: {"total_sisa": _i(r["total_sisa"]), "jumlah_proyek": _i(r["jumlah_proyek"])}
            for r in rows}


def ringkasan_proyek():
    """Angka ringkasan untuk kartu dashboard, sidebar badge, dan halaman Proyek."""
    p = query("""
        SELECT COUNT(*) AS total,
               COALESCE(SUM(status = 'Aktif'), 0) AS aktif,
               COALESCE(SUM(status = 'Selesai'), 0) AS selesai,
               COALESCE(SUM(status = 'Ditunda'), 0) AS ditunda,
               COALESCE(SUM(status = 'Dibatalkan'), 0) AS dibatalkan
        FROM proyek
    """, one=True)

    hari_ini = date.today()
    batas_minggu = hari_ini + timedelta(days=7)
    it = query("""
        SELECT COUNT(*) AS total_open,
               COALESCE(SUM(i.tanggal_target < %s), 0) AS terlambat,
               COALESCE(SUM(i.tanggal_target <= %s), 0) AS minggu_ini,
               COALESCE(SUM(b.stok < (i.qty_diminta - i.qty_dikirim)), 0) AS kurang_item,
               COALESCE(SUM(i.tanggal_target <= %s AND b.stok < (i.qty_diminta - i.qty_dikirim)), 0) AS kurang_mendesak
        FROM proyek_item i
        JOIN proyek p ON p.id_proyek = i.id_proyek
        JOIN barang b ON b.kode_barang = i.kode_barang
        WHERE p.status = 'Aktif' AND i.qty_dikirim < i.qty_diminta
    """, (hari_ini, batas_minggu, batas_minggu), one=True)

    # Hitung juga kekurangan stok agregat per barang (mengantisipasi rebutan stok antar proyek)
    agregat_rows = query("""
        SELECT i.kode_barang, b.stok, SUM(i.qty_diminta - i.qty_dikirim) AS total_butuh
        FROM proyek_item i
        JOIN proyek p ON p.id_proyek = i.id_proyek
        JOIN barang b ON b.kode_barang = i.kode_barang
        WHERE p.status = 'Aktif' AND i.qty_dikirim < i.qty_diminta
          AND i.tanggal_target <= %s
        GROUP BY i.kode_barang, b.stok
        HAVING b.stok < SUM(i.qty_diminta - i.qty_dikirim)
    """, (batas_minggu,))

    return {
        "total": _i(p["total"]),
        "aktif": _i(p["aktif"]),
        "selesai": _i(p["selesai"]),
        "ditunda": _i(p["ditunda"]),
        "dibatalkan": _i(p["dibatalkan"]),
        "total_open": _i(it["total_open"]),
        "terlambat": _i(it["terlambat"]),
        "minggu_ini": _i(it["minggu_ini"]),
        "kurang_item": _i(it["kurang_item"]),
        "kurang_mendesak": _i(it["kurang_mendesak"]),
        "barang_shortfall": len(agregat_rows),
        "alert_total": _i(it["terlambat"]) + len(agregat_rows),
    }


def proyek_daftar(q="", status="", kondisi="", page=1, per=15):
    where, params = [], []
    if q:
        where.append("""(p.kode_proyek LIKE %s OR p.nama_proyek LIKE %s OR p.nama_pic LIKE %s
                         OR EXISTS (
                           SELECT 1 FROM proyek_item xi
                           JOIN barang xb ON xb.kode_barang = xi.kode_barang
                           WHERE xi.id_proyek = p.id_proyek
                             AND (xb.nama_barang LIKE %s OR xb.kode_barang LIKE %s)
                         ))""")
        lk = s.like(q)
        params += [lk, lk, lk, lk, lk]
    if status in STATUS_PROYEK:
        where.append("p.status = %s")
        params.append(status)

    hari_ini = date.today()
    having = ""
    if kondisi == "terlambat":
        having = "HAVING jml_terlambat > 0"
    elif kondisi == "kurang":
        having = "HAVING jml_kurang > 0"
    elif kondisi == "aman":
        having = "HAVING total_diminta > 0 AND jml_terlambat = 0 AND jml_kurang = 0 AND total_sisa > 0"
    elif kondisi == "selesai":
        having = "HAVING total_item > 0 AND total_sisa = 0"

    w = (" WHERE " + " AND ".join(where)) if where else ""
    sql_inti = f"""
        SELECT p.*,
               COUNT(i.id_item) AS total_item,
               COALESCE(SUM(i.qty_diminta), 0) AS total_diminta,
               COALESCE(SUM(i.qty_dikirim), 0) AS total_dikirim,
               COALESCE(SUM(GREATEST(0, i.qty_diminta - i.qty_dikirim)), 0) AS total_sisa,
               COALESCE(SUM(p.status = 'Aktif' AND i.qty_dikirim < i.qty_diminta AND i.tanggal_target < %s), 0) AS jml_terlambat,
               COALESCE(SUM(p.status = 'Aktif' AND i.qty_dikirim < i.qty_diminta AND b.stok < (i.qty_diminta - i.qty_dikirim)), 0) AS jml_kurang,
               MIN(CASE WHEN i.qty_dikirim < i.qty_diminta THEN i.tanggal_target END) AS target_terdekat
        FROM proyek p
        LEFT JOIN proyek_item i ON i.id_proyek = p.id_proyek
        LEFT JOIN barang b ON b.kode_barang = i.kode_barang
        {w}
        GROUP BY p.id_proyek
        {having}
    """
    semua_rows = query(
        f"SELECT * FROM ({sql_inti}) t ORDER BY (t.jml_terlambat > 0) DESC, (t.jml_kurang > 0) DESC, (t.status = 'Aktif') DESC, t.dibuat_pada DESC",
        [hari_ini] + params,
    )
    pg = s.paginasi(len(semua_rows), page, per)
    halaman = semua_rows[pg["offset"]:pg["offset"] + pg["per"]]
    for r in halaman:
        td = _i(r["total_diminta"])
        tk = _i(r["total_dikirim"])
        r["persen"] = int(round((tk / td) * 100)) if td > 0 else 0
        r["jml_terlambat"] = _i(r["jml_terlambat"])
        r["jml_kurang"] = _i(r["jml_kurang"])
        r["total_item"] = _i(r["total_item"])
        r["total_diminta"] = td
        r["total_dikirim"] = tk
        r["total_sisa"] = _i(r["total_sisa"])
    return halaman, pg


def proyek_satu(id_proyek):
    p = query("""
        SELECT p.*, u.nama AS pembuat
        FROM proyek p
        LEFT JOIN users u ON u.id = p.id_pengguna
        WHERE p.id_proyek = %s
    """, (id_proyek,), one=True)
    if not p:
        return None
    items = query("""
        SELECT i.*, b.nama_barang, b.stok, b.stok_minimum, b.harga_jual, st.nama_satuan, k.nama_kategori
        FROM proyek_item i
        JOIN barang b ON b.kode_barang = i.kode_barang
        JOIN satuan st ON st.id_satuan = b.id_satuan
        JOIN kategori k ON k.id_kategori = b.id_kategori
        WHERE i.id_proyek = %s
        ORDER BY (i.qty_dikirim >= i.qty_diminta) ASC, i.tanggal_target ASC, b.nama_barang ASC
    """, (id_proyek,))
    hari_ini = date.today()
    agr_aktif = kebutuhan_agregat_aktif()
    agr_minggu = kebutuhan_agregat_aktif(dalam_hari=7)
    for it in items:
        hitung_status_item(it, p["status"], hari_ini)
        a_all = agr_aktif.get(it["kode_barang"], {"total_sisa": 0, "jumlah_proyek": 0})
        a_mgg = agr_minggu.get(it["kode_barang"], {"total_sisa": 0, "jumlah_proyek": 0})
        it["agregat_sisa"] = a_all["total_sisa"]
        it["agregat_proyek"] = a_all["jumlah_proyek"]
        it["agregat_kurang"] = max(0, a_all["total_sisa"] - _i(it["stok"]))
        it["agregat_minggu_sisa"] = a_mgg["total_sisa"]
        it["agregat_minggu_kurang"] = max(0, a_mgg["total_sisa"] - _i(it["stok"]))

    pengiriman = query("""
        SELECT pg.*, u.nama AS pencatat,
               COUNT(d.id_detail) AS jml_item,
               COALESCE(SUM(d.qty_kirim), 0) AS total_unit
        FROM pengiriman_proyek pg
        LEFT JOIN users u ON u.id = pg.id_pengguna
        LEFT JOIN detail_pengiriman_proyek d ON d.id_pengiriman = pg.id_pengiriman
        WHERE pg.id_proyek = %s
        GROUP BY pg.id_pengiriman
        ORDER BY pg.tanggal_kirim DESC, pg.id_pengiriman DESC
    """, (id_proyek,))

    total_diminta = sum(_i(i["qty_diminta"]) for i in items)
    total_dikirim = sum(_i(i["qty_dikirim"]) for i in items)
    total_sisa = sum(_i(i["sisa"]) for i in items)
    nilai_estimasi = sum(_i(i["qty_diminta"]) * _f(i["harga_satuan"]) for i in items)
    ring = {
        "total_item": len(items),
        "total_diminta": total_diminta,
        "total_dikirim": total_dikirim,
        "total_sisa": total_sisa,
        "persen": int(round((total_dikirim / total_diminta) * 100)) if total_diminta > 0 else 0,
        "terlambat": sum(1 for i in items if i["status_kirim"] == "terlambat"),
        "kurang": sum(1 for i in items if i["status_stok"] == "kurang"),
        "sebagian": sum(1 for i in items if i["status_kirim"] == "sebagian"),
        "selesai": sum(1 for i in items if i["status_kirim"] == "selesai"),
        "nilai_estimasi": nilai_estimasi,
        "jml_pengiriman": len(pengiriman),
    }
    return {"p": p, "items": items, "pengiriman": pengiriman, "ring": ring}


def jadwal_prioritas(limit=None, filter_status="semua", q=""):
    """Daftar item kebutuhan proyek aktif yang perlu dipantau / diprioritaskan."""
    hari_ini = date.today()
    batas_minggu = hari_ini + timedelta(days=7)
    where = ["p.status = 'Aktif'", "i.qty_dikirim < i.qty_diminta"]
    params = []
    if q:
        lk = s.like(q)
        where.append("(p.nama_proyek LIKE %s OR p.kode_proyek LIKE %s OR p.nama_pic LIKE %s OR b.nama_barang LIKE %s OR b.kode_barang LIKE %s)")
        params += [lk] * 5
    if filter_status == "terlambat":
        where.append("i.tanggal_target < %s")
        params.append(hari_ini)
    elif filter_status == "kurang":
        where.append("b.stok < (i.qty_diminta - i.qty_dikirim)")
    elif filter_status == "minggu":
        where.append("i.tanggal_target <= %s")
        params.append(batas_minggu)
    elif filter_status == "prioritas":
        where.append("(i.tanggal_target < %s OR b.stok < (i.qty_diminta - i.qty_dikirim) OR i.tanggal_target <= %s)")
        params += [hari_ini, batas_minggu]

    sql = f"""
        SELECT i.*, p.kode_proyek, p.nama_proyek, p.nama_pic, p.no_hp, p.status AS status_proyek,
               b.nama_barang, b.stok, b.stok_minimum, st.nama_satuan
        FROM proyek_item i
        JOIN proyek p ON p.id_proyek = i.id_proyek
        JOIN barang b ON b.kode_barang = i.kode_barang
        JOIN satuan st ON st.id_satuan = b.id_satuan
        WHERE {' AND '.join(where)}
        ORDER BY (i.tanggal_target < %s) DESC,
                 (b.stok < (i.qty_diminta - i.qty_dikirim)) DESC,
                 i.tanggal_target ASC,
                 b.nama_barang ASC
    """
    params.append(hari_ini)
    if limit:
        sql += " LIMIT %s"
        params.append(limit)
    rows = query(sql, params)
    for r in rows:
        hitung_status_item(r, r["status_proyek"], hari_ini)
    return rows


def shortfall_per_barang(dalam_hari=7, limit=6):
    """Barang yang total kebutuhan proyek aktifnya (jatuh tempo / minggu ini) melebihi stok fisik."""
    batas = date.today() + timedelta(days=dalam_hari) if dalam_hari is not None else None
    sql = """
        SELECT i.kode_barang, b.nama_barang, b.stok, st.nama_satuan,
               SUM(i.qty_diminta - i.qty_dikirim) AS total_butuh,
               COUNT(DISTINCT i.id_proyek) AS jml_proyek,
               MIN(i.tanggal_target) AS target_terdekat
        FROM proyek_item i
        JOIN proyek p ON p.id_proyek = i.id_proyek
        JOIN barang b ON b.kode_barang = i.kode_barang
        JOIN satuan st ON st.id_satuan = b.id_satuan
        WHERE p.status = 'Aktif' AND i.qty_dikirim < i.qty_diminta
    """
    params = []
    if batas is not None:
        sql += " AND i.tanggal_target <= %s"
        params.append(batas)
    sql += """
        GROUP BY i.kode_barang, b.nama_barang, b.stok, st.nama_satuan
        HAVING b.stok < SUM(i.qty_diminta - i.qty_dikirim)
        ORDER BY (SUM(i.qty_diminta - i.qty_dikirim) - b.stok) DESC, target_terdekat ASC
    """
    if limit:
        sql += " LIMIT %s"
        params.append(limit)
    rows = query(sql, params)
    for r in rows:
        r["total_butuh"] = _i(r["total_butuh"])
        r["stok"] = _i(r["stok"])
        r["kurang"] = max(0, r["total_butuh"] - r["stok"])
    return rows


def surat_jalan_detail(id_pengiriman):
    h = query("""
        SELECT pg.*, p.kode_proyek, p.nama_proyek, p.nama_pic, p.no_hp, p.alamat_lokasi,
               u.nama AS pencatat
        FROM pengiriman_proyek pg
        JOIN proyek p ON p.id_proyek = pg.id_proyek
        LEFT JOIN users u ON u.id = pg.id_pengguna
        WHERE pg.id_pengiriman = %s
    """, (id_pengiriman,), one=True)
    if not h:
        return None, []
    items = query("""
        SELECT d.qty_kirim, d.kode_barang, b.nama_barang, st.nama_satuan,
               i.qty_diminta, i.qty_dikirim, i.tanggal_target,
               r.stok_sebelum, r.stok_sesudah
        FROM detail_pengiriman_proyek d
        JOIN proyek_item i ON i.id_item = d.id_item
        JOIN barang b ON b.kode_barang = d.kode_barang
        JOIN satuan st ON st.id_satuan = b.id_satuan
        LEFT JOIN riwayat_stok r ON r.referensi = %s AND r.kode_barang = d.kode_barang
        WHERE d.id_pengiriman = %s
        ORDER BY b.nama_barang ASC
    """, (h["no_surat_jalan"], id_pengiriman))
    # Catatan: bila ada 2 item berbeda dengan kode_barang sama dalam 1 surat jalan,
    # tetap aman karena qty_kirim diambil dari detail_pengiriman_proyek.
    return h, items


def simpan_pengiriman_bertahap(id_proyek, tanggal_kirim, penerima, catatan, daftar_kirim, id_pengguna):
    """daftar_kirim: list of (id_item, qty_kirim).
    Semua perubahan dibungkus satu transaksi database (SELECT ... FOR UPDATE)."""
    if not daftar_kirim:
        raise TolakProyek("Masukkan jumlah kirim minimal pada satu barang.")

    hari = tanggal_kirim
    for _ in range(5):
        try:
            with transaksi() as cur:
                cur.execute("SELECT id_proyek, nama_proyek, status FROM proyek WHERE id_proyek = %s FOR UPDATE",
                            (id_proyek,))
                pr = cur.fetchone()
                if not pr:
                    raise TolakProyek("Proyek tidak ditemukan.")
                if pr["status"] != "Aktif":
                    raise TolakProyek(f"Pengiriman tidak dapat dicatat karena proyek berstatus '{pr['status']}'.")

                # Validasi & kunci semua baris item dan barang (urutan kode_barang mencegah deadlock)
                terkunci_item = {}
                kebutuhan_per_barang = {}
                for id_item, qty in daftar_kirim:
                    if qty <= 0:
                        continue
                    cur.execute("""
                        SELECT i.id_item, i.id_proyek, i.kode_barang, i.qty_diminta, i.qty_dikirim, b.nama_barang
                        FROM proyek_item i
                        JOIN barang b ON b.kode_barang = i.kode_barang
                        WHERE i.id_item = %s AND i.id_proyek = %s
                        FOR UPDATE
                    """, (id_item, id_proyek))
                    row = cur.fetchone()
                    if not row:
                        raise TolakProyek("Salah satu item barang tidak ditemukan pada proyek ini.")
                    sisa = _i(row["qty_diminta"]) - _i(row["qty_dikirim"])
                    if qty > sisa:
                        raise TolakProyek(
                            f"Jumlah kirim '{row['nama_barang']}' ({qty}) melebihi sisa kebutuhan ({sisa})."
                        )
                    terkunci_item[id_item] = row
                    kebutuhan_per_barang[row["kode_barang"]] = kebutuhan_per_barang.get(row["kode_barang"], 0) + qty

                if not terkunci_item:
                    raise TolakProyek("Masukkan jumlah kirim lebih dari 0 pada minimal satu barang.")

                # Kunci & cek stok fisik seluruh barang yang akan dikirim
                stok_saat_ini = {}
                for kode in sorted(kebutuhan_per_barang):
                    cur.execute("SELECT nama_barang, stok FROM barang WHERE kode_barang = %s FOR UPDATE", (kode,))
                    b = cur.fetchone()
                    if not b:
                        raise TolakProyek(f"Barang {kode} tidak ditemukan.")
                    butuh = kebutuhan_per_barang[kode]
                    if _i(b["stok"]) < butuh:
                        kurang = butuh - _i(b["stok"])
                        raise TolakProyek(
                            f"Stok '{b['nama_barang']}' tidak mencukupi (tersedia {_i(b['stok'])}, "
                            f"akan dikirim {butuh}, kurang {kurang})."
                        )
                    stok_saat_ini[kode] = _i(b["stok"])

                # Buat nomor surat jalan unik (panjang 15 char <= riwayat_stok.referensi VARCHAR(30))
                awalan = f"SJ-{hari:%Y%m%d}-"
                cur.execute(
                    "SELECT MAX(no_surat_jalan) AS m FROM pengiriman_proyek WHERE no_surat_jalan LIKE %s FOR UPDATE",
                    (awalan + "%",),
                )
                terakhir = cur.fetchone()["m"]
                urut = (int(terakhir[len(awalan):]) + 1) if terakhir else 1
                no_sj = f"{awalan}{urut:03d}"

                cur.execute("""
                    INSERT INTO pengiriman_proyek (no_surat_jalan, id_proyek, tanggal_kirim, id_pengguna, penerima, catatan)
                    VALUES (%s, %s, %s, %s, %s, %s)
                """, (no_sj, id_proyek, hari, id_pengguna, penerima or None, catatan or None))
                id_pengiriman = cur.lastrowid

                # Proses pembaruan proyek_item, barang, dan catat riwayat_stok
                for id_item, qty in daftar_kirim:
                    if qty <= 0 or id_item not in terkunci_item:
                        continue
                    it = terkunci_item[id_item]
                    kode = it["kode_barang"]
                    cur.execute("""
                        INSERT INTO detail_pengiriman_proyek (id_pengiriman, id_item, kode_barang, qty_kirim)
                        VALUES (%s, %s, %s, %s)
                    """, (id_pengiriman, id_item, kode, qty))
                    cur.execute(
                        "UPDATE proyek_item SET qty_dikirim = qty_dikirim + %s WHERE id_item = %s",
                        (qty, id_item),
                    )
                    sebelum = stok_saat_ini[kode]
                    sesudah = sebelum - qty
                    stok_saat_ini[kode] = sesudah
                    cur.execute(
                        "UPDATE barang SET stok = %s, stok_sesudah = %s WHERE kode_barang = %s",
                        (sesudah, sesudah, kode),
                    )
                    cur.execute("""
                        INSERT INTO riwayat_stok (kode_barang, tanggal, jenis_perubahan, jumlah,
                                                  stok_sebelum, stok_sesudah, referensi)
                        VALUES (%s, NOW(), 'keluar', %s, %s, %s, %s)
                    """, (kode, qty, sebelum, sesudah, no_sj))

                # Cek apakah semua item proyek sudah terkirim penuh
                cur.execute("""
                    SELECT COUNT(*) AS sisa_baris
                    FROM proyek_item
                    WHERE id_proyek = %s AND qty_dikirim < qty_diminta
                """, (id_proyek,))
                semua_selesai = _i(cur.fetchone()["sisa_baris"]) == 0
                return id_pengiriman, no_sj, semua_selesai
        except mysql.connector.errors.IntegrityError:
            continue
    raise TolakProyek("Gagal membuat nomor surat jalan unik. Silakan coba lagi.")


def buat_kode_proyek():
    r = query("SELECT MAX(id_proyek) AS m FROM proyek", one=True)
    nxt = _i(r["m"]) + 1 if r else 1
    while query("SELECT 1 FROM proyek WHERE kode_proyek = %s", (f"PRJ-{nxt:04d}",), one=True):
        nxt += 1
    return f"PRJ-{nxt:04d}"
