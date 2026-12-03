import sqlite3
from pathlib import Path

from ngoab.config.settings import settings
from ngoab.auth.auth_service import AuthService

def main() -> None:
    auth = AuthService()
    username = settings.DEFAULT_ADMIN_USERNAME.strip()
    password = settings.DEFAULT_ADMIN_PASSWORD.strip()

    if not username or not password:
        raise ValueError("Missing admin credentials")

    hashed_password = auth.hash_password(password)
    db_path = Path(auth.db.db_path)

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO users (username, password_hash, role)
            VALUES (?, ?, 'admin')
            ON CONFLICT(username) DO UPDATE SET
                password_hash = excluded.password_hash,
                role = 'admin'
            """,
            (username, hashed_password),
        )
        conn.commit()

    print(f"Admin user '{username}' created or updated in {db_path.resolve()}")


if __name__ == "__main__":
    main()
