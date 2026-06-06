# Diet Management System (Local)

Local Flask + MySQL web app for user-first diet tracking.

## Project Status (Current Position)

- App now follows this flow: **register -> login -> choose plan -> track daily foods**.
- Tracking is user-owned (not admin-operated).
- `adi` admin account is monitor/cleanup only (not linked to personal daily tracking).
- Dashboard shows target vs consumed vs remaining calories/protein.
- Warnings are shown when target calories/protein are exceeded.
- UI refreshed with modern multi-color palette inspired by nutrition dashboards, smooth transitions, and animated interactions.
- Existing DB compatibility is handled automatically:
  - `daily_log` uses (`user_id`, `log_date`) as log identity.
  - `meal_plan` joins goals using `meal_plan.goal = goal_template.goal_name`.
  - `food_items.calories` is auto-added on app start if missing.

## Implemented Features

- User registration (`/register`) with username/password.
- User login (`/login`) with account-based auth (`app_auth`).
- Admin login (`adi / 2006`) opens admin dashboard only.
- Theme switcher with two modes: light and dark.
- Plan selection (`/choose-plan`) from predefined goal-based plans.
- Plan selection now auto-fills sensible target values if a plan has missing/invalid targets.
- Modern dashboard includes weekly calorie trend chart.
- Dashboard includes circular progress rings for daily calorie/protein completion.
- Dashboard chart labels are generated in Python date format to avoid SQL format issues.
- App shell now uses sidebar + content layout closer to modern nutrition dashboard references.
- Profile page (`/profile`) for height, weight, age, activity, health level, notes, and BMI.
- Food catalog page (`/foods`) to add foods with calories/protein.
- Food creation enforces calories > 0 and prevents duplicate names.
- Daily tracker (`/logs`) for adding foods eaten today.
- Daily tracker supports `Other (type manually)` to add custom food name + calories + protein inline.
- Auto-summed daily calories and protein from selected foods.
- Remaining intake calculation:
  - `remaining calories = target - consumed`
  - `remaining protein = target - consumed`
- Over-intake warning messages for calories/protein.
- Admin utility account `adi / 2006` remains available for cleanup only.
- Fallback target mapping prevents `0 cal / 0 protein` plan displays.

## Tech Stack

- Frontend: HTML, CSS, Jinja templates
- Backend: Python + Flask
- Database: MySQL
- Python libs:
  - `Flask`
  - `mysql-connector-python`
  - `python-dotenv` (optional at runtime; app has fallback)

## Folder Map

- `app.py` - Flask routes and application logic
- `db.py` - MySQL connection and query helpers
- `cleanup_foods.py` - utility to merge duplicate foods and fix zero-calorie rows
- `schema.sql` - DB schema + seed data for goal templates
- `requirements.txt` - Python dependencies
- `.env.example` - sample environment configuration
- `templates/` - all HTML pages
- `static/styles.css` - application styling

## Database Design Summary

Main tables and relationships:

- `user`: profile data, selected plan via `plan_id`
- `app_auth`: login credentials and role, maps to `user_id`
- `goal_template`: predefined targets (calories/protein)
- `meal_plan`: plan name + goal label (linked by goal text)
- `food_items`: food list with calories and proteins
- `daily_log`: daily summary row for each (`user_id`, `log_date`)
- `dailylog_food`: foods consumed per day for each user

## Local Setup

1. Ensure MySQL is running.
2. Create DB and tables:
   - Run `schema.sql` in MySQL Workbench or CLI.
3. Create and activate virtual environment:
   - `python -m venv .venv`
   - PowerShell: `.venv\Scripts\Activate.ps1`
4. Install dependencies:
   - `pip install -r requirements.txt`
5. Configure environment:
   - Copy `.env.example` to `.env`
   - Edit DB values if your setup differs
6. Start app:
   - `python app.py`
7. Open browser:
   - `http://127.0.0.1:5000`
8. Optional one-time data cleanup for old duplicates:
   - `python cleanup_foods.py`
9. UI customization:
   - Visual design and transitions are controlled from `static/styles.css`.

## Environment Variables

Use `.env` (copy from `.env.example`):

- `MYSQL_HOST=localhost`
- `MYSQL_PORT=3306`
- `MYSQL_USER=root`
- `MYSQL_PASSWORD=2006`
- `MYSQL_DATABASE=diet_management`
- `FLASK_SECRET_KEY=change-this-secret`
- `APP_PASSWORD=2006`

`APP_PASSWORD` is used as the default seed password for new accounts.

## Troubleshooting

- Error: `ModuleNotFoundError: No module named 'dotenv'`
  - Make sure you run from activated venv:
    - `.venv\Scripts\Activate.ps1`
    - `python -m pip install -r requirements.txt`
  - Verify interpreter:
    - `python -c "import sys; print(sys.executable)"`
  - App now has fallback and can run even without `python-dotenv`.

- MySQL connection error
  - Check `MYSQL_*` values in `.env`
  - Confirm MySQL service is running
  - Confirm `diet_management` DB exists (run `schema.sql`)

- Error: `Unknown column 'mp.goal_id' in 'on clause'`
  - Your DB likely has no `meal_plan.goal_id` column.
  - App now joins goals using `meal_plan.goal = goal_template.goal_name`.

- Error: `Unknown column 'dl.log_id' in 'field list'`
  - Your DB likely identifies logs by (`user_id`, `log_date`) instead of `log_id`.
  - App routes and queries now use this composite key for logs.

- Error: `Unknown column 'fi.calories' in 'field list'`
  - App now checks `information_schema.columns` and adds `food_items.calories` only if missing.
  - Restart `python app.py` and retry.

- Error: `Unknown column 'fi.proteins' in 'field list'`
  - Your DB may have a legacy typo column like `protiens` or `protein`.
  - App now auto-creates canonical `food_items.proteins` and backfills from legacy columns on startup.
  - Restart `python app.py` and retry.

- Error: `Column 'user_id' cannot be null` during dashboard load
  - This can happen if logging in with an admin account that has no linked user profile.
  - App now routes admin to an admin dashboard and blocks user-tracker pages for admin.

- Duplicate foods and zero-calorie foods in old data
  - Run `python cleanup_foods.py`.
  - It merges duplicate names safely (updates log/plan references) and fills missing calories.

## Suggested Next Enhancements

- Quantity/serving support per selected food.
- Edit/delete foods from today's log.
- Weekly/monthly analytics page with trends.
- Password reset and profile edit pages.

## Handoff Notes For Any AI/Developer

If continuing this project, start here:

1. Read `app.py` setup helpers: `ensure_setup`, `get_user_profile`, `refresh_total_calories`.
2. Review user journey routes:
   - `/register`
   - `/login`
   - `/choose-plan`
   - `/logs`
   - `/dashboard`
3. Confirm DB contains `goal_template` rows and user can select a plan.
4. Confirm tracker updates remaining calories/protein and warnings correctly.
5. Confirm custom "Other" food entry path works in `/logs`.
6. Add quantity support as first high-value extension.

Current objective completed: **user-first MVP with account signup/login, goal plan selection, and daily intake tracking with remaining target warnings**.
