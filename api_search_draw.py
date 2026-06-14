# 用接口找股票并画图
import matplotlib.pyplot as plt
import adata

from k_line import draw_kline


def _find_stock_row(column_name, column_value):
    all_codes = adata.stock.info.all_code()
    matched = all_codes[all_codes[column_name] == column_value]
    if matched.empty:
        return None
    return matched.iloc[0]


def _draw_stock_chart(stock_code, show_plot=True):
    k_data = adata.stock.market.get_market_min(stock_code)
    fig = draw_kline(k_data, stock_code)
    if show_plot:
        plt.show()
    return fig


def api_search_code_draw(short_name, show_plot=True):
    stock_row = _find_stock_row('short_name', short_name)
    if stock_row is None:
        print("未找到相关股票")
        return None

    stock_code = stock_row['stock_code']
    print(f"股票代码是: {stock_code}")
    return _draw_stock_chart(stock_code, show_plot=show_plot)


def api_search_name_draw(stock_code, show_plot=True):
    stock_row = _find_stock_row('stock_code', stock_code)
    if stock_row is None:
        print("未找到相关股票")
        return None

    short_name = stock_row['short_name']
    print(f"股票名字是: {short_name}")
    return _draw_stock_chart(stock_code, show_plot=show_plot)
