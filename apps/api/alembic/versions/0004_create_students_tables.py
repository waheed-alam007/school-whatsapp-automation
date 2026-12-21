"""create subjects, sections, students, guardians, enrollments, and teacher assignments

Revision ID: 0004_create_students_tables
Revises: 0003_create_auth_audit_tables
Create Date: 2026-12-20

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_create_students_tables"
down_revision: Union[str, Sequence[str], None] = "0003_create_auth_audit_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "subjects",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("school_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["school_id"],
            ["schools.id"],
            name="fk_subjects_school_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("school_id", "name", name="uq_subjects_school_id_name"),
        sa.UniqueConstraint("school_id", "id", name="uq_subjects_school_id_id"),
    )

    op.create_table(
        "sections",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("school_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("academic_year", sa.Text(), nullable=False),
        sa.Column("grade_label", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["school_id"],
            ["schools.id"],
            name="fk_sections_school_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "school_id",
            "academic_year",
            "grade_label",
            "name",
            name="uq_sections_school_year_grade_name",
        ),
        sa.UniqueConstraint("school_id", "id", name="uq_sections_school_id_id"),
    )

    op.create_table(
        "students",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("school_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("admission_no", sa.Text(), nullable=False),
        sa.Column("first_name", sa.Text(), nullable=False),
        sa.Column("last_name", sa.Text(), nullable=False),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("gender", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False, server_default=sa.text("'active'")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("status IN ('active', 'withdrawn')", name="ck_students_status"),
        sa.ForeignKeyConstraint(
            ["school_id"],
            ["schools.id"],
            name="fk_students_school_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("school_id", "admission_no", name="uq_students_school_id_admission_no"),
        sa.UniqueConstraint("school_id", "id", name="uq_students_school_id_id"),
    )
    op.create_index("ix_students_school_id_status", "students", ["school_id", "status"], unique=False)

    op.create_table(
        "guardians",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("school_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("phone_e164", sa.Text(), nullable=False),
        sa.Column("relationship", sa.Text(), nullable=False),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("whatsapp_opt_in_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["school_id"],
            ["schools.id"],
            name="fk_guardians_school_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["school_id", "student_id"],
            ["students.school_id", "students.id"],
            name="fk_guardians_school_student",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "school_id",
            "student_id",
            "phone_e164",
            name="uq_guardians_school_student_phone",
        ),
        sa.UniqueConstraint("school_id", "id", name="uq_guardians_school_id_id"),
    )
    op.create_index(
        "ix_guardians_school_id_phone_e164",
        "guardians",
        ["school_id", "phone_e164"],
        unique=False,
    )
    op.create_index(
        "uq_guardians_school_student_primary",
        "guardians",
        ["school_id", "student_id"],
        unique=True,
        postgresql_where=sa.text("is_primary IS TRUE"),
    )

    op.create_table(
        "enrollments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("school_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("section_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("started_on", sa.Date(), nullable=False),
        sa.Column("ended_on", sa.Date(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["school_id"],
            ["schools.id"],
            name="fk_enrollments_school_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["school_id", "student_id"],
            ["students.school_id", "students.id"],
            name="fk_enrollments_school_student",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["school_id", "section_id"],
            ["sections.school_id", "sections.id"],
            name="fk_enrollments_school_section",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("school_id", "id", name="uq_enrollments_school_id_id"),
    )
    op.create_index(
        "uq_enrollments_school_student_open",
        "enrollments",
        ["school_id", "student_id"],
        unique=True,
        postgresql_where=sa.text("ended_on IS NULL"),
    )
    op.create_index(
        "ix_enrollments_school_id_section_id",
        "enrollments",
        ["school_id", "section_id"],
        unique=False,
    )

    op.create_table(
        "teacher_assignments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("school_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("section_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["school_id"],
            ["schools.id"],
            name="fk_teacher_assignments_school_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["school_id", "user_id"],
            ["users.school_id", "users.id"],
            name="fk_teacher_assignments_school_user",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["school_id", "section_id"],
            ["sections.school_id", "sections.id"],
            name="fk_teacher_assignments_school_section",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["school_id", "subject_id"],
            ["subjects.school_id", "subjects.id"],
            name="fk_teacher_assignments_school_subject",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "school_id",
            "user_id",
            "section_id",
            "subject_id",
            name="uq_teacher_assignments_school_user_section_subject",
        ),
        sa.UniqueConstraint("school_id", "id", name="uq_teacher_assignments_school_id_id"),
    )
    op.create_index(
        "ix_teacher_assignments_school_id_user_id",
        "teacher_assignments",
        ["school_id", "user_id"],
        unique=False,
    )
    op.create_index(
        "ix_teacher_assignments_school_id_section_id",
        "teacher_assignments",
        ["school_id", "section_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_teacher_assignments_school_id_section_id", table_name="teacher_assignments")
    op.drop_index("ix_teacher_assignments_school_id_user_id", table_name="teacher_assignments")
    op.drop_table("teacher_assignments")
    op.drop_index("ix_enrollments_school_id_section_id", table_name="enrollments")
    op.drop_index("uq_enrollments_school_student_open", table_name="enrollments")
    op.drop_table("enrollments")
    op.drop_index("uq_guardians_school_student_primary", table_name="guardians")
    op.drop_index("ix_guardians_school_id_phone_e164", table_name="guardians")
    op.drop_table("guardians")
    op.drop_index("ix_students_school_id_status", table_name="students")
    op.drop_table("students")
    op.drop_table("sections")
    op.drop_table("subjects")
