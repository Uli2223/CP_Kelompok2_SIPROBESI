"""UJI AKURASI PREDIKSI STOK (hold-out / backtest).

Cara kerja: N minggu penjualan paling baru "disembunyikan". Model hanya diberi data sebelum itu,
disuruh meramal N minggu tersebut, lalu hasil ramalan dibandingkan dengan penjualan yang SEBENARNYA terjadi.
Sebagai pembanding dipakai metode naif: "rata-rata 4 minggu terakhir dianggap terus berlanjut".
Model yang bagus seharusnya lebih akurat daripada metode naif.

Letakkan file ini di folder project (sejajar app.py), lalu jalankan:

  python cek_prediksi.py                    -> sembunyikan 4 minggu, riwayat 26 minggu
  python cek_prediksi.py --uji=2            -> sembunyikan 2 minggu
  python cek_prediksi.py --uji=4 --riwayat=52

Hasil: tampil di layar dan disimpan ke hasil_cek_prediksi.xlsx (Ringkasan, Per Barang, Detail Mingguan).
Tidak mengubah database sama sekali (hanya membaca).
"""
import sys
from datetime import date, timedelta

import numpy as np
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment

import prediksi as pm
from db import query


def opsi(nama, bawaan):
    for a in sys.argv[1:]:
        if a.startswith(f"--{nama}="):
            return int(a.split("=")[1])
    return bawaan


def tren_dari(rata_ramalan_atau_aktual, dasar):
    if dasar > 0 and rata_ramalan_atau_aktual > dasar * (1 + pm.AMBANG_TREN):
        return "meningkat"
    if dasar > 0 and rata_ramalan_atau_aktual < dasar * (1 - pm.AMBANG_TREN):
        return "menurun"
    return "stabil"


def persen(x):
    return None if x is None else round(x * 100, 1)


def main():
    uji, riw = opsi("uji", 4), opsi("riwayat", 26)
    pertama = query("SELECT MIN(tanggal_transaksi) AS t FROM penjualan", one=True)["t"]
    if pertama is None:
        sys.exit("Belum ada transaksi penjualan. Import dulu data_transaksi_contoh.sql atau isi transaksi.")
    hari_acuan = date.today()
    akhir = pm.akhir_minggu_selesai(hari_acuan)
    awal = pm.senin(akhir) - timedelta(weeks=riw - 1)
    baris = [(r["tgl"], r["kode"], float(r["qty"])) for r in query(
        """SELECT p.tanggal_transaksi AS tgl, d.kode_barang AS kode, SUM(d.jumlah) AS qty
           FROM detail_penjualan d JOIN penjualan p ON p.no_transaksi = d.no_transaksi
           WHERE p.tanggal_transaksi >= %s AND p.tanggal_transaksi <= %s
           GROUP BY p.tanggal_transaksi, d.kode_barang""", (awal, akhir))]
    df = pm.deret_mingguan(baris, pertama, riw, hari=hari_acuan)
    anomali = pm.deteksi_anomali_data(df)
    if anomali:
        print(f"[PERINGATAN DATA] Volume minggu {anomali['minggu_terakhir']}..{anomali['akhir_minggu']} "
              f"turun {anomali['penurunan_pct']}% ({anomali['volume_terakhir']} vs median {anomali['median_normal']}).")
    butuh = pm.MIN_MINGGU + uji
    if len(df) < butuh:
        sys.exit(f"Riwayat penjualan baru {len(df)} minggu lengkap; uji ini butuh minimal {butuh} minggu "
                 f"({pm.MIN_MINGGU} untuk melatih + {uji} untuk diuji). Kecilkan --uji atau tambah data.")

    latih, tes = df.iloc[:-uji], df.iloc[-uji:]
    nama = {r["kode_barang"]: r["nama_barang"] for r in query("SELECT kode_barang, nama_barang FROM barang")}
    label_uji = [d.strftime("%d/%m/%Y") for d in tes.index]

    hasil, detail = [], []
    for kode in df.columns:
        y = latih[kode].values
        if y.sum() == 0:
            continue
        r = pm.prediksi_barang(y, uji)
        if r is None:
            continue
        aktual = tes[kode].values.astype(float)
        ramal = np.array(r["ramalan"], dtype=float)
        naif_mgg = float(np.mean(y[-4:]))
        naif = np.full(uji, naif_mgg)
        akt_total, pred_total, naif_total = float(aktual.sum()), float(ramal.sum()), naif_mgg * uji
        hasil.append({
            "kode": kode, "nama": nama.get(kode, kode), "model": r["model"],
            "aktual": akt_total, "prediksi": pred_total, "naif": naif_total,
            "selisih": pred_total - akt_total,
            "galat_pct": None if akt_total == 0 else abs(pred_total - akt_total) / akt_total,
            "abs_model": float(np.abs(aktual - ramal).sum()), "abs_naif": float(np.abs(aktual - naif).sum()),
            "tren_pred": r["tren"], "tren_aktual": tren_dari(float(aktual.mean()), r["rata_4_minggu"]),
            "akurasi_internal": r["akurasi"],
        })
        for i in range(uji):
            detail.append((kode, nama.get(kode, kode), label_uji[i], aktual[i], round(float(ramal[i]), 2), round(naif_mgg, 2)))

    if not hasil:
        sys.exit("Tidak ada barang dengan riwayat cukup untuk diuji.")

    sum_akt = sum(h["aktual"] for h in hasil)
    abs_m, abs_n = sum(h["abs_model"] for h in hasil), sum(h["abs_naif"] for h in hasil)
    wape_m = abs_m / sum_akt if sum_akt else None
    wape_n = abs_n / sum_akt if sum_akt else None
    wape_total = (sum(abs(h["selisih"]) for h in hasil) / sum_akt) if sum_akt else None
    bias = (sum(h["prediksi"] for h in hasil) - sum_akt) / sum_akt if sum_akt else None
    lebih_baik = sum(h["abs_model"] < h["abs_naif"] for h in hasil)
    sama = sum(h["abs_model"] == h["abs_naif"] for h in hasil)
    tren_cocok = sum(h["tren_pred"] == h["tren_aktual"] for h in hasil)
    n = len(hasil)

    if wape_m is None:
        nilai = "tidak dapat dinilai (tidak ada penjualan pada periode uji)"
    elif wape_m < 0.20:
        nilai = "SANGAT BAIK (galat < 20%)"
    elif wape_m < 0.40:
        nilai = "CUKUP BAIK (galat 20-40%, wajar untuk penjualan mingguan per barang)"
    else:
        nilai = "LEMAH (galat > 40%): tambah riwayat penjualan atau cek kualitas datanya"

    ringkasan = [
        ("Minggu riwayat dipakai", len(df)),
        ("Minggu untuk melatih", len(latih)),
        ("Minggu disembunyikan (diuji)", uji),
        ("Periode uji", f"{label_uji[0]} s/d minggu {label_uji[-1]}"),
        ("Jumlah barang diuji", n),
        ("WAPE model (mingguan, makin kecil makin baik)", f"{persen(wape_m)}%"),
        ("WAPE metode naif pembanding", f"{persen(wape_n)}%"),
        ("Akurasi model = 100% - WAPE", f"{max(0, 100 - persen(wape_m)):.1f}%" if wape_m is not None else "-"),
        ("WAPE total per barang selama periode uji", f"{persen(wape_total)}%"),
        ("Bias (+ = cenderung kelebihan prediksi)", f"{persen(bias)}%"),
        ("Barang yang model-nya lebih baik dari naif", f"{lebih_baik} dari {n} ({lebih_baik / n * 100:.0f}%)"),
        ("Barang yang hasilnya sama dengan naif", sama),
        ("Tren prediksi sesuai kenyataan", f"{tren_cocok} dari {n} ({tren_cocok / n * 100:.0f}%)"),
        ("Penilaian", nilai),
    ]

    print("\n=== UJI AKURASI PREDIKSI (hold-out) ===")
    for k, v in ringkasan:
        print(f"{k:<52}: {v}")
    print("\n10 barang dengan selisih terbesar:")
    print(f"{'Kode':<14}{'Barang':<26}{'Aktual':>8}{'Prediksi':>10}{'Naif':>8}{'Selisih':>9}")
    for h in sorted(hasil, key=lambda x: -abs(x["selisih"]))[:10]:
        print(f"{h['kode'][:13]:<14}{h['nama'][:25]:<26}{h['aktual']:>8.0f}{h['prediksi']:>10.1f}{h['naif']:>8.1f}{h['selisih']:>9.1f}")

    wb = openpyxl.Workbook()
    kepala = PatternFill("solid", fgColor="14213D")

    def tulis(ws, judul, baris):
        ws.append(judul)
        for c in ws[1]:
            c.font, c.fill, c.alignment = Font(bold=True, color="FFFFFF"), kepala, Alignment(wrap_text=True, vertical="center")
        for b in baris:
            ws.append(b)
        for kol in ws.columns:
            ws.column_dimensions[kol[0].column_letter].width = min(48, max(12, max(len(str(c.value or "")) for c in kol) + 2))
        ws.freeze_panes = "A2"

    ws = wb.active
    ws.title = "Ringkasan"
    tulis(ws, ["Ukuran", "Nilai"], ringkasan)
    ws2 = wb.create_sheet("Per Barang")
    tulis(ws2, ["Kode", "Barang", "Model dipilih", "Aktual (total)", "Prediksi (total)", "Naif (total)", "Selisih (prediksi-aktual)",
                "Galat %", "Model lebih baik dari naif?", "Tren prediksi", "Tren sebenarnya", "Akurasi internal aplikasi %"],
          [[h["kode"], h["nama"], h["model"], h["aktual"], round(h["prediksi"], 1), round(h["naif"], 1), round(h["selisih"], 1),
            persen(h["galat_pct"]), "Ya" if h["abs_model"] < h["abs_naif"] else ("Sama" if h["abs_model"] == h["abs_naif"] else "Tidak"),
            h["tren_pred"], h["tren_aktual"], persen(h["akurasi_internal"])]
           for h in sorted(hasil, key=lambda x: -abs(x["selisih"]))])
    ws3 = wb.create_sheet("Detail Mingguan")
    tulis(ws3, ["Kode", "Barang", "Minggu (Senin)", "Aktual", "Prediksi model", "Prediksi naif"], detail)
    wb.save("hasil_cek_prediksi.xlsx")
    print("\nTersimpan: hasil_cek_prediksi.xlsx  (sheet: Ringkasan, Per Barang, Detail Mingguan)")


if __name__ == "__main__":
    main()
