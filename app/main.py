from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect, text

from app.config import settings
from app.database import Base, SessionLocal, engine
from app.dependencies import ensure_admin_privileges, get_current_user
from app.models import (  # noqa: F401
    InvitedJob,
    Job,
    JobInvitation,
    JobTemplate,
    OnboardingSubmission,
    RealJob,
    ScrapeSession,
    User,
    UserImportedRealJob,
    UserImportedTemplate,
)
from app.models.user import UserRole, UserStatus
from app.routers import admin, auth, invitations, jobs
from app.schemas.auth import UserResponse
from app.services.invitations import seed_invited_jobs
from app.services.job_templates import seed_job_templates
from app.services.real_jobs import seed_real_jobs
from app.services.security import hash_password

UNIQUE_IMPORT_INDEXES = [
    ("user_imported_templates", "uq_user_imported_templates_user_template", "user_id, template_id"),
    ("user_imported_real_jobs", "uq_user_imported_real_jobs_user_real_job", "user_id, real_job_id"),
]


def ensure_unique_import_indexes() -> None:
    """Older databases were created without these unique indexes: dedupe, then add them."""
    with engine.begin() as connection:
        # Duplicate real-job rows created by the old concurrent-import race
        connection.execute(text(
            "DELETE FROM jobs WHERE is_real = true AND id NOT IN ("
            "SELECT keep_id FROM (SELECT MIN(id) AS keep_id FROM jobs WHERE is_real = true "
            "GROUP BY user_id, job_link) AS keep)"
        ))
        for table, index_name, columns in UNIQUE_IMPORT_INDEXES:
            connection.execute(text(
                f"DELETE FROM {table} WHERE id NOT IN ("
                f"SELECT keep_id FROM (SELECT MIN(id) AS keep_id FROM {table} GROUP BY {columns}) AS keep)"
            ))
            connection.execute(text(f"CREATE UNIQUE INDEX IF NOT EXISTS {index_name} ON {table} ({columns})"))


def migrate_schema() -> None:
    inspector = inspect(engine)
    if "users" not in inspector.get_table_names():
        return

    columns = {column["name"] for column in inspector.get_columns("users")}
    with engine.begin() as connection:
        if "role" not in columns:
            connection.execute(text("ALTER TABLE users ADD COLUMN role VARCHAR(32) NOT NULL DEFAULT 'user'"))
        if "status" not in columns:
            connection.execute(text("ALTER TABLE users ADD COLUMN status VARCHAR(32) NOT NULL DEFAULT 'pending'"))
            # Existing verified accounts stay usable after deploy
            if settings.database_url.startswith("sqlite"):
                connection.execute(
                    text("UPDATE users SET status = 'active' WHERE is_verified = 1 OR is_verified = true")
                )
            else:
                connection.execute(text("UPDATE users SET status = 'active' WHERE is_verified = true"))

        if "jobs" in inspector.get_table_names():
            job_columns = {column["name"] for column in inspector.get_columns("jobs")}
            if "is_real" not in job_columns:
                if settings.database_url.startswith("sqlite"):
                    connection.execute(text("ALTER TABLE jobs ADD COLUMN is_real BOOLEAN NOT NULL DEFAULT 0"))
                else:
                    connection.execute(text("ALTER TABLE jobs ADD COLUMN is_real BOOLEAN NOT NULL DEFAULT FALSE"))


def ensure_admin_account() -> None:
    with SessionLocal() as db:
        admin = (
            db.query(User)
            .filter(User.email == settings.admin_email.lower())
            .first()
        )
        if not admin:
            return
        if ensure_admin_privileges(admin):
            db.add(admin)
            db.commit()


def ensure_seed_admin() -> None:
    """Create the configured extra admin account once. Never resets an existing password."""
    email = settings.seed_admin_email.strip().lower()
    if not email or not settings.seed_admin_password:
        return
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == email).first()
        if user is None:
            db.add(
                User(
                    email=email,
                    hashed_password=hash_password(settings.seed_admin_password),
                    is_verified=True,
                    role=UserRole.admin,
                    status=UserStatus.active,
                )
            )
        else:
            user.role = UserRole.admin
            user.status = UserStatus.active
            user.is_verified = True
        db.commit()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    migrate_schema()
    ensure_unique_import_indexes()
    with SessionLocal() as db:
        seed_job_templates(db)
        seed_real_jobs(db)
        seed_invited_jobs(db)
    ensure_admin_account()
    ensure_seed_admin()
    yield


app = FastAPI(title="Iasty Bid API", version="1.0.0", lifespan=lifespan)

cors_origins = {
    settings.frontend_url.rstrip("/"),
    "http://localhost:5173",
    "http://127.0.0.1:5173",
}

app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api")
app.include_router(jobs.router, prefix="/api")
app.include_router(admin.router, prefix="/api")
app.include_router(invitations.router, prefix="/api")


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/auth/me", response_model=UserResponse)
def read_me(current_user: User = Depends(get_current_user)):
    return current_user
