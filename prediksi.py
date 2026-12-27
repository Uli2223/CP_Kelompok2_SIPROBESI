"""Sprint 3: prediksi kebutuhan stok berbasis time-series (F11).

Alur (sesuai Scrum 3.5, 3.6, 3.9):
  1. Preprocessing  : penjualan harian -> total per MINGGU per barang, minggu kosong = 0,
                      minggu berjalan (belum selesai) tidak ikut, periode sebelum toko mulai mencatat dibuang.
  2. Pemodelan      : 4 model kandidat dicoba pada tiap barang:
                        - rata-rata bergerak 4 minggu
                        - exponential smoothing sederhana (alpha dipilih otomatis)
                        - regresi tren linear (scikit-learn LinearRegression)
                        - autoregresi lag 1-4 (scikit-learn Ridge)
  3. Pemilihan model: backtest rolling-origin dengan horizon yang sama seperti horizon prediksi; MAE terkecil dipakai.
  4. Akurasi        : 1 - WAPE = 1 - sum|aktual - prediksi| / sum(aktual) pada backtest tadi (dibatasi 0-100%).
  5. Hasil          : prediksi kebutuhan = jumlah prakiraan mingguan selama horizon, dibulatkan ke atas.
"""
import math
from datetime import date, timedelta

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression, Ridge

MIN_MINGGU = 8              # riwayat toko minimal (minggu) agar prediksi boleh dijalankan
MIN_MINGGU_BERJUALAN = 4    # barang harus terjual minimal di sekian minggu berbeda
AMBANG_TREN = 0.10          # +-10% terhadap rata-rata 4 minggu terakhir


# ----------------------------------------------------------------- preprocessing
def senin(d):
    return d - timedelta(days=d.weekday())


def akhir_minggu_selesai(hari=None):
    """Minggu (hari Minggu) terakhir yang sudah lengkap."""
    return senin(hari or date.today()) - timedelta(days=1)


def deret_mingguan(baris, penjualan_pertama, jumlah_minggu, hari=None):
    """baris: iterable of (tanggal, kode_barang, jumlah). Mengembalikan DataFrame (minggu x barang).
    penjualan_pertama: tanggal penjualan paling awal di seluruh toko (None jika belum ada)."""
    akhir = akhir_minggu_selesai(hari)
    awal_jendela = senin(akhir) - timedelta(weeks=jumlah_minggu - 1)
    if penjualan_pertama is None:
        return pd.DataFrame()
    awal = max(awal_jendela, senin(penjualan_pertama))
    if awal > senin(akhir):
        return pd.DataFrame()
    minggu = pd.date_range(awal, senin(akhir), freq="7D")
    df = pd.DataFrame(list(baris), columns=["tgl", "kode", "qty"])
    if df.empty:
        return pd.DataFrame(index=minggu)
    df["tgl"] = pd.to_datetime(df["tgl"])
    df = df[(df["tgl"] >= pd.Timestamp(awal)) & (df["tgl"] <= pd.Timestamp(akhir))]
    df["minggu"] = df["tgl"] - pd.to_timedelta(df["tgl"].dt.weekday, unit="D")
    pivot = df.pivot_table(index="minggu", columns="kode", values="qty", aggfunc="sum", fill_value=0)
    return pivot.reindex(minggu, fill_value=0).astype(float)


# ----------------------------------------------------------------- model kandidat
def f_rata(y, h):
    return np.full(h, float(np.mean(y[-4:])))


def f_ses(y, h):
    terbaik = None
    for a in (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9):
        level, sse = float(y[0]), 0.0
        for v in y[1:]:
            sse += (v - level) ** 2
            level = a * v + (1 - a) * level
        if terbaik is None or sse < terbaik[0]:
            terbaik = (sse, level)
    return np.full(h, terbaik[1])


def f_tren(y, h):
    y = np.asarray(y[-26:], dtype=float)
    t = np.arange(len(y)).reshape(-1, 1)
    m = LinearRegression().fit(t, y)
    depan = np.arange(len(y), len(y) + h).reshape(-1, 1)
    return np.maximum(m.predict(depan), 0.0)


def f_lag(y, h, p=4):
    if len(y) < p + 4:
        return None
    X = np.array([y[i - p:i] for i in range(p, len(y))])
    m = Ridge(alpha=1.0).fit(X, y[p:])
    riwayat, hasil = list(y[-p:]), []
    for _ in range(h):
        v = max(0.0, float(m.predict(np.array(riwayat[-p:]).reshape(1, -1))[0]))
        hasil.append(v)
        riwayat.append(v)
    return np.array(hasil)


MODEL = {
    "Rata-rata bergerak 4 minggu": f_rata,
    "Exponential smoothing": f_ses,
    "Regresi tren linear": f_tren,
    "Autoregresi (Ridge, lag 4)": f_lag,
}


def backtest(y, fn, k, h):
    """Rolling-origin: pada k titik awal terakhir, ramal h minggu ke depan lalu bandingkan dengan kenyataan.
    Horizon uji sama dengan horizon yang dipakai, supaya model dipilih untuk tugas yang sebenarnya."""
    galat, aktual = [], []
    for o in range(len(y) - h - k + 1, len(y) - h + 1):
        if o < 4:
            return None                              # data latih terlalu sedikit
        f = fn(y[:o], h)
        if f is None:
            return None
        galat.extend(np.abs(y[o:o + h] - f))
        aktual.extend(y[o:o + h])
    return np.array(galat), np.array(aktual)


def pilih_jendela_uji(n, horizon):
    """Tentukan (k, h_uji) untuk rolling-origin backtest secara adil.

    - Utamakan h_uji == horizon selama fold pertama masih punya >= 4 minggu latih (n >= horizon + 5).
    - Jika riwayat cukup untuk f_lag (min 8 minggu latih) dengan minimal 2 fold uji (n >= h_uji + 9),
      batasi k agar ke-4 model dibandingkan pada titik fold yang sama persis.
    """
    if n >= horizon + 5:
        h_uji = horizon
    else:
        h_uji = min(horizon, max(1, n // 4))
    k_raw = min(4, max(2, n - h_uji - 3))
    if n - h_uji - 7 >= 2:
        k = max(2, min(k_raw, n - h_uji - 7))
    else:
        k = k_raw
    return k, h_uji


def prediksi_barang(y, horizon):
    """y: array penjualan mingguan. Mengembalikan dict hasil atau None bila data tidak cukup."""
    y = np.asarray(y, dtype=float)
    n = len(y)
    if n < MIN_MINGGU or np.count_nonzero(y) < MIN_MINGGU_BERJUALAN:
        return None
    k, h_uji = pilih_jendela_uji(n, horizon)
    kandidat, model_dilewati = [], []
    for nama, fn in MODEL.items():
        bt = backtest(y, fn, k, h_uji)
        if bt is None:
            model_dilewati.append(nama)
            continue
        galat, aktual = bt
        kandidat.append((float(galat.mean()), nama, fn, galat, aktual))
    if not kandidat:
        return None
    kandidat.sort(key=lambda x: x[0])           # urutan stabil: seri MAE sama -> model lebih sederhana (urutan MODEL)
    mae, nama, fn, galat, aktual = kandidat[0]
    ramalan_raw = np.maximum(np.asarray(fn(y, horizon), dtype=float), 0.0)
    ramalan_bulat = [round(float(v), 2) for v in ramalan_raw]
    jumlah_aktual = float(aktual.sum())
    akurasi = None if jumlah_aktual == 0 else float(min(1.0, max(0.0, 1.0 - galat.sum() / jumlah_aktual)))
    dasar = float(np.mean(y[-4:]))
    rata_ramalan = float(np.mean(ramalan_bulat))
    if dasar > 0 and rata_ramalan > dasar * (1 + AMBANG_TREN):
        tren = "meningkat"
    elif dasar > 0 and rata_ramalan < dasar * (1 - AMBANG_TREN):
        tren = "menurun"
    else:
        tren = "stabil"
    return {
        "model": nama, "mae": mae, "akurasi": akurasi,
        "horizon": int(horizon), "uji_titik": int(len(aktual)), "uji_k": int(k), "uji_horizon": int(h_uji),
        "horizon_disesuaikan": bool(h_uji != horizon),
        "model_dilewati": model_dilewati,
        "ramalan": ramalan_bulat,
        # Pembulatan ke atas dihitung dari nilai yang ditampilkan di grafik agar selalu konsisten.
        "total": int(math.ceil(sum(ramalan_bulat) - 1e-9)),
        "rata_4_minggu": round(dasar, 2), "tren": tren,
    }


def deteksi_anomali_data(df, ambang_turun=0.70):
    """Deteksi penurunan tajam volume transaksi pada minggu lengkap terakhir (mis. data terpotong di tengah minggu)."""
    if df.empty or len(df) < 6:
        return None
    seri = df.sum(axis=1).astype(float)
    baseline = float(np.median(seri.iloc[:-2].values))
    if baseline <= 0:
        return None
    terakhir_val = float(seri.iloc[-1])
    terakhir_tgl = df.index[-1].date()
    penurunan = (baseline - terakhir_val) / baseline
    if penurunan >= ambang_turun:
        return {
            "minggu_terakhir": terakhir_tgl.strftime("%d/%m/%Y"),
            "akhir_minggu": (terakhir_tgl + timedelta(days=6)).strftime("%d/%m/%Y"),
            "volume_terakhir": int(round(terakhir_val)),
            "median_normal": int(round(baseline)),
            "penurunan_pct": int(round(penurunan * 100)),
        }
    return None


# ----------------------------------------------------------------- menjalankan untuk banyak barang
def jalankan(df, horizon, info_barang):
    """df: hasil deret_mingguan. info_barang: {kode: {'nama','stok','satuan'}}.
    Mengembalikan (hasil, ringkasan)."""
    hasil, tidak_cukup = [], 0
    if df.empty:
        return [], {"dianalisis": 0, "meningkat": 0, "stabil": 0, "menurun": 0, "perlu": 0,
                    "tidak_cukup": 0, "minggu": 0}
    label = [d.strftime("%d/%m") for d in df.index]
    label_depan = [(df.index[-1] + timedelta(weeks=i + 1)).strftime("%d/%m") for i in range(horizon)]
    for kode in df.columns:
        y = df[kode].values
        if y.sum() == 0:
            continue
        r = prediksi_barang(y, horizon)
        if r is None:
            tidak_cukup += 1
            continue
        b = info_barang.get(kode, {"nama": kode, "stok": 0, "satuan": ""})
        r.update({
            "kode": kode, "nama": b["nama"], "stok": int(b["stok"]), "satuan": b["satuan"],
            "kekurangan": max(0, r["total"] - int(b["stok"])),
            "perlu": r["total"] > int(b["stok"]),
            "riwayat": [int(v) for v in y], "label": label, "label_depan": label_depan,
        })
        hasil.append(r)
    hasil.sort(key=lambda r: (-r["kekurangan"], -r["total"], r["nama"]))
    ringkasan = {
        "dianalisis": len(hasil),
        "meningkat": sum(r["tren"] == "meningkat" for r in hasil),
        "stabil": sum(r["tren"] == "stabil" for r in hasil),
        "menurun": sum(r["tren"] == "menurun" for r in hasil),
        "perlu": sum(r["perlu"] for r in hasil),
        "tidak_cukup": tidak_cukup,
        "minggu": len(df),
    }
    return hasil, ringkasan
