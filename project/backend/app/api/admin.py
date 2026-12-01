"""Trial metrics behind `X-Admin-Token` (`/admin/*`). T25.

Routes carry their full path; main.py includes this router with no prefix.
"""

from fastapi import APIRouter

router = APIRouter()
