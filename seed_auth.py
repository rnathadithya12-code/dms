import os

import mysql.connector
from werkzeug.security import generate_password_hash


def sanitize_username(name, user_id):
    base = "".join(ch for ch in (name or "").strip().lower() if ch.isalnum()) or f"user{user_id}"
    return base


conn = mysql.connector.connect(
    host=os.getenv("MYSQL_HOST", "localhost"),
    port=int(os.getenv("MYSQL_PORT", "3306")),
    user=os.getenv("MYSQL_USER", "root"),
    password=os.getenv("MYSQL_PASSWORD", "2006"),
    database=os.getenv("MYSQL_DATABASE", "diet_management"),
)
cur = conn.cursor(dictionary=True)

cur.execute(
    """
    CREATE TABLE IF NOT EXISTS app_auth (
        auth_id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NULL,
        username VARCHAR(60) NOT NULL UNIQUE,
        password_hash VARCHAR(255) NOT NULL,
        role VARCHAR(20) NOT NULL DEFAULT 'user',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """
)

password_hash = generate_password_hash(os.getenv("APP_PASSWORD", "2006"))

cur.execute("SELECT auth_id FROM app_auth WHERE username = %s", ("adi",))
if not cur.fetchone():
    cur.execute(
        "INSERT INTO app_auth (user_id, username, password_hash, role) VALUES (%s, %s, %s, %s)",
        (None, "adi", password_hash, "admin"),
    )

cur.execute("SELECT user_id, u_name FROM user")
for row in cur.fetchall():
    cur.execute("SELECT auth_id FROM app_auth WHERE user_id = %s", (row["user_id"],))
    if cur.fetchone():
        continue
    username = sanitize_username(row["u_name"], row["user_id"])
    cur.execute("SELECT auth_id FROM app_auth WHERE username = %s", (username,))
    if cur.fetchone():
        username = f"{username}{row['user_id']}"
    cur.execute(
        "INSERT INTO app_auth (user_id, username, password_hash, role) VALUES (%s, %s, %s, %s)",
        (row["user_id"], username, password_hash, "user"),
    )

conn.commit()
cur.execute("SELECT username, role, user_id FROM app_auth ORDER BY role DESC, username")
for row in cur.fetchall():
    print(f"{row['username']} ({row['role']}) -> user_id={row['user_id']}")

cur.close()
conn.close()
