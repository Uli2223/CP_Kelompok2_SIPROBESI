import os
import secrets
import socket
from pathlib import Path


def _kunci_rahasia():
    """Kunci sesi acak, dibuat sekali lalu disimpan di .secret_key."""
    berkas = Path(__file__).with_name(".secret_key")
    if not berkas.exists():
        berkas.write_text(secrets.token_hex(32))
    return berkas.read_text().strip()


def _port_mysql():
    """Pakai DB_PORT bila diisi; kalau tidak, cari MySQL di 3306 lalu 3307."""
    if os.environ.get("DB_PORT"):
        return int(os.environ["DB_PORT"])
    for port in (3306, 3307):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                return port
        except OSError:
            pass
    return 3306


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY") or _kunci_rahasia()
    DB = dict(
        host="127.0.0.1",
        port=_port_mysql(),
        user=os.environ.get("DB_USER", "root"),
        password=os.environ.get("DB_PASSWORD", ""),
        # Database utama toko.
        database=os.environ.get("DB_NAME", "toko_fajar"),
    )
