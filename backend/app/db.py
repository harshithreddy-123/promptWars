from sqlalchemy import create_engine,String,Text,Float,DateTime,UniqueConstraint,Index,ForeignKey,inspect,text,Boolean
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import DeclarativeBase,Mapped,mapped_column,sessionmaker
from datetime import datetime,timezone
from pgvector.sqlalchemy import Vector
from .config import DB_URL


@compiles(Vector, "sqlite")
def compile_vector_sqlite(type_, compiler, **kwargs):
    return "JSON"


engine=create_engine(DB_URL,connect_args={"check_same_thread":False} if DB_URL.startswith("sqlite") else {})
Session=sessionmaker(engine,autoflush=False,autocommit=False)
class Base(DeclarativeBase):pass

class Item(Base):
 __tablename__="items"
 id:Mapped[str]=mapped_column(String(36),primary_key=True)
 owner_id:Mapped[str]=mapped_column(String(36),index=True)
 kind:Mapped[str]=mapped_column(String(8),index=True)
 title:Mapped[str]=mapped_column(String(100));category:Mapped[str]=mapped_column(String(50))
 description:Mapped[str]=mapped_column(Text);location:Mapped[str]=mapped_column(String(180))
 occurred_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
 text_embedding_json:Mapped[str|None]=mapped_column(Text,nullable=True)
 image_embedding_json:Mapped[str|None]=mapped_column(Text,nullable=True)
 description_vector:Mapped[list[float]|None]=mapped_column(Vector(384),nullable=True)
 visual_vector:Mapped[list[float]|None]=mapped_column(Vector(512),nullable=True)
 visual_attributes_json:Mapped[str]=mapped_column(Text,default="{}")
 latitude:Mapped[float|None]=mapped_column(Float,nullable=True)
 longitude:Mapped[float|None]=mapped_column(Float,nullable=True)
 fingerprint:Mapped[str|None]=mapped_column(String(64),nullable=True,index=True)
 image_storage_path:Mapped[str|None]=mapped_column(Text,nullable=True)
 created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))
class Match(Base):
 __tablename__="matches"
 id:Mapped[str]=mapped_column(String(36),primary_key=True)
 lost_id:Mapped[str]=mapped_column(String(36));found_id:Mapped[str]=mapped_column(String(36))
 score:Mapped[float]=mapped_column(Float);reasons:Mapped[str]=mapped_column(Text)
 components_json:Mapped[str]=mapped_column(Text,default="{}")
 conflicts_json:Mapped[str]=mapped_column(Text,default="[]")
 confidence_level:Mapped[str]=mapped_column(String(16),default="low")
 ambiguous:Mapped[bool]=mapped_column(Boolean,default=False)
 status:Mapped[str]=mapped_column(String(32),default="potential")
 __table_args__=(UniqueConstraint("lost_id","found_id",name="uq_lost_found_match"),Index("ix_match_status","status"))

class Verification(Base):
 __tablename__="verifications"
 id:Mapped[str]=mapped_column(String(36),primary_key=True)
 match_id:Mapped[str]=mapped_column(String(36),ForeignKey("matches.id"),unique=True,index=True)
 questions:Mapped[str]=mapped_column(Text)
 answers:Mapped[str]=mapped_column(Text,default="[]")
 evaluation:Mapped[str]=mapped_column(Text,default="{}")
 status:Mapped[str]=mapped_column(String(32),default="pending")
 created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))

class Notification(Base):
 __tablename__="notifications"
 id:Mapped[str]=mapped_column(String(36),primary_key=True)
 recipient:Mapped[str]=mapped_column(String(320),index=True)
 match_id:Mapped[str]=mapped_column(String(36),ForeignKey("matches.id"),index=True)
 channel:Mapped[str]=mapped_column(String(16),default="email")
 status:Mapped[str]=mapped_column(String(32),default="queued")
 attempts:Mapped[int]=mapped_column(default=0)
 error:Mapped[str|None]=mapped_column(Text,nullable=True)
 created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))
 updated_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))
 __table_args__=(UniqueConstraint("recipient","match_id","channel",name="uq_notification_recipient_match"),)

class RecoveryEvent(Base):
 __tablename__="recovery_events"
 id:Mapped[str]=mapped_column(String(36),primary_key=True)
 match_id:Mapped[str]=mapped_column(String(36),ForeignKey("matches.id"),index=True)
 actor:Mapped[str]=mapped_column(String(320),index=True)
 from_status:Mapped[str]=mapped_column(String(32))
 to_status:Mapped[str]=mapped_column(String(32))
 reason:Mapped[str|None]=mapped_column(Text,nullable=True)
 created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))

class PrivateClue(Base):
 __tablename__="item_private_clues"
 item_id:Mapped[str]=mapped_column(String(36),ForeignKey("items.id"),primary_key=True)
 owner_id:Mapped[str]=mapped_column(String(36),index=True)
 clues_json:Mapped[str]=mapped_column(Text)
 created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))

class AuditEvent(Base):
 __tablename__="audit_events"
 id:Mapped[str]=mapped_column(String(36),primary_key=True)
 actor_id:Mapped[str]=mapped_column(String(36),index=True)
 action:Mapped[str]=mapped_column(String(64),index=True)
 resource_type:Mapped[str]=mapped_column(String(32))
 resource_id:Mapped[str]=mapped_column(String(36),index=True)
 metadata_json:Mapped[str]=mapped_column(Text,default="{}")
 created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))


def init():
    if engine.dialect.name == "postgresql":
        with engine.begin() as connection:
            connection.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
        required_tables = {
            "items",
            "matches",
            "item_private_clues",
            "verifications",
            "notifications",
            "recovery_events",
            "audit_events",
        }
        missing_tables = required_tables - set(inspect(engine).get_table_names())
        if missing_tables:
            raise RuntimeError(
                "Supabase schema is incomplete; apply supabase/schema.sql. "
                f"Missing: {', '.join(sorted(missing_tables))}"
            )
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE INDEX IF NOT EXISTS ix_items_description_vector_hnsw "
                "ON items USING hnsw (description_vector vector_cosine_ops)"
            )
            connection.exec_driver_sql(
                "CREATE INDEX IF NOT EXISTS ix_items_visual_vector_hnsw "
                "ON items USING hnsw (visual_vector vector_cosine_ops)"
            )
        return
    Base.metadata.create_all(engine)
    if "items" in inspect(engine).get_table_names():
        columns={column["name"] for column in inspect(engine).get_columns("items")}
        vector_type = "VECTOR" if engine.dialect.name == "postgresql" else "JSON"
        required_columns = {
            "text_embedding_json": "TEXT",
            "image_embedding_json": "TEXT",
            "visual_attributes_json": "TEXT",
            "description_vector": f"{vector_type}(384)" if vector_type == "VECTOR" else vector_type,
            "visual_vector": f"{vector_type}(512)" if vector_type == "VECTOR" else vector_type,
            "latitude": "FLOAT",
            "longitude": "FLOAT",
            "fingerprint": "VARCHAR(64)",
            "owner_id": "VARCHAR(36)",
            "image_storage_path": "TEXT",
            "description_vector": f"{vector_type}(384)" if vector_type == "VECTOR" else vector_type,
            "visual_vector": f"{vector_type}(512)" if vector_type == "VECTOR" else vector_type,
            "latitude": "FLOAT",
            "longitude": "FLOAT",
        }
        with engine.begin() as connection:
            for name, column_type in required_columns.items():
                if name not in columns:
                    connection.execute(text(f"ALTER TABLE items ADD COLUMN {name} {column_type}"))
    if "matches" in inspect(engine).get_table_names():
        columns={column["name"] for column in inspect(engine).get_columns("matches")}
        required_columns = {
            "components_json": "TEXT DEFAULT '{}'",
            "conflicts_json": "TEXT DEFAULT '[]'",
            "confidence_level": "VARCHAR(16) DEFAULT 'low'",
            "ambiguous": "BOOLEAN DEFAULT FALSE",
        }
        with engine.begin() as connection:
            for name, column_type in required_columns.items():
                if name not in columns:
                    connection.execute(text(f"ALTER TABLE matches ADD COLUMN {name} {column_type}"))
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_items_fingerprint ON items (fingerprint)"
        )
        connection.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_matches_lost_found ON matches (lost_id, found_id)"
        )
