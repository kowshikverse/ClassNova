```
# Smart Classroom Timetable Scheduler Using Machine Learning

An intelligent system that automatically generates optimized, conflict-free academic timetables using machine learning and constraint-based optimization.

## Quick Start

```bash
# Install dependencies
pip install -r backend/requirements.txt

# Run the application
cd backend
python app.py
```

Open http://localhost:5000 in your browser.
**Default logins:** `admin` / `admin123`, `faculty1` / `faculty123`, `faculty2` / `faculty123`, `faculty3` / `faculty123`, `student1` / `student123`, `student2` / `student123`, `student3` / `student123`
New faculty logins:

faculty1 / faculty123
faculty2 / faculty123
faculty3 / faculty123
New student logins:

student1 / student123
student2 / student123
student3 / student123

## Academic management additions

The existing SQLite database is extended additively when the application starts. Existing department, student, timetable, attendance, and notification records are retained. The migration adds a `student_id` link to student user accounts and creates tables for examinations, internal marks, assignments, support tickets and replies, and student assistant conversations and messages. It also adds lookup indexes. Demo student accounts are linked to roster rows during initialization. Back up `database/scheduler.db` before deploying schema changes.

The student assistant uses a grounded local FAQ/data response when no LLM endpoint is configured. To enable an OpenAI-compatible chat endpoint, set `LLM_API_KEY`, `LLM_API_URL` (the chat completions URL), and optionally `LLM_MODEL` in the deployment environment. Do not commit these values.

## Render deployment

Set the Render service root directory to `smartclass` (the project folder containing `backend`, `frontend`, and `database`). Use `pip install -r backend/requirements.txt` as the build command and `cd backend && gunicorn --preload wsgi:application` as the start command. The process starts in `backend` so `wsgi.py` can import `app`, while the project-level frontend and database files remain available. Set `SECRET_KEY` to a private random value. The WSGI entry point runs the additive database initializer before serving requests. SQLite data on Render needs a mounted persistent disk; set `DATABASE_PATH` to a database file on that disk if records must survive instance replacement.
## Project Structure

```
Yogi/
├── backend/
│   ├── app.py                  # Flask application (REST API + routes)
│   ├── ml/
│   │   ├── __init__.py
│   │   ├── csp_solver.py       # Constraint Satisfaction Problem solver
│   │   ├── genetic_algorithm.py # Genetic Algorithm optimizer
│   │   ├── decision_tree.py    # Pattern learning from historical data
│   │   ├── clustering.py       # K-Means classroom utilization analysis
│   │   └── pipeline.py         # ML Pipeline orchestrator
├── frontend/
│   ├── templates/
│   │   ├── login.html          # Login page
│   │   ├── dashboard.html      # Admin dashboard
│   │   ├── faculty.html        # Faculty portal
│   │   └── student.html        # Student portal
│   └── static/
│       ├── css/style.css       # Application styles
│       └── js/app.js           # Frontend JavaScript
├── backend/
│   ├── app.py                  # Flask application (REST API + routes)
│   ├── ML/                     # Scheduling algorithms
│   ├── requirements.txt
│   └── wsgi.py
│   ├── database/
│   │   ├── schema.sql          # Database schema
│   │   ├── seed_data.sql       # Sample data
│   │   └── scheduler.db        # SQLite database
├── docs/
│   └── PROJECT_REPORT.md       # Full project documentation
├── requirements.txt
└── README.md
```

## ML Algorithms Used

| Algorithm | Purpose |
|-----------|---------|
| CSP (Constraint Satisfaction) | Generates valid, conflict-free schedules |
| Genetic Algorithm | Optimizes schedule quality (preferences, balance) |
| Decision Tree | Learns optimal patterns from historical data |
| K-Means Clustering | Analyzes classroom utilization patterns |

## Tech Stack

- **Backend:** Python Flask
- **Frontend:** HTML5, CSS3, JavaScript (vanilla)
- **Database:** SQLite (SQL Server compatible schema)
- **ML:** scikit-learn, NumPy

```
