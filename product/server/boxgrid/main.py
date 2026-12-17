from fastapi import FastAPI

from . import config, db


def create_app() -> FastAPI:
    settings = config.get_settings()
    conn = db.connect(settings.db_path)
    db.init_db(conn)

    app = FastAPI(title="BoxGrid")
    app.state.db = conn
    app.state.settings = settings

    @app.get("/api/health")
    def health() -> dict:
        conn.execute("SELECT 1").fetchone()
        return {"status": "ok", "db": "ok"}

    return app


app = create_app()
