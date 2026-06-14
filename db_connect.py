from sqlalchemy import create_engine
from sqlalchemy.engine import URL
import os
import streamlit as st


_ENGINE = None


def db_connect():
    """创建并复用数据库引擎。"""
    global _ENGINE
    if _ENGINE is not None:
        return _ENGINE

    # Render/Railway 等部署环境优先使用环境变量。
    db_user = (os.getenv("DB_USER") or os.getenv("db_user") or "").strip()
    db_password = (os.getenv("DB_PASSWORD") or os.getenv("db_password") or "").strip()
    db_host = (os.getenv("DB_HOST") or os.getenv("db_host") or "mysql2.sqlpub.com").strip()
    db_port = (os.getenv("DB_PORT") or os.getenv("db_port") or "3307").strip()
    db_name = (os.getenv("DB_NAME") or os.getenv("db_name") or "all_stock").strip()

    # 兼容本地 streamlit secrets。
    if (not db_user or not db_password):
        try:
            if not db_user:
                db_user = str(st.secrets.get("db_user", "")).strip()
            if not db_password:
                db_password = str(st.secrets.get("db_password", "")).strip()
        except (AttributeError, KeyError, TypeError):
            pass

    if not db_user or not db_password:
        raise ValueError("Missing DB credentials: set DB_USER/DB_PASSWORD or streamlit secrets.")

    database_url = URL.create(
        drivername="mysql+pymysql",
        username=db_user,
        password=db_password,
        host=db_host,
        port=int(db_port),
        database=db_name,
    )

    _ENGINE = create_engine(
        database_url,
        pool_pre_ping=True,
        pool_recycle=3600,
    )
    return _ENGINE
