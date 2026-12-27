import re, sys

sumber = sys.argv[1]
sql = open(sumber, encoding="utf-8-sig").read()
views = set(re.findall(r"VIEW\s+`([^`]+)`", sql))

def tambah_drop(m):
    nama = m.group(1)
    drop = f"DROP TABLE IF EXISTS `{nama}`;\n"
    if nama in views:
        drop += f"DROP VIEW IF EXISTS `{nama}`;\n"
    return drop + m.group(0)

sql = re.sub(r"^CREATE TABLE (?:IF NOT EXISTS )?`([^`]+)`", tambah_drop, sql, flags=re.M)

with open("import_replace.sql", "w", encoding="utf-8") as f:
    f.write("SET FOREIGN_KEY_CHECKS=0;\n" + sql + "\nSET FOREIGN_KEY_CHECKS=1;\n")
print("Selesai: import_replace.sql")