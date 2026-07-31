import sqlite3

conn = sqlite3.connect('analyzer.db')
conn.execute('PRAGMA foreign_keys = ON;')

conn.execute(
    "INSERT OR IGNORE INTO labs (id, name, location) VALUES (?, ?, ?)",
    ('00000000-0000-0000-0000-000000000001', 'Main Hematology Lab', 'Floor 2, Wing A')
)
conn.execute(
    """INSERT OR IGNORE INTO analyzers 
       (id, lab_id, name, model, vendor, ip_address, port, connection_mode, protocol_type)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
    ('00000000-0000-0000-0000-000000000002',
     '00000000-0000-0000-0000-000000000001',
     'Meril CelQuant Edge - Lab 1',
     'CelQuant Edge', 'Meril',
     '192.168.0.16', 5800, 'client', 'raw')
)
conn.commit()

rows = conn.execute("SELECT id, name, status FROM analyzers").fetchall()
print("Analyzers in DB:")
for r in rows:
    print(f"  {r[0]} | {r[1]} | {r[2]}")

conn.close()
print("Done!")
