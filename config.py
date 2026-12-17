"""Central configuration for the College Management System."""
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
DB_PATH = os.path.join(INSTANCE_DIR, "college.db")
SECRET_FILE = os.path.join(INSTANCE_DIR, "secret.key")

COLLEGE_NAME = "MULUND COLLEGE OF COMMARCE"

# Exam structure: (name, max marks). Totals to 100 per course.
EXAMS = [("Unit Test 1", 25), ("Unit Test 2", 25), ("Final Exam", 50)]

MIN_ATTENDANCE = 75          # % required; below this a warning is shown
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]


def get_secret_key():
    """Use SECRET_KEY env var, else a random key persisted in instance/."""
    env = os.environ.get("SECRET_KEY")
    if env:
        return env
    os.makedirs(INSTANCE_DIR, exist_ok=True)
    if not os.path.exists(SECRET_FILE):
        with open(SECRET_FILE, "wb") as f:
            f.write(os.urandom(32))
    with open(SECRET_FILE, "rb") as f:
        return f.read()
