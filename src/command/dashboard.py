"""REQ-OPS-001 / REQ-OPS-002 / REQ-OPS-003 / REQ-OPS-004 / REQ-OPS-005 / REQ-OPS-006: Command visibility.

The palette's colors (REQ-OPS-003) are tokens at the top of dashboard.html's <style> block.
The header row and three panel layout (REQ-OPS-004) live in dashboard.html too.
"""

from contextlib import asynccontextmanager
import logging
from pathlib import Path
import sqlite3

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from src.command.incidents import add_freshness
from src.command.airport import get_airport_state
from src.command.alerts import get_alert_snapshot

# NOTE these are tower's responsibility
#from src.command.aircraft import get_aircraft_state
#from src.command.messages import get_command_messages

from src.tower.messaging.cmd_1 import get_aircraft_state
from src.tower.messaging.cmd_2 import get_command_messages

from src.tower.messaging import inbox, send
from src.tower.messaging.db import init_db


logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app):
    # Keep the airport visible if Tower messaging cannot initialize.
    try:
        init_db()
    except sqlite3.Error:
        logger.warning("Tower messaging could not initialize", exc_info=True)
    yield


app = FastAPI(title="Command Visibility Dashboard", lifespan=lifespan)
app.include_router(send.router)
app.include_router(inbox.router)


@app.exception_handler(sqlite3.Error)
async def database_unavailable(_request, _error):
    """Let the page display degraded data links without exposing DB details."""
    return JSONResponse(status_code=503, content={"detail": "Data temporarily unavailable. Try again shortly."})


@app.get("/", response_class=HTMLResponse)
def dashboard():
    """Serve the airport and Tower messaging dashboard."""
    page = Path(__file__).with_name("dashboard.html")
    return page.read_text(encoding="utf-8")


@app.get("/command/alert-controls.js", response_class=FileResponse)
def alert_controls():
    """REQ-OPS-007: alert audio and browser refresh controls."""
    return FileResponse(Path(__file__).with_name("alert-controls.js"), media_type="text/javascript")


@app.get("/api/airport")
def airport_state():
    """Return the airport and runway snapshot."""
    return get_airport_state()


@app.get("/api/command-messages")
def command_messages():
    """Return a stable inbox snapshot without marking Tower's messages as read."""
    return get_command_messages()


@app.get("/api/aircraft")
def aircraft_state():
    """Return recorded geographic positions from the shared local Radar store."""
    return add_freshness(get_aircraft_state())


@app.get("/api/alerts")
def alerts():
    """REQ-OPS-007: Tower incidents, severity and matching resolutions."""
    return get_alert_snapshot()
