"""FastAPI app: the upload API, plus the screens in app/ui.py (step 4)."""
import os
import secrets
from datetime import date

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.calls import ConflictError, call_status, create_call
from app.db import connect
from app.ui import router as ui_router

MAX_TRANSCRIPT_CHARS = int(os.environ.get("MAX_TRANSCRIPT_CHARS", "60000"))

app = FastAPI(title="Call commitments")
app.include_router(ui_router)


def require_demo_key(x_demo_key: str | None = Header(default=None)) -> None:
    """Every write needs the demo key. Fails closed: with DEMO_KEY unset, nothing can be written."""
    expected = os.environ.get("DEMO_KEY")
    if not expected or not x_demo_key or not secrets.compare_digest(x_demo_key, expected):
        raise HTTPException(status_code=401, detail="missing or wrong demo key")


class CallIn(BaseModel):
    source: str = Field(min_length=1, max_length=50)
    external_id: str = Field(min_length=1, max_length=200)
    call_date: date
    timezone: str
    title: str = ""
    transcript: str


@app.post("/calls", dependencies=[Depends(require_demo_key)])
def post_call(body: CallIn):
    if len(body.transcript) > MAX_TRANSCRIPT_CHARS:
        raise HTTPException(status_code=413, detail=f"transcript longer than {MAX_TRANSCRIPT_CHARS} characters")
    try:
        with connect() as conn:
            result = create_call(conn, source=body.source, external_id=body.external_id, transcript=body.transcript,
                                 call_date=body.call_date, timezone=body.timezone, title=body.title)
    except ConflictError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return JSONResponse(status_code=201 if result.created else 200,
                        content={"id": result.call_id, "created": result.created})


@app.get("/calls/{call_id}")
def get_call(call_id: int):
    with connect() as conn:
        status = call_status(conn, call_id)
    if status is None:
        raise HTTPException(status_code=404, detail="call not found")
    return status


@app.get("/health")
def health():
    return {"ok": True}
