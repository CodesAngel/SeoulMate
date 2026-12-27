"""Shared pytest setup.

The tests run on SQLite and never reach Supabase, but importing database.session
builds DatabaseSettings, which requires these values. Placeholders are enough;
real values already in the environment (or backend/.env) win.
"""

import os

for name, value in {
    "DATABASE_URL": "postgresql://placeholder:placeholder@localhost:5432/placeholder",
    "SUPABASE_URL": "http://localhost:54321",
    "SUPABASE_PUBLISHABLE_KEY": "placeholder",
    "SUPABASE_SECRET_KEY": "placeholder",
}.items():
    os.environ.setdefault(name, value)
