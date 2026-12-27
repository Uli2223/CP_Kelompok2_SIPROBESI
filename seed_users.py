import bcrypt
from db import query, execute

USERS = [
    ("Kasir",   "Kasir",   "SIPROBESIKASIR", "kasir"),
    ("Admin",   "Admin",   "SIPROBESIADMIN", "admin"),
    ("Pemilik", "Pemilik", "SIPROBESIOWNER", "pemilik"),
]

for nama, username, pw, role in USERS:
    hashed = bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()
    ada = query("SELECT id FROM users WHERE username=%s", (username,), one=True)
    if ada:
        execute("UPDATE users SET nama=%s, password=%s, role=%s WHERE id=%s",
                (nama, hashed, role, ada["id"]))
    else:
        execute("INSERT INTO users (nama, username, password, role) VALUES (%s,%s,%s,%s)",
                (nama, username, hashed, role))
    print("OK:", username, "->", role)
