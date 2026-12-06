"""CV text extraction and structured profile parsing via Ollama."""

import io
from pathlib import Path
from typing import Any

from fastapi import UploadFile
from pydantic import BaseModel, Field
from pypdf import PdfReader

from backend.llm import ollama_json

MAX_CV_CHARS = 6000


class ProjectItem(BaseModel):
    title: str
    summary: str = ""


class ProfileData(BaseModel):
    name: str | None = None
    college: str | None = None
    degree: str | None = None
    grad_year: int | None = None
    skills: list[str] = Field(default_factory=list)
    past_companies: list[str] = Field(default_factory=list)
    projects: list[ProjectItem] = Field(default_factory=list)
    interests: list[str] = Field(default_factory=list)
    target_roles: list[str] = Field(default_factory=list)


PROFILE_SCHEMA_HINT = (
    "Return ONLY valid JSON matching this exact schema:\n"
    '{\n'
    '  "name": string or null,\n'
    '  "college": string or null,\n'
    '  "degree": string or null,\n'
    '  "grad_year": integer or null,\n'
    '  "skills": [strings],\n'
    '  "past_companies": [strings],\n'
    '  "projects": [{"title": string, "summary": string}],\n'
    '  "interests": [strings],\n'
    '  "target_roles": [strings]\n'
    '}'
)


def extract_text(file: UploadFile) -> str:
    """Extract plain text from an uploaded .pdf or .txt CV file."""
    filename = file.filename or ""
    suffix = Path(filename).suffix.lower()
    if suffix not in {".pdf", ".txt"}:
        raise ValueError("Unsupported file type. Please upload a .pdf or .txt file.")

    file.file.seek(0)
    raw_bytes = file.file.read()
    if not raw_bytes:
        raise ValueError("Uploaded file is empty.")

    if suffix == ".txt":
        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("Text file must be valid UTF-8.") from exc
    else:
        try:
            reader = PdfReader(io.BytesIO(raw_bytes))
            text = "\n".join((page.extract_text() or "") for page in reader.pages)
        except Exception as exc:
            raise ValueError("Could not read PDF file.") from exc

    cleaned = text.strip()
    if not cleaned:
        raise ValueError("No readable text found in uploaded file.")
    return cleaned


def _clean_str(val: Any) -> str | None:
    if not isinstance(val, str):
        return None
    s = val.strip()
    return s if s else None


def _clean_str_list(val: Any) -> list[str]:
    if not isinstance(val, list):
        return []
    return [str(item).strip() for item in val if isinstance(item, str) and item.strip()]


def _clean_grad_year(val: Any) -> int | None:
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    if isinstance(val, str) and val.strip().isdigit():
        return int(val.strip())
    return None


def _clean_projects(val: Any) -> list[ProjectItem]:
    if not isinstance(val, list):
        return []
    items: list[ProjectItem] = []
    for entry in val:
        if not isinstance(entry, dict):
            continue
        title = _clean_str(entry.get("title"))
        if not title:
            continue
        summary = _clean_str(entry.get("summary")) or ""
        items.append(ProjectItem(title=title, summary=summary))
    return items


def normalize_profile(raw: dict[str, Any] | None) -> ProfileData:
    """Coerce LLM JSON output into a valid ProfileData object without crashing."""
    if not isinstance(raw, dict):
        return ProfileData()

    return ProfileData(
        name=_clean_str(raw.get("name")),
        college=_clean_str(raw.get("college")),
        degree=_clean_str(raw.get("degree")),
        grad_year=_clean_grad_year(raw.get("grad_year")),
        skills=_clean_str_list(raw.get("skills")),
        past_companies=_clean_str_list(raw.get("past_companies")),
        projects=_clean_projects(raw.get("projects")),
        interests=_clean_str_list(raw.get("interests")),
        target_roles=_clean_str_list(raw.get("target_roles")),
    )


def extract_profile(text: str) -> ProfileData:
    """Extract structured candidate profile from CV text via Ollama."""
    truncated = text[:MAX_CV_CHARS]
    prompt = (
        "Extract structured candidate details from the CV text below.\n"
        "Rules:\n"
        "- Extract ONLY what is explicitly stated in the CV. Never guess or infer.\n"
        "- Use null for missing scalar fields and [] for missing lists.\n"
        "- Employers and internships go in past_companies.\n"
        "- skills: one atomic skill per item (e.g. split \"ML: Pandas, NumPy\" into "
        "\"Pandas\", \"NumPy\"); include programming languages, frameworks, and tools; "
        "no section headings or prefixes.\n"
        "- interests: topics or domains the person explicitly says they are interested in "
        "(e.g. \"voice AI\", \"robotics\"). Do NOT put spoken/natural languages "
        "(like English, Telugu, Hindi), hobbies without a stated tech link, or skills here. "
        "Use [] if none are stated.\n"
        "- projects: put ONLY the project title in \"title\" (do NOT append the tech-stack "
        "list to \"title\"); mention the tech stack inside \"summary\" and keep "
        "\"summary\" to at most 2 sentences.\n\n"
        f"CV Text:\n{truncated}"
    )
    raw = ollama_json(prompt, PROFILE_SCHEMA_HINT)
    return normalize_profile(raw)
