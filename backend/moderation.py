"""Reports on community posts and comments, and what moderators do with them.

A moderator is a row in `moderators`, added on the server with scripts/set_moderator.py.
Nothing in the API can add one.
"""

from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import desc, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from auth import AuthenticatedUser, require_user
from community import (
    AuthorSummary,
    is_moderator,
    refuse_hidden,
    serialize_author,
    visible_comment,
    visible_post,
)
from database.models import CommunityComment, CommunityPost, CommunityReport
from database.request_session import get_db
from rate_limit import count_action

router = APIRouter(prefix="/community", tags=["Moderation"])

Kind = Literal["posts", "comments"]
TARGETS = {
    "posts": (CommunityPost, CommunityReport.post_id),
    "comments": (CommunityComment, CommunityReport.comment_id),
}

# The page shows one screenful of work, not an archive. The oldest reports come first, so
# handling them brings up the rest.
MAX_OPEN_REPORTS = 500
MAX_HIDDEN = 100


def _tidy(value: str | None) -> str | None:
    return " ".join(value.split()) or None if value else None


class ReportRequest(BaseModel):
    reason: Literal["spam", "abuse", "spoiler", "other"]
    details: str | None = Field(default=None, max_length=500)

    _tidy_details = field_validator("details")(_tidy)


class HiddenRequest(BaseModel):
    hidden: bool
    reason: str | None = Field(default=None, max_length=200)

    _tidy_reason = field_validator("reason")(_tidy)


class ReportSummary(BaseModel):
    reason: str
    details: str | None = None
    created_at: datetime


class ModerationItem(BaseModel):
    kind: Kind
    id: UUID
    post_id: UUID
    # For a comment: the title of the post it is under.
    title: str
    body: str
    contains_spoilers: bool
    created_at: datetime
    author: AuthorSummary
    report_count: int = 0
    reports: list[ReportSummary] = Field(default_factory=list)
    hidden_at: datetime | None = None
    hidden_reason: str | None = None


class ModerationQueue(BaseModel):
    open: list[ModerationItem]
    hidden: list[ModerationItem]


def require_moderator(
    user: AuthenticatedUser = Depends(require_user), db: Session = Depends(get_db)
) -> AuthenticatedUser:
    if not is_moderator(db, user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Only moderators can do this")
    return user


# ==========================================
# REPORTING
# ==========================================


def _save_report(
    db: Session, user: AuthenticatedUser, item: CommunityPost | CommunityComment, body: ReportRequest, **target: UUID
) -> dict:
    if item.user_id == user.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="You can't report something you wrote yourself")
    refuse_hidden(item)
    count_action("report", user)
    db.add(CommunityReport(reporter_id=user.id, reason=body.reason, details=body.details, **target))
    try:
        db.commit()
    except IntegrityError:
        # Reported before, or deleted a moment ago. Either way there is nothing left to do.
        db.rollback()
    return {"reported": True}


@router.post("/posts/{post_id}/report")
def report_post(
    post_id: UUID,
    body: ReportRequest,
    user: AuthenticatedUser = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Tell the moderators about a post. Reporting it twice changes nothing."""
    return _save_report(db, user, visible_post(db, post_id, user), body, post_id=post_id)


@router.post("/comments/{comment_id}/report")
def report_comment(
    comment_id: UUID,
    body: ReportRequest,
    user: AuthenticatedUser = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Tell the moderators about a comment. Reporting it twice changes nothing."""
    return _save_report(db, user, visible_comment(db, comment_id, user), body, comment_id=comment_id)


# ==========================================
# MODERATORS
# ==========================================


@router.get("/moderation/me")
def moderation_me(user: AuthenticatedUser = Depends(require_user), db: Session = Depends(get_db)):
    """Whether the website should show the moderator controls. Every action checks again."""
    return {"is_moderator": is_moderator(db, user)}


def _item(post: CommunityPost, comment: CommunityComment | None) -> ModerationItem:
    source = comment or post
    return ModerationItem(
        kind="comments" if comment else "posts",
        id=source.id,
        post_id=post.id,
        title=post.title,
        body=source.body,
        contains_spoilers=source.contains_spoilers,
        created_at=source.created_at,
        author=serialize_author(source.author, source.user_id),
        hidden_at=source.hidden_at,
        hidden_reason=source.hidden_reason,
    )


@router.get("/moderation/queue", response_model=ModerationQueue)
def moderation_queue(
    _moderator: AuthenticatedUser = Depends(require_moderator), db: Session = Depends(get_db)
):
    """Open reports per item, most reported first, and what is hidden now. Never says who reported."""
    rows = db.execute(
        select(CommunityReport, CommunityPost, CommunityComment)
        .outerjoin(CommunityComment, CommunityComment.id == CommunityReport.comment_id)
        .join(CommunityPost, CommunityPost.id == func.coalesce(CommunityReport.post_id, CommunityComment.post_id))
        .where(
            CommunityReport.status == "open",
            # A report that arrived while the item was being hidden: the item is in the other list.
            CommunityComment.hidden_at.is_(None),
            or_(CommunityReport.comment_id.is_not(None), CommunityPost.hidden_at.is_(None)),
        )
        .order_by(CommunityReport.created_at)
        .limit(MAX_OPEN_REPORTS)
    ).all()
    reported: dict[UUID, ModerationItem] = {}
    for report, post, comment in rows:
        item = reported.setdefault(comment.id if comment else post.id, _item(post, comment))
        item.report_count += 1
        item.reports.append(
            ReportSummary(reason=report.reason, details=report.details, created_at=report.created_at)
        )

    posts = db.scalars(
        select(CommunityPost)
        .where(CommunityPost.hidden_at.is_not(None))
        .order_by(desc(CommunityPost.hidden_at))
        .limit(MAX_HIDDEN)
    ).all()
    comments = db.execute(
        select(CommunityPost, CommunityComment)
        .join(CommunityComment, CommunityComment.post_id == CommunityPost.id)
        .where(CommunityComment.hidden_at.is_not(None))
        .order_by(desc(CommunityComment.hidden_at))
        .limit(MAX_HIDDEN)
    ).all()
    hidden = [_item(post, None) for post in posts] + [_item(post, comment) for post, comment in comments]
    return ModerationQueue(
        open=sorted(reported.values(), key=lambda item: -item.report_count),
        hidden=sorted(hidden, key=lambda item: item.hidden_at, reverse=True)[:MAX_HIDDEN],
    )


def _close_reports(db: Session, kind: Kind, item_id: UUID, moderator: AuthenticatedUser, outcome: str) -> int:
    return db.execute(
        update(CommunityReport)
        .where(TARGETS[kind][1] == item_id, CommunityReport.status == "open")
        .values(status=outcome, resolved_at=datetime.now(timezone.utc), resolved_by=moderator.id)
        .execution_options(synchronize_session=False)
    ).rowcount


@router.put("/moderation/{kind}/{item_id}/hidden")
def set_hidden(
    kind: Kind,
    item_id: UUID,
    body: HiddenRequest,
    moderator: AuthenticatedUser = Depends(require_moderator),
    db: Session = Depends(get_db),
):
    """Hide a post or comment, which also closes its reports, or put it back."""
    model = TARGETS[kind][0]
    if body.hidden:
        values = {
            # Hiding it again only changes the reason.
            "hidden_at": func.coalesce(model.hidden_at, datetime.now(timezone.utc)),
            "hidden_by": moderator.id,
            "hidden_reason": body.reason,
        }
    else:
        values = {"hidden_at": None, "hidden_by": None, "hidden_reason": None}
    changed = db.execute(
        update(model).where(model.id == item_id).values(**values).execution_options(synchronize_session=False)
    ).rowcount
    if not changed:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="It no longer exists")
    if body.hidden:
        _close_reports(db, kind, item_id, moderator, "resolved")
    db.commit()
    return {"is_hidden": body.hidden, "hidden_reason": values["hidden_reason"]}


@router.post("/moderation/{kind}/{item_id}/dismiss")
def dismiss_reports(
    kind: Kind,
    item_id: UUID,
    moderator: AuthenticatedUser = Depends(require_moderator),
    db: Session = Depends(get_db),
):
    """Close the open reports on something that may stay."""
    dismissed = _close_reports(db, kind, item_id, moderator, "dismissed")
    db.commit()
    return {"dismissed": dismissed}
