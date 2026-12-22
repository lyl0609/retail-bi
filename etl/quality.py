# -*- coding: utf-8 -*-
"""数据质量统计与报告生成

统计项在 transform.clean 中采集,本模块负责写入 Markdown 报告。
报告中的每个数字都来自同一份 stats(同时写入 meta.etl_quality_stats),
保证文档与数据库口径一致、可追溯。
"""
from datetime import datetime
from pathlib import Path

# 报告表格列(与 stats 字典字段对应)
_TABLE_HEADER = (
    '| 检查项 | 层级 | 行数 | 占原始比例 | 说明 |',
    '|---|---|---|---|---|',
)


def write_quality_report(stats: list, path: Path,
                         source_name: str = 'Online Retail') -> None:
    """将质量统计写入 Markdown 报告(供论文附录/答辩展示)"""
    lines = [
        '# 数据质量报告(Online Retail)', '',
        f'> 由 ETL 流程自动生成于 {datetime.now():%Y-%m-%d %H:%M:%S},'
        f'数据源:{source_name}。', '',
        '> 口径说明:取消单、退货行、异常价格行不删除,以标记列保留在 DWD 层,'
        '分析查询统一按"有效销售口径"过滤;重复行在清洗阶段删除。', '',
        *_TABLE_HEADER,
    ]
    for item in stats:
        pct = f"{item['pct']:.2f}%" if item.get('pct') is not None else '-'
        note = item.get('note') or ''
        lines.append(
            f"| {item['check_name']} | {item['layer']} | "
            f"{item['row_count']:,} | {pct} | {note} |")
    path.parent.mkdir(parents=True, exist_ok=True)
    # 先写临时文件再原子替换,避免写到一半失败留下截断的报告
    tmp_path = path.with_name(path.name + '.tmp')
    try:
        tmp_path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        tmp_path.replace(path)
    finally:
        tmp_path.unlink(missing_ok=True)
