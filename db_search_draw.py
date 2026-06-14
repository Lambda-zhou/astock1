# 用数据库找股票名画k线图
# 推荐使用pandas方式
import matplotlib.pyplot as plt
import adata
import pandas as pd

from db_connect import db_connect
from k_line import draw_kline


def _query_stock(query, param):
    engine = db_connect()
    return pd.read_sql_query(query, engine, params=(param,))


def _draw_stock_chart(stock_code, show_plot=True):
    k_data = adata.stock.market.get_market_min(stock_code)
    fig = draw_kline(k_data, stock_code)
    if show_plot:
        plt.show()
    return fig


def database_search_name_draw(short_name, show_plot=True):
    query = "SELECT stock_code, short_name FROM all_stock WHERE short_name = %s"
    find_code = _query_stock(query, short_name)
    if find_code.empty:
        print(f"未找到股票: {short_name}")
        return None

    stock_code = find_code.iloc[0]['stock_code']
    print(f"股票代码是: {stock_code}")
    _draw_stock_chart(stock_code, show_plot=show_plot)
    return stock_code


def database_search_code_draw(stock_code, show_plot=True):
    query = "SELECT stock_code, short_name FROM all_stock WHERE stock_code = %s"
    find_code = _query_stock(query, stock_code)
    if find_code.empty:
        print(f"未找到股票: {stock_code}")
        return None

    short_name = find_code.iloc[0]['short_name']
    print(f"股票名称是: {short_name}")
    _draw_stock_chart(stock_code, show_plot=show_plot)
    return short_name


def database_fuzzy_search(keyword):
    """数据库模糊查询股票"""
    query = "SELECT stock_code, short_name FROM all_stock WHERE short_name LIKE %s"
    result = _query_stock(query, f'%{keyword}%')
    if result.empty:
        print(f"未找到包含'{keyword}'的股票")
        return None

    print(f"找到 {len(result)} 只包含'{keyword}'的股票:")
    for _, row in result.iterrows():
        print(f"  {row['short_name']} ({row['stock_code']})")
    return result


def database_get_stock_name(stock_code):
    """从数据库获取股票名称（不绘图）"""
    query = "SELECT stock_code, short_name FROM all_stock WHERE stock_code = %s"
    find_code = _query_stock(query, stock_code)
    if not find_code.empty:
        return find_code.iloc[0]['short_name']
    return None


def database_get_stock_code(short_name):
    """从数据库获取股票代码（不绘图）"""
    query = "SELECT stock_code, short_name FROM all_stock WHERE short_name = %s"
    find_code = _query_stock(query, short_name)
    if not find_code.empty:
        return find_code.iloc[0]['stock_code']
    return None
