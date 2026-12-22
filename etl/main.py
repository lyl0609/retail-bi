# -*- coding: utf-8 -*-
"""ETL 入口:Online Retail → 分层数仓(ODS/DWD/DWS/ADS)+ 数据质量报告
运行:python etl/main.py
前提:PostgreSQL 已启动且 retail_dw 数据库存在
"""
import logging
import sys
import time

from config import QUALITY_REPORT_PATH, RAW_DIR
from extract import find_raw_file
from load import LOAD_ORDER, load_all
from quality import write_quality_report
from transform import build_all

logger = logging.getLogger(__name__)


class _MaxLevelFilter(logging.Filter):
    """WARNING 及以下输出到 stdout,ERROR 及以上单独输出到 stderr"""

    def __init__(self, level: int):
        super().__init__()
        self._level = level

    def filter(self, record: logging.LogRecord) -> bool:
        return record.levelno < self._level


def _configure_logging() -> None:
    # Windows 控制台默认 GBK,显式用 UTF-8 输出,避免中文日志乱码
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')

    formatter = logging.Formatter(
        '%(asctime)s [%(levelname)s] %(message)s', datefmt='%H:%M:%S')
    root = logging.getLogger()
    root.setLevel(logging.INFO)

    stdout_handler = logging.StreamHandler(sys.stdout)
    stdout_handler.setFormatter(formatter)
    stdout_handler.addFilter(_MaxLevelFilter(logging.ERROR))
    root.addHandler(stdout_handler)

    stderr_handler = logging.StreamHandler(sys.stderr)
    stderr_handler.setLevel(logging.ERROR)
    stderr_handler.setFormatter(formatter)
    root.addHandler(stderr_handler)


def main() -> None:
    _configure_logging()
    started = time.time()
    try:
        raw_path = find_raw_file(RAW_DIR)
        logger.info('读取数据文件:%s', raw_path.name)
        tables, stats = build_all(raw_path)

        for table_name in LOAD_ORDER:
            logger.info('  %-24s %10s 行',
                        table_name, f'{len(tables[table_name]):,}')

        load_all(tables, stats)

        try:
            write_quality_report(
                stats, QUALITY_REPORT_PATH, source_name=raw_path.name)
        except Exception:
            # 数据事务已提交,报告失败不改变装载结果,但必须以非零码提示
            logger.exception('数据已成功装载(事务已提交),但质量报告生成失败')
            sys.exit(2)
        logger.info('数据质量报告 → %s', QUALITY_REPORT_PATH)
    except SystemExit:
        raise
    except Exception:
        logger.exception('ETL 失败')
        sys.exit(1)
    finally:
        logger.info('ETL 总耗时 %.1f 秒', time.time() - started)


if __name__ == '__main__':
    main()
