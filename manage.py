"""One-time initialization and administrative commands."""

import argparse
import getpass
import os
from pathlib import Path
import re
import secrets


def configure():
    if Path(".env").exists() or Path(".judge.env").exists():
        raise SystemExit("Configuration exists. Preserve those files.")
    token = secrets.token_hex(32)
    for filename, content in [
        (
            ".env",
            f"CAMPUSRANK_SECRET={secrets.token_hex(32)}\nEXAMHUB_ENV=development\nJUDGE_URL=http://127.0.0.1:8791\n",
        ),
        (".judge.env", ""),
    ]:
        with open(
            os.open(filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
        ) as f:
            f.write(content + "JUDGE_TOKEN=" + token + "\n")
    print("Created private local configuration. Do not share either environment file.")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["configure", "init", "admin", "bank", "recover"])
    cmd = p.parse_args().command
    if cmd == "configure":
        return configure()
    from app.db import get_db, close_db, init_db, now_iso, new_id, _using_pg

    if os.getenv("EXAMHUB_ENV") == "production" and not _using_pg():
        raise SystemExit("Production requires PostgreSQL")
    try:
        if cmd == "init":
            init_db()
        elif cmd == "bank":
            from app.seed import seed_database

            seed_database()
        elif cmd == "admin":
            from app.auth import hash_password

            db = get_db()
            if db.execute("SELECT id FROM users WHERE role='ADMIN'").fetchone():
                raise SystemExit("An administrator already exists.")
            email = input("Administrator email: ").strip().lower()
            password = getpass.getpass("Choose password (12 to 128 characters): ")
            if (
                not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
                or not 12 <= len(password) <= 128
                or password != getpass.getpass("Confirm password: ")
            ):
                raise SystemExit("Invalid email, length or password confirmation.")
            db.execute(
                "INSERT INTO users(id,name,email,password_hash,role,created_at) VALUES (?,?,?,?,'ADMIN',?)",
                (
                    new_id("usr"),
                    "Exam Administrator",
                    email,
                    hash_password(password),
                    now_iso(),
                ),
            )
            db.commit()
        else:
            from app.routes.api import sweep

            sweep()
        print("Completed:", cmd)
    finally:
        close_db()


if __name__ == "__main__":
    main()
