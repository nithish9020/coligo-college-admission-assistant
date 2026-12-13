from typing import Optional

from sqlalchemy import Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from api.core.database import Base


class TNEACutoff(Base):
    __tablename__ = "tnea_cutoffs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    college_code: Mapped[str] = mapped_column(String(16), index=True, nullable=False)
    college_name: Mapped[str] = mapped_column(String(256), index=True, nullable=False)
    branch_code: Mapped[str] = mapped_column(String(16), index=True, default="")
    branch_name: Mapped[str] = mapped_column(String(256), index=True, nullable=False)
    community: Mapped[str] = mapped_column(String(8), index=True, nullable=False)
    # NULL = blank cell in the source table: no admission was recorded for this
    # community in this branch (rendered as "not available").
    cutoff_mark: Mapped[Optional[float]] = mapped_column(
        Float, index=True, nullable=True
    )
    # NULL when the source states no counselling round.
    round_no: Mapped[Optional[int]] = mapped_column(Integer, default=1, nullable=True)
    academic_year: Mapped[str] = mapped_column(
        String(16), default="2024", nullable=False
    )
