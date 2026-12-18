# Student Performance Prediction Using Machine Learning

A B.Tech CSE minor project at Jagannath University, Jaipur. The research compares supervised regression models for estimating a student's final Mathematics grade (G3, 0–20) using the UCI Student Performance dataset.

**Project status:** dataset loading and initial EDA are done; model training and evaluation are in progress. This is a research prototype, not a deployed school system or a tool for high-stakes decisions.

## What is included

- Responsive React, Vite, Tailwind CSS and Recharts frontend with guest, user and admin experiences.
- FastAPI backend with SQLAlchemy, SQLite by default, PostgreSQL support through `DATABASE_URL`, JWT access tokens and rotating httpOnly refresh cookies.
- Protected user prediction history and role-checked administration endpoints.
- Dataset validation, EDA, training, and separate Experiment A/B reports. No model metrics or trained artifacts are bundled.
- Admin seeding from environment variables; no default or hardcoded admin password.

## Project tree

```text
backend/
  __init__.py
  app/
    __init__.py
    config.py
    database.py
    dependencies.py
    main.py
    models.py
    schemas.py
    security.py
    services.py
    routers/
      __init__.py
      admin.py
      auth.py
      datasets.py
      predictions.py
      public.py
data/
  student-mat.csv
frontend/
  index.html
  package.json
  package-lock.json
  postcss.config.js
  tailwind.config.js
  tsconfig.json
  vite.config.ts
  src/
    App.tsx
    api.ts
    auth.tsx
    main.tsx
    styles.css
    components/
      Layout.tsx
      UI.tsx
    pages/
      Admin.tsx
      PublicPages.tsx
      UserPages.tsx
scripts/
  seed_admin.py
train_model.py
requirements.txt
.env.example
.gitignore
README.md
```

## Requirements

- Python 3.11 or newer
- Node.js 20 or newer and npm
- The included Mathematics CSV (`data/student-mat.csv`) from the [UCI Student Performance dataset](https://doi.org/10.24432/C5TG7T)

The included source file is the UCI Mathematics subset (395 rows, 33 columns), semicolon-delimited and licensed CC BY 4.0. It is included with attribution for this project; the application can also accept a validated replacement from the admin area.

## Setup (Windows PowerShell)

From the project root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` and set `SECRET_KEY` to a random value, plus a unique `ADMIN_EMAIL` and strong `ADMIN_PASSWORD` (at least 12 characters). The example file uses an empty admin email/password intentionally.

If using PostgreSQL, set `DATABASE_URL` to a PostgreSQL connection URL and install/run your database. The default is a local SQLite database.

### Create the first administrator

With the virtual environment active and `.env` configured:

```powershell
python scripts/seed_admin.py
```

The script creates or updates the configured admin account. Never commit `.env`.

### Train the models

The UCI Mathematics CSV is already in `data\student-mat.csv`. Train the models with:

```powershell
python train_model.py --dataset data\student-mat.csv
```

The script validates the 33-column UCI schema and trains a mean baseline, Linear Regression, Decision Tree Regressor and Random Forest Regressor using an 80:20 split (`random_state=42`). It writes one joblib artifact per experiment under `models/` and measured metrics plus test predictions/residuals to `reports/metrics.json`.

- **Experiment A:** includes G1 and G2.
- **Experiment B:** excludes G1 and G2.

Transformers are fitted inside each training pipeline, after the split. If the dataset is missing or invalid, training exits with an error and does not create a metrics report.

### Run the backend

From the project root:

```powershell
python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

The API is available at `http://localhost:8000`; interactive API documentation is at `http://localhost:8000/docs` during development.

### Run the frontend

In another PowerShell window:

```powershell
Set-Location frontend
npm install
npm run dev
```

Open `http://localhost:5173`. To use another API host, create `frontend\.env.local` with `VITE_API_URL=http://localhost:8000` and restart Vite. Add the exact frontend origin to `CORS_ORIGINS` in `.env` if it differs from the defaults.

## Authentication and privacy

- Registration and sign-in are rate limited. Five failed password attempts lock an account for 15 minutes.
- Access tokens are short-lived and held in frontend memory. Refresh tokens rotate in httpOnly cookies.
- Admin endpoints enforce roles in the backend; the frontend route guards are additional UX protection.
- Predictions save only entered feature values, experiment/model selection, estimate and timestamp. Do not enter names, student IDs or other identifying information.
- A prediction is a statistical estimate from historical data, not a judgement of a student's ability.

## Academic details

Submitted by **Chhotu Kumar** (Enrollment **0201230130**), B.Tech CSE, Jagannath University, Jaipur, Session **2023–27**. Guide: **Dr. Rishi Kumar Sharma**. Coordinator: **Prof. (Dr.) Om Prakash Sharma**.

Dataset credit: Paulo Cortez, UCI Student Performance dataset, Mathematics subset, CC BY 4.0, DOI [10.24432/C5TG7T](https://doi.org/10.24432/C5TG7T).
