"""Private notes, a shareable list, and the numbers behind hours watched and badges."""

import uuid
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from auth import AuthenticatedUser, require_user
from database.models import (
    CommunityPost,
    Drama,
    DramaGenre,
    DramaNote,
    Genre,
    ListShare,
    Profile,
    Rating,
    WatchlistItem,
)
from database.request_session import get_db
from user_library import _commit_with_retry, _drama_payload, _library_rows, _require_drama
from wrapped import episode_minutes

router = APIRouter(tags=["My library"])

NOTE_MAX = 1000
# What a shared list shows. Paused and stopped dramas, ratings, notes and progress stay private.
SHARED_STATUSES = ("watching", "planned", "completed")
SHARED_MAX = 300
# Nearly every drama has these, so they don't make anyone "a Drama fan".
BROAD_GENRES = {"Drama", "Life"}


class NoteUpdate(BaseModel):
    body: str = Field(max_length=NOTE_MAX)


class ListShareUpdate(BaseModel):
    show_name: bool = True


def _note(db: Session, user_id, drama_id: int) -> DramaNote | None:
    return db.get(DramaNote, {"user_id": user_id, "drama_id": drama_id})


@router.get("/me/notes/{drama_id}")
def get_note(
    drama_id: int,
    current_user: AuthenticatedUser = Depends(require_user),
    db: Session = Depends(get_db),
):
    note = _note(db, current_user.id, drama_id)
    return {"body": note.body if note else ""}


@router.put("/me/notes/{drama_id}")
def save_note(
    drama_id: int,
    update: NoteUpdate,
    current_user: AuthenticatedUser = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Saves the note; an empty one is deleted."""
    _require_drama(db, drama_id)
    body = update.body.strip()

    def write():
        note = _note(db, current_user.id, drama_id)
        if not body:
            if note is not None:
                db.delete(note)
        elif note is None:
            db.add(DramaNote(user_id=current_user.id, drama_id=drama_id, body=body))
        else:
            note.body = body
        db.flush()

    _commit_with_retry(db, write)
    return {"body": body}


def _list_share(db: Session, user_id) -> ListShare | None:
    return db.scalar(select(ListShare).where(ListShare.user_id == user_id))


def _share_payload(share: ListShare | None) -> dict:
    return {"share": {"id": str(share.id), "show_name": share.show_name} if share else None}


@router.get("/me/list-share")
def get_list_share(
    current_user: AuthenticatedUser = Depends(require_user), db: Session = Depends(get_db)
):
    return _share_payload(_list_share(db, current_user.id))


@router.post("/me/list-share")
def share_list(
    update: ListShareUpdate,
    current_user: AuthenticatedUser = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Makes the public link, or changes whether it shows the name; the link stays the same."""

    def write():
        share = _list_share(db, current_user.id)
        if share is None:
            share = ListShare(user_id=current_user.id)
            db.add(share)
        share.show_name = update.show_name
        db.flush()
        return share

    share = _commit_with_retry(db, write)
    db.refresh(share)
    return _share_payload(share)


@router.delete("/me/list-share", status_code=status.HTTP_204_NO_CONTENT)
def stop_sharing_list(
    current_user: AuthenticatedUser = Depends(require_user), db: Session = Depends(get_db)
):
    share = _list_share(db, current_user.id)
    if share is not None:
        db.delete(share)
        db.commit()


@router.get("/lists/shared/{share_id}")
def get_shared_list(share_id: str, db: Session = Depends(get_db)):
    """Public: the dramas on the list as it is now, and the name if its owner chose so."""
    try:
        share = db.get(ListShare, uuid.UUID(share_id))
    except ValueError:
        share = None
    if share is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    profile = db.get(Profile, share.user_id) if share.show_name else None
    groups: dict[str, list] = {name: [] for name in SHARED_STATUSES}
    rows = [row for row in _library_rows(db, share.user_id) if row[0].status in groups]
    for item, drama in rows[:SHARED_MAX]:
        groups[item.status].append(_drama_payload(drama))
    return {"name": profile.display_name if profile else None, "lists": groups}


@router.get("/me/watch-stats")
def get_watch_stats(
    current_user: AuthenticatedUser = Depends(require_user), db: Session = Depends(get_db)
):
    """Plain counts over the fan's own list, ratings and posts."""
    rows = _library_rows(db, current_user.id)
    finished = [drama for item, drama in rows if item.status == "completed"]
    minutes = 0
    for item, drama in rows:
        episodes = item.episodes_watched or 0
        if item.status == "completed":
            episodes = drama.episodes or episodes
        minutes += episodes * episode_minutes(drama.duration)
    genres: Counter = Counter()
    if finished:
        names = db.scalars(
            select(Genre.name)
            .join(DramaGenre, DramaGenre.genre_id == Genre.id)
            .where(DramaGenre.drama_id.in_([drama.id for drama in finished]))
        )
        genres.update(name for name in names if name not in BROAD_GENRES)
    top = min(genres.items(), key=lambda pair: (-pair[1], pair[0]), default=None)
    ratings = db.scalar(select(func.count()).select_from(Rating).where(Rating.user_id == current_user.id))
    reviews = db.scalar(
        select(func.count())
        .select_from(CommunityPost)
        .where(
            CommunityPost.user_id == current_user.id,
            CommunityPost.post_type == "review",
            CommunityPost.hidden_at.is_(None),
        )
    )
    return {
        "hours": round(minutes / 60),
        "finished": len(finished),
        "ratings": ratings or 0,
        "reviews": reviews or 0,
        "longest_finished": max((drama.episodes or 0 for drama in finished), default=0),
        "top_genre": {"name": top[0], "count": top[1]} if top else None,
    }
