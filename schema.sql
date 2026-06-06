CREATE DATABASE IF NOT EXISTS diet_management;
USE diet_management;

CREATE TABLE IF NOT EXISTS user (
    user_id INT AUTO_INCREMENT PRIMARY KEY,
    u_name VARCHAR(100) NOT NULL,
    phone_no VARCHAR(20) NOT NULL,
    dob DATE NOT NULL,
    plan_id INT NULL
);

CREATE TABLE IF NOT EXISTS food_items (
    food_id INT AUTO_INCREMENT PRIMARY KEY,
    f_name VARCHAR(100) NOT NULL,
    calories INT NOT NULL,
    proteins DECIMAL(6,2) NOT NULL
);

CREATE TABLE IF NOT EXISTS goal_template (
    goal_id INT AUTO_INCREMENT PRIMARY KEY,
    goal_name VARCHAR(50) NOT NULL UNIQUE,
    target_calories INT NOT NULL,
    target_protein DECIMAL(6,2) NOT NULL,
    notes VARCHAR(255) NULL
);

CREATE TABLE IF NOT EXISTS meal_plan (
    plan_id INT AUTO_INCREMENT PRIMARY KEY,
    p_name VARCHAR(100) NOT NULL,
    goal VARCHAR(50) NOT NULL,
    goal_id INT NULL,
    FOREIGN KEY (goal_id) REFERENCES goal_template(goal_id)
);

CREATE TABLE IF NOT EXISTS mealplan_food (
    plan_id INT NOT NULL,
    food_id INT NOT NULL,
    PRIMARY KEY (plan_id, food_id),
    FOREIGN KEY (plan_id) REFERENCES meal_plan(plan_id) ON DELETE CASCADE,
    FOREIGN KEY (food_id) REFERENCES food_items(food_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS daily_log (
    log_id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    log_date DATE NOT NULL,
    total_cal INT DEFAULT 0,
    FOREIGN KEY (user_id) REFERENCES user(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS dailylog_food (
    log_id INT NOT NULL,
    food_id INT NOT NULL,
    PRIMARY KEY (log_id, food_id),
    FOREIGN KEY (log_id) REFERENCES daily_log(log_id) ON DELETE CASCADE,
    FOREIGN KEY (food_id) REFERENCES food_items(food_id) ON DELETE CASCADE
);

INSERT IGNORE INTO goal_template (goal_name, target_calories, target_protein, notes) VALUES
('Weight Loss', 1800, 120, 'Moderate calorie deficit with high protein'),
('Muscle Gain', 2800, 160, 'Calorie surplus and high protein'),
('Weight Gain', 3000, 120, 'Healthy surplus for mass gain'),
('Maintenance', 2200, 100, 'Maintain current weight');
