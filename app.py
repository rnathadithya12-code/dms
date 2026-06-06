import os
from datetime import date

from flask import Flask, flash, redirect, render_template, request, session, url_for
from mysql.connector import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from db import execute_commit, fetch_all, fetch_one

try:
    from dotenv import load_dotenv

    load_dotenv()
except ModuleNotFoundError:
    pass

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "dev-secret")
DEFAULT_ACCOUNT_PASSWORD = os.getenv("APP_PASSWORD", "2006")
SETUP_READY = False


def is_logged_in():
    return bool(session.get("logged_in"))


def current_user_id():
    return session.get("user_id")


def is_admin():
    return session.get("role") == "admin"


@app.context_processor
def inject_theme():
    return {"theme_mode": session.get("theme_mode", "light")}


def infer_targets(goal_text, plan_name=""):
    text = f"{goal_text or ''} {plan_name or ''}".lower()
    if "muscle" in text or "high protein" in text:
        return 2800, 160.0
    if "weight loss" in text or "fat" in text or "keto" in text or "cut" in text:
        return 1800, 120.0
    if "weight gain" in text or "bulk" in text:
        return 3000, 120.0
    if "maint" in text or "balanced" in text:
        return 2200, 100.0
    return 2200, 100.0


def ensure_setup():
    execute_commit(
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
    execute_commit(
        """
        CREATE TABLE IF NOT EXISTS user_profile (
            user_id INT PRIMARY KEY,
            height_cm DECIMAL(6,2) NULL,
            weight_kg DECIMAL(6,2) NULL,
            age INT NULL,
            gender VARCHAR(20) NULL,
            activity_level VARCHAR(40) NULL,
            health_level VARCHAR(40) NULL,
            medical_notes VARCHAR(255) NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES user(user_id) ON DELETE CASCADE
        )
        """
    )
    # Add calories support if missing so target-vs-intake works (MySQL-version safe).
    column_exists = fetch_one(
        """
        SELECT COUNT(*) AS c
        FROM information_schema.columns
        WHERE table_schema = %s AND table_name = 'food_items' AND column_name = 'calories'
        """,
        (os.getenv("MYSQL_DATABASE", "diet_management"),),
    )
    if not column_exists or int(column_exists["c"]) == 0:
        execute_commit("ALTER TABLE food_items ADD COLUMN calories INT NOT NULL DEFAULT 0")

    # Ensure canonical protein column exists, and migrate from legacy typo columns if needed.
    protein_col_exists = fetch_one(
        """
        SELECT COUNT(*) AS c
        FROM information_schema.columns
        WHERE table_schema = %s AND table_name = 'food_items' AND column_name = 'proteins'
        """,
        (os.getenv("MYSQL_DATABASE", "diet_management"),),
    )
    if not protein_col_exists or int(protein_col_exists["c"]) == 0:
        execute_commit("ALTER TABLE food_items ADD COLUMN proteins DECIMAL(6,2) NOT NULL DEFAULT 0")

    legacy_protiens_exists = fetch_one(
        """
        SELECT COUNT(*) AS c
        FROM information_schema.columns
        WHERE table_schema = %s AND table_name = 'food_items' AND column_name = 'protiens'
        """,
        (os.getenv("MYSQL_DATABASE", "diet_management"),),
    )
    if legacy_protiens_exists and int(legacy_protiens_exists["c"]) > 0:
        execute_commit(
            """
            UPDATE food_items
            SET proteins = CASE
                WHEN proteins IS NULL OR proteins = 0 THEN COALESCE(protiens, 0)
                ELSE proteins
            END
            """
        )

    legacy_protein_exists = fetch_one(
        """
        SELECT COUNT(*) AS c
        FROM information_schema.columns
        WHERE table_schema = %s AND table_name = 'food_items' AND column_name = 'protein'
        """,
        (os.getenv("MYSQL_DATABASE", "diet_management"),),
    )
    if legacy_protein_exists and int(legacy_protein_exists["c"]) > 0:
        execute_commit(
            """
            UPDATE food_items
            SET proteins = CASE
                WHEN proteins IS NULL OR proteins = 0 THEN COALESCE(protein, 0)
                ELSE proteins
            END
            """
        )

    admin = fetch_one("SELECT auth_id FROM app_auth WHERE username = %s", ("adi",))
    if not admin:
        execute_commit(
            "INSERT INTO app_auth (user_id, username, password_hash, role) VALUES (%s, %s, %s, %s)",
            (None, "adi", generate_password_hash(DEFAULT_ACCOUNT_PASSWORD), "admin"),
        )

    goals = fetch_all("SELECT goal_name FROM goal_template")
    for goal in goals:
        existing = fetch_one("SELECT plan_id FROM meal_plan WHERE goal = %s LIMIT 1", (goal["goal_name"],))
        if not existing:
            execute_commit(
                "INSERT INTO meal_plan (p_name, goal) VALUES (%s, %s)",
                (f"{goal['goal_name']} Default Plan", goal["goal_name"]),
            )


@app.before_request
def protect_routes():
    global SETUP_READY
    if not SETUP_READY:
        ensure_setup()
        SETUP_READY = True
    allowed = {"login", "register", "static"}
    if request.endpoint in allowed:
        return
    if not is_logged_in():
        return redirect(url_for("login"))


def get_user_profile(user_id):
    profile = fetch_one(
        """
        SELECT u.user_id, u.u_name, u.plan_id, mp.goal, gt.target_calories, gt.target_protein,
               up.height_cm, up.weight_kg, up.age, up.gender, up.activity_level, up.health_level, up.medical_notes
        FROM user u
        LEFT JOIN meal_plan mp ON mp.plan_id = u.plan_id
        LEFT JOIN goal_template gt ON gt.goal_name = mp.goal
        LEFT JOIN user_profile up ON up.user_id = u.user_id
        WHERE u.user_id = %s
        """,
        (user_id,),
    )
    if profile:
        cal = profile.get("target_calories")
        protein = profile.get("target_protein")
        if cal is None or float(protein or 0) == 0:
            inferred_cal, inferred_protein = infer_targets(profile.get("goal"))
            profile["target_calories"] = inferred_cal
            profile["target_protein"] = inferred_protein
    return profile


def bmi_value(height_cm, weight_kg):
    if not height_cm or not weight_kg or float(height_cm) <= 0:
        return None
    h = float(height_cm) / 100.0
    return round(float(weight_kg) / (h * h), 2)


def ensure_today_log(user_id, log_date):
    exists = fetch_one(
        "SELECT user_id FROM daily_log WHERE user_id = %s AND log_date = %s",
        (user_id, log_date),
    )
    if not exists:
        execute_commit(
            "INSERT INTO daily_log (user_id, log_date, total_cal) VALUES (%s, %s, 0)",
            (user_id, log_date),
        )


def refresh_total_calories(user_id, log_date):
    row = fetch_one(
        """
        SELECT COALESCE(SUM(fi.calories), 0) AS c_total
        FROM dailylog_food dlf
        JOIN food_items fi ON fi.food_id = dlf.food_id
        WHERE dlf.user_id = %s AND dlf.log_date = %s
        """,
        (user_id, log_date),
    )
    execute_commit(
        "UPDATE daily_log SET total_cal = %s WHERE user_id = %s AND log_date = %s",
        ((row["c_total"] if row else 0), user_id, log_date),
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")
        full_name = request.form.get("u_name", "").strip()
        phone = request.form.get("phone_no", "").strip()
        dob = request.form.get("dob", "")

        if not username or not password or not full_name or not phone or not dob:
            flash("Please fill all fields.")
            return redirect(url_for("register"))

        existing = fetch_one("SELECT auth_id FROM app_auth WHERE username = %s", (username,))
        if existing:
            flash("Username already exists. Choose another one.")
            return redirect(url_for("register"))

        execute_commit(
            "INSERT INTO user (u_name, phone_no, dob, plan_id) VALUES (%s, %s, %s, %s)",
            (full_name, phone, dob, None),
        )
        user_row = fetch_one("SELECT user_id FROM user ORDER BY user_id DESC LIMIT 1")
        execute_commit(
            "INSERT INTO app_auth (user_id, username, password_hash, role) VALUES (%s, %s, %s, %s)",
            (user_row["user_id"], username, generate_password_hash(password), "user"),
        )
        flash("Account created. Please login.")
        return redirect(url_for("login"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")
        auth_row = fetch_one(
            "SELECT user_id, username, password_hash, role FROM app_auth WHERE username = %s",
            (username,),
        )
        if auth_row and check_password_hash(auth_row["password_hash"], password):
            session["logged_in"] = True
            session["username"] = auth_row["username"]
            session["role"] = auth_row["role"]
            session["user_id"] = auth_row["user_id"]
            return redirect(url_for("dashboard"))
        flash("Invalid username or password.")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/theme/<mode>")
def set_theme(mode):
    session["theme_mode"] = "dark" if mode == "dark" else "light"
    return redirect(request.referrer or url_for("dashboard"))


@app.route("/")
@app.route("/dashboard")
def dashboard():
    if is_admin():
        user_count = fetch_one("SELECT COUNT(*) AS c FROM user")["c"]
        food_count = fetch_one("SELECT COUNT(*) AS c FROM food_items")["c"]
        logs_today = fetch_one("SELECT COUNT(*) AS c FROM daily_log WHERE log_date = CURDATE()")["c"]
        return render_template(
            "dashboard.html",
            admin_mode=True,
            session_user=session.get("username"),
            user_count=user_count,
            food_count=food_count,
            logs_today=logs_today,
        )

    user_id = current_user_id()
    if user_id is None:
        flash("Your account is not linked to a user profile. Please register a user account.")
        return redirect(url_for("logout"))
    profile = get_user_profile(user_id)
    today = str(date.today())
    ensure_today_log(user_id, today)
    refresh_total_calories(user_id, today)

    totals = fetch_one(
        """
        SELECT COALESCE(SUM(fi.calories), 0) AS cal, COALESCE(SUM(fi.proteins), 0) AS protein
        FROM dailylog_food dlf
        JOIN food_items fi ON fi.food_id = dlf.food_id
        WHERE dlf.user_id = %s AND dlf.log_date = %s
        """,
        (user_id, today),
    )
    consumed_cal = totals["cal"] if totals else 0
    consumed_protein = float(totals["protein"] if totals else 0)
    target_cal = profile["target_calories"] if profile and profile["target_calories"] is not None else 0
    target_protein = float(
        profile["target_protein"] if profile and profile["target_protein"] is not None else 0
    )
    bmi = bmi_value(profile.get("height_cm"), profile.get("weight_kg")) if profile else None
    weekly = fetch_all(
        """
        SELECT log_date, total_cal
        FROM daily_log
        WHERE user_id = %s
        ORDER BY log_date DESC
        LIMIT 7
        """,
        (user_id,),
    )
    weekly = list(reversed(weekly))
    weekly_labels = [row["log_date"].strftime("%d-%b") if row.get("log_date") else "" for row in weekly]
    weekly_values = [int(row["total_cal"] or 0) for row in weekly]

    remaining_cal = max(target_cal - consumed_cal, 0)
    remaining_protein = max(target_protein - consumed_protein, 0)
    over_cal_amount = max(consumed_cal - target_cal, 0) if target_cal > 0 else 0
    over_protein_amount = max(consumed_protein - target_protein, 0) if target_protein > 0 else 0
    calorie_progress = min(int((consumed_cal / target_cal) * 100), 100) if target_cal > 0 else 0
    protein_progress = min(int((consumed_protein / target_protein) * 100), 100) if target_protein > 0 else 0

    return render_template(
        "dashboard.html",
        profile=profile,
        today=today,
        consumed_cal=consumed_cal,
        consumed_protein=consumed_protein,
        target_cal=target_cal,
        target_protein=target_protein,
        remaining_cal=remaining_cal,
        remaining_protein=remaining_protein,
        over_cal_amount=over_cal_amount,
        over_protein_amount=over_protein_amount,
        calorie_progress=calorie_progress,
        protein_progress=protein_progress,
        over_cal=target_cal > 0 and consumed_cal > target_cal,
        over_protein=target_protein > 0 and consumed_protein > target_protein,
        session_user=session.get("username"),
        bmi=bmi,
        weekly_labels=weekly_labels,
        weekly_values=weekly_values,
    )


@app.route("/profile", methods=["GET", "POST"])
def profile():
    if is_admin():
        flash("Admin account does not have a personal profile.")
        return redirect(url_for("dashboard"))
    user_id = current_user_id()
    if user_id is None:
        flash("Please login with a user account.")
        return redirect(url_for("logout"))
    if request.method == "POST":
        height_cm = request.form.get("height_cm") or None
        weight_kg = request.form.get("weight_kg") or None
        age = request.form.get("age") or None
        gender = request.form.get("gender") or None
        activity_level = request.form.get("activity_level") or None
        health_level = request.form.get("health_level") or None
        medical_notes = request.form.get("medical_notes") or None

        existing = fetch_one("SELECT user_id FROM user_profile WHERE user_id = %s", (user_id,))
        if existing:
            execute_commit(
                """
                UPDATE user_profile
                SET height_cm=%s, weight_kg=%s, age=%s, gender=%s, activity_level=%s, health_level=%s, medical_notes=%s
                WHERE user_id=%s
                """,
                (height_cm, weight_kg, age, gender, activity_level, health_level, medical_notes, user_id),
            )
        else:
            execute_commit(
                """
                INSERT INTO user_profile (user_id, height_cm, weight_kg, age, gender, activity_level, health_level, medical_notes)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                (user_id, height_cm, weight_kg, age, gender, activity_level, health_level, medical_notes),
            )
        flash("Profile updated.")
        return redirect(url_for("profile"))

    profile_row = get_user_profile(user_id)
    return render_template("profile.html", profile=profile_row, bmi=bmi_value(profile_row.get("height_cm"), profile_row.get("weight_kg")))


@app.route("/choose-plan", methods=["GET", "POST"])
def choose_plan():
    if is_admin():
        flash("Admin account does not use personal plan tracking.")
        return redirect(url_for("dashboard"))
    user_id = current_user_id()
    if user_id is None:
        flash("Please login with a user account.")
        return redirect(url_for("logout"))
    if request.method == "POST":
        plan_id = request.form.get("plan_id")
        execute_commit("UPDATE user SET plan_id = %s WHERE user_id = %s", (plan_id, user_id))
        flash("Plan selected successfully.")
        return redirect(url_for("dashboard"))

    plans = fetch_all(
        """
        SELECT mp.plan_id, mp.p_name, mp.goal, gt.target_calories, gt.target_protein, gt.notes
        FROM meal_plan mp
        LEFT JOIN goal_template gt ON gt.goal_name = mp.goal
        ORDER BY mp.p_name
        """
    )
    for plan in plans:
        cal = plan.get("target_calories")
        protein = plan.get("target_protein")
        if cal is None or float(protein or 0) == 0:
            inferred_cal, inferred_protein = infer_targets(plan.get("goal"), plan.get("p_name"))
            plan["target_calories"] = inferred_cal
            plan["target_protein"] = inferred_protein
            if not plan.get("notes"):
                plan["notes"] = "Auto-estimated from goal/plan name"
    profile = get_user_profile(user_id)
    return render_template("choose_plan.html", plans=plans, profile=profile)


@app.route("/foods", methods=["GET", "POST"])
def foods():
    if is_admin():
        flash("Admin account is for cleanup/monitoring. Use a user account to track data.")
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        f_name = (request.form.get("f_name") or "").strip()
        calories = int(request.form.get("calories") or 0)
        proteins = float(request.form.get("proteins") or 0)

        if not f_name:
            flash("Food name is required.")
            return redirect(url_for("foods"))
        if calories <= 0:
            flash("Calories must be greater than 0.")
            return redirect(url_for("foods"))
        if proteins < 0:
            flash("Protein cannot be negative.")
            return redirect(url_for("foods"))

        existing = fetch_one(
            "SELECT food_id, calories, proteins FROM food_items WHERE LOWER(TRIM(f_name)) = LOWER(TRIM(%s)) LIMIT 1",
            (f_name,),
        )
        if existing:
            execute_commit(
                "UPDATE food_items SET calories = %s, proteins = %s WHERE food_id = %s",
                (calories, proteins, existing["food_id"]),
            )
            flash("Food already existed; updated calories/protein.")
            return redirect(url_for("foods"))

        execute_commit(
            "INSERT INTO food_items (f_name, calories, proteins) VALUES (%s, %s, %s)",
            (f_name, calories, proteins),
        )
        flash("Food item added.")
        return redirect(url_for("foods"))

    foods_data = fetch_all("SELECT food_id, f_name, calories, proteins FROM food_items ORDER BY f_name")
    return render_template("foods.html", foods=foods_data)


@app.route("/logs", methods=["GET", "POST"])
def logs():
    if is_admin():
        flash("Admin account does not have personal daily logs.")
        return redirect(url_for("dashboard"))
    user_id = current_user_id()
    if user_id is None:
        flash("Please login with a user account.")
        return redirect(url_for("logout"))
    today = str(date.today())
    ensure_today_log(user_id, today)

    if request.method == "POST":
        food_id = request.form.get("food_id")
        custom_name = request.form.get("custom_f_name", "").strip()
        custom_calories = request.form.get("custom_calories", "0").strip() or "0"
        custom_proteins = request.form.get("custom_proteins", "0").strip() or "0"

        if food_id == "__other__":
            if not custom_name:
                flash("Please enter custom food name.")
                return redirect(url_for("logs"))
            if int(float(custom_calories)) <= 0:
                flash("Custom food calories must be greater than 0.")
                return redirect(url_for("logs"))
            if float(custom_proteins) < 0:
                flash("Custom food protein cannot be negative.")
                return redirect(url_for("logs"))

            existing_custom = fetch_one(
                "SELECT food_id FROM food_items WHERE LOWER(TRIM(f_name)) = LOWER(TRIM(%s)) LIMIT 1",
                (custom_name,),
            )
            if existing_custom:
                food_id = existing_custom["food_id"]
                execute_commit(
                    "UPDATE food_items SET calories = %s, proteins = %s WHERE food_id = %s",
                    (int(float(custom_calories)), float(custom_proteins), food_id),
                )
            else:
                food_id = execute_commit(
                    "INSERT INTO food_items (f_name, calories, proteins) VALUES (%s, %s, %s)",
                    (custom_name, int(float(custom_calories)), float(custom_proteins)),
                )

        try:
            execute_commit(
                "INSERT INTO dailylog_food (user_id, log_date, food_id) VALUES (%s, %s, %s)",
                (user_id, today, food_id),
            )
            refresh_total_calories(user_id, today)
            flash("Food added for today.")
        except IntegrityError:
            flash("Food already added for today.")
        return redirect(url_for("logs"))

    profile = get_user_profile(user_id)
    foods_data = fetch_all("SELECT food_id, f_name FROM food_items ORDER BY f_name")
    selected_foods = fetch_all(
        """
        SELECT fi.f_name, fi.calories, fi.proteins
        FROM dailylog_food dlf
        JOIN food_items fi ON fi.food_id = dlf.food_id
        WHERE dlf.user_id = %s AND dlf.log_date = %s
        ORDER BY fi.f_name
        """,
        (user_id, today),
    )
    totals = fetch_one(
        """
        SELECT COALESCE(SUM(fi.calories), 0) AS cal, COALESCE(SUM(fi.proteins), 0) AS protein
        FROM dailylog_food dlf
        JOIN food_items fi ON fi.food_id = dlf.food_id
        WHERE dlf.user_id = %s AND dlf.log_date = %s
        """,
        (user_id, today),
    )
    consumed_cal = totals["cal"] if totals else 0
    consumed_protein = float(totals["protein"] if totals else 0)
    target_cal = profile["target_calories"] if profile and profile["target_calories"] is not None else 0
    target_protein = float(
        profile["target_protein"] if profile and profile["target_protein"] is not None else 0
    )
    remaining_cal = max(target_cal - consumed_cal, 0)
    remaining_protein = max(target_protein - consumed_protein, 0)
    over_cal_amount = max(consumed_cal - target_cal, 0) if target_cal > 0 else 0
    over_protein_amount = max(consumed_protein - target_protein, 0) if target_protein > 0 else 0

    return render_template(
        "logs.html",
        today=today,
        foods=foods_data,
        selected_foods=selected_foods,
        consumed_cal=consumed_cal,
        consumed_protein=consumed_protein,
        target_cal=target_cal,
        target_protein=target_protein,
        remaining_cal=remaining_cal,
        remaining_protein=remaining_protein,
        over_cal_amount=over_cal_amount,
        over_protein_amount=over_protein_amount,
        over_cal=target_cal > 0 and consumed_cal > target_cal,
        over_protein=target_protein > 0 and consumed_protein > target_protein,
    )


@app.post("/admin/cleanup")
def admin_cleanup():
    if session.get("role") != "admin":
        flash("Only admin can run cleanup.")
        return redirect(url_for("dashboard"))
    execute_commit("DELETE FROM dailylog_food")
    execute_commit("DELETE FROM daily_log")
    flash("Cleanup completed.")
    return redirect(url_for("dashboard"))


if __name__ == "__main__":
    app.run(debug=True)
