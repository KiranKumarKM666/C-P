"""Fill the database with DUMMY data for development. Run: python -m app.seed"""
import datetime as dt
import os
import random

from .auth import hash_password
from .database import Base, SessionLocal, engine
from .models import (
    Attendance, ClassSession, Course, CourseOffering, GuardianLink, Mark,
    PolicySetting, Student, TimetableSlot, User,
)

NAMES = ["Asha Rao", "Bharat Kumar", "Chitra Nair", "Deepak Shetty", "Esha Patil",
         "Farhan Khan", "Gita Hegde", "Harsh Verma", "Isha Menon", "Jayant Gowda",
         "Kavya Reddy", "Lokesh Naik"]


def main():
    if os.getenv("SEED_DEMO_DATA", "").strip().lower() not in ("1", "true", "yes"):
        raise RuntimeError("Demo seeding is disabled. Set SEED_DEMO_DATA=true only in an isolated development database.")
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    random.seed(7)
    admin = User(name="Dr. HOD", email="hod@college.edu", role="admin",
                 password_hash=hash_password("admin123"))
    fac = User(name="Prof. Meera", email="meera@college.edu", role="faculty",
               password_hash=hash_password("faculty123"))
    fac2 = User(name="Prof. Ravi", email="ravi@college.edu", role="faculty",
                password_hash=hash_password("faculty123"))
    stu = User(name="Asha Rao", email="asha@college.edu", role="student",
               password_hash=hash_password("student123"))
    db.add_all([admin, fac, fac2, stu])
    db.flush()
    c1 = Course(course_name="Data Structures", course_code="CS301", semester=3, faculty_id=fac.user_id)
    c2 = Course(course_name="Database Systems", course_code="CS302", semester=3, faculty_id=fac2.user_id)
    db.add_all([c1, c2])
    db.flush()

    # Attendance habits: first students good, some borderline, some poor
    habits = [0.95, 0.9, 0.8, 0.6, 0.97, 0.7, 0.88, 0.5, 0.92, 0.82, 0.99, 0.65]
    score_level = [0.8, 0.75, 0.6, 0.3, 0.9, 0.35, 0.7, 0.25, 0.85, 0.55, 0.95, 0.45]
    days = []
    d = dt.date.today()
    while len(days) < 20:
        d -= dt.timedelta(days=1)
        if d.weekday() < 5:
            days.append(d)
    for i, nm in enumerate(NAMES):
        stu_email = "asha@college.edu" if i == 0 else f"{nm.split()[0].lower()}@college.edu"
        s = Student(usn=f"1XX23CS{i + 1:03d}", name=nm, course_id=c1.course_id, email=stu_email)
        db.add(s)
        if i > 0 and not db.query(User).filter(User.email == stu_email).first():
            db.add(User(name=nm, email=stu_email, password_hash=hash_password("student123"), role="student"))
        db.flush()
        for day in days:
            db.add(Attendance(student_id=s.student_id, course_id=c1.course_id, date=day,
                              status="Present" if random.random() < habits[i] else "Absent"))
        for j, (an, mx) in enumerate([("Quiz 1", 10), ("Internal Test 1", 25), ("Assignment 1", 10)]):
            lvl = score_level[i]
            if i == 6 and j == 2:  # sudden drop example
                lvl = 0.2
            obtained = round(min(mx, max(0, mx * (lvl + random.uniform(-0.1, 0.1)))), 1)
            db.add(Mark(student_id=s.student_id, course_id=c1.course_id, assessment_name=an,
                        max_marks=mx, marks_obtained=obtained, is_absent=False))
    # Populate CS302 (c2) with a synthetic demo cohort so both courses start ready
    from .routers.courses import DEMO_STUDENTS
    for idx_demo, (usn_d, nm_d) in enumerate(DEMO_STUDENTS[:10]):
        d_email = f"{usn_d.lower()}@student.college.edu"
        sd = Student(usn=usn_d, name=nm_d, course_id=c2.course_id, email=d_email)
        db.add(sd)
        if not db.query(User).filter(User.email == d_email).first():
            db.add(User(name=nm_d, email=d_email, password_hash=hash_password("student123"), role="student"))
        db.flush()
        for day in days[:5]:
            db.add(Attendance(student_id=sd.student_id, course_id=c2.course_id, date=day,
                              status="Present" if (idx_demo + day.day) % 4 != 0 else "Absent"))
    db.flush()
    # Seed Phase 1-4 Offerings, Policy, 8-period Timetable & Sample Guardians for immediate demo loop
    off1 = CourseOffering(course_id=c1.course_id, department="CSE", term="2026-Odd", section="A",
                          faculty_id=fac.user_id, policy_version="v1.0", lab_attendance_rule="single_session")
    off2 = CourseOffering(course_id=c2.course_id, department="CSE", term="2026-Odd", section="A",
                          faculty_id=fac2.user_id, policy_version="v1.0", lab_attendance_rule="single_session")
    db.add_all([off1, off2])
    db.add(PolicySetting(department="CSE", version="v1.0", source_doc="Phase 0 Institutional Decision Record",
                         effective_date=dt.date(2026, 8, 1), min_attendance_pct=75.0, cie_cutoff_pct=40.0,
                         late_weight=1.0, on_duty_counts=True, excused_in_denominator=False,
                         same_day_lock_hour=23, status="Effective"))
    db.flush()
    today = dt.date.today()
    for wd in range(5):
        db.add(TimetableSlot(offering_id=off1.offering_id, weekday=wd, period_start=2, period_end=2,
                             room="CSE-204", default_faculty_id=fac.user_id, is_lab=False))
        db.add(TimetableSlot(offering_id=off2.offering_id, weekday=wd, period_start=4, period_end=4,
                             room="CSE-108", default_faculty_id=fac2.user_id, is_lab=False))
    db.add(ClassSession(offering_id=off1.offering_id, date=today, period_start=2, period_end=2,
                        actual_faculty_id=fac.user_id, is_lab=False, status="Open", policy_version="v1.0"))
    first_two = db.query(Student).filter(Student.course_id == c1.course_id).order_by(Student.usn).limit(2).all()
    for idx, st_row in enumerate(first_two, 1):
        db.add(GuardianLink(student_id=st_row.student_id, guardian_name=f"Guardian of {st_row.name.split()[0]}",
                            relationship_type="Parent", phone=f"+91980000010{idx}", verified=True,
                            opt_in=True, opt_in_source="seeded_demo_consent", digest_mode="eod_digest", allow_marks=False))
    db.commit()
    print("Seeded. Logins:\n  hod@college.edu / admin123\n  meera@college.edu / faculty123\n"
          "  ravi@college.edu / faculty123\n  asha@college.edu / student123")


if __name__ == "__main__":
    main()
