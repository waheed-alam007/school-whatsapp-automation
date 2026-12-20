from uuid import uuid4

from alembic import command
from alembic.config import Config
from app.core.config import get_settings
from app.core.db import engine
from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError, IntegrityError


def _alembic_config() -> Config:
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", get_settings().database_url)
    return config


STUDENT_TABLES = {
    "subjects",
    "sections",
    "students",
    "guardians",
    "enrollments",
    "teacher_assignments",
}


def test_students_migration_upgrade_creates_section_9_3_tables() -> None:
    config = _alembic_config()
    try:
        command.upgrade(config, "head")
        engine.dispose()
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        assert STUDENT_TABLES.issubset(tables)

        assert {column["name"] for column in inspector.get_columns("subjects")} == {
            "id",
            "school_id",
            "name",
            "created_at",
            "updated_at",
        }
        assert {column["name"] for column in inspector.get_columns("sections")} == {
            "id",
            "school_id",
            "academic_year",
            "grade_label",
            "name",
            "created_at",
            "updated_at",
        }
        assert {column["name"] for column in inspector.get_columns("students")} == {
            "id",
            "school_id",
            "admission_no",
            "first_name",
            "last_name",
            "date_of_birth",
            "gender",
            "status",
            "created_at",
            "updated_at",
        }
        assert {column["name"] for column in inspector.get_columns("guardians")} == {
            "id",
            "school_id",
            "student_id",
            "full_name",
            "phone_e164",
            "relationship",
            "is_primary",
            "whatsapp_opt_in_at",
            "created_at",
            "updated_at",
        }
        assert {column["name"] for column in inspector.get_columns("enrollments")} == {
            "id",
            "school_id",
            "student_id",
            "section_id",
            "started_on",
            "ended_on",
            "created_at",
            "updated_at",
        }
        assert {column["name"] for column in inspector.get_columns("teacher_assignments")} == {
            "id",
            "school_id",
            "user_id",
            "section_id",
            "subject_id",
            "created_at",
        }

        subject_uniques = {
            constraint["name"] for constraint in inspector.get_unique_constraints("subjects")
        }
        assert "uq_subjects_school_id_name" in subject_uniques
        assert "uq_subjects_school_id_id" in subject_uniques
        section_uniques = {
            constraint["name"] for constraint in inspector.get_unique_constraints("sections")
        }
        assert "uq_sections_school_year_grade_name" in section_uniques
        assert "uq_sections_school_id_id" in section_uniques
        student_uniques = {
            constraint["name"] for constraint in inspector.get_unique_constraints("students")
        }
        assert "uq_students_school_id_admission_no" in student_uniques
        assert "uq_students_school_id_id" in student_uniques
        guardian_uniques = {
            constraint["name"] for constraint in inspector.get_unique_constraints("guardians")
        }
        assert "uq_guardians_school_student_phone" in guardian_uniques
        assignment_uniques = {
            constraint["name"]
            for constraint in inspector.get_unique_constraints("teacher_assignments")
        }
        assert "uq_teacher_assignments_school_user_section_subject" in assignment_uniques

        student_indexes = {index["name"] for index in inspector.get_indexes("students")}
        assert "ix_students_school_id_status" in student_indexes
        guardian_indexes = {index["name"]: index for index in inspector.get_indexes("guardians")}
        assert "ix_guardians_school_id_phone_e164" in guardian_indexes
        assert guardian_indexes["uq_guardians_school_student_primary"]["unique"] is True
        enrollment_indexes = {
            index["name"]: index for index in inspector.get_indexes("enrollments")
        }
        assert enrollment_indexes["uq_enrollments_school_student_open"]["unique"] is True
        assert "ix_enrollments_school_id_section_id" in enrollment_indexes
        assignment_indexes = {
            index["name"] for index in inspector.get_indexes("teacher_assignments")
        }
        assert "ix_teacher_assignments_school_id_user_id" in assignment_indexes
        assert "ix_teacher_assignments_school_id_section_id" in assignment_indexes

        student_checks = {
            constraint["name"] for constraint in inspector.get_check_constraints("students")
        }
        assert "ck_students_status" in student_checks

        with engine.connect() as connection:
            version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
        assert version == "0004_create_students_tables"
    finally:
        command.upgrade(config, "head")
        engine.dispose()


def _seed_two_schools() -> dict[str, object]:
    ids = {
        "school_a": uuid4(),
        "school_b": uuid4(),
        "user_a": uuid4(),
        "user_b": uuid4(),
        "subject_a": uuid4(),
        "subject_b": uuid4(),
        "section_a": uuid4(),
        "section_b": uuid4(),
        "student_a": uuid4(),
        "student_b": uuid4(),
    }
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO schools (id, name, slug, timezone, status)
                VALUES
                    (:school_a, 'School A', :slug_a, 'Asia/Karachi', 'active'),
                    (:school_b, 'School B', :slug_b, 'Asia/Karachi', 'active')
                """
            ),
            {
                "school_a": ids["school_a"],
                "school_b": ids["school_b"],
                "slug_a": f"a-{ids['school_a'].hex[:10]}",
                "slug_b": f"b-{ids['school_b'].hex[:10]}",
            },
        )
        connection.execute(
            text(
                """
                INSERT INTO users (id, school_id, email, password_hash, full_name, role)
                VALUES
                    (:user_a, :school_a, :email_a, 'hash', 'Teacher A', 'teacher'),
                    (:user_b, :school_b, :email_b, 'hash', 'Teacher B', 'teacher')
                """
            ),
            {
                "user_a": ids["user_a"],
                "user_b": ids["user_b"],
                "school_a": ids["school_a"],
                "school_b": ids["school_b"],
                "email_a": f"teacher-a-{ids['user_a'].hex[:8]}@example.test",
                "email_b": f"teacher-b-{ids['user_b'].hex[:8]}@example.test",
            },
        )
        connection.execute(
            text(
                """
                INSERT INTO subjects (id, school_id, name)
                VALUES
                    (:subject_a, :school_a, 'Math'),
                    (:subject_b, :school_b, 'Math')
                """
            ),
            ids,
        )
        connection.execute(
            text(
                """
                INSERT INTO sections (id, school_id, academic_year, grade_label, name)
                VALUES
                    (:section_a, :school_a, '2026', '5', 'A'),
                    (:section_b, :school_b, '2026', '5', 'A')
                """
            ),
            ids,
        )
        connection.execute(
            text(
                """
                INSERT INTO students (
                    id, school_id, admission_no, first_name, last_name, status
                ) VALUES
                    (:student_a, :school_a, 'A-1', 'Ali', 'Khan', 'active'),
                    (:student_b, :school_b, 'B-1', 'Sara', 'Ahmed', 'active')
                """
            ),
            ids,
        )
    return ids


def _cleanup_two_schools(ids: dict[str, object]) -> None:
    with engine.begin() as connection:
        connection.execute(
            text("DELETE FROM teacher_assignments WHERE school_id IN (:school_a, :school_b)"),
            ids,
        )
        connection.execute(
            text("DELETE FROM enrollments WHERE school_id IN (:school_a, :school_b)"),
            ids,
        )
        connection.execute(
            text("DELETE FROM guardians WHERE school_id IN (:school_a, :school_b)"),
            ids,
        )
        connection.execute(
            text("DELETE FROM students WHERE school_id IN (:school_a, :school_b)"),
            ids,
        )
        connection.execute(
            text("DELETE FROM sections WHERE school_id IN (:school_a, :school_b)"),
            ids,
        )
        connection.execute(
            text("DELETE FROM subjects WHERE school_id IN (:school_a, :school_b)"),
            ids,
        )
        connection.execute(
            text("DELETE FROM users WHERE school_id IN (:school_a, :school_b)"),
            ids,
        )
        connection.execute(
            text("DELETE FROM schools WHERE id IN (:school_a, :school_b)"),
            ids,
        )


def test_guardian_enrollment_and_assignment_reject_cross_school_parents() -> None:
    ids = _seed_two_schools()
    try:
        try:
            with engine.begin() as connection:
                connection.execute(
                    text(
                        """
                        INSERT INTO guardians (
                            id, school_id, student_id, full_name, phone_e164, relationship
                        ) VALUES (
                            :id, :school_b, :student_a, 'Parent', '+923001111111', 'mother'
                        )
                        """
                    ),
                    {"id": uuid4(), "school_b": ids["school_b"], "student_a": ids["student_a"]},
                )
            raise AssertionError("cross-school guardian insert should fail")
        except (IntegrityError, DBAPIError):
            pass

        try:
            with engine.begin() as connection:
                connection.execute(
                    text(
                        """
                        INSERT INTO enrollments (
                            id, school_id, student_id, section_id, started_on
                        ) VALUES (
                            :id, :school_a, :student_a, :section_b, CURRENT_DATE
                        )
                        """
                    ),
                    {
                        "id": uuid4(),
                        "school_a": ids["school_a"],
                        "student_a": ids["student_a"],
                        "section_b": ids["section_b"],
                    },
                )
            raise AssertionError("cross-school enrollment insert should fail")
        except (IntegrityError, DBAPIError):
            pass

        try:
            with engine.begin() as connection:
                connection.execute(
                    text(
                        """
                        INSERT INTO teacher_assignments (
                            id, school_id, user_id, section_id, subject_id
                        ) VALUES (
                            :id, :school_a, :user_b, :section_a, :subject_a
                        )
                        """
                    ),
                    {
                        "id": uuid4(),
                        "school_a": ids["school_a"],
                        "user_b": ids["user_b"],
                        "section_a": ids["section_a"],
                        "subject_a": ids["subject_a"],
                    },
                )
            raise AssertionError("cross-school assignment insert should fail")
        except (IntegrityError, DBAPIError):
            pass
    finally:
        _cleanup_two_schools(ids)


def test_partial_unique_indexes_enforce_one_primary_guardian_and_one_open_enrollment() -> None:
    ids = _seed_two_schools()
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO guardians (
                        id, school_id, student_id, full_name, phone_e164,
                        relationship, is_primary
                    ) VALUES (
                        :id, :school_a, :student_a, 'Primary Parent',
                        '+923001111111', 'mother', true
                    )
                    """
                ),
                {"id": uuid4(), "school_a": ids["school_a"], "student_a": ids["student_a"]},
            )
        try:
            with engine.begin() as connection:
                connection.execute(
                    text(
                        """
                        INSERT INTO guardians (
                            id, school_id, student_id, full_name, phone_e164,
                            relationship, is_primary
                        ) VALUES (
                            :id, :school_a, :student_a, 'Second Primary',
                            '+923002222222', 'father', true
                        )
                        """
                    ),
                    {"id": uuid4(), "school_a": ids["school_a"], "student_a": ids["student_a"]},
                )
            raise AssertionError("second primary guardian should fail")
        except (IntegrityError, DBAPIError):
            pass

        with engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO enrollments (
                        id, school_id, student_id, section_id, started_on
                    ) VALUES (
                        :id, :school_a, :student_a, :section_a, CURRENT_DATE
                    )
                    """
                ),
                {
                    "id": uuid4(),
                    "school_a": ids["school_a"],
                    "student_a": ids["student_a"],
                    "section_a": ids["section_a"],
                },
            )
        try:
            with engine.begin() as connection:
                connection.execute(
                    text(
                        """
                        INSERT INTO enrollments (
                            id, school_id, student_id, section_id, started_on
                        ) VALUES (
                            :id, :school_a, :student_a, :section_a, CURRENT_DATE
                        )
                        """
                    ),
                    {
                        "id": uuid4(),
                        "school_a": ids["school_a"],
                        "student_a": ids["student_a"],
                        "section_a": ids["section_a"],
                    },
                )
            raise AssertionError("second open enrollment should fail")
        except (IntegrityError, DBAPIError):
            pass
    finally:
        _cleanup_two_schools(ids)


def test_students_migration_downgrade_leaves_m3_tables() -> None:
    config = _alembic_config()
    try:
        command.downgrade(config, "0003_create_auth_audit_tables")
        engine.dispose()
        tables = set(inspect(engine).get_table_names())
        assert STUDENT_TABLES.isdisjoint(tables)
        assert {
            "schools",
            "users",
            "refresh_tokens",
            "audit_logs",
            "wa_contacts",
            "message_templates",
            "outbound_messages",
            "inbound_messages",
            "webhook_events",
        }.issubset(tables)
    finally:
        command.upgrade(config, "head")
        engine.dispose()
