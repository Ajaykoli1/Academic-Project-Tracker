# ACADEMIC PROJECT TRACKER
### One Student, One Project – Complete Project Monitoring & Management Web Application

Built with Python 3.12+, Django, Django REST Framework, Bootstrap 5, Chart.js, OpenPyXL, and ReportLab.

---

## Roles & Access Control

1. **ADMIN**
   - Full institutional control across all four academic years.
   - **Exclusively** creates, activates, or disables **Faculty** accounts (`Faculty Accounts`).
   - Approves/rejects student registrations, imports students in bulk via Excel, approves/rejects/reopens project proposals, reviews & unlocks phases, assigns mentors, sets mandatory milestones, evaluates projects (100 marks), publishes Showcase projects, exports 10 institutional reports, sends bulk announcements, and inspects the immutable `AuditLog`.
2. **FACULTY**
   - Accounts created strictly by Admin (no self-registration).
   - Dedicated **Faculty Login Portal** (`/accounts/faculty-login/`) and **Faculty Dashboard**.
   - Tracks students' complete project progress (all students or assigned mentees), views individual student project profiles, reviews & comments on weekly progress updates, monitors delayed/at-risk projects, gives/resolves faculty feedback, manages tasks, views/downloads project documents, and responds to/resolves student queries.
3. **STUDENT**
   - Self-registers (with optional Admin approval) and logs in via `/accounts/login/`.
   - Manages only their own project (or authorized team projects): registers proposals (`PRJ-YYYY-0001`), submits deliverables across Phases 1–10, logs weekly progress updates, manages tasks, replies to feedback, raises `Ask Admin / Faculty` queries (`QRY-YYYY-0001`), views published evaluations, and exports their PDF portfolio.

---

## Project Structure

```
academic_project_tracker/
├── manage.py
├── requirements.txt
├── .env.example
├── README.md
├── config/          # Settings, URLs, WSGI/ASGI, protected media serving
├── accounts/        # Custom User (ADMIN/FACULTY/STUDENT), auth, approvals, Faculty creation
├── students/        # AcademicYear, Department, Section, FacultyMentor, StudentProfile, Faculty dashboard, bulk import
├── projects/        # Project (PRJ-YYYY-0001), Category, TeamMember, ProposalHistory, Documents, Showcase, Tracker
├── phases/          # 10-Phase lifecycle & PhaseSubmission
├── progress/        # ProgressUpdate & immutable ProgressHistory
├── feedback/        # Feedback & FeedbackReply
├── queries/         # StudentQuery & QueryMessage
├── tasks/           # Task & Milestone
├── notifications/   # In-app notifications & bulk announcements
├── evaluations/     # 100-mark ProjectEvaluation & EvaluationAudit
├── reports/         # Admin/Faculty Chart.js APIs, 10 Excel/PDF/CSV reports
├── audit/           # AuditLog
├── templates/       # Modular Bootstrap 5 + Chart.js templates
├── static/          # Custom CSS & JS
└── media/           # Uploaded files (gitignored)
```

---

## Windows Setup Instructions (VS Code)

1. **Open the Project in VS Code**
   - Open `academic_project_tracker` in VS Code and launch an integrated PowerShell terminal.

2. **Create & Activate Virtual Environment**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
   *(If PowerShell execution policy blocks activation, invoke `.\.venv\Scripts\python.exe` directly.)*

3. **Install Dependencies**
   ```powershell
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   ```

4. **Configure Environment Variables**
   ```powershell
   Copy-Item .env.example .env
   ```
   Edit `.env` to set `SECRET_KEY`, `DB_ENGINE` (`sqlite` or `postgresql`), and optional SMTP settings.

5. **Run Database Migrations & Collect Static Files**
   ```powershell
   python manage.py migrate
   python manage.py collectstatic --noinput
   ```

6. **Seed Reference Academic Data & Optional Demo Accounts**
   ```powershell
   python manage.py seed_demo_data
   ```
   To also create sample Admin, Faculty, and Student accounts (generates a random password printed once in terminal, or accepts `--demo-password`):
   ```powershell
   python manage.py seed_demo_data --with-demo-accounts
   ```

---

## Creating the First Administrator Account

Never hardcode admin passwords in source code. Create your first Admin account interactively using:

```powershell
python manage.py create_admin_account
```
Or Django's built-in command:
```powershell
python manage.py createsuperuser
```

---

## Running the Application Locally

```powershell
python manage.py runserver
```

- **Student Login / Home**: http://127.0.0.1:8000/accounts/login/
- **Student Registration**: http://127.0.0.1:8000/accounts/register/
- **Faculty Login Portal**: http://127.0.0.1:8000/accounts/faculty-login/
- **Admin Login Portal**: http://127.0.0.1:8000/accounts/admin-login/
- **Django Admin**: http://127.0.0.1:8000/dj-admin/

---

## Running Automated Tests

```powershell
python manage.py test -v 2
```

---

## Switching to PostgreSQL

1. Uncomment `psycopg[binary]>=3.2` in `requirements.txt` and run `pip install -r requirements.txt`.
2. Create a PostgreSQL database (e.g., `academic_project_tracker`).
3. Update `.env`:
   ```env
   DB_ENGINE=postgresql
   DB_NAME=academic_project_tracker
   DB_USER=postgres
   DB_PASSWORD=your_secure_password
   DB_HOST=localhost
   DB_PORT=5432
   ```
4. Run `python manage.py migrate` and `python manage.py create_admin_account`.

---

## Database Backup & Restoration

### SQLite (Local Development)
- **Backup**:
  ```powershell
  python manage.py dumpdata --natural-foreign --natural-primary -e contenttypes -e auth.Permission --indent 2 > backup_academic_tracker.json
  ```
- **Restore**:
  ```powershell
  python manage.py migrate
  python manage.py loaddata backup_academic_tracker.json
  ```

### PostgreSQL (Production)
- **Backup**:
  ```bash
  pg_dump -U postgres -h localhost -F c -b -v -f academic_tracker_backup.dump academic_project_tracker
  ```
- **Restore**:
  ```bash
  pg_restore -U postgres -h localhost -d academic_project_tracker -v academic_tracker_backup.dump
  ```

---

## Production Deployment Checklist

1. Set `DEBUG=False` and a strong random `SECRET_KEY` in `.env`.
2. Set `ALLOWED_HOSTS` to your institution domain(s).
3. Use PostgreSQL (`DB_ENGINE=postgresql`).
4. Run `python manage.py collectstatic --noinput` (WhiteNoise serves static assets).
5. Run behind Gunicorn (Linux) or Waitress (Windows) with Nginx/IIS and HTTPS/TLS.
