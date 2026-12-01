"""Entry point for Vercel (vercel.json, service "backend"). Settings come from the project's
environment variables: LIVE_TRANSPORT=poll and DB_POOL=null there (docs/ARCHITECTURE.md §14)."""

from app.main import create_app

app = create_app()
