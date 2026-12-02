import sqlite3

con = sqlite3.connect("data/pricinghub.db")
for (name,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'"):
    print(f"== {name} ==")
    for row in con.execute(f"PRAGMA table_info({name})"):
        print(f"   {row[1]:22} {row[2]}")
    print()