from uuid import UUID

from sqlalchemy import and_, case, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from core.exception.exceptions import NotFoundError
from model.message import Message, utc_now
from model.user import User
from schema.message import ReceiptUpdate


class MessageRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, message: Message) -> Message:
        self.session.add(message)
        try:
            await self.session.commit()
        except IntegrityError:
            await self.session.rollback()
            raise
        return message

    async def get_by_client_id(self, sender_id: UUID, client_id: UUID) -> Message | None:
        stmt = select(Message).where(
            Message.sender_id == sender_id, Message.client_message_id == client_id,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def history(self, user_id: UUID, peer_id: UUID, limit: int, cursor: UUID | None) -> list[Message]:
        participants = or_(
            and_(Message.sender_id == user_id, Message.receiver_id == peer_id),
            and_(Message.sender_id == peer_id, Message.receiver_id == user_id),
        )
        stmt = await self._paginate(select(Message), participants, limit, cursor)
        return list((await self.session.scalars(stmt)).all())

    @staticmethod
    def _with_participants():
        sender, receiver = aliased(User), aliased(User)
        return (
            select(Message, sender.username, receiver.username)
            .join(sender, Message.sender_id == sender.user_id)
            .join(receiver, Message.receiver_id == receiver.user_id)
        )

    async def admin_history(self, sender_id: UUID | None, limit: int, cursor: UUID | None):
        condition = Message.sender_id == sender_id if sender_id is not None else None
        stmt = await self._paginate(self._with_participants(), condition, limit, cursor)
        return (await self.session.execute(stmt)).all()

    async def export_history(self, user_id: UUID):
        stmt = (
            self._with_participants()
            .where(or_(Message.sender_id == user_id, Message.receiver_id == user_id))
            .order_by(Message.created_at, Message.message_id)
        )
        return (await self.session.execute(stmt)).all()

    async def _paginate(self, stmt, condition, limit: int, cursor: UUID | None):
        if condition is not None:
            stmt = stmt.where(condition)
        if cursor is not None:
            cursor_stmt = select(Message.created_at).where(Message.message_id == cursor)
            if condition is not None:
                cursor_stmt = cursor_stmt.where(condition)
            boundary = (await self.session.execute(cursor_stmt)).scalar_one_or_none()
            if boundary is None:
                raise NotFoundError("History cursor not found")
            stmt = stmt.where(or_(
                Message.created_at < boundary,
                and_(Message.created_at == boundary, Message.message_id < cursor),
            ))
        return stmt.order_by(Message.created_at.desc(), Message.message_id.desc()).limit(limit)

    async def get_conversations(self, user_id: UUID, limit: int):
        peer = case((Message.sender_id == user_id, Message.receiver_id), else_=Message.sender_id)
        latest = func.max(Message.created_at).label("last_message_at")
        unread = func.sum(case(
            (and_(Message.receiver_id == user_id, Message.read_at.is_(None)), 1), else_=0,
        )).label("unread_count")
        stmt = (
            select(User.username, latest, unread)
            .select_from(Message)
            .join(User, User.user_id == peer)
            .where(or_(Message.sender_id == user_id, Message.receiver_id == user_id))
            .group_by(User.user_id, User.username)
            .order_by(latest.desc(), User.username)
            .limit(limit)
        )
        return (await self.session.execute(stmt)).all()

    async def update_receipts(self, receiver_id: UUID, data: ReceiptUpdate) -> None:
        now = utc_now()
        values = {"delivered_at": func.coalesce(Message.delivered_at, now)}
        if data.status == "read":
            values["read_at"] = func.coalesce(Message.read_at, now)
        stmt = (
            update(Message)
            .where(Message.receiver_id == receiver_id, Message.message_id.in_(data.message_ids))
            .values(**values)
        )
        await self.session.execute(stmt)
        await self.session.commit()
