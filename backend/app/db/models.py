from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class DesktopSetting(Base):
    __tablename__ = "desktop_settings"

    name: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class GitCheckout(Base):
    __tablename__ = "git_checkouts"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    full_name: Mapped[str]
    directory: Mapped[str] = mapped_column(Text, unique=True)
    visibility: Mapped[str]
    status: Mapped[str]
    message: Mapped[str] = mapped_column(Text)
    percent: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AgentChat(Base):
    __tablename__ = "agent_chats"

    id: Mapped[str] = mapped_column(primary_key=True)
    scope: Mapped[str] = mapped_column(index=True)
    title: Mapped[str]
    revision: Mapped[int]
    summary: Mapped[str] = mapped_column(Text)
    use_memory: Mapped[bool] = mapped_column(default=True)
    suggest_memory: Mapped[bool] = mapped_column(default=True)
    summarized: Mapped[int]
    updated: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ChatExchange(Base):
    __tablename__ = "chat_exchanges"

    chat_id: Mapped[str] = mapped_column(primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    question: Mapped[str] = mapped_column(Text)
    response: Mapped[str] = mapped_column(Text)
    page: Mapped[str]
    version: Mapped[str]
