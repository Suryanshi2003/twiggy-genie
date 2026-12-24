import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.db import SessionLocal, init_db
from app.errors import ServiceError
from app.events import order_bus
from app.mcp_server import build_mcp_http_app
from app.routers import auth, cart, catalog, eval_tokens, orders
from app.seed import is_catalog_empty, seed_all, seed_demo_users
from app.services.simulator import simulator_loop

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("twiggy")

mcp_guarded_app, mcp_inner_app = build_mcp_http_app()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    if settings.auto_seed:
        with SessionLocal() as db:
            if is_catalog_empty(db):
                counts = seed_all(db)
                logger.info("Seeded database: %s", counts)
            else:
                seed_demo_users(db)
    loop = asyncio.get_running_loop()
    order_bus.bind_loop(loop)
    stop_event = asyncio.Event()
    sim_task = asyncio.create_task(simulator_loop(stop_event), name="order-simulator")
    try:
        async with mcp_inner_app.router.lifespan_context(mcp_inner_app):
            yield
    finally:
        stop_event.set()
        sim_task.cancel()
        try:
            await sim_task
        except (asyncio.CancelledError, Exception):
            pass


app = FastAPI(
    title="Twiggy Genie",
    version="1.0.0",
    description="Twiggy commerce API + remote MCP server (/mcp) + Genie agent.",
    lifespan=lifespan,
)

class _MountSlashRewrite:
    """Route /mcp straight to the mounted MCP app instead of a 307 to /mcp/ (MCP clients do not follow redirects)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope.get("path") == "/mcp":
            scope = {**scope, "path": "/mcp/", "raw_path": b"/mcp/"}
        await self.app(scope, receive, send)


app.add_middleware(_MountSlashRewrite)

_origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()] or ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(ServiceError)
async def service_error_handler(_request: Request, exc: ServiceError):
    return JSONResponse(status_code=exc.status_code, content={"error": exc.as_dict()})


@app.get("/health")
def health():
    return {"status": "ok", "service": "twiggy-genie"}


app.include_router(auth.router)
app.include_router(eval_tokens.router)
app.include_router(catalog.router)
app.include_router(cart.router)
app.include_router(orders.router)

try:  # chat router is optional so the API can boot while the agent is being built
    from app.routers import chat as chat_router

    app.include_router(chat_router.router)
except ImportError:  # pragma: no cover
    logger.warning("chat router not available")

# Remote MCP server: Streamable HTTP at exactly /mcp (bearer auth enforced by the guard).
app.mount("/mcp", mcp_guarded_app)

# --- Genie web app (built React SPA in web/dist) -------------------------------
_DIST = Path(settings.frontend_dist)
if (_DIST / "index.html").exists():
    _assets = _DIST / "assets"
    if _assets.exists():
        app.mount("/assets", StaticFiles(directory=str(_assets)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        # index.html must always be revalidated so a redeploy picks up new hashed bundles.
        no_cache = {"Cache-Control": "no-cache"}
        if full_path in ("api", "mcp") or full_path.startswith(("api/", "mcp/")):
            return JSONResponse({"error": {"code": "NOT_FOUND", "message": "Not found"}}, status_code=404)
        if full_path:
            candidate = (_DIST / full_path).resolve()
            if candidate.is_file() and candidate.is_relative_to(_DIST.resolve()):
                return FileResponse(candidate, headers=no_cache)
        return FileResponse(_DIST / "index.html", headers=no_cache)

else:

    @app.get("/", include_in_schema=False)
    def root_placeholder():
        return HTMLResponse(
            "<h1>Twiggy Genie API is running</h1>"
            "<p>Commerce API: <a href='/docs'>/docs</a> · MCP endpoint: <code>/mcp</code> · Health: <a href='/health'>/health</a></p>"
            "<p>The Genie web app is served from <code>web/dist</code> once built (<code>cd web &amp;&amp; npm run build</code>).</p>"
        )
