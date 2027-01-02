"""Game script ORM model."""

from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from grembyte.core.settings import DEFAULT_OVERLAY_MS
from grembyte.db.base import Base


class GameScript(Base):  # pylint: disable=too-few-public-methods
    """A saved script of a process: code that calls game code by time.

    ``mode`` and ``seconds`` say when it runs (see grembyte.features.scripts);
    ``params`` are its parameters (JSON, see params_to_json), ``last_args``
    the values they were last run with (JSON, by name), ``lookups`` the
    classes and objects an Unreal script looked up (JSON, see ScriptSpec.lookups).
    """

    __tablename__ = "game_scripts"

    id = Column(Integer, primary_key=True)
    process_id = Column(
        Integer, ForeignKey("processes.id", ondelete="CASCADE"), nullable=False
    )
    label = Column(String, nullable=False, default="")
    source = Column(Text, nullable=False)
    mode = Column(String, nullable=False, default="manual")
    seconds = Column(Float, nullable=False, default=0.0)
    enabled = Column(Boolean, nullable=False, default=True)
    params = Column(Text, nullable=True)
    last_args = Column(Text, nullable=True)
    hotkey = Column(String, nullable=True)  # e.g. "Ctrl+Shift+G", see grembyte.core.hotkeys
    overlay_result = Column(Boolean, nullable=False, default=False)
    overlay_duration_ms = Column(Integer, nullable=False, default=DEFAULT_OVERLAY_MS)
    lookups = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    process = relationship("Process", back_populates="scripts")


class ScriptGroupRecord(Base):  # pylint: disable=too-few-public-methods
    """A named sequence of actions on the saved scripts of one program."""

    __tablename__ = "script_groups"

    id = Column(Integer, primary_key=True)
    process_id = Column(Integer, ForeignKey("processes.id", ondelete="CASCADE"), nullable=False)
    name = Column(String, nullable=False)
    hotkey = Column(String)
    continue_on_error = Column(Boolean, nullable=False, default=True)
    overlay_mode = Column(String, nullable=False, default="summary")
    overlay_duration_ms = Column(Integer, nullable=False, default=DEFAULT_OVERLAY_MS)

    steps = relationship("ScriptGroupStep", order_by="ScriptGroupStep.position",
                         cascade="all, delete-orphan", lazy="selectin")


class ScriptGroupStep(Base):  # pylint: disable=too-few-public-methods
    """Deleting a script removes its steps, even if SQLite later reuses its id."""

    __tablename__ = "script_group_steps"

    group_id = Column(Integer, ForeignKey("script_groups.id", ondelete="CASCADE"),
                      primary_key=True)
    position = Column(Integer, primary_key=True)
    script_id = Column(Integer, ForeignKey("game_scripts.id", ondelete="CASCADE"), nullable=False)
    action = Column(String, nullable=False)
