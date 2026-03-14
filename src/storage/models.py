"""SQLAlchemy database models for meal plans."""

from datetime import datetime

from sqlalchemy import JSON, Column, DateTime, Integer, String, Text

from src.storage.database import Base


class PlanModel(Base):
    """Database model for meal plans."""

    __tablename__ = "plans"

    # Primary key
    task_id = Column(String, primary_key=True, index=True)
    plan_id = Column(String, index=True)  # plan_id from MealPlan object

    # Status and metadata
    status = Column(String, nullable=False, index=True)  # pending, running, completed, failed
    profile_id = Column(String, index=True)
    week_start = Column(String)  # ISO date string

    # Processing info
    iterations_used = Column(Integer, default=0)
    processing_time_ms = Column(Integer, default=0)
    error = Column(Text, nullable=True)

    # Full plan data stored as JSON
    plan_data = Column(JSON, nullable=True)  # Full MealPlan as JSON

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    def __repr__(self):
        return f"<PlanModel(task_id={self.task_id}, status={self.status})>"

