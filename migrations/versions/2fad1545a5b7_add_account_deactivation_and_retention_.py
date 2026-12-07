"""Add account deactivation and retention constraints."""

from alembic import op
import sqlalchemy as sa


revision = "2fad1545a5b7"
down_revision = "c543bfc3a1df"
branch_labels = None
depends_on = None


FK_NAMING = {
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"
}


def upgrade():
    # Preserve historical analyses when a user account is deleted.
    with op.batch_alter_table(
        "analyses",
        naming_convention=FK_NAMING
    ) as batch_op:
        batch_op.drop_constraint(
            "fk_analyses_user_id_users",
            type_="foreignkey"
        )
        batch_op.create_foreign_key(
            "fk_analyses_user_id_users",
            "users",
            ["user_id"],
            ["id"],
            ondelete="RESTRICT"
        )

    # Preserve historical chat messages and conversations.
    with op.batch_alter_table(
        "chat_messages",
        naming_convention=FK_NAMING
    ) as batch_op:
        batch_op.drop_constraint(
            "fk_chat_messages_conversation_id_conversations",
            type_="foreignkey"
        )
        batch_op.create_foreign_key(
            "fk_chat_messages_conversation_id_conversations",
            "conversations",
            ["conversation_id"],
            ["id"],
            ondelete="RESTRICT"
        )

    with op.batch_alter_table(
        "conversations",
        naming_convention=FK_NAMING
    ) as batch_op:
        batch_op.drop_constraint(
            "fk_conversations_user_id_users",
            type_="foreignkey"
        )
        batch_op.create_foreign_key(
            "fk_conversations_user_id_users",
            "users",
            ["user_id"],
            ["id"],
            ondelete="RESTRICT"
        )

    # Preserve uploaded policy documents and their ownership history.
    with op.batch_alter_table(
        "documents",
        naming_convention=FK_NAMING
    ) as batch_op:
        batch_op.drop_constraint(
            "fk_documents_user_id_users",
            type_="foreignkey"
        )
        batch_op.create_foreign_key(
            "fk_documents_user_id_users",
            "users",
            ["user_id"],
            ["id"],
            ondelete="RESTRICT"
        )

    # Add account fields without assuming existing rows are empty.
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(
            sa.Column("is_active", sa.Boolean(), nullable=True)
        )
        batch_op.add_column(
            sa.Column("deactivated_at", sa.DateTime(), nullable=True)
        )
        batch_op.create_index(
            "ix_users_is_active",
            ["is_active"],
            unique=False
        )

    # Existing accounts remain active unless explicitly deactivated.
    op.execute(
        sa.text("UPDATE users SET is_active = 1 WHERE is_active IS NULL")
    )

    # Enforce the non-null requirement after existing rows are populated.
    with op.batch_alter_table("users") as batch_op:
        batch_op.alter_column(
            "is_active",
            existing_type=sa.Boolean(),
            nullable=False
        )


def downgrade():
    # Restore the original cascading relationship behaviour.
    with op.batch_alter_table(
        "users"
    ) as batch_op:
        batch_op.drop_index("ix_users_is_active")
        batch_op.drop_column("deactivated_at")
        batch_op.drop_column("is_active")

    with op.batch_alter_table(
        "documents",
        naming_convention=FK_NAMING
    ) as batch_op:
        batch_op.drop_constraint(
            "fk_documents_user_id_users",
            type_="foreignkey"
        )
        batch_op.create_foreign_key(
            "fk_documents_user_id_users",
            "users",
            ["user_id"],
            ["id"],
            ondelete="CASCADE"
        )

    with op.batch_alter_table(
        "conversations",
        naming_convention=FK_NAMING
    ) as batch_op:
        batch_op.drop_constraint(
            "fk_conversations_user_id_users",
            type_="foreignkey"
        )
        batch_op.create_foreign_key(
            "fk_conversations_user_id_users",
            "users",
            ["user_id"],
            ["id"],
            ondelete="CASCADE"
        )

    with op.batch_alter_table(
        "chat_messages",
        naming_convention=FK_NAMING
    ) as batch_op:
        batch_op.drop_constraint(
            "fk_chat_messages_conversation_id_conversations",
            type_="foreignkey"
        )
        batch_op.create_foreign_key(
            "fk_chat_messages_conversation_id_conversations",
            "conversations",
            ["conversation_id"],
            ["id"],
            ondelete="CASCADE"
        )

    with op.batch_alter_table(
        "analyses",
        naming_convention=FK_NAMING
    ) as batch_op:
        batch_op.drop_constraint(
            "fk_analyses_user_id_users",
            type_="foreignkey"
        )
        batch_op.create_foreign_key(
            "fk_analyses_user_id_users",
            "users",
            ["user_id"],
            ["id"],
            ondelete="CASCADE"
        )
