# -*- coding: utf-8 -*-
"""数据库引擎"""
from sqlalchemy import create_engine

from config import DB_URL

engine = create_engine(DB_URL, pool_pre_ping=True)
