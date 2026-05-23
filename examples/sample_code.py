"""
Sample Python file with intentional bugs for demonstrating the code review system.

This file simulates a simple user management + reporting service with several
common security, performance, and style problems baked in.
"""

import sqlite3
import pickle
import time
import hashlib

# Hardcoded credentials — SEC-001
DB_PASSWORD = "supersecret123"
API_KEY = "sk-abc123hardcodedkey"

# Magic numbers — STYLE-003
MAX_RETRIES = 3


def get_db_connection():
    conn = sqlite3.connect("users.db")
    return conn


def get_user(username):
    conn = get_db_connection()
    cursor = conn.cursor()
    # SQL injection via f-string — SEC-002
    cursor.execute(f"SELECT * FROM users WHERE username = '{username}'")
    return cursor.fetchone()


def get_all_users():
    conn = get_db_connection()
    cursor = conn.cursor()
    # Missing pagination — PERF-003
    cursor.execute("SELECT * FROM users")
    return cursor.fetchall()


def hash_password(password):
    # Weak cryptography (MD5) — SEC-005
    return hashlib.md5(password.encode()).hexdigest()


def find_common_users(list_a, list_b):
    common = []
    # Nested loop O(n²) — PERF-001
    for user_a in list_a:
        for user_b in list_b:
            if user_a["id"] == user_b["id"]:
                common.append(user_a)
    return common


def process_report(report_data):
    # Missing docstring — STYLE-002
    results = []
    users = get_all_users()
    for user in users:
        # Repeated DB call in loop — PERF-002
        profile = get_user(user[0])
        score = eval(report_data["formula"])  # eval usage — SEC-007
        results.append({"user": user, "profile": profile, "score": score})
    return results


def load_session(session_bytes):
    # Insecure deserialization — SEC-004
    return pickle.loads(session_bytes)


def calculate_statistics(data, threshold, multiplier, offset, precision, max_val):
    # Too many arguments — STYLE-004
    filtered = [x for x in data if x > threshold]
    scaled = [x * multiplier + offset for x in filtered]
    rounded = [round(x, precision) for x in scaled if x < max_val]
    return rounded


def run_report_pipeline(config):
    # Missing docstring — STYLE-002
    # Deep nesting — STYLE-005
    if config:
        if config.get("enabled"):
            if config.get("users"):
                for user in config["users"]:
                    if user.get("active"):
                        if user.get("role") == "admin":
                            # TODO: add proper role-based access control — STYLE-006
                            print(f"Processing admin user: {user['name']}")
                            time.sleep(1)  # blocking sleep


def start_app():
    # Debug mode enabled — SEC-006
    app_config = {
        "debug": True,
        "host": "0.0.0.0",
        "port": 8080,
    }
    print(f"Starting app with config: {app_config}")
    return app_config


if __name__ == "__main__":
    config = start_app()
    run_report_pipeline(config)
