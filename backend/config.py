# -*- coding: utf-8 -*-
"""后端配置:读取根目录 .env,构造并校验数据库连接 URL"""
import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import URL

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')


def _db_params() -> dict:
    """校验数据库配置,缺失或非法时抛出带变量名的明确错误"""
    values = {
        'host': os.getenv('DB_HOST', 'localhost'),
        'port': os.getenv('DB_PORT', '5432'),
        'user': os.getenv('DB_USER', 'postgres'),
        'password': os.getenv('DB_PASSWORD', ''),
        'database': os.getenv('DB_NAME', 'retail_dw'),
    }
    env_keys = {'DB_HOST': 'host', 'DB_PORT': 'port',
                'DB_USER': 'user', 'DB_NAME': 'database'}
    missing = [env_name for env_name, key in env_keys.items()
               if not str(values[key]).strip()]
    if missing:
        raise ValueError(f'数据库配置缺失:{missing},请检查 .env')
    try:
        port = int(values['port'])
    except ValueError as exc:
        raise ValueError(
            f'DB_PORT 必须是整数,当前值:{values["port"]!r}') from exc
    if not 1 <= port <= 65535:
        raise ValueError(f'DB_PORT 超出范围(1-65535),当前值:{port}')
    return {
        'username': values['user'],
        'password': values['password'],
        'host': values['host'],
        'port': port,
        'database': values['database'],
    }


# URL.create 会自动转义密码中的 @ : / 等特殊字符
DB_URL = URL.create('postgresql+psycopg2', **_db_params())
