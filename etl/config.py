# -*- coding: utf-8 -*-
"""全局配置:数据库连接、原始数据目录与报告输出路径"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')

DB_CONFIG = {
    'host': os.getenv('DB_HOST', 'localhost'),
    'port': os.getenv('DB_PORT', '5432'),
    'user': os.getenv('DB_USER', 'postgres'),
    'password': os.getenv('DB_PASSWORD', ''),
    'database': os.getenv('DB_NAME', 'retail_dw'),
}

RAW_DIR = BASE_DIR / 'data' / 'raw'
RAW_FILE_CANDIDATES = ('Online Retail.xlsx', 'Online Retail.csv')
QUALITY_REPORT_PATH = BASE_DIR / 'docs' / '数据质量报告.md'
PERF_REPORT_PATH = BASE_DIR / 'docs' / '性能对比报告.md'
