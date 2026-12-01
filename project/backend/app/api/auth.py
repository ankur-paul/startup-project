"""Login, logout and the current Teacher (`/auth/*`, `/me`). T03.

Routes carry their full path; main.py includes this router with no prefix.
"""

from fastapi import APIRouter

router = APIRouter()
