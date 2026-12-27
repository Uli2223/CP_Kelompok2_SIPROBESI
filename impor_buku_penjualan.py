"""
Impor idempotent buku penjualan fisik Toko Besi Fajar Baru
(DATA_PENJUALAN_TB_FAJAR_BARU.xlsx) ke tabel additive buku_penjualan_fajar.

Tidak mengubah tabel penjualan kasir, detail_penjualan, barang.stok, maupun riwayat_stok.

Pemakaian:
  python impor_buku_penjualan.py --dry-run
  python impor_buku_penjualan.py
  python impor_buku_penjualan.py DATA_PENJUALAN_TB_FAJAR_BARU.xlsx --chunk 500
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from skema_buku_penjualan import pastikan_skema_buku_penjualan
from services_buku_penjualan import impor_file_buku_penjualan

DEFAULT_FILE = Path("DATA_PENJUALAN_TB_FAJAR_BARU.xlsx")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Impor idempotent DATA_PENJUALAN_TB_FAJAR_BARU.xlsx ke buku_penjualan_fajar."
    )
    parser.add_argument("file", nargs="?", default=str(DEFAULT_FILE), help="Path file Excel (.xlsx)")
    parser.add_argument("--dry-run", "--cek", action="store_true", dest="dry_run",
                        help="Simulasi penuh dalam transaksi lalu rollback.")
    parser.add_argument("--chunk", type=int, default=500, help="Ukuran batch insert (default: 500).")
    args = parser.parse_args()

    path = Path(args.file)
    if not path.is_file():
        sys.exit(f"ERROR: File Excel tidak ditemukan: {path}")

    pastikan_skema_buku_penjualan()
    hasil = impor_file_buku_penjualan(
        path,
        sumber_file=path.name,
        dry_run=args.dry_run,
        chunk_size=max(1, args.chunk),
    )

    mode = "DRY-RUN (TIDAK DISIMPAN)" if args.dry_run else "EKSEKUSI AKTUAL (COMMITTED)"
    print(f"\n=== IMPOR BUKU PENJUALAN TB FAJAR BARU [{mode}] ===")
    print(f"Sumber file : {path}")
    print(f"Total baris : {hasil['total']:,}")
    print(f"Inserted    : {hasil['inserted']:,}")
    print(f"Skipped     : {hasil['skipped']:,} (duplikat fingerprint)")
    print(f"Error       : {hasil['errors']:,}")
    print(f"Nota baru   : {hasil['nota_baru']:,}")
    print(f"Omzet baru  : Rp {hasil['omzet_baru']:,.0f}".replace(",", "."))
    if hasil["log_errors"]:
        print("\n[LOG ERROR]")
        for msg in hasil["log_errors"][:20]:
            print(" -", msg)
        sys.exit(1)


if __name__ == "__main__":
    main()
