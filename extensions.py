"""
Flask extensions — SmartNet Monitor.

SQLAlchemy is configured to use Supabase (PostgreSQL).
The DATABASE_URL env var must be set to your Supabase connection string.
"""

import os
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def init_app(app):
    """Configure SQLAlchemy for Supabase Postgres."""

    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL environment variable is not set.")

    # SQLAlchemy requires 'postgresql://' not 'postgres://'
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql://", 1)

    app.config["SQLALCHEMY_DATABASE_URI"]        = database_url
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    # Connection pool settings — important for Supabase (shared Postgres)
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
        "pool_size":         5,
        "max_overflow":      10,
        "pool_pre_ping":     True,   # test connection health before use
        "pool_recycle":      300,    # recycle connections every 5 min
        "connect_args": {
            "options":       "-c timezone=UTC",   # always store UTC
            "connect_timeout": 10,
        },
    }

    db.init_app(app)