from fastapi import FastAPI
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import api, config, db, email, vision


def create_app() -> FastAPI:
    settings = config.get_settings()
    conn = db.connect(settings.db_path)
    db.init_db(conn)

    app = FastAPI(title="BoxGrid")
    app.state.db = conn
    app.state.settings = settings
    app.state.email_sender = email.build_sender(settings)
    app.state.vision_client = vision.build_vision_client(settings)
    app.include_router(api.router)
    app.include_router(api.auth_router)

    @app.get("/api/health")
    def health() -> dict:
        conn.execute("SELECT 1").fetchone()
        return {"status": "ok", "db": "ok"}

    @app.get("/js/engine.js")
    def engine_js() -> FileResponse:
        return FileResponse(
            config.REPO_ROOT / "assets" / "engine.js",
            media_type="application/javascript",
        )

    @app.get("/js/seed.js")
    def seed_js() -> FileResponse:
        return FileResponse(
            config.REPO_ROOT / "assets" / "seed.js",
            media_type="application/javascript",
        )

    web_dir = config.PRODUCT_ROOT / "web"
    if web_dir.exists():
        @app.get("/")
        def root_page() -> RedirectResponse:
            return RedirectResponse("/today", status_code=302)

        @app.get("/login")
        def login_page() -> FileResponse:
            return FileResponse(web_dir / "login.html", media_type="text/html")

        @app.get("/onboarding")
        def onboarding_page() -> FileResponse:
            return FileResponse(
                web_dir / "onboarding.html", media_type="text/html"
            )

        @app.get("/today")
        def today_page() -> FileResponse:
            return FileResponse(
                web_dir / "today.html", media_type="text/html"
            )

        @app.get("/plan")
        def plan_page() -> FileResponse:
            return FileResponse(
                web_dir / "plan.html", media_type="text/html"
            )

        @app.get("/shoes")
        def shoes_page() -> FileResponse:
            return FileResponse(
                web_dir / "shoes.html", media_type="text/html"
            )

        @app.get("/profile")
        def profile_page() -> FileResponse:
            return FileResponse(
                web_dir / "profile.html", media_type="text/html"
            )

        app.mount("/", StaticFiles(directory=str(web_dir), html=True), name="web")

    return app


app = create_app()
