import os
from collections import defaultdict

import mysql.connector


def norm(name):
    return (name or "").strip().lower()


CALORIE_MAP = {
    "egg": 78,
    "chicken breast": 165,
    "paneer": 265,
    "milk": 103,
    "rice": 130,
    "oats": 389,
    "fish": 206,
    "almonds": 579,
    "tofu": 144,
    "yogurt": 61,
    "protein shake": 160,
    "biriyani": 2500,
}


conn = mysql.connector.connect(
    host=os.getenv("MYSQL_HOST", "localhost"),
    port=int(os.getenv("MYSQL_PORT", "3306")),
    user=os.getenv("MYSQL_USER", "root"),
    password=os.getenv("MYSQL_PASSWORD", "2006"),
    database=os.getenv("MYSQL_DATABASE", "diet_management"),
)
cur = conn.cursor(dictionary=True)

cur.execute("SELECT food_id, f_name, calories, proteins FROM food_items ORDER BY food_id")
foods = cur.fetchall()

groups = defaultdict(list)
for food in foods:
    groups[norm(food["f_name"])].append(food)

for _, rows in groups.items():
    if len(rows) <= 1:
        continue
    rows_sorted = sorted(
        rows,
        key=lambda r: (
            1 if int(r.get("calories") or 0) > 0 else 0,
            int(r.get("calories") or 0),
            float(r.get("proteins") or 0),
            -int(r["food_id"]),
        ),
        reverse=True,
    )
    keeper = rows_sorted[0]
    keeper_id = keeper["food_id"]

    for duplicate in rows_sorted[1:]:
        dup_id = duplicate["food_id"]
        cur.execute(
            """
            INSERT IGNORE INTO mealplan_food (plan_id, food_id)
            SELECT plan_id, %s FROM mealplan_food WHERE food_id = %s
            """,
            (keeper_id, dup_id),
        )
        cur.execute("DELETE FROM mealplan_food WHERE food_id = %s", (dup_id,))

        cur.execute(
            """
            INSERT IGNORE INTO dailylog_food (user_id, log_date, food_id)
            SELECT user_id, log_date, %s FROM dailylog_food WHERE food_id = %s
            """,
            (keeper_id, dup_id),
        )
        cur.execute("DELETE FROM dailylog_food WHERE food_id = %s", (dup_id,))
        cur.execute("DELETE FROM food_items WHERE food_id = %s", (dup_id,))

# enforce calories > 0
cur.execute("SELECT food_id, f_name, calories, proteins FROM food_items")
for food in cur.fetchall():
    calories = int(food.get("calories") or 0)
    if calories > 0:
        continue
    guessed = CALORIE_MAP.get(norm(food["f_name"]))
    if guessed is None:
        protein = float(food.get("proteins") or 0)
        guessed = max(int(round(protein * 4)), 50)
    cur.execute("UPDATE food_items SET calories = %s WHERE food_id = %s", (guessed, food["food_id"]))

conn.commit()
cur.execute("SELECT COUNT(*) AS c FROM food_items")
count = cur.fetchone()["c"]
print(f"Food cleanup complete. Unique foods now: {count}")

cur.close()
conn.close()
