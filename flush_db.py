# all_stock写入数据库
import adata
from sqlalchemy.exc import SQLAlchemyError

from db_connect import db_connect


def _filter_a_stock_codes(all_df):
    return all_df[
        (all_df['stock_code'].str.startswith('00'))  # 深交所主板和中小板
        | (all_df['stock_code'].str.startswith('60'))  # 上交所主板
        | (all_df['stock_code'].str.startswith('68'))  # 科创板
    ].copy()


def flush_database():
    """刷新数据库中的 all_stock 基础表。"""
    all_df = adata.stock.info.all_code()
    if all_df is None or getattr(all_df, "empty", True):
        print("写入数据库时出错: 股票基础数据为空")
        return None

    filtered_all_df = _filter_a_stock_codes(all_df)
    if filtered_all_df.empty:
        print("写入数据库时出错: 过滤后的股票基础数据为空")
        return None

    engine = db_connect()
    try:
        filtered_all_df.to_sql(
            name='all_stock',
            con=engine,
            if_exists='replace',
            index=False,
            method='multi',
        )
        message = f"成功写入 {len(filtered_all_df)} 条记录到 all_stock 表"
        print(message)
        return message
    except (SQLAlchemyError, ValueError, TypeError, AttributeError) as e:
        message = f"写入数据库时出错: {e}"
        print(message)
        return None
