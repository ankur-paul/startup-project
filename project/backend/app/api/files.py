"""Stored files behind the session (`/files/{area}/{name}`). T12.

Routes carry their full path; main.py includes this router with no prefix.
"""

from fastapi import APIRouter

router = APIRouter()
