"""Deduplication service - resolve duplicate groups."""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.image import DedupGroup, DedupGroupMember, Image


async def resolve_dedup_group(
    db: AsyncSession,
    group_id: UUID,
    keep_image_id: UUID,
    action: str = "ignore",  # ignore | delete
) -> None:
    """Resolve a dedup group by keeping one image and handling others."""
    result = await db.execute(
        select(DedupGroupMember).where(DedupGroupMember.group_id == group_id)
    )
    members = result.scalars().all()

    for member in members:
        if member.image_id == keep_image_id:
            member.is_primary = True
        else:
            if action == "ignore":
                image = await db.get(Image, member.image_id)
                if image:
                    image.status = "ignored"
            elif action == "delete":
                image = await db.get(Image, member.image_id)
                if image:
                    await db.delete(image)

    group = await db.get(DedupGroup, group_id)
    if group:
        group.status = "resolved"

    await db.flush()
