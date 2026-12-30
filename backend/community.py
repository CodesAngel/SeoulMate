"""Community discussions, reviews, recommendations, comments, and reactions."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal
from uuid import UUID
import re
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import desc, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from auth import AuthenticatedUser, optional_user, require_user
from database.models import (
    CommunityComment,
    CommunityPost,
    CommunityReaction,
    Drama,
    Moderator,
    Profile,
)
from database.request_session import get_db
from database.settings import storage_url
from rate_limit import count_action

PostType = Literal["discussion", "review", "recommendation"]

community_router = APIRouter(prefix="/community", tags=["Community"])


def _clean_text(val: str) -> str:
    cleaned = " ".join(val.strip().split())
    if not cleaned:
        raise ValueError("Field cannot be empty")
    return cleaned


# ==========================================
# SCHEMAS
# ==========================================


class AuthorSummary(BaseModel):
    user_id: UUID
    display_name: str
    avatar_url: str | None = None


class DramaSummary(BaseModel):
    drama_id: int
    title: str
    poster_thumbnail_url: str | None = None
    rating_value: float | None = None
    year: str | None = None


class PostCreateRequest(BaseModel):
    post_type: PostType
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=2000)
    drama_id: int | None = None
    rating: float | None = Field(default=None, ge=1, le=10)
    contains_spoilers: bool = False

    @field_validator("title", "body")
    @classmethod
    def validate_non_empty(cls, v: str) -> str:
        return _clean_text(v)


class PostUpdateRequest(BaseModel):
    post_type: PostType | None = None
    title: str | None = Field(default=None, min_length=1, max_length=120)
    body: str | None = Field(default=None, min_length=1, max_length=2000)
    drama_id: int | None = None
    rating: float | None = Field(default=None, ge=1, le=10)
    contains_spoilers: bool | None = None

    @field_validator("title", "body")
    @classmethod
    def validate_clean(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _clean_text(v)


class CommentCreateRequest(BaseModel):
    body: str = Field(min_length=1, max_length=1000)
    contains_spoilers: bool = False

    @field_validator("body")
    @classmethod
    def validate_body(cls, v: str) -> str:
        return _clean_text(v)


class CommentUpdateRequest(BaseModel):
    body: str | None = Field(default=None, min_length=1, max_length=1000)
    contains_spoilers: bool | None = None

    @field_validator("body")
    @classmethod
    def validate_body(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _clean_text(v)


class CommunityCommentResponse(BaseModel):
    id: UUID
    post_id: UUID
    body: str
    contains_spoilers: bool
    created_at: datetime
    updated_at: datetime
    author: AuthorSummary
    is_author: bool = False
    # Only its author and moderators ever get a hidden comment.
    is_hidden: bool = False
    hidden_reason: str | None = None


class CommunityPostResponse(BaseModel):
    id: UUID
    post_type: PostType
    title: str
    body: str
    rating: float | None = None
    contains_spoilers: bool
    created_at: datetime
    updated_at: datetime
    like_count: int
    comment_count: int
    author: AuthorSummary
    drama: DramaSummary | None = None
    is_liked_by_me: bool = False
    is_author: bool = False
    # Only its author and moderators ever get a hidden post.
    is_hidden: bool = False
    hidden_reason: str | None = None


class CommunityPostsListResponse(BaseModel):
    posts: list[CommunityPostResponse]
    total: int
    page: int
    has_more: bool


class TrendingPostItem(BaseModel):
    id: UUID
    title: str
    short_title: str
    post_type: PostType
    contains_spoilers: bool
    like_count: int
    comment_count: int
    drama_id: int | None = None
    drama_title: str | None = None
    drama_poster_thumbnail_url: str | None = None
    participant_avatars: list[str] = Field(default_factory=list)


# ==========================================
# HELPERS
# ==========================================


def calculate_trending_score(likes: int, comments: int, created_at: datetime) -> float:
    now = datetime.now(timezone.utc)
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    age_seconds = max(0.0, (now - created_at).total_seconds())
    age_days = age_seconds / 86400.0
    recency_bonus = max(0.0, (7.0 - min(age_days, 7.0)) * 3.0)
    return float(likes + (comments * 2) + recency_bonus)


TRENDING_WINDOW_DAYS = 30


def is_moderator(db: Session, user: AuthenticatedUser | None) -> bool:
    """Costs a database round trip: on ordinary requests, ask only when something hidden is involved."""
    return user is not None and db.get(Moderator, user.id) is not None


def visible_post(db: Session, post_id: UUID, user: AuthenticatedUser | None) -> CommunityPost:
    """The post, or 404. A hidden post exists only for its author and moderators."""
    post = db.scalar(select(CommunityPost).where(CommunityPost.id == post_id))
    if post and (
        post.hidden_at is None or (user and user.id == post.user_id) or is_moderator(db, user)
    ):
        return post
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND, detail="Community post not found"
    )


def visible_comment(db: Session, comment_id: UUID, user: AuthenticatedUser) -> CommunityComment:
    """The comment, or 404. A hidden post hides its comments too, but never someone's own comment."""
    row = db.execute(
        select(CommunityComment, CommunityPost.hidden_at, CommunityPost.user_id)
        .join(CommunityPost, CommunityPost.id == CommunityComment.post_id)
        .where(CommunityComment.id == comment_id)
    ).first()
    if row:
        comment, post_hidden_at, post_author = row
        public = comment.hidden_at is None and (post_hidden_at is None or post_author == user.id)
        if public or comment.user_id == user.id or is_moderator(db, user):
            return comment
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Comment not found")


def refuse_hidden(item: CommunityPost | CommunityComment) -> None:
    """For actions that nobody can do on something hidden."""
    if item.hidden_at is not None:
        kind = "post" if isinstance(item, CommunityPost) else "comment"
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=f"This {kind} was hidden by a moderator"
        )


def _engagement_counts(db: Session, post_ids: list[UUID]) -> tuple[dict[UUID, int], dict[UUID, int]]:
    """Like and comment counts per post, in two grouped queries."""
    if not post_ids:
        return {}, {}
    likes = db.execute(
        select(CommunityReaction.post_id, func.count())
        .where(
            CommunityReaction.post_id.in_(post_ids),
            CommunityReaction.reaction_type == "like",
        )
        .group_by(CommunityReaction.post_id)
    ).all()
    comments = db.execute(
        select(CommunityComment.post_id, func.count())
        .where(CommunityComment.post_id.in_(post_ids), CommunityComment.hidden_at.is_(None))
        .group_by(CommunityComment.post_id)
    ).all()
    return dict(likes), dict(comments)


def _trending_page(db: Session, stmt, offset: int, limit: int) -> list[CommunityPost]:
    """Posts from the last 30 days ranked by trending score, then older posts newest first.

    Only the recent window is loaded and scored, so the cost doesn't grow with the archive.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=TRENDING_WINDOW_DAYS)
    recent = db.scalars(stmt.where(CommunityPost.created_at >= cutoff)).all()
    likes, comments = _engagement_counts(db, [p.id for p in recent])
    ranked = sorted(
        recent,
        key=lambda p: calculate_trending_score(
            likes.get(p.id, 0), comments.get(p.id, 0), p.created_at
        ),
        reverse=True,
    )
    page = list(ranked[offset : offset + limit])
    if len(page) < limit:
        page += db.scalars(
            stmt.where(CommunityPost.created_at < cutoff)
            .order_by(desc(CommunityPost.created_at))
            .offset(max(0, offset - len(ranked)))
            .limit(limit - len(page))
        ).all()
    return page


def serialize_author(profile: Profile | None, user_id: UUID) -> AuthorSummary:
    display_name = (
        profile.display_name if profile and profile.display_name else f"User {str(user_id)[:8]}"
    )
    avatar_url = storage_url("avatars", profile.avatar_path) if profile else None
    return AuthorSummary(
        user_id=user_id,
        display_name=display_name,
        avatar_url=avatar_url,
    )


def serialize_drama(drama: Drama | None) -> DramaSummary | None:
    if not drama:
        return None
    thumb = storage_url("drama-posters", drama.poster_thumbnail_key)
    year = drama.aired.split("-")[0].strip() if drama.aired else None
    return DramaSummary(
        drama_id=drama.id,
        title=drama.title,
        poster_thumbnail_url=thumb,
        rating_value=float(drama.rating_value) if drama.rating_value is not None else None,
        year=year,
    )


# ==========================================
# PUBLIC ENDPOINTS
# ==========================================


@community_router.get("/posts", response_model=CommunityPostsListResponse)
def list_community_posts(
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=50),
    post_type: PostType | None = Query(None),
    search: str | None = Query(None, max_length=100),
    drama_id: int | None = Query(None),
    sort: str = Query("trending", pattern="^(trending|recent)$"),
    user: AuthenticatedUser | None = Depends(optional_user),
    db: Session = Depends(get_db),
):
    """List community posts with filtering, search, and deterministic trending / recency sort."""
    stmt = select(CommunityPost).where(CommunityPost.hidden_at.is_(None))

    if post_type:
        stmt = stmt.where(CommunityPost.post_type == post_type)

    if drama_id:
        stmt = stmt.where(CommunityPost.drama_id == drama_id)

    if search:
        # Escape LIKE wildcards so "_" or "100%" match literally.
        literal = re.sub(r"([\\%_])", r"\\\1", search.strip())
        search_pattern = f"%{literal}%"
        stmt = stmt.where(
            or_(
                CommunityPost.title.ilike(search_pattern, escape="\\"),
                CommunityPost.body.ilike(search_pattern, escape="\\"),
                CommunityPost.drama.has(Drama.title.ilike(search_pattern, escape="\\")),
            )
        )

    # Count total
    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = db.scalar(count_stmt) or 0

    start = (page - 1) * limit
    if sort == "recent":
        paged_posts = db.scalars(
            stmt.order_by(desc(CommunityPost.created_at)).offset(start).limit(limit)
        ).all()
    else:  # trending
        paged_posts = _trending_page(db, stmt, start, limit)
    has_more = (start + limit) < total

    # Counts and the visitor's likes for this page only
    post_ids = [p.id for p in paged_posts]
    likes_by_post, comments_by_post = _engagement_counts(db, post_ids)
    my_likes: set[UUID] = set()

    if post_ids:
        if user:
            liked_pids = db.scalars(
                select(CommunityReaction.post_id).where(
                    CommunityReaction.post_id.in_(post_ids),
                    CommunityReaction.user_id == user.id,
                    CommunityReaction.reaction_type == "like",
                )
            ).all()
            my_likes = set(liked_pids)

    result_items: list[CommunityPostResponse] = []
    for p in paged_posts:
        result_items.append(
            CommunityPostResponse(
                id=p.id,
                post_type=p.post_type,  # type: ignore[arg-type]
                title=p.title,
                body=p.body,
                rating=float(p.rating) if p.rating is not None else None,
                contains_spoilers=p.contains_spoilers,
                created_at=p.created_at,
                updated_at=p.updated_at,
                like_count=likes_by_post.get(p.id, 0),
                comment_count=comments_by_post.get(p.id, 0),
                author=serialize_author(p.author, p.user_id),
                drama=serialize_drama(p.drama),
                is_liked_by_me=p.id in my_likes,
                is_author=bool(user and user.id == p.user_id),
            )
        )

    return CommunityPostsListResponse(
        posts=result_items,
        total=total,
        page=page,
        has_more=has_more,
    )


@community_router.get("/trending", response_model=list[TrendingPostItem])
def get_homepage_trending(
    db: Session = Depends(get_db),
):
    """Get exactly four top trending community posts for the homepage."""
    top_four = _trending_page(db, select(CommunityPost).where(CommunityPost.hidden_at.is_(None)), 0, 4)
    if not top_four:
        return []

    post_ids = [p.id for p in top_four]
    likes_map, comments_map = _engagement_counts(db, post_ids)

    # Fetch participant avatars for each post (up to 3 distinct avatars)
    participants_by_post: dict[UUID, list[str]] = {}
    if post_ids:
        commenter_rows = db.execute(
            select(CommunityComment.post_id, Profile.avatar_path)
            .join(Profile, Profile.id == CommunityComment.user_id, isouter=True)
            .where(CommunityComment.post_id.in_(post_ids), CommunityComment.hidden_at.is_(None))
            .order_by(desc(CommunityComment.created_at))
        ).all()
        for pid, av_path in commenter_rows:
            if pid not in participants_by_post:
                participants_by_post[pid] = []
            url = storage_url("avatars", av_path)
            if url and url not in participants_by_post[pid] and len(participants_by_post[pid]) < 3:
                participants_by_post[pid].append(url)

    items: list[TrendingPostItem] = []
    for p in top_four:
        short_title = p.title[:45] + ("…" if len(p.title) > 45 else "")
        drama_thumb = storage_url("drama-posters", p.drama.poster_thumbnail_key) if p.drama else None
        avatars = participants_by_post.get(p.id, [])
        if not avatars and p.author and p.author.avatar_path:
            author_av = storage_url("avatars", p.author.avatar_path)
            if author_av:
                avatars.append(author_av)

        items.append(
            TrendingPostItem(
                id=p.id,
                title=p.title,
                short_title=short_title,
                post_type=p.post_type,  # type: ignore[arg-type]
                contains_spoilers=p.contains_spoilers,
                like_count=likes_map.get(p.id, 0),
                comment_count=comments_map.get(p.id, 0),
                drama_id=p.drama_id,
                drama_title=p.drama.title if p.drama else None,
                drama_poster_thumbnail_url=drama_thumb,
                participant_avatars=avatars,
            )
        )

    return items


@community_router.get("/posts/{post_id}", response_model=CommunityPostResponse)
def get_community_post(
    post_id: UUID,
    user: AuthenticatedUser | None = Depends(optional_user),
    db: Session = Depends(get_db),
):
    """Retrieve full details of a single post."""
    post = visible_post(db, post_id, user)

    like_count = (
        db.scalar(
            select(func.count()).where(
                CommunityReaction.post_id == post_id,
                CommunityReaction.reaction_type == "like",
            )
        )
        or 0
    )

    comment_count = (
        db.scalar(
            select(func.count()).where(
                CommunityComment.post_id == post_id, CommunityComment.hidden_at.is_(None)
            )
        )
        or 0
    )

    is_liked = False
    if user:
        is_liked = bool(
            db.scalar(
                select(CommunityReaction.post_id).where(
                    CommunityReaction.post_id == post_id,
                    CommunityReaction.user_id == user.id,
                    CommunityReaction.reaction_type == "like",
                )
            )
        )

    return CommunityPostResponse(
        id=post.id,
        post_type=post.post_type,  # type: ignore[arg-type]
        title=post.title,
        body=post.body,
        rating=float(post.rating) if post.rating is not None else None,
        contains_spoilers=post.contains_spoilers,
        created_at=post.created_at,
        updated_at=post.updated_at,
        like_count=like_count,
        comment_count=comment_count,
        author=serialize_author(post.author, post.user_id),
        drama=serialize_drama(post.drama),
        is_liked_by_me=is_liked,
        is_author=bool(user and user.id == post.user_id),
        is_hidden=post.hidden_at is not None,
        hidden_reason=post.hidden_reason,
    )


@community_router.get(
    "/posts/{post_id}/comments", response_model=list[CommunityCommentResponse]
)
def list_post_comments(
    post_id: UUID,
    user: AuthenticatedUser | None = Depends(optional_user),
    db: Session = Depends(get_db),
):
    """List all comments for a post, ordered oldest-first."""
    rows = db.execute(
        select(CommunityComment, CommunityPost.hidden_at, CommunityPost.user_id)
        .join(CommunityPost, CommunityPost.id == CommunityComment.post_id)
        .where(CommunityComment.post_id == post_id)
        .order_by(CommunityComment.created_at.asc())
    ).all()
    if not rows:
        return []
    comments = [row[0] for row in rows]
    _, post_hidden_at, post_author = rows[0]
    if post_hidden_at or any(c.hidden_at for c in comments):
        my_id = user.id if user else None
        if not is_moderator(db, user):
            if post_hidden_at and post_author != my_id:
                return []  # the same answer as for a deleted post
            comments = [c for c in comments if c.hidden_at is None or c.user_id == my_id]

    return [
        CommunityCommentResponse(
            id=c.id,
            post_id=c.post_id,
            body=c.body,
            contains_spoilers=c.contains_spoilers,
            created_at=c.created_at,
            updated_at=c.updated_at,
            author=serialize_author(c.author, c.user_id),
            is_author=bool(user and user.id == c.user_id),
            is_hidden=c.hidden_at is not None,
            hidden_reason=c.hidden_reason,
        )
        for c in comments
    ]


# ==========================================
# AUTHENTICATED ENDPOINTS
# ==========================================


@community_router.post(
    "/posts", response_model=CommunityPostResponse, status_code=status.HTTP_201_CREATED
)
def create_community_post(
    payload: PostCreateRequest,
    user: AuthenticatedUser = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Publish a new community discussion, review, or recommendation."""
    # Validate drama if provided
    drama = None
    if payload.drama_id is not None:
        drama = db.scalar(select(Drama).where(Drama.id == payload.drama_id))
        if not drama:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Drama with ID {payload.drama_id} does not exist",
            )

    count_action("post", user)
    post = CommunityPost(
        id=uuid.uuid4(),
        user_id=user.id,
        drama_id=payload.drama_id,
        post_type=payload.post_type,
        title=payload.title,
        body=payload.body,
        rating=Decimal(str(payload.rating)) if payload.rating is not None else None,
        contains_spoilers=payload.contains_spoilers,
    )
    db.add(post)
    db.commit()
    db.refresh(post)

    return CommunityPostResponse(
        id=post.id,
        post_type=post.post_type,  # type: ignore[arg-type]
        title=post.title,
        body=post.body,
        rating=float(post.rating) if post.rating is not None else None,
        contains_spoilers=post.contains_spoilers,
        created_at=post.created_at,
        updated_at=post.updated_at,
        like_count=0,
        comment_count=0,
        author=serialize_author(post.author, post.user_id),
        drama=serialize_drama(post.drama),
        is_liked_by_me=False,
        is_author=True,
    )


@community_router.patch("/posts/{post_id}", response_model=CommunityPostResponse)
def update_community_post(
    post_id: UUID,
    payload: PostUpdateRequest,
    user: AuthenticatedUser = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Update a post. Authors only."""
    post = visible_post(db, post_id, user)

    if post.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only edit your own posts",
        )
    refuse_hidden(post)

    if payload.post_type is not None:
        post.post_type = payload.post_type
    if payload.title is not None:
        post.title = payload.title
    if payload.body is not None:
        post.body = payload.body
    if payload.drama_id is not None:
        drama = db.scalar(select(Drama).where(Drama.id == payload.drama_id))
        if not drama:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Drama with ID {payload.drama_id} not found",
            )
        post.drama_id = payload.drama_id
    if payload.rating is not None:
        post.rating = Decimal(str(payload.rating))
    if payload.contains_spoilers is not None:
        post.contains_spoilers = payload.contains_spoilers

    db.commit()
    db.refresh(post)

    like_count = (
        db.scalar(
            select(func.count()).where(
                CommunityReaction.post_id == post_id,
                CommunityReaction.reaction_type == "like",
            )
        )
        or 0
    )
    comment_count = (
        db.scalar(
            select(func.count()).where(
                CommunityComment.post_id == post_id, CommunityComment.hidden_at.is_(None)
            )
        )
        or 0
    )
    is_liked = bool(
        db.scalar(
            select(CommunityReaction.post_id).where(
                CommunityReaction.post_id == post_id,
                CommunityReaction.user_id == user.id,
                CommunityReaction.reaction_type == "like",
            )
        )
    )

    return CommunityPostResponse(
        id=post.id,
        post_type=post.post_type,  # type: ignore[arg-type]
        title=post.title,
        body=post.body,
        rating=float(post.rating) if post.rating is not None else None,
        contains_spoilers=post.contains_spoilers,
        created_at=post.created_at,
        updated_at=post.updated_at,
        like_count=like_count,
        comment_count=comment_count,
        author=serialize_author(post.author, post.user_id),
        drama=serialize_drama(post.drama),
        is_liked_by_me=is_liked,
        is_author=True,
    )


@community_router.delete("/posts/{post_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_community_post(
    post_id: UUID,
    user: AuthenticatedUser = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Delete a post. Authors only."""
    post = visible_post(db, post_id, user)

    if post.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only delete your own posts",
        )

    db.delete(post)
    db.commit()
    return None


@community_router.post(
    "/posts/{post_id}/comments",
    response_model=CommunityCommentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_comment(
    post_id: UUID,
    payload: CommentCreateRequest,
    user: AuthenticatedUser = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Add a comment to a community post."""
    refuse_hidden(visible_post(db, post_id, user))

    count_action("comment", user)
    comment = CommunityComment(
        id=uuid.uuid4(),
        post_id=post_id,
        user_id=user.id,
        body=payload.body,
        contains_spoilers=payload.contains_spoilers,
    )
    db.add(comment)
    db.commit()
    db.refresh(comment)

    return CommunityCommentResponse(
        id=comment.id,
        post_id=comment.post_id,
        body=comment.body,
        contains_spoilers=comment.contains_spoilers,
        created_at=comment.created_at,
        updated_at=comment.updated_at,
        author=serialize_author(comment.author, comment.user_id),
        is_author=True,
    )


@community_router.patch(
    "/comments/{comment_id}", response_model=CommunityCommentResponse
)
def update_comment(
    comment_id: UUID,
    payload: CommentUpdateRequest,
    user: AuthenticatedUser = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Edit an existing comment. Authors only."""
    comment = visible_comment(db, comment_id, user)

    if comment.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only edit your own comments",
        )
    refuse_hidden(comment)

    if payload.body is not None:
        comment.body = payload.body
    if payload.contains_spoilers is not None:
        comment.contains_spoilers = payload.contains_spoilers

    db.commit()
    db.refresh(comment)

    return CommunityCommentResponse(
        id=comment.id,
        post_id=comment.post_id,
        body=comment.body,
        contains_spoilers=comment.contains_spoilers,
        created_at=comment.created_at,
        updated_at=comment.updated_at,
        author=serialize_author(comment.author, comment.user_id),
        is_author=True,
    )


@community_router.delete(
    "/comments/{comment_id}", status_code=status.HTTP_204_NO_CONTENT
)
def delete_comment(
    comment_id: UUID,
    user: AuthenticatedUser = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Delete a comment. Authors only."""
    comment = visible_comment(db, comment_id, user)

    if comment.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only delete your own comments",
        )

    db.delete(comment)
    db.commit()
    return None


@community_router.put("/posts/{post_id}/like")
def like_post(
    post_id: UUID,
    user: AuthenticatedUser = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Like a community post (idempotent)."""
    refuse_hidden(visible_post(db, post_id, user))
    count_action("like", user)

    reaction = db.scalar(
        select(CommunityReaction).where(
            CommunityReaction.post_id == post_id,
            CommunityReaction.user_id == user.id,
            CommunityReaction.reaction_type == "like",
        )
    )

    if not reaction:
        reaction = CommunityReaction(
            post_id=post_id,
            user_id=user.id,
            reaction_type="like",
        )
        db.add(reaction)
        try:
            db.commit()
        except IntegrityError:
            # A double click already inserted this like; liking is idempotent.
            db.rollback()

    like_count = (
        db.scalar(
            select(func.count()).where(
                CommunityReaction.post_id == post_id,
                CommunityReaction.reaction_type == "like",
            )
        )
        or 0
    )

    return {"success": True, "liked": True, "like_count": like_count}


@community_router.delete("/posts/{post_id}/like")
def unlike_post(
    post_id: UUID,
    user: AuthenticatedUser = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Remove like from a community post (idempotent)."""
    refuse_hidden(visible_post(db, post_id, user))
    count_action("like", user)

    reaction = db.scalar(
        select(CommunityReaction).where(
            CommunityReaction.post_id == post_id,
            CommunityReaction.user_id == user.id,
            CommunityReaction.reaction_type == "like",
        )
    )

    if reaction:
        db.delete(reaction)
        db.commit()

    like_count = (
        db.scalar(
            select(func.count()).where(
                CommunityReaction.post_id == post_id,
                CommunityReaction.reaction_type == "like",
            )
        )
        or 0
    )

    return {"success": True, "liked": False, "like_count": like_count}
