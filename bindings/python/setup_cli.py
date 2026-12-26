#!/usr/bin/env python3
"""CLI setup for Molcajete: initializes SQLite DB, admin user, and mandatory TOTP."""

import argparse
import getpass
import time
from pathlib import Path

from auth import generate_totp_secret, hash_password, init_db, totp_uri


def main():
    ap = argparse.ArgumentParser(description="Molcajete first-time CLI setup")
    ap.add_argument("--db", default="molcajete.db", help="Path to SQLite database")
    ap.add_argument("--admin", default="admin", help="Initial admin username")
    args = ap.parse_args()

    db_path = Path(args.db).resolve()
    con = init_db(db_path)

    password = getpass.getpass(f"Password for {args.admin}: ")
    confirm = getpass.getpass("Confirm password: ")
    if not password or password != confirm:
        raise SystemExit("Error: passwords do not match or are empty.")

    now = int(time.time())
    con.execute("INSERT OR IGNORE INTO companies (id, name, created_at) VALUES (1, 'Default Company', ?)", (now,))
    con.execute(
        "INSERT OR IGNORE INTO datacenters (id, company_id, name, location) VALUES (1, 1, 'Default Datacenter', 'local')"
    )

    secret = generate_totp_secret()
    pw_hash = hash_password(password)
    con.execute(
        "INSERT OR REPLACE INTO users (username, password_hash, totp_secret, role, company_id, enabled, created_at) "
        "VALUES (?, ?, ?, 'admin', 1, 1, ?)",
        (args.admin, pw_hash, secret, now),
    )
    con.commit()
    con.close()

    print(f"\nInitialized SQLite DB: {db_path}")
    print(f"Admin user '{args.admin}' created with mandatory TOTP.")
    print(f"TOTP Secret: {secret}")
    print(f"OTPAuth URI: {totp_uri(args.admin, secret)}")


if __name__ == "__main__":
    main()
