import os
from datetime import datetime
from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime, Text, JSON, event, LargeBinary
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:////app/data/byd_dashboard.db")

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
)

if DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def set_wal(dbapi_con, _):
        dbapi_con.execute("PRAGMA journal_mode=WAL")
        dbapi_con.execute("PRAGMA busy_timeout=10000")

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


class UploadTask(Base):
    """Upload işlem durumu — memory cache yerine DB'de tutulur."""
    __tablename__ = "upload_tasks"
    id          = Column(String(40), primary_key=True)   # batch_id
    tip         = Column(String(10), nullable=False)      # satis | servis
    status      = Column(String(20), default="processing") # processing|done|error
    total       = Column(Integer)
    ton_counts  = Column(JSON)
    preview     = Column(JSON)
    excel_data  = Column(LargeBinary)                    # işlenmiş Excel bytes
    error_msg   = Column(Text)
    created_at  = Column(DateTime, default=datetime.utcnow)


class SurveyRecord(Base):
    __tablename__ = "survey_records"
    id            = Column(Integer, primary_key=True, index=True)
    tip           = Column(String(10),  nullable=False, index=True)  # satis | servis
    bolge         = Column(String(20))
    bayi          = Column(String(80),  index=True)
    bayi_grubu    = Column(String(5))
    musteri       = Column(String(120))
    sasi_no       = Column(String(50))
    is_emri_no    = Column(String(50))
    fatura_tarihi = Column(DateTime)
    anket_tarihi  = Column(DateTime, index=True)
    ay            = Column(String(20))
    uzun_anket_mi = Column(String(5))
    tavsiye       = Column(Float)
    ton           = Column(String(15), index=True)
    tavsiye_notu  = Column(Text)
    sentimental_1 = Column(String(120))
    sentimental_2 = Column(String(200))
    survey_data   = Column(JSON)
    upload_batch  = Column(String(40))
    created_at    = Column(DateTime, default=datetime.utcnow)


def init_db():
    Base.metadata.create_all(bind=engine, checkfirst=True)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
