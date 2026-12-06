"""FastAPI backend for the India startup cold-mailing tool."""

import json
from contextlib import asynccontextmanager
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from backend.db import (
    ensure_tables,
    load_current_profile,
    query_all,
    save_current_profile,
)

from backend.profile import ProfileData, extract_profile, extract_text

load_dotenv()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_tables()
    yield


app = FastAPI(title="Cold-Mailing Agent API", lifespan=lifespan)

from backend.matching import router as matching_router
app.include_router(matching_router)

from backend.emails import router as emails_router
app.include_router(emails_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class HealthResponse(BaseModel):
    ok: bool


class StartupOut(BaseModel):
    id: int
    name: str
    slug: str | None = None
    website: str | None = None
    one_liner: str | None = None
    description: str | None = None
    category: str | None = None
    city: str | None = None
    hq_in_india: int | None = None
    is_hiring: int | None = None
    team_size: int | None = None
    stage: str | None = None
    batch: str | None = None
    source: str


class FounderOut(BaseModel):
    id: int
    startup_id: int
    startup_name: str
    name: str
    role: str | None = None
    college: str | None = None
    past_companies: list[str]
    skills: list[str]
    interests: list[str]
    bio_text: str | None = None
    bio_source_url: str | None = None
    email: str | None = None
    email_status: str | None = None
    email_method: str | None = None


def _parse_json_list(raw: Any) -> list[str]:
    """Safely parse a JSON-encoded list string into a list of strings."""
    if isinstance(raw, list):
        return [str(x) for x in raw]
    if not isinstance(raw, str) or not raw.strip():
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(x) for x in parsed]
    except json.JSONDecodeError:
        pass
    return []


@app.get("/api/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(ok=True)


@app.get("/api/startups", response_model=list[StartupOut])
def list_startups(
    category: str | None = Query(default=None),
) -> list[StartupOut]:
    if category:
        rows = query_all(
            "SELECT * FROM startups WHERE LOWER(category) = LOWER(?) ORDER BY id",
            (category.strip(),),
        )
    else:
        rows = query_all("SELECT * FROM startups ORDER BY id")
    return [StartupOut(**row) for row in rows]


@app.get("/api/founders", response_model=list[FounderOut])
def list_founders() -> list[FounderOut]:
    rows = query_all(
        """
        SELECT f.*, s.name AS startup_name
        FROM founders f
        JOIN startups s ON s.id = f.startup_id
        ORDER BY f.id
        """
    )
    founders: list[FounderOut] = []
    for row in rows:
        row["past_companies"] = _parse_json_list(row.get("past_companies"))
        row["skills"] = _parse_json_list(row.get("skills"))
        row["interests"] = _parse_json_list(row.get("interests"))
        founders.append(FounderOut(**row))
    return founders


@app.post("/api/profile/upload", response_model=ProfileData)
def upload_profile(file: UploadFile = File(...)) -> ProfileData:
    try:
        text = extract_text(file)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    profile = extract_profile(text)
    save_current_profile(profile.model_dump_json())
    return profile


@app.get("/api/profile", response_model=ProfileData)
def get_profile() -> ProfileData:
    raw = load_current_profile()
    if raw is None:
        raise HTTPException(status_code=404, detail="No profile found.")
    return ProfileData.model_validate_json(raw)


@app.put("/api/profile", response_model=ProfileData)
def update_profile(profile: ProfileData) -> ProfileData:
    save_current_profile(profile.model_dump_json())
    return profile


