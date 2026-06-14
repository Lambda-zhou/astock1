import streamlit as st
import pandas as pd
import matplotlib.pyplot as plt
import os
import warnings
import adata
import time
import importlib

from pypinyin import lazy_pinyin, Style
from sqlalchemy.exc import SQLAlchemyError

from ai_ui import (
    AI_SESSION_DEFAULTS,
    apply_ai_settings_source,
    handle_ai_chat,
    render_sidebar_ai_settings,
)


IMAGE_DIR = "image"
FUNCTION_OPTIONS = ["股票查询与K线图", "龙虎榜查询", "同花顺热榜", "AI 问答助手", "数据库管理"]
MODULE_CONFIGS = [
    ('api_search', ['api_search_draw'], ['api_search_code_draw', 'api_search_name_draw']),
    ('db_search', ['db_search_draw'], ['database_search_name_draw', 'database_search_code_draw', 'database_get_stock_name', 'database_get_stock_code']),
    ('lhb', ['find_lhs'], ['search_in_lh', 'find_lhb']),
    ('ths_hot', ['ths_hot'], ['code_draw', 'concept_count']),
    ('db_connect', ['db_connect'], ['db_connect']),
    ('flush_db', ['flush_db'], ['flush_database']),
    ('k_line', ['k_line'], ['draw_kline']),
]
OPTIONAL_MODULE_FUNCTIONS = {
    'ths_hot': ['main'],
}
SESSION_DEFAULTS = {
    'query_result': None,
    'query_stock_code': None,
    'query_stock_name': None,
    'query_source': None,
    'hot_data': None,
    'hot_data_time': None,
    'lhb_data': None,
    'lhb_target_code': None,
    'lhb_target_name': None,
    'lhb_query_type': None,
    'lhb_data_time': None,
    'sidebar_visible': True,
    'show_status': False,
    'show_help': False,
}
SESSION_DEFAULTS.update(AI_SESSION_DEFAULTS)

# 导入项目介绍模块
try:
    import streamlit_explan as explan
    IMPORT_EXPLAN = True
except ImportError:
    IMPORT_EXPLAN = False
    st.warning("项目介绍模块导入失败")

# 忽略警告信息
warnings.filterwarnings('ignore')
plt.switch_backend('Agg')

# 创建image文件夹
os.makedirs(IMAGE_DIR, exist_ok=True)

# 设置页面配置
st.set_page_config(
    page_title="股票分析系统",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded"
)

def collect_module_functions(module, function_names):
    """从模块中收集指定函数。"""
    module_dict = {}
    for func_name in function_names:
        if hasattr(module, func_name):
            module_dict[func_name] = getattr(module, func_name)
    return module_dict


def import_module_bundle(module_name, import_paths, function_names):
    """导入模块集合并提取所需函数。"""
    module_dict = {}
    optional_function_names = OPTIONAL_MODULE_FUNCTIONS.get(module_name, [])
    target_function_names = list(function_names) + list(optional_function_names)

    for path in import_paths:
        module = importlib.import_module(path)
        module_dict.update(collect_module_functions(module, target_function_names))
    return module_dict


def safe_import():
    """安全导入模块"""
    modules = {}
    import_status = {}

    for module_name, import_paths, function_names in MODULE_CONFIGS:
        try:
            modules[module_name] = import_module_bundle(module_name, import_paths, function_names)
            import_status[module_name] = True
        except ImportError as e:
            st.warning(f"{module_name}模块导入失败: {e}")
            import_status[module_name] = False

    return modules, import_status

MODULES, IMPORT_STATUS = safe_import()

# 缓存函数
@st.cache_data(ttl=1800)
def get_all_stock_codes():
    """获取所有股票代码和名称，并补充首字母检索字段。"""
    try:
        all_codes = adata.stock.info.all_code()
        if all_codes is None or all_codes.empty:
            return pd.DataFrame()

        all_codes = all_codes.copy()
        if 'stock_code' in all_codes.columns:
            all_codes['stock_code'] = all_codes['stock_code'].astype(str).str.strip()
        if 'short_name' in all_codes.columns:
            all_codes['short_name'] = all_codes['short_name'].astype(str).str.strip()
            all_codes['short_name_initials'] = all_codes['short_name'].apply(get_name_initials)
        else:
            all_codes['short_name_initials'] = ""

        return all_codes
    except (AttributeError, TypeError, ValueError, RuntimeError):
        return pd.DataFrame()


def get_name_initials(name):
    """将中文股票名称转换为拼音首字母，兼容英文和数字。"""
    text = str(name or "").strip()
    if not text:
        return ""

    if text.isascii():
        return "".join(char.upper() for char in text if char.isalnum())

    initials = lazy_pinyin(text, style=Style.FIRST_LETTER, errors='ignore')
    return "".join(initials).upper()


@st.cache_data(ttl=1800)
def search_stock_candidates(keyword, limit=10):
    """按代码、名称、名称首字母搜索候选股票。"""
    raw_keyword = str(keyword or "").strip()
    query = raw_keyword.upper()
    if not query:
        return pd.DataFrame()

    all_codes = get_all_stock_codes()
    if all_codes.empty:
        return pd.DataFrame()

    result = all_codes.copy()
    if 'stock_code' not in result.columns or 'short_name' not in result.columns:
        return pd.DataFrame()

    result['stock_code'] = result['stock_code'].astype(str).str.strip()
    result['short_name'] = result['short_name'].astype(str).str.strip()
    result['short_name_initials'] = result.get(
        'short_name_initials',
        pd.Series([""] * len(result), index=result.index),
    ).astype(str).str.upper()

    code_series = result['stock_code'].str.upper()
    name_series = result['short_name']
    initials_series = result['short_name_initials']

    matched = result[
        code_series.str.contains(query, na=False)
        | name_series.str.contains(query, na=False)
        | initials_series.str.startswith(query, na=False)
    ].copy()

    if matched.empty:
        return pd.DataFrame()

    matched_code_series = matched['stock_code'].str.upper()
    matched_name_series = matched['short_name']
    matched_initials_series = matched['short_name_initials']

    matched['match_priority'] = 4
    matched.loc[matched_code_series == query, 'match_priority'] = 0
    matched.loc[matched_name_series == raw_keyword, 'match_priority'] = 1
    matched.loc[matched_initials_series == query, 'match_priority'] = 2
    matched.loc[
        (matched['match_priority'] > 2)
        & matched_code_series.str.startswith(query, na=False),
        'match_priority'
    ] = 3

    matched = matched.sort_values(
        by=['match_priority', 'stock_code'],
        ascending=[True, True]
    )

    return matched.head(limit)

@st.cache_data(ttl=180)
def get_stock_data_cached(stock_code):
    """缓存股票数据获取"""
    try:
        return adata.stock.market.get_market_min(stock_code)
    except (AttributeError, TypeError, ValueError, RuntimeError):
        return None

def get_stock_name_by_code(stock_code):
    """通过股票代码获取股票名称"""
    all_codes = get_all_stock_codes()
    if not all_codes.empty and 'stock_code' in all_codes.columns and 'short_name' in all_codes.columns:
        result = all_codes[all_codes['stock_code'] == stock_code]
        if not result.empty:
            return result['short_name'].values[0]

    if IMPORT_STATUS.get('db_search', False):
        db_func = MODULES['db_search'].get('database_get_stock_name')
        if db_func:
            try:
                db_result = db_func(stock_code)
                if db_result:
                    return db_result
            except (SQLAlchemyError, ValueError, TypeError):
                pass

    return "未知"

def get_stock_code_by_name(short_name):
    """通过股票名称、代码或首字母获取股票代码。"""
    keyword = str(short_name or "").strip()
    if not keyword:
        return None

    candidates = search_stock_candidates(keyword, limit=1)
    if not candidates.empty and 'stock_code' in candidates.columns:
        return candidates.iloc[0]['stock_code']
    return None


def render_stock_search_candidates(keyword):
    """展示股票名称/首字母候选结果。"""
    keyword = str(keyword or "").strip()
    if not keyword:
        return

    candidates = search_stock_candidates(keyword, limit=8)
    if candidates.empty:
        return

    preview = candidates[['stock_code', 'short_name']].copy()
    if 'short_name_initials' in candidates.columns:
        preview['首字母'] = candidates['short_name_initials']

    st.caption("已匹配到候选股票，可直接点击下方查询按钮。")
    st.dataframe(
        preview.rename(columns={'stock_code': '股票代码', 'short_name': '股票名称'}),
        use_container_width=True,
        hide_index=True
    )

def save_kline_image(df, stock_code, stock_name=""):
    """保存K线图"""
    try:
        fig = MODULES['k_line']['draw_kline'](df, stock_code)
        timestamp = int(time.time())
        filename = os.path.join(IMAGE_DIR, f"{stock_code}_{timestamp}.png")
        fig.savefig(filename, dpi=300, bbox_inches='tight')
        plt.close(fig)
        return filename
    except (OSError, ValueError, KeyError, RuntimeError) as e:
        st.error(f"保存K线图失败: {str(e)}")
        return None

def get_latest_kline_image(stock_code):
    """获取最新的K线图"""
    try:
        image_files = [f for f in os.listdir(IMAGE_DIR) if f.startswith(f"{stock_code}_")]
        if image_files:
            image_files.sort(key=lambda x: int(x.split('_')[1].split('.')[0]), reverse=True)
            return os.path.join(IMAGE_DIR, image_files[0])
        return None
    except (OSError, ValueError, IndexError):
        return None

def get_stock_name_from_db(stock_code):
    """从数据库获取股票名称"""
    if not IMPORT_STATUS.get('db_search', False):
        return None
    
    try:
        result = MODULES['db_search']['database_get_stock_name'](stock_code)
        return result if result else None
    except (SQLAlchemyError, ValueError, TypeError) as e:
        st.error(f"数据库查询股票名称失败: {str(e)}")
        return None


def has_meaningful_result(result):
    """判断结果是否包含有效数据。"""
    if result is None:
        return False
    if isinstance(result, pd.DataFrame):
        return not result.empty
    if isinstance(result, (list, dict, tuple, set)):
        return bool(result)
    return True


def render_structured_result(result):
    """按结果类型渲染结构化数据。"""
    if isinstance(result, pd.DataFrame):
        st.dataframe(result, use_container_width=True)
    else:
        st.json(result)


def clear_stock_query_state():
    """清理股票查询状态，避免展示过期结果。"""
    st.session_state.query_result = None
    st.session_state.query_stock_code = None
    st.session_state.query_stock_name = None
    st.session_state.query_source = None


def persist_stock_query_result(k_data, stock_code, stock_name, data_source):
    """持久化股票查询结果。"""
    st.session_state.query_result = k_data
    st.session_state.query_stock_code = stock_code
    st.session_state.query_stock_name = stock_name
    st.session_state.query_source = data_source


def clear_lhb_state():
    """清理龙虎榜查询状态。"""
    st.session_state.lhb_data = None
    st.session_state.lhb_target_code = None
    st.session_state.lhb_target_name = None
    st.session_state.lhb_query_type = None
    st.session_state.lhb_data_time = None


def persist_lhb_result(result, target_code, target_name, query_type):
    """持久化龙虎榜查询结果。"""
    st.session_state.lhb_data = result
    st.session_state.lhb_target_code = target_code
    st.session_state.lhb_target_name = target_name
    st.session_state.lhb_query_type = query_type
    st.session_state.lhb_data_time = pd.Timestamp.now()


def clear_hot_data_state():
    """清理热榜状态。"""
    st.session_state.hot_data = None
    st.session_state.hot_data_time = None


def initialize_session_state():
    """初始化页面状态。"""
    for key, value in SESSION_DEFAULTS.items():
        if key not in st.session_state:
            st.session_state[key] = value


def set_hot_data_state(result):
    """持久化热榜结果。"""
    st.session_state.hot_data = result
    st.session_state.hot_data_time = pd.Timestamp.now()


def render_stock_chart_from_state():
    """显示最近一次保存的K线图。"""
    image_path = get_latest_kline_image(st.session_state.query_stock_code)
    if image_path and os.path.exists(image_path):
        st.success("K线图生成成功！")
        st.image(
            image_path,
            caption=f"{st.session_state.query_stock_name} ({st.session_state.query_stock_code}) K线图",
            use_column_width=True,
        )
        display_stock_info(
            st.session_state.query_result,
            st.session_state.query_stock_code,
            st.session_state.query_stock_name,
            st.session_state.query_source,
        )
    else:
        st.error("未找到保存的K线图，请重新查询")


def run_stock_query(stock_code, stock_name, data_source, failure_message):
    """执行单次股票查询并更新状态。"""
    k_data, final_stock_name, final_code = query_stock_data(stock_code, stock_name, data_source)
    if not has_meaningful_result(k_data):
        clear_stock_query_state()
        st.error(failure_message)
        return

    image_path = save_kline_image(k_data, final_code, final_stock_name)
    persist_stock_query_result(k_data, final_code, final_stock_name, data_source)
    if image_path is None:
        st.warning("股票数据已获取，但K线图保存失败。")
    st.success("查询成功！")
    display_stock_info(k_data, final_code, final_stock_name, data_source)


def resolve_lhb_target(stock_code, short_name):
    """统一解析龙虎榜查询目标。"""
    resolved_code = str(stock_code or '').strip()
    input_name = str(short_name or '').strip()
    if not resolved_code:
        resolved_code = get_stock_code_by_name(input_name)

    target_code = resolved_code or input_name
    if not target_code:
        return None, None

    if input_name and input_name != target_code:
        target_name = input_name
    elif resolved_code:
        target_name = get_stock_name_by_code(resolved_code)
    else:
        target_name = "未知"
    return target_code, target_name


def execute_lhb_action(action_name, target_code, target_name, success_message, empty_message, error_message):
    """执行龙虎榜查询动作。"""
    try:
        result = MODULES['lhb'][action_name](target_code)
        if has_meaningful_result(result):
            persist_lhb_result(result, target_code, target_name, action_name)
            st.success(success_message)
            render_structured_result(result)
        else:
            clear_lhb_state()
            st.info(empty_message)
    except (AttributeError, TypeError, ValueError, RuntimeError, KeyError) as e:
        clear_lhb_state()
        st.error(f"{error_message}: {str(e)}")


def filter_hot_data(dataframe, price_filter, change_filter, volume_filter):
    """筛选热榜数据。"""
    filtered_data = dataframe.copy()
    if 'price' in filtered_data.columns:
        filtered_data['price'] = pd.to_numeric(filtered_data['price'], errors='coerce')
        filtered_data = filtered_data[filtered_data['price'].notna() & (filtered_data['price'] <= price_filter)]

    if 'change_pct' in filtered_data.columns:
        filtered_data['change_pct'] = pd.to_numeric(filtered_data['change_pct'], errors='coerce')
        filtered_data = filtered_data[filtered_data['change_pct'].notna() & (filtered_data['change_pct'] >= change_filter)]

    if 'volume' in filtered_data.columns:
        filtered_data['volume'] = pd.to_numeric(filtered_data['volume'], errors='coerce')
        filtered_data = filtered_data[filtered_data['volume'].notna() & (filtered_data['volume'] >= volume_filter * 10000)]

    return filtered_data


def normalize_stock_data_frame(k_data):
    """标准化股票时序数据中的数值列。"""
    if not has_meaningful_result(k_data):
        return None

    numeric_columns = [column for column in ['price', 'change', 'change_pct'] if column in k_data.columns]
    for column in numeric_columns:
        k_data[column] = pd.to_numeric(k_data[column], errors='coerce')

    if numeric_columns and k_data[numeric_columns].dropna(how='all').empty:
        return None
    return k_data


def resolve_stock_display_name(stock_code, stock_name, data_source):
    """解析股票展示名称。"""
    final_stock_name = stock_name
    if stock_name and stock_name != "未知":
        return final_stock_name

    if data_source == "数据库查询":
        db_stock_name = get_stock_name_from_db(stock_code)
        if db_stock_name:
            return db_stock_name
    return get_stock_name_by_code(stock_code)


def get_module_function(module_name, function_name):
    """安全获取模块函数。"""
    return MODULES.get(module_name, {}).get(function_name)


def fetch_hot_data():
    """获取热榜数据并更新状态。"""
    hot_main = get_module_function('ths_hot', 'main')
    if hot_main is None:
        st.error("热榜功能暂时不可用")
        return None

    result = hot_main()
    if has_meaningful_result(result):
        set_hot_data_state(result)
        return result

    clear_hot_data_state()
    return None


def render_hot_data_table():
    """渲染热榜表格与筛选器。"""
    if st.session_state.get('hot_data') is None:
        return

    st.subheader("📊 热榜数据")
    hot_data_time = st.session_state.get('hot_data_time')
    if hot_data_time:
        st.info(f"数据更新时间: {hot_data_time.strftime('%Y-%m-%d %H:%M:%S')}")

    hot_data = st.session_state.hot_data
    if not isinstance(hot_data, pd.DataFrame) or hot_data.empty:
        st.write(hot_data)
        return

    col_filter1, col_filter2, col_filter3 = st.columns(3)
    with col_filter1:
        price_filter = st.number_input("价格上限", min_value=0.0, max_value=1000.0, value=50.0, step=1.0)
    with col_filter2:
        change_filter = st.number_input("涨跌幅下限(%)", min_value=-20.0, max_value=20.0, value=0.0, step=0.1)
    with col_filter3:
        volume_filter = st.number_input("成交量下限(万)", min_value=0.0, max_value=10000.0, value=0.0, step=100.0)

    filtered_data = filter_hot_data(hot_data, price_filter, change_filter, volume_filter)

    st.success(f"筛选结果: {len(filtered_data)} 只股票")
    st.dataframe(filtered_data, use_container_width=True)


def render_hot_stock_chart_panel():
    """渲染热榜股票K线图面板。"""
    st.subheader("绘制热榜股票K线图")
    hot_stock_code = st.text_input("输入热榜股票代码", key="hot_stock")
    if not st.button("绘制K线图", disabled=not hot_stock_code):
        return

    with st.spinner("正在绘制K线图..."):
        stock_name = get_stock_name_by_code(hot_stock_code)
        k_data = get_stock_data_cached(hot_stock_code)
        if not has_meaningful_result(k_data):
            st.error("获取股票数据失败，请检查股票代码是否正确")
            return

        try:
            st.success("K线图绘制成功!")
            fig = MODULES['k_line']['draw_kline'](k_data, hot_stock_code)
            st.pyplot(fig)
            plt.close(fig)
            display_stock_info(k_data, hot_stock_code, stock_name, "API查询")
        except (ValueError, KeyError, RuntimeError) as e:
            st.error(f"绘制过程中出现错误: {str(e)}")


def render_hot_concept_stats():
    """渲染热榜概念统计。"""
    if st.session_state.get('hot_data') is None:
        return

    st.subheader("📊 概念统计")
    if not st.button("统计概念出现次数", type="secondary"):
        return

    concept_counter = get_module_function('ths_hot', 'concept_count')
    if concept_counter is None:
        st.error("概念统计功能暂时不可用")
        return

    with st.spinner("正在统计概念..."):
        try:
            concept_counts = concept_counter(st.session_state.hot_data)
            if concept_counts is not None and not concept_counts.empty:
                st.success("概念统计完成!")
                st.dataframe(concept_counts, use_container_width=True)
                total_concepts = len(concept_counts)
                total_stocks = concept_counts['count'].sum()
                st.info(f"统计信息: 共发现 {total_concepts} 个概念，涉及 {total_stocks} 只股票")
            else:
                st.warning("未找到概念数据")
        except (AttributeError, TypeError, ValueError, RuntimeError, KeyError) as e:
            st.error(f"概念统计过程中出现错误: {str(e)}")


def test_database_connection():
    """测试数据库连接。"""
    db_connect_func = get_module_function('db_connect', 'db_connect')
    if db_connect_func is None:
        st.error("数据库连接模块未正确加载")
        return

    with st.spinner("正在测试数据库连接..."):
        try:
            engine = db_connect_func()
            with engine.connect() as conn:
                conn.exec_driver_sql("SELECT 1")
            st.success("数据库连接成功!")
        except (SQLAlchemyError, ValueError, TypeError) as e:
            st.error(f"连接测试失败: {str(e)}")


def update_database():
    """更新数据库基础数据。"""
    flush_database_func = get_module_function('flush_db', 'flush_database')
    if flush_database_func is None:
        st.error("数据库更新功能暂时不可用")
        return

    with st.spinner("正在更新数据库..."):
        try:
            result = flush_database_func()
            if result:
                st.success("数据库更新完成!")
                st.write(result)
            else:
                st.error("数据库更新失败，请检查日志或数据库配置")
        except (SQLAlchemyError, ValueError, TypeError) as e:
            st.error(f"数据库更新失败: {str(e)}")


def resolve_stock_query_code(short_name):
    """通过股票名称解析股票代码。"""
    found_code = get_stock_code_by_name(short_name)
    if found_code:
        return found_code

    clear_stock_query_state()
    st.error("未找到相关股票，请检查股票名称是否正确")
    return None


def render_stock_query_actions(stock_code, short_name, data_source):
    """渲染股票查询按钮区。"""
    col1, col2 = st.columns(2)

    with col1:
        if st.button("通过股票代码查询", type="primary", disabled=not stock_code):
            with st.spinner("正在查询股票数据..."):
                run_stock_query(stock_code, "未知", data_source, "查询失败，请检查股票代码是否正确")

    with col2:
        if st.button("通过股票名称查询", type="primary", disabled=not short_name):
            with st.spinner("正在查询股票数据..."):
                found_code = resolve_stock_query_code(short_name)
                if found_code:
                    run_stock_query(found_code, short_name, data_source, "获取股票数据失败")


def render_stock_chart_section():
    """渲染查询后的K线图区。"""
    if st.session_state.query_result is None:
        return

    st.subheader("📈 生成K线图")
    if st.button("显示K线图", type="primary"):
        render_stock_chart_from_state()


def render_lhb_action_buttons(target_code, target_name):
    """渲染龙虎榜查询按钮区。"""
    col1, col2 = st.columns(2)

    with col1:
        if st.button("查询是否在龙虎榜", type="primary"):
            with st.spinner("正在查询龙虎榜数据..."):
                execute_lhb_action(
                    "search_in_lh",
                    target_code,
                    target_name,
                    f"{target_code} {target_name}在龙虎榜中!",
                    "该股票未在龙虎榜中",
                    "查询过程中出现错误",
                )

    with col2:
        if st.button("获取龙虎榜详细数据", type="primary"):
            with st.spinner("正在获取详细数据..."):
                execute_lhb_action(
                    "find_lhb",
                    target_code,
                    target_name,
                    f"获取{target_code} {target_name}龙虎榜数据成功!",
                    "未找到相关龙虎榜数据",
                    "获取数据过程中出现错误",
                )


def query_stock_data(stock_code, stock_name, data_source):
    """查询股票数据"""
    normalized_code = str(stock_code or "").strip()
    if not normalized_code:
        return None, None, None

    final_stock_name = resolve_stock_display_name(normalized_code, stock_name, data_source)

    if data_source == "数据库查询" and not IMPORT_STATUS.get('db_search', False):
        st.error("数据库查询模块未正确加载")
        return None, None, None

    k_data = get_stock_data_cached(normalized_code)
    normalized_k_data = normalize_stock_data_frame(k_data)
    return normalized_k_data, final_stock_name, normalized_code

def display_stock_info(k_data, stock_code, stock_name, data_source):
    """股票信息"""
    if has_meaningful_result(k_data):
        current_price = pd.to_numeric(pd.Series([k_data.iloc[-1].get('price')]), errors='coerce').iloc[0]
        current_change = pd.to_numeric(pd.Series([k_data.iloc[-1].get('change')]), errors='coerce').iloc[0]
        current_change_pct = pd.to_numeric(pd.Series([k_data.iloc[-1].get('change_pct')]), errors='coerce').iloc[0]

        price_text = f"{current_price:.2f}" if pd.notna(current_price) else "暂无数据"
        change_text = f"{current_change:+.2f}" if pd.notna(current_change) else "暂无数据"
        change_pct_text = f"{current_change_pct:+.2f}%" if pd.notna(current_change_pct) else "暂无数据"
        
        st.info(f"""
        **股票信息:**
        - 股票代码: {stock_code}
        - 股票名称: {stock_name}
        - 当前价格: {price_text}
        - 涨跌额: {change_text}
        - 涨跌幅: {change_pct_text}
        - 数据源: {data_source}
        """)

def handle_stock_query(stock_code, short_name):
    """处理股票查询和K线图绘制"""
    st.header("📊 股票查询与K线图")
    
    if not IMPORT_STATUS.get('k_line', False):
        st.error("K线图模块未正确加载，无法使用此功能")
        return
    
    if short_name:
        render_stock_search_candidates(short_name)
    
    # 数据源选择
    data_source = st.radio(
        "选择查询方式",
        ["API查询", "数据库查询"],
        horizontal=True
    )
    
    if data_source == "数据库查询" and not IMPORT_STATUS.get('db_connect', False):
        st.warning("⚠️ 数据库连接模块未正确加载，请先测试数据库连接")

    render_stock_query_actions(stock_code, short_name, data_source)
    render_stock_chart_section()

def handle_lhb_query(stock_code, short_name):
    """处理龙虎榜查询"""
    st.header("🏆 龙虎榜查询")
    
    if not IMPORT_STATUS.get('lhb', False):
        st.error("龙虎榜查询模块未正确加载，无法使用此功能")
        return
    
    target_code, target_name = resolve_lhb_target(stock_code, short_name)
    
    if target_code:
        render_lhb_action_buttons(target_code, target_name)
    else:
        st.warning("请输入股票代码或股票名称")

def handle_ths_hot():
    """处理同花顺热榜"""
    st.header("🔥 同花顺热榜")
    
    if not IMPORT_STATUS.get('ths_hot', False):
        st.error("同花顺热榜模块未正确加载，无法使用此功能")
        return
    
    col1, col2 = st.columns(2)
    
    with col1:
        if st.button("获取同花顺热榜", type="primary"):
            with st.spinner("正在获取热榜数据..."):
                try:
                    result = fetch_hot_data()
                    if has_meaningful_result(result):
                        st.success("热榜数据获取成功!")
                    else:
                        st.error("获取热榜数据失败")
                except (AttributeError, TypeError, ValueError, RuntimeError, KeyError) as e:
                    clear_hot_data_state()
                    st.error(f"获取热榜过程中出现错误: {str(e)}")
        render_hot_data_table()
    
    with col2:
        render_hot_stock_chart_panel()

    render_hot_concept_stats()

def handle_database_management():
    """处理数据库管理"""
    st.header("💾 数据库管理")
    
    col1, col2 = st.columns(2)
    
    with col1:
        st.subheader("数据库连接测试")
        if st.button("测试数据库连接", type="primary"):
            if not IMPORT_STATUS.get('db_connect', False):
                st.error("数据库连接模块未正确加载")
                return
            test_database_connection()
    
    with col2:
        st.subheader("数据库更新")
        if st.button("更新数据库", type="secondary"):
            if not IMPORT_STATUS.get('flush_db', False):
                st.error("数据库更新模块未正确加载")
                return
            update_database()


def render_sidebar(function_options, secrets_config):
    """渲染侧边栏并返回所选功能。"""
    st.sidebar.title("功能选择")
    function_choice = st.sidebar.selectbox("选择功能模块", function_options, key="sidebar_function_choice")
    render_sidebar_ai_settings(function_choice, secrets_config)

    if IMPORT_EXPLAN and st.sidebar.checkbox("显示项目介绍", value=False, key="sidebar_show_explan"):
        explan.show_explan()
    return function_choice


def render_top_toolbar():
    """渲染顶部工具栏。"""
    col1, col2, col3 = st.columns([1, 1, 1])
    with col1:
        if st.button("切换侧边栏", help="隐藏或显示侧边栏", key="main_toggle_sidebar"):
            st.session_state.sidebar_visible = not st.session_state.get('sidebar_visible', True)
    with col2:
        if st.button("系统状态", help="查看模块加载状态", key="main_toggle_status"):
            st.session_state.show_status = not st.session_state.get('show_status', False)
    with col3:
        if st.button("快速帮助", help="查看基础使用说明", key="main_toggle_help"):
            st.session_state.show_help = not st.session_state.get('show_help', False)


def render_global_help_panels():
    """渲染公共帮助和状态面板。"""
    if IMPORT_EXPLAN:
        explan.show_ui_components(
            import_status=IMPORT_STATUS,
            show_help=st.session_state.get('show_help', False),
            show_status=st.session_state.get('show_status', False),
            show_welcome=False
        )
    elif 'explan' in globals() and hasattr(explan, 'show_fallback_ui'):
        explan.show_fallback_ui(
            import_status=IMPORT_STATUS,
            show_help=st.session_state.get('show_help', False),
            show_status=st.session_state.get('show_status', False)
        )


def render_stock_inputs(function_choice):
    """渲染股票代码/名称输入框。"""
    stock_code = ""
    short_name = ""
    if function_choice in ["股票查询与K线图", "龙虎榜查询"]:
        col1, col2 = st.columns(2)
        with col1:
            stock_code = st.text_input("股票代码", placeholder="例如: 000001, 600519", key="main_stock_code")
        with col2:
            short_name = st.text_input("股票名称/首字母", placeholder="例如: 平安银行, PAYH, 贵州茅台, GZMT", key="main_short_name")
        st.markdown("---")
    return stock_code, short_name

def main():
    st.title("股票分析系统")
    st.markdown("---")

    if 'first_visit' not in st.session_state:
        st.session_state.first_visit = True
        if IMPORT_EXPLAN:
            explan.show_welcome_message()
        else:
            st.success("欢迎使用股票分析系统。")
            st.info("首次使用建议先查看快速帮助，并确认系统状态中的模块加载结果。")

    initialize_session_state()
    secrets_config = apply_ai_settings_source()
    render_top_toolbar()
    render_global_help_panels()

    if st.session_state.get('sidebar_visible', True):
        function_choice = render_sidebar(FUNCTION_OPTIONS, secrets_config)
    else:
        function_choice = st.selectbox("选择功能模块", FUNCTION_OPTIONS, key="main_function_choice")

    stock_code, short_name = render_stock_inputs(function_choice)

    if function_choice == "股票查询与K线图":
        handle_stock_query(stock_code, short_name)
    elif function_choice == "龙虎榜查询":
        handle_lhb_query(stock_code, short_name)
    elif function_choice == "同花顺热榜":
        handle_ths_hot()
    elif function_choice == "AI 问答助手":
        handle_ai_chat(get_stock_name_by_code)
    elif function_choice == "数据库管理":
        handle_database_management()


if __name__ == "__main__":
    main()

