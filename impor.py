"""
Impor data simulasi (Supplier, Kategori, Satuan, Barang, Barang Masuk, Penjualan)
dari file Excel (.xlsx) ke database toko_fajar secara idempotent (insert-if-not-exists).

Aturan utama:
  - Data yang sudah ada di database dilewati (SKIP) tanpa menimpa data lama.
  - Histori Barang Masuk dan Penjualan TIDAK mengubah barang.stok maupun riwayat_stok
    (anti double-stock karena Jumlah Barang di sheet Barang sudah merupakan stok akhir).
  - Tidak pernah melakukan TRUNCATE atau DELETE data eksisting.

Pemakaian:
  python impor.py [path_file.xlsx] --dry-run
  python impor.py [path_file.xlsx]
  python impor.py [path_file.xlsx] --chunk 500
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
import sys
from typing import Any

import openpyxl

from db import get_db

DEFAULT_CANDIDATES = (
    Path("dataset_lengkap_SIMULASI.xlsx"),
    Path("data/dataset_lengkap_SIMULASI.xlsx"),
)

REQUIRED_SHEETS = {
    "supplier": "Supplier",
    "barang": "Barang",
    "barang masuk": "Barang Masuk",
    "penjualan": "Penjualan",
}


@dataclass
class StatEntitas:
    nama: str
    total: int = 0
    inserted: int = 0
    skipped: int = 0
    errors: int = 0
    catatan: str = ""


def clean_str(val: Any) -> str:
    """Konversi nilai sel Excel menjadi string bersih tanpa akhiran .0 untuk angka bulat."""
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


def parse_int(val: Any, min_val: int = 0) -> int:
    """Parse angka bulat dari Excel secara ketat."""
    if val is None or (isinstance(val, str) and not val.strip()):
        raise ValueError("nilai kosong")
    if isinstance(val, bool):
        raise ValueError(f"nilai boolean tidak valid: {val}")
    num = float(str(val).replace(",", "").strip()) if isinstance(val, str) else float(val)
    if not num.is_integer():
        raise ValueError(f"bukan bilangan bulat: {val}")
    hasil = int(num)
    if hasil < min_val:
        raise ValueError(f"nilai {hasil} < {min_val}")
    return hasil


def parse_float(val: Any, min_val: float = 0.0) -> float:
    """Parse angka desimal/rupiah dari Excel."""
    if val is None or (isinstance(val, str) and not val.strip()):
        return 0.0
    if isinstance(val, bool):
        raise ValueError(f"nilai boolean tidak valid: {val}")
    num = float(str(val).replace(",", "").strip()) if isinstance(val, str) else float(val)
    if num < min_val:
        raise ValueError(f"nilai {num} < {min_val}")
    return num


def parse_tanggal(val: Any) -> date:
    """Konversi berbagai representasi tanggal Excel menjadi datetime.date."""
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        # Excel epoch 1899-12-30 (sistem tanggal Windows Excel standar)
        return date(1899, 12, 30) + timedelta(days=int(val))
    teks = clean_str(val)
    if not teks:
        raise ValueError("tanggal kosong")
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(teks, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"format tanggal tidak dikenali: {teks!r}")


def resolve_xlsx_path(arg_path: str | None) -> Path:
    """Temukan path file Excel di dalam direktori proyek saat ini."""
    if arg_path:
        p = Path(arg_path)
        if not p.is_file():
            sys.exit(f"ERROR: File Excel tidak ditemukan: {p}")
        return p
    for cand in DEFAULT_CANDIDATES:
        if cand.is_file():
            return cand
    daftar = ", ".join(str(c) for c in DEFAULT_CANDIDATES)
    sys.exit(
        f"ERROR: File dataset_lengkap_SIMULASI.xlsx tidak ditemukan di direktori proyek "
        f"(dicek: {daftar}). Letakkan file di direktori proyek lalu jalankan ulang."
    )


def map_sheet_names(wb: openpyxl.Workbook) -> dict[str, str]:
    """Petakan nama sheet secara case-insensitive."""
    tersedia = {name.strip().lower(): name for name in wb.sheetnames}
    hasil: dict[str, str] = {}
    kurang: list[str] = []
    for key, label in REQUIRED_SHEETS.items():
        if key in tersedia:
            hasil[key] = tersedia[key]
        else:
            kurang.append(label)
    if kurang:
        sys.exit(f"ERROR: Sheet wajib tidak ditemukan: {', '.join(kurang)}. Sheet tersedia: {wb.sheetnames}")
    return hasil


def read_sheet_dicts(ws, expected_cols: tuple[str, ...]) -> list[tuple[int, dict[str, Any]]]:
    """Baca sheet read-only menjadi list (nomor_baris, dict kolom terpetakan)."""
    rows_iter = ws.iter_rows(values_only=True)
    try:
        header_row = next(rows_iter)
    except StopIteration:
        return []

    header_idx: dict[str, int] = {}
    for idx, col_val in enumerate(header_row):
        col_name = clean_str(col_val).lower()
        if col_name:
            header_idx[col_name] = idx

    missing = [col for col in expected_cols if col not in header_idx]
    if missing:
        raise ValueError(
            f"Sheet '{ws.title}' kekurangan kolom wajib: {', '.join(missing)}. "
            f"Header ditemukan: {list(header_idx.keys())}"
        )

    records: list[tuple[int, dict[str, Any]]] = []
    for row_no, row in enumerate(rows_iter, start=2):
        if row is None or all(v is None or (isinstance(v, str) and v.strip() == "") for v in row):
            continue
        item = {}
        for col in expected_cols:
            idx = header_idx[col]
            item[col] = row[idx] if idx < len(row) else None
        records.append((row_no, item))
    return records


def ambil_pengguna_default(cur) -> tuple[int, int]:
    """Ambil ID pengguna default untuk barang_masuk (admin) dan penjualan (kasir)."""
    cur.execute("SELECT id, LOWER(role) FROM users ORDER BY id")
    users = cur.fetchall()
    if not users:
        raise RuntimeError("Tabel users kosong; minimal 1 pengguna diperlukan untuk foreign key.")
    admin_id = next((uid for uid, role in users if role == "admin"), users[0][0])
    kasir_id = next((uid for uid, role in users if role == "kasir"), users[0][0])
    return admin_id, kasir_id


def impor_supplier(conn, cur, ws, log_errors: list[str], dry_run: bool) -> tuple[StatEntitas, dict[str, int]]:
    """Impor sheet Supplier secara insert-if-not-exists berdasarkan nama_supplier (case-insensitive)."""
    stat = StatEntitas("Supplier")
    rows = read_sheet_dicts(ws, ("nama supplier", "alamat", "telepon"))
    stat.total = len(rows)

    cur.execute("SELECT id_supplier, nama_supplier FROM supplier")
    sup_map: dict[str, int] = {
        clean_str(nama).lower(): sid for sid, nama in cur.fetchall() if clean_str(nama)
    }

    for row_no, r in rows:
        nama = clean_str(r["nama supplier"])
        alamat = clean_str(r["alamat"])[:255] or None
        telepon_raw = clean_str(r["telepon"])
        if len(telepon_raw) > 15:
            telepon_raw = telepon_raw.replace(" ", "")[:15]
        telepon = telepon_raw or None

        if not nama:
            stat.errors += 1
            log_errors.append(f"[Supplier] baris {row_no}: Nama Supplier kosong")
            continue

        key = nama.lower()
        if key in sup_map:
            stat.skipped += 1
            continue

        cur.execute(
            "INSERT INTO supplier (nama_supplier, alamat, no_hp, aktif, status_diubah) "
            "VALUES (%s, %s, %s, 1, NULL)",
            (nama[:100], alamat, telepon),
        )
        sup_map[key] = cur.lastrowid
        stat.inserted += 1

    if not dry_run:
        conn.commit()
    return stat, sup_map


def impor_kategori_satuan_barang(
    conn, cur, ws, log_errors: list[str], dry_run: bool, chunk_size: int
) -> tuple[StatEntitas, StatEntitas, StatEntitas, dict[str, tuple[str, float]]]:
    """Impor Kategori, Satuan, dan Barang secara idempotent."""
    rows = read_sheet_dicts(
        ws,
        (
            "kode",
            "kategori barang",
            "nama barang",
            "jumlah barang",
            "satuan barang",
            "harga beli",
            "harga jual",
            "stok minimum",
            "supplier",
        ),
    )

    stat_kat = StatEntitas("Kategori")
    stat_sat = StatEntitas("Satuan")
    stat_brg = StatEntitas("Barang", total=len(rows))

    cur.execute("SELECT id_kategori, nama_kategori FROM kategori")
    kat_map: dict[str, int] = {
        clean_str(n).lower(): kid for kid, n in cur.fetchall() if clean_str(n)
    }

    cur.execute("SELECT id_satuan, nama_satuan FROM satuan")
    sat_map: dict[str, int] = {
        clean_str(n).lower(): sid for sid, n in cur.fetchall() if clean_str(n)
    }

    cur.execute("SELECT kode_barang, nama_barang, harga_beli, harga_jual FROM barang")
    brg_map: dict[str, tuple[str, float]] = {}
    brg_by_nama: dict[str, tuple[str, float]] = {}
    for kode_db, nama_db, _, h_jual in cur.fetchall():
        k_clean = clean_str(kode_db)
        n_clean = clean_str(nama_db)
        info = (k_clean, float(h_jual or 0.0))
        if k_clean:
            brg_map[k_clean.upper()] = info
        if n_clean:
            brg_by_nama[n_clean.lower()] = info

    # 1. Kumpulkan & sinkronkan Kategori dan Satuan unik
    kat_unik: dict[str, str] = {}
    sat_unik: dict[str, str] = {}
    for _, r in rows:
        k = clean_str(r["kategori barang"])
        s = clean_str(r["satuan barang"])
        if k and k.lower() not in kat_unik:
            kat_unik[k.lower()] = k[:100]
        if s and s.lower() not in sat_unik:
            sat_unik[s.lower()] = s[:50]

    stat_kat.total = len(kat_unik)
    for k_low, k_orig in kat_unik.items():
        if k_low in kat_map:
            stat_kat.skipped += 1
        else:
            cur.execute("INSERT INTO kategori (nama_kategori) VALUES (%s)", (k_orig,))
            kat_map[k_low] = cur.lastrowid
            stat_kat.inserted += 1

    stat_sat.total = len(sat_unik)
    for s_low, s_orig in sat_unik.items():
        if s_low in sat_map:
            stat_sat.skipped += 1
        else:
            cur.execute("INSERT INTO satuan (nama_satuan) VALUES (%s)", (s_orig,))
            sat_map[s_low] = cur.lastrowid
            stat_sat.inserted += 1

    if not dry_run:
        conn.commit()

    # 2. Impor Barang secara chunked berdasarkan kode_barang atau nama_barang
    # (Jika nama_barang sudah ada dengan kode berbeda mis. BB-001 vs SMN-001,
    # lewati insert agar tidak menduplikasi master barang dan petakan alias kodenya.)
    batch: list[tuple[Any, ...]] = []
    seen_in_file: set[str] = set()
    alias_nama_count = 0

    def flush_barang() -> None:
        if not batch:
            return
        cur.executemany(
            """
            INSERT INTO barang
                (kode_barang, id_kategori, id_satuan, nama_barang,
                 harga_beli, harga_jual, stok, stok_sesudah, stok_minimum)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            batch,
        )
        if not dry_run:
            conn.commit()
        batch.clear()

    for row_no, r in rows:
        kode = clean_str(r["kode"])
        kat = clean_str(r["kategori barang"])
        nama = clean_str(r["nama barang"])
        sat = clean_str(r["satuan barang"])

        if not kode or not nama or not kat or not sat:
            stat_brg.errors += 1
            log_errors.append(f"[Barang] baris {row_no}: Kode/Kategori/Nama/Satuan ada yang kosong")
            continue
        if len(kode) > 20:
            stat_brg.errors += 1
            log_errors.append(f"[Barang] baris {row_no}: Kode '{kode}' melebihi 20 karakter")
            continue

        kode_key = kode.upper()
        nama_key = nama.lower()
        if kode_key in brg_map or kode_key in seen_in_file:
            stat_brg.skipped += 1
            continue
        if nama_key in brg_by_nama:
            # Map kode Excel ke kode eksisting di DB agar histori tetap terhubung tanpa duplikat barang
            brg_map[kode_key] = brg_by_nama[nama_key]
            stat_brg.skipped += 1
            alias_nama_count += 1
            continue

        try:
            stok = parse_int(r["jumlah barang"], min_val=0)
            harga_beli = parse_float(r["harga beli"], min_val=0.0)
            harga_jual = parse_float(r["harga jual"], min_val=0.0)
            stok_min = parse_int(r["stok minimum"], min_val=0) if r["stok minimum"] is not None else 0
        except ValueError as exc:
            stat_brg.errors += 1
            log_errors.append(f"[Barang] baris {row_no} ({kode}): {exc}")
            continue

        id_kat = kat_map.get(kat.lower())
        id_sat = sat_map.get(sat.lower())
        if not id_kat or not id_sat:
            stat_brg.errors += 1
            log_errors.append(f"[Barang] baris {row_no} ({kode}): Kategori/Satuan gagal dipetakan")
            continue

        seen_in_file.add(kode_key)
        info_baru = (kode, harga_jual)
        brg_map[kode_key] = info_baru
        brg_by_nama[nama_key] = info_baru
        batch.append(
            (kode, id_kat, id_sat, nama[:100], harga_beli, harga_jual, stok, stok, stok_min)
        )
        stat_brg.inserted += 1

        if len(batch) >= chunk_size:
            flush_barang()

    flush_barang()
    if alias_nama_count:
        stat_brg.catatan = f"{alias_nama_count} cocok nama_barang eksisting (alias kode dipetakan)"
    return stat_kat, stat_sat, stat_brg, brg_map


def impor_barang_masuk(
    conn,
    cur,
    ws,
    sup_map: dict[str, int],
    brg_map: dict[str, tuple[str, float]],
    admin_id: int,
    log_errors: list[str],
    dry_run: bool,
    chunk_size: int,
) -> StatEntitas:
    """
    Impor histori Barang Masuk tanpa mengubah barang.stok maupun riwayat_stok.
    Deteksi duplikat menggunakan Counter 5-tuple:
    (tanggal_masuk, id_supplier, kode_barang_upper, jumlah, round(harga_beli, 4)).
    """
    stat = StatEntitas("Barang Masuk")
    rows = read_sheet_dicts(ws, ("tanggal", "supplier", "kode", "nama barang", "jumlah", "harga beli"))
    stat.total = len(rows)

    cur.execute(
        """
        SELECT m.tanggal_masuk, m.id_supplier, d.kode_barang, d.jumlah, d.harga_beli
        FROM barang_masuk m
        JOIN detail_barang_masuk d ON d.id_barang_masuk = m.id_barang_masuk
        """
    )
    existing_counts: Counter[tuple[date, int, str, int, float]] = Counter()
    for tgl_db, sid_db, kode_db, jml_db, h_beli_db in cur.fetchall():
        tgl_norm = tgl_db.date() if isinstance(tgl_db, datetime) else tgl_db
        existing_counts[
            (tgl_norm, int(sid_db), clean_str(kode_db).upper(), int(jml_db), round(float(h_beli_db), 4))
        ] += 1

    seen_counts: Counter[tuple[date, int, str, int, float]] = Counter()
    groups: dict[tuple[date, int], list[tuple[str, int, float, float]]] = defaultdict(list)

    for row_no, r in rows:
        sup_name = clean_str(r["supplier"])
        kode_raw = clean_str(r["kode"])
        if not sup_name or not kode_raw:
            stat.errors += 1
            log_errors.append(f"[Barang Masuk] baris {row_no}: Supplier atau Kode kosong")
            continue

        sid = sup_map.get(sup_name.lower())
        if sid is None:
            stat.errors += 1
            log_errors.append(f"[Barang Masuk] baris {row_no}: Supplier '{sup_name}' tidak ditemukan")
            continue

        brg_info = brg_map.get(kode_raw.upper())
        if brg_info is None:
            stat.errors += 1
            log_errors.append(f"[Barang Masuk] baris {row_no}: Kode '{kode_raw}' tidak ditemukan di barang")
            continue
        kode_db, _ = brg_info

        try:
            tgl = parse_tanggal(r["tanggal"])
            jumlah = parse_int(r["jumlah"], min_val=1)
            harga_beli = parse_float(r["harga beli"], min_val=0.0)
        except ValueError as exc:
            stat.errors += 1
            log_errors.append(f"[Barang Masuk] baris {row_no}: {exc}")
            continue

        sig = (tgl, sid, kode_db.upper(), jumlah, round(harga_beli, 4))
        if seen_counts[sig] < existing_counts[sig]:
            seen_counts[sig] += 1
            stat.skipped += 1
            continue

        seen_counts[sig] += 1
        subtotal = round(jumlah * harga_beli, 2)
        groups[(tgl, sid)].append((kode_db, jumlah, harga_beli, subtotal))

    # Insert header + detail secara chunked (tidak menyentuh barang.stok)
    detail_batch: list[tuple[int, str, int, float, float]] = []

    def flush_details() -> None:
        if not detail_batch:
            return
        cur.executemany(
            """
            INSERT INTO detail_barang_masuk
                (id_barang_masuk, kode_barang, jumlah, harga_beli, subtotal)
            VALUES (%s, %s, %s, %s, %s)
            """,
            detail_batch,
        )
        if not dry_run:
            conn.commit()
        detail_batch.clear()

    for (tgl, sid), items in groups.items():
        total_biaya = round(sum(it[3] for it in items), 2)
        cur.execute(
            """
            INSERT INTO barang_masuk (id_supplier, id_pengguna, tanggal_masuk, total_biaya)
            VALUES (%s, %s, %s, %s)
            """,
            (sid, admin_id, tgl, total_biaya),
        )
        id_bm = cur.lastrowid
        for kode_db, jumlah, harga_beli, subtotal in items:
            detail_batch.append((id_bm, kode_db, jumlah, harga_beli, subtotal))
            stat.inserted += 1
            if len(detail_batch) >= chunk_size:
                flush_details()

    flush_details()
    if not dry_run and groups:
        conn.commit()
    stat.catatan = f"{len(groups)} header transaksi baru" if groups else "0 header baru"
    return stat


def impor_penjualan(
    conn,
    cur,
    ws,
    brg_map: dict[str, tuple[str, float]],
    kasir_id: int,
    log_errors: list[str],
    dry_run: bool,
    chunk_size: int,
) -> StatEntitas:
    """
    Impor histori Penjualan secara chunked tanpa memotong barang.stok maupun riwayat_stok.
    Deteksi duplikat menggunakan No Nota (penjualan.no_transaksi).
    """
    stat = StatEntitas("Penjualan")
    rows = read_sheet_dicts(ws, ("tanggal", "no nota", "kode", "nama barang", "jumlah"))
    stat.total = len(rows)

    cur.execute("SELECT no_transaksi FROM penjualan")
    existing_nota: set[str] = {clean_str(n) for (n,) in cur.fetchall() if clean_str(n)}

    nota_groups: dict[str, dict[str, Any]] = {}
    unik_nota_excel: set[str] = set()

    for row_no, r in rows:
        no_nota = clean_str(r["no nota"])
        kode_raw = clean_str(r["kode"])
        if not no_nota or not kode_raw:
            stat.errors += 1
            log_errors.append(f"[Penjualan] baris {row_no}: No Nota atau Kode kosong")
            continue
        if len(no_nota) > 20:
            stat.errors += 1
            log_errors.append(f"[Penjualan] baris {row_no}: No Nota '{no_nota}' melebihi 20 karakter")
            continue

        unik_nota_excel.add(no_nota)
        if no_nota in existing_nota:
            stat.skipped += 1
            continue

        brg_info = brg_map.get(kode_raw.upper())
        if brg_info is None:
            stat.errors += 1
            log_errors.append(f"[Penjualan] baris {row_no} ({no_nota}): Kode '{kode_raw}' tidak ditemukan")
            continue
        kode_db, harga_jual = brg_info

        try:
            tgl = parse_tanggal(r["tanggal"])
            jumlah = parse_int(r["jumlah"], min_val=1)
        except ValueError as exc:
            stat.errors += 1
            log_errors.append(f"[Penjualan] baris {row_no} ({no_nota}): {exc}")
            continue

        subtotal = round(jumlah * harga_jual, 2)
        if no_nota not in nota_groups:
            nota_groups[no_nota] = {"tanggal": tgl, "items": []}
        nota_groups[no_nota]["items"].append((kode_db, jumlah, harga_jual, subtotal))

    # Chunked batch insert per chunk_size header transaksi
    header_batch: list[tuple[Any, ...]] = []
    detail_batch: list[tuple[Any, ...]] = []
    nota_baru = 0

    def flush_penjualan() -> None:
        if not header_batch:
            return
        cur.executemany(
            """
            INSERT INTO penjualan
                (no_transaksi, id_pengguna, tanggal_transaksi, total_harga, uang_bayar, kembalian)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            header_batch,
        )
        cur.executemany(
            """
            INSERT INTO detail_penjualan
                (no_transaksi, kode_barang, jumlah, harga_jual, subtotal)
            VALUES (%s, %s, %s, %s, %s)
            """,
            detail_batch,
        )
        if not dry_run:
            conn.commit()
        header_batch.clear()
        detail_batch.clear()

    for no_nota, payload in nota_groups.items():
        items = payload["items"]
        if not items:
            continue
        total_harga = round(sum(it[3] for it in items), 2)
        header_batch.append((no_nota, kasir_id, payload["tanggal"], total_harga, total_harga, 0.0))
        nota_baru += 1
        for kode_db, jumlah, harga_jual, subtotal in items:
            detail_batch.append((no_nota, kode_db, jumlah, harga_jual, subtotal))
            stat.inserted += 1

        if len(header_batch) >= chunk_size:
            flush_penjualan()

    flush_penjualan()
    stat.catatan = f"{len(unik_nota_excel)} No Nota unik ({nota_baru} nota baru)"
    return stat


def cetak_ringkasan(stats: list[StatEntitas], log_errors: list[str], dry_run: bool, xlsx_path: Path) -> None:
    """Cetak tabel ringkasan hasil import dan daftar error jika ada."""
    mode = "DRY-RUN (TIDAK DISIMPAN KE DB)" if dry_run else "EKSEKUSI AKTUAL (COMMITTED)"
    print(f"\n=== HASIL IMPOR EXCEL SIPRO-BESI [{mode}] ===")
    print(f"Sumber file : {xlsx_path}")
    print("-" * 88)
    print(f"{'Entitas':<14} | {'Total Excel':>11} | {'Inserted':>10} | {'Skipped':>10} | {'Error':>7} | Catatan")
    print("-" * 88)
    for st in stats:
        print(
            f"{st.nama:<14} | {st.total:>11,} | {st.inserted:>10,} | {st.skipped:>10,} | {st.errors:>7,} | {st.catatan}"
        )
    print("-" * 88)

    if log_errors:
        maks_tampil = 30
        print(f"\n[LOG ERROR] Total {len(log_errors)} baris gagal dipetakan/validasi:")
        for msg in log_errors[:maks_tampil]:
            print(f"  - {msg}")
        if len(log_errors) > maks_tampil:
            print(f"  ... dan {len(log_errors) - maks_tampil} baris error lainnya.")
    else:
        print("\n[LOG ERROR] 0 error.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Impor idempotent dataset simulasi Excel ke database toko_fajar SIPRO-BESI."
    )
    parser.add_argument("file", nargs="?", default=None, help="Path ke file .xlsx (opsional)")
    parser.add_argument(
        "--dry-run",
        "--cek",
        action="store_true",
        dest="dry_run",
        help="Simulasi penuh dalam transaksi lalu rollback (tidak mengubah database).",
    )
    parser.add_argument(
        "--chunk",
        type=int,
        default=500,
        help="Ukuran batch insert per transaksi (default: 500).",
    )
    parser.add_argument(
        "--lengkap",
        action="store_true",
        help="Opsi kompatibilitas; impor selalu memproses seluruh sheet simulasi secara berurutan.",
    )
    args = parser.parse_args()

    if args.chunk < 1:
        sys.exit("ERROR: --chunk harus >= 1")

    xlsx_path = resolve_xlsx_path(args.file)
    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    log_errors: list[str] = []

    conn = get_db()
    conn.autocommit = False
    cur = conn.cursor()

    try:
        sheet_map = map_sheet_names(wb)
        admin_id, kasir_id = ambil_pengguna_default(cur)

        st_sup, sup_map = impor_supplier(
            conn, cur, wb[sheet_map["supplier"]], log_errors, args.dry_run
        )
        st_kat, st_sat, st_brg, brg_map = impor_kategori_satuan_barang(
            conn, cur, wb[sheet_map["barang"]], log_errors, args.dry_run, args.chunk
        )
        st_bm = impor_barang_masuk(
            conn,
            cur,
            wb[sheet_map["barang masuk"]],
            sup_map,
            brg_map,
            admin_id,
            log_errors,
            args.dry_run,
            args.chunk,
        )
        st_pj = impor_penjualan(
            conn,
            cur,
            wb[sheet_map["penjualan"]],
            brg_map,
            kasir_id,
            log_errors,
            args.dry_run,
            args.chunk,
        )

        if args.dry_run:
            conn.rollback()
        else:
            conn.commit()

        cetak_ringkasan([st_sup, st_kat, st_sat, st_brg, st_bm, st_pj], log_errors, args.dry_run, xlsx_path)
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()
        wb.close()


if __name__ == "__main__":
    main()
