# -*- coding: utf-8 -*-
"""提取层:读取 UCI Online Retail 原始文件(兼容 xlsx / csv)

原始数据保持原样进入 ODS 层,清洗逻辑全部在 transform.py 中完成。
"""
import logging
from pathlib import Path

import pandas as pd

from config import RAW_FILE_CANDIDATES

logger = logging.getLogger(__name__)

REQUIRED_COLUMNS = (
    'InvoiceNo', 'StockCode', 'Description', 'Quantity',
    'InvoiceDate', 'UnitPrice', 'CustomerID', 'Country',
)

# 标识列按文本读取,避免 Excel 把数字型编码转成浮点数;
# Description 强制文本,防止个别数值型描述被误判为缺失
READ_DTYPES = {
    'InvoiceNo': str, 'StockCode': str, 'CustomerID': str, 'Description': str,
}

# 编码尝试顺序:utf-8-sig 兼容带/不带 BOM,最后回退官方数据集的 latin-1
CSV_ENCODINGS = ('utf-8-sig', 'utf-8', 'latin-1')


def find_raw_file(raw_dir: Path) -> Path:
    """返回 raw_dir 下第一个存在的原始数据文件,不存在则抛 FileNotFoundError"""
    for name in RAW_FILE_CANDIDATES:
        path = raw_dir / name
        if path.exists():
            return path
    raise FileNotFoundError(
        f'{raw_dir} 下未找到 {" / ".join(RAW_FILE_CANDIDATES)},请先放入数据集')


def _read_csv(path: Path) -> pd.DataFrame:
    """按 UTF-8 → latin-1 依次尝试解码;回退 latin-1 时告警,便于发现编码问题"""
    last_error = None
    for encoding in CSV_ENCODINGS:
        try:
            df = pd.read_csv(path, encoding=encoding, dtype=READ_DTYPES)
            if encoding == 'latin-1':
                logger.warning(
                    'CSV %s 无法按 UTF-8 解码,已回退 latin-1;'
                    '若中文显示异常请将文件转存为 UTF-8', path)
            else:
                logger.debug('CSV %s 使用编码 %s 读取', path, encoding)
            return df
        except UnicodeDecodeError as exc:
            logger.debug('CSV %s 按 %s 解码失败', path, encoding)
            last_error = exc
    raise ValueError(
        f'无法解码 CSV 文件 {path},已尝试编码:{CSV_ENCODINGS}') from last_error


def read_raw(path: Path) -> pd.DataFrame:
    """读取原始交易数据,并校验必需列是否存在"""
    suffix = path.suffix.lower()
    if suffix == '.xlsx':
        df = pd.read_excel(path, dtype=READ_DTYPES)
    elif suffix == '.csv':
        df = _read_csv(path)
    else:
        raise ValueError(f'不支持的数据文件格式:{path.suffix}')

    # 去掉列名首尾空白与 UTF-8 BOM,避免 KeyError 指向错误的列名
    df.columns = [c.strip().lstrip('﻿') for c in df.columns]
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f'数据文件缺少必需列:{missing}')
    return df
