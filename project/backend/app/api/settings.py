"""The Teacher's settings and preferred websites (`/settings`). T03.

Routes carry their full path; main.py includes this router with no prefix.
"""

from fastapi import APIRouter

from app.api.schemas import Settings
from app.auth.deps import CurrentTeacher
from app.db.session import DbSession

router = APIRouter()


def clean_sites(sites: list[str]) -> list[str]:
    """Trimmed, without empties or duplicates (case-insensitive), first spelling kept, in order."""
    cleaned: list[str] = []
    seen: set[str] = set()
    for site in sites:
        site = site.strip()
        if site and site.lower() not in seen:
            seen.add(site.lower())
            cleaned.append(site)
    return cleaned


@router.get("/settings", response_model=Settings)
async def read_settings(teacher: CurrentTeacher) -> Settings:
    return Settings(preferred_sites=teacher.preferred_sites)


@router.put("/settings", response_model=Settings)
async def save_settings(body: Settings, teacher: CurrentTeacher, session: DbSession) -> Settings:
    teacher.preferred_sites = clean_sites(body.preferred_sites)
    await session.commit()
    return Settings(preferred_sites=teacher.preferred_sites)
