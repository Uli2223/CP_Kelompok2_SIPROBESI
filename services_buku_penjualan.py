"""Layanan query, rekap dashboard, dan impor idempotent untuk buku penjualan fisik
(DATA_PENJUALAN_TB_FAJAR_BARU.xlsx) tanpa mengubah tabel transaksi kasir atau stok."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from fractions import Fraction
import hashlib
from io import BytesIO
from pathlib import Path
import re
from typing import Any

import openpyxl

from db import get_db, query, execute
from services import like, paginasi

EXPECTED_HEADERS = {
    "tanggal": "tanggal",
    "no nota": "no_nota",
    "jumlah": "jumlah",
    "satuan": "satuan",
    "barang (seperti di buku)": "barang",
    "barang": "barang",
    "total (rp)": "total_rp",
    "total": "total_rp",
    "keterbacaan": "keterbacaan",
    "foto": "foto",
    "sudah dicek": "sudah_dicek",
}

REQUIRED_KEYS = ("tanggal", "no_nota", "barang", "total_rp")


def _clean_str(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, bool):
        return str(val).strip()
    if isinstance(val, int):
        return str(val).strip()
    if isinstance(val, float):
        if val.is_integer():
            return str(int(val))
        return str(val).strip()
    return str(val).strip()


def _parse_tanggal(val: Any) -> tuple[date | None, str]:
    if isinstance(val, datetime):
        d = val.date()
        return d, d.strftime("%d/%m/%Y")
    if isinstance(val, date):
        return val, val.strftime("%d/%m/%Y")
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        d = date(1899, 12, 30) + timedelta(days=int(val))
        return d, d.strftime("%d/%m/%Y")
    teks = _clean_str(val)
    if not teks:
        return None, ""
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%Y/%m/%d", "%d/%m/%y"):
        try:
            d = datetime.strptime(teks, fmt).date()
            return d, teks[:40]
        except ValueError:
            continue
    return None, teks[:40]


def _parse_jumlah(val: Any) -> tuple[Decimal | None, str | None]:
    if val is None:
        return None, None
    if isinstance(val, bool):
        return None, _clean_str(val)[:30]
    if isinstance(val, (int, float)):
        try:
            return Decimal(str(val)).quantize(Decimal("0.001")), _clean_str(val)[:30]
        except (InvalidOperation, ValueError):
            return None, _clean_str(val)[:30]
    teks = _clean_str(val)
    if not teks:
        return None, None
    norm = teks.replace(",", ".").strip()
    # Tangani pecahan seperti "1/2", "1/4", atau campuran "1 1/2"
    m_mix = re.fullmatch(r"(\d+)\s+(\d+/\d+)", norm)
    if m_mix:
        try:
            v = Decimal(m_mix.group(1)) + Decimal(str(float(Fraction(m_mix.group(2)))))
            return v.quantize(Decimal("0.001")), teks[:30]
        except Exception:
            return None, teks[:30]
    if re.fullmatch(r"\d+/\d+", norm):
        try:
            f = Fraction(norm)
            return Decimal(str(float(f))).quantize(Decimal("0.001")), teks[:30]
        except Exception:
            return None, teks[:30]
    try:
        v = Decimal(norm)
        if v >= 0:
            return v.quantize(Decimal("0.001")), teks[:30]
    except InvalidOperation:
        pass
    return None, teks[:30]


def _parse_rupiah(val: Any) -> float | None:
    if val is None:
        return None
    if isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val) if val >= 0 else None
    teks = _clean_str(val).replace("Rp", "").replace("rp", "").replace(" ", "")
    if not teks:
        return None
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", teks):
        teks = teks.replace(".", "").replace(",", ".")
    else:
        teks = teks.replace(",", ".")
    try:
        v = float(teks)
        return v if v >= 0 else None
    except ValueError:
        return None


def _buat_fingerprint(
    baris_excel: int,
    tgl_teks: str,
    no_nota: str | None,
    nama_barang: str | None,
    jumlah_teks: str | None,
    total_rp: float | None,
    foto: str | None,
) -> str:
    payload = "|".join([
        str(baris_excel),
        (tgl_teks or "").strip().lower(),
        (no_nota or "").strip().lower(),
        (nama_barang or "").strip().lower(),
        (jumlah_teks or "").strip().lower(),
        "" if total_rp is None else f"{total_rp:.2f}",
        (foto or "").strip().lower(),
    ])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _buat_ref_nota(tgl: date | None, no_nota: str | None) -> str | None:
    if not tgl or not no_nota:
        return None
    bersih = re.sub(r"[^A-Za-z0-9]+", "", no_nota).upper()[:12]
    if not bersih:
        return None
    if bersih.isdigit():
        bersih = bersih.zfill(3)
    return f"BK-{tgl:%Y%m%d}-{bersih}"


def baca_workbook_buku(source: Path | BytesIO | bytes) -> tuple[list[dict[str, Any]], list[str]]:
    """Baca sheet Transaksi (atau sheet pertama bila nama berbeda) menjadi daftar record bersih."""
    if isinstance(source, bytes):
        wb = openpyxl.load_workbook(BytesIO(source), read_only=True, data_only=True)
    else:
        wb = openpyxl.load_workbook(source, read_only=True, data_only=True)

    errors: list[str] = []
    records: list[dict[str, Any]] = []
    try:
        sheet_map = {n.strip().lower(): n for n in wb.sheetnames}
        nama_sheet = sheet_map.get("transaksi", wb.sheetnames[0])
        ws = wb[nama_sheet]
        rows_iter = ws.iter_rows(values_only=True)
        try:
            header_row = next(rows_iter)
        except StopIteration:
            return [], ["File Excel kosong (tidak ada baris header)."]

        col_idx: dict[str, int] = {}
        for idx, raw_h in enumerate(header_row):
            h = _clean_str(raw_h).lower()
            mapped = EXPECTED_HEADERS.get(h)
            if mapped and mapped not in col_idx:
                col_idx[mapped] = idx

        kurang = [k for k in REQUIRED_KEYS if k not in col_idx]
        if kurang:
            return [], [
                f"Sheet '{nama_sheet}' kekurangan kolom wajib: {', '.join(kurang)}. "
                f"Header ditemukan: {[ _clean_str(x) for x in header_row if x is not None ]}"
            ]

        for row_no, row in enumerate(rows_iter, start=2):
            if not row or all(v is None or (isinstance(v, str) and not v.strip()) for v in row):
                continue

            def ambil(kunci: str):
                idx = col_idx.get(kunci)
                if idx is None or idx >= len(row):
                    return None
                return row[idx]

            tgl, tgl_teks = _parse_tanggal(ambil("tanggal"))
            no_nota = _clean_str(ambil("no_nota"))[:30] or None
            jumlah, jumlah_teks = _parse_jumlah(ambil("jumlah"))
            satuan = _clean_str(ambil("satuan"))[:30] or None
            nama_barang = _clean_str(ambil("barang"))[:255] or None
            total_rp = _parse_rupiah(ambil("total_rp"))
            keterbacaan = _clean_str(ambil("keterbacaan"))[:30] or "Perlu cek"
            foto = _clean_str(ambil("foto"))[:180] or None
            sudah_dicek = _clean_str(ambil("sudah_dicek"))[:20] or "Tidak"
            if sudah_dicek.lower() not in ("ya", "tidak"):
                sudah_dicek = "Tidak"
            else:
                sudah_dicek = "Ya" if sudah_dicek.lower() == "ya" else "Tidak"

            fp = _buat_fingerprint(row_no, tgl_teks, no_nota, nama_barang, jumlah_teks, total_rp, foto)
            ref_nota = _buat_ref_nota(tgl, no_nota)

            records.append({
                "fingerprint": fp,
                "baris_excel": row_no,
                "tanggal_transaksi": tgl,
                "tanggal_teks": tgl_teks or None,
                "no_nota": no_nota,
                "ref_nota": ref_nota,
                "jumlah": jumlah,
                "jumlah_teks": jumlah_teks,
                "satuan": satuan,
                "nama_barang_buku": nama_barang,
                "total_rp": total_rp,
                "keterbacaan": keterbacaan,
                "foto_sumber": foto,
                "sudah_dicek": sudah_dicek,
            })
    finally:
        wb.close()

    return records, errors


def impor_file_buku_penjualan(
    source: Path | BytesIO | bytes,
    sumber_file: str = "DATA_PENJUALAN_TB_FAJAR_BARU.xlsx",
    dry_run: bool = False,
    chunk_size: int = 500,
) -> dict[str, Any]:
    """Impor idempotent ke tabel buku_penjualan_fajar tanpa menyentuh tabel stok/kasir."""
    records, parse_errors = baca_workbook_buku(source)
    if parse_errors:
        return {
            "total": 0,
            "inserted": 0,
            "skipped": 0,
            "errors": len(parse_errors),
            "log_errors": parse_errors,
            "omzet_baru": 0.0,
            "nota_baru": 0,
        }

    sumber_nama = Path(sumber_file).name[:120]
    conn = get_db()
    conn.autocommit = False
    cur = conn.cursor()

    inserted = 0
    skipped = 0
    omzet_baru = 0.0
    nota_baru_set: set[str] = set()
    log_errors: list[str] = []

    try:
        # Peta pencocokan eksak nama_barang opsional (jika ada yang cocok)
        cur.execute("SELECT kode_barang, nama_barang FROM barang")
        kode_by_nama = {
            _clean_str(n).lower(): _clean_str(k)
            for k, n in cur.fetchall()
            if _clean_str(n) and _clean_str(k)
        }

        cur.execute("SELECT fingerprint FROM buku_penjualan_fajar")
        existing_fps = {r[0] for r in cur.fetchall()}

        seen_in_file: set[str] = set()
        batch: list[tuple[Any, ...]] = []

        sql_insert = """
            INSERT INTO buku_penjualan_fajar (
                fingerprint, sumber_file, baris_excel, tanggal_transaksi, tanggal_teks,
                no_nota, ref_nota, jumlah, jumlah_teks, satuan,
                nama_barang_buku, kode_barang_cocok, total_rp,
                keterbacaan, foto_sumber, sudah_dicek
            ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        """

        def flush() -> None:
            if not batch:
                return
            cur.executemany(sql_insert, batch)
            if not dry_run:
                conn.commit()
            batch.clear()

        for rec in records:
            fp = rec["fingerprint"]
            if fp in existing_fps or fp in seen_in_file:
                skipped += 1
                continue
            seen_in_file.add(fp)

            nama_low = (rec["nama_barang_buku"] or "").strip().lower()
            kode_cocok = kode_by_nama.get(nama_low) if nama_low else None

            batch.append((
                fp,
                sumber_nama,
                rec["baris_excel"],
                rec["tanggal_transaksi"],
                rec["tanggal_teks"],
                rec["no_nota"],
                rec["ref_nota"],
                rec["jumlah"],
                rec["jumlah_teks"],
                rec["satuan"],
                rec["nama_barang_buku"],
                kode_cocok,
                rec["total_rp"],
                rec["keterbacaan"],
                rec["foto_sumber"],
                rec["sudah_dicek"],
            ))
            inserted += 1
            if rec["total_rp"] and rec["total_rp"] > 0:
                omzet_baru += rec["total_rp"]
            if rec["ref_nota"]:
                nota_baru_set.add(rec["ref_nota"])

            if len(batch) >= chunk_size:
                flush()

        flush()
        if dry_run:
            conn.rollback()
        else:
            conn.commit()
    except Exception as exc:
        conn.rollback()
        log_errors.append(f"Gagal menyimpan ke database: {exc}")
        return {
            "total": len(records),
            "inserted": 0,
            "skipped": skipped,
            "errors": 1,
            "log_errors": log_errors,
            "omzet_baru": 0.0,
            "nota_baru": 0,
        }
    finally:
        cur.close()
        conn.close()

    return {
        "total": len(records),
        "inserted": inserted,
        "skipped": skipped,
        "errors": len(log_errors),
        "log_errors": log_errors,
        "omzet_baru": omzet_baru,
        "nota_baru": len(nota_baru_set),
    }


def ringkasan_buku() -> dict[str, Any]:
    try:
        r = query("""
            SELECT
                COUNT(*) AS total_baris,
                COUNT(DISTINCT ref_nota) AS total_nota,
                COUNT(DISTINCT tanggal_transaksi) AS total_hari,
                COALESCE(SUM(CASE WHEN total_rp > 0 THEN total_rp ELSE 0 END), 0) AS total_omzet,
                COALESCE(SUM(keterbacaan = 'Jelas'), 0) AS jelas,
                COALESCE(SUM(keterbacaan <> 'Jelas'), 0) AS perlu_cek,
                COALESCE(SUM(sudah_dicek = 'Ya'), 0) AS sudah_cek,
                COALESCE(SUM(tanggal_transaksi IS NULL), 0) AS tgl_kosong,
                COALESCE(SUM(total_rp IS NULL OR total_rp <= 0), 0) AS harga_kosong,
                MIN(tanggal_transaksi) AS tgl_awal,
                MAX(tanggal_transaksi) AS tgl_akhir
            FROM buku_penjualan_fajar
        """, one=True)
        return {
            "total_baris": int(r["total_baris"] or 0),
            "total_nota": int(r["total_nota"] or 0),
            "total_hari": int(r["total_hari"] or 0),
            "total_omzet": float(r["total_omzet"] or 0),
            "jelas": int(r["jelas"] or 0),
            "perlu_cek": int(r["perlu_cek"] or 0),
            "sudah_cek": int(r["sudah_cek"] or 0),
            "tgl_kosong": int(r["tgl_kosong"] or 0),
            "harga_kosong": int(r["harga_kosong"] or 0),
            "tgl_awal": r["tgl_awal"],
            "tgl_akhir": r["tgl_akhir"],
        }
    except Exception:
        return {
            "total_baris": 0, "total_nota": 0, "total_hari": 0, "total_omzet": 0.0,
            "jelas": 0, "perlu_cek": 0, "sudah_cek": 0, "tgl_kosong": 0, "harga_kosong": 0,
            "tgl_awal": None, "tgl_akhir": None,
        }


def grafik_harian_buku(limit_hari: int = 30) -> dict[str, Any]:
    """Ambil deret harian omzet & jumlah baris untuk Chart.js di Dashboard Admin & halaman Buku."""
    try:
        rows = query("""
            SELECT tanggal_transaksi AS tgl,
                   COUNT(*) AS baris,
                   COUNT(DISTINCT ref_nota) AS nota,
                   COALESCE(SUM(CASE WHEN total_rp > 0 THEN total_rp ELSE 0 END), 0) AS omzet
            FROM buku_penjualan_fajar
            WHERE tanggal_transaksi IS NOT NULL
            GROUP BY tanggal_transaksi
            ORDER BY tanggal_transaksi DESC
            LIMIT %s
        """, (limit_hari,))
        rows = list(reversed(rows))
        return {
            "labels": [r["tgl"].strftime("%d/%m") for r in rows],
            "omzet": [round(float(r["omzet"] or 0)) for r in rows],
            "baris": [int(r["baris"] or 0) for r in rows],
            "nota": [int(r["nota"] or 0) for r in rows],
        }
    except Exception:
        return {"labels": [], "omzet": [], "baris": [], "nota": []}


def daftar_buku(
    q: str = "",
    keterbacaan: str = "",
    sudah_dicek: str = "",
    dari: str = "",
    sampai: str = "",
    page: int = 1,
    per: int = 25,
):
    where, params = [], []
    if q:
        where.append("(nama_barang_buku LIKE %s OR no_nota LIKE %s OR ref_nota LIKE %s OR foto_sumber LIKE %s)")
        lk = like(q)
        params.extend([lk, lk, lk, lk])
    if keterbacaan in ("Jelas", "Perlu cek"):
        where.append("keterbacaan = %s")
        params.append(keterbacaan)
    if sudah_dicek in ("Ya", "Tidak"):
        where.append("sudah_dicek = %s")
        params.append(sudah_dicek)
    if dari:
        where.append("tanggal_transaksi >= %s")
        params.append(dari)
    if sampai:
        where.append("tanggal_transaksi <= %s")
        params.append(sampai)
    w = (" WHERE " + " AND ".join(where)) if where else ""
    total = int(query("SELECT COUNT(*) AS n FROM buku_penjualan_fajar" + w, params, one=True)["n"] or 0)
    pg = paginasi(total, page, per)
    rows = query(f"""
        SELECT id_buku, baris_excel, tanggal_transaksi, tanggal_teks, no_nota, ref_nota,
               jumlah, jumlah_teks, satuan, nama_barang_buku, kode_barang_cocok,
               total_rp, keterbacaan, foto_sumber, sudah_dicek
        FROM buku_penjualan_fajar
        {w}
        ORDER BY COALESCE(tanggal_transaksi, '1900-01-01') DESC,
                 COALESCE(CAST(no_nota AS UNSIGNED), 9999) DESC,
                 baris_excel ASC
        LIMIT %s OFFSET %s
    """, params + [pg["per"], pg["offset"]])
    return rows, pg


def ubah_status_cek(id_buku: int) -> str | None:
    row = query("SELECT sudah_dicek FROM buku_penjualan_fajar WHERE id_buku = %s", (id_buku,), one=True)
    if not row:
        return None
    baru = "Tidak" if row["sudah_dicek"] == "Ya" else "Ya"
    execute("UPDATE buku_penjualan_fajar SET sudah_dicek = %s WHERE id_buku = %s", (baru, id_buku))
    return baru
