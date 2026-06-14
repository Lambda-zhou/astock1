import html
import os
from datetime import datetime

import pandas as pd
import streamlit as st

from ai_client import AIClientError, chat_completion


AI_SESSION_DEFAULTS = {
    'ai_chat_history': [],
    'ai_base_url': "",
    'ai_api_key': "",
    'ai_model': "",
    'ai_use_secrets': False,
    'ai_use_secrets_base_url': False,
    'ai_use_secrets_api_key': False,
    'ai_use_secrets_model': False,
    'ai_secrets_available': False,
    'ai_secrets_fields': {'base_url': False, 'api_key': False, 'model': False},
    'ai_settings_source_map': {'base_url': 'manual', 'api_key': 'manual', 'model': 'manual'},
    'ai_system_prompt': "你是一个中文股票分析助手。仅基于用户提供的信息和上下文回答，不要编造数据。当用户指定标的时候，请按照1、标的概况，2、核心业务内容，3、最新的行情（价格），4、财务状况，5、核心看点，最后增加对于这个标的的风险提示。",
    'ai_temperature': 0.7,
    'ai_timeout': 60,
    'ai_include_stock': True,
    'ai_include_hot': False,
    'ai_include_lhb': False,
    'ai_last_error': None,
    'ai_user_prompt': "",
    'ai_prompt_nonce': 0,
}


def get_streamlit_secret(*keys, default=""):
    """按多个候选键读取 Streamlit secrets。"""
    try:
        secrets = st.secrets
    except AttributeError:
        return default

    for key in keys:
        if not key:
            continue
        try:
            if "." in key:
                current = secrets
                matched = True
                for part in key.split("."):
                    if hasattr(current, "get"):
                        current = current.get(part)
                    else:
                        matched = False
                        break
                    if current is None:
                        matched = False
                        break
                if matched:
                    return current
            elif hasattr(secrets, "get"):
                value = secrets.get(key)
                if value not in (None, ""):
                    return value
        except (AttributeError, KeyError, TypeError):
            continue

    return default


def load_ai_settings_from_secrets():
    """读取 AI 配置，兼容顶层键和 [ai] 分组。"""
    return {
        "base_url": get_streamlit_secret("AI_BASE_URL", "ai.base_url", default=""),
        "api_key": get_streamlit_secret("AI_API_KEY", "ai.api_key", default=""),
        "model": get_streamlit_secret("AI_MODEL", "ai.model", default=""),
    }


def load_ai_settings_from_env():
    """读取部署平台环境变量中的 AI 配置。"""
    return {
        "base_url": str(os.getenv("AI_BASE_URL") or os.getenv("ai_base_url") or "").strip(),
        "api_key": str(os.getenv("AI_API_KEY") or os.getenv("ai_api_key") or "").strip(),
        "model": str(os.getenv("AI_MODEL") or os.getenv("ai_model") or "").strip(),
    }


def build_available_ai_settings():
    """按优先级聚合 secrets 和环境变量中可用的 AI 配置。"""
    secrets_config = load_ai_settings_from_secrets()
    env_config = load_ai_settings_from_env()
    merged_config = {}
    source_map = {}

    for field in ("base_url", "api_key", "model"):
        secret_value = str(secrets_config.get(field, "") or "").strip()
        env_value = str(env_config.get(field, "") or "").strip()
        if secret_value:
            merged_config[field] = secret_value
            source_map[field] = "secrets"
        elif env_value:
            merged_config[field] = env_value
            source_map[field] = "environment"
        else:
            merged_config[field] = ""
            source_map[field] = "manual"

    return merged_config, source_map


def apply_ai_settings_source():
    """检测可复用的 AI 配置来源，但不把敏感值回写到可见输入框状态。"""
    available_config, source_map = build_available_ai_settings()
    available_flags = {
        "base_url": bool(str(available_config.get("base_url", "") or "").strip()),
        "api_key": bool(str(available_config.get("api_key", "") or "").strip()),
        "model": bool(str(available_config.get("model", "") or "").strip()),
    }
    st.session_state.ai_secrets_fields = available_flags
    st.session_state.ai_secrets_available = any(available_flags.values())
    st.session_state.ai_settings_source_map = source_map
    return available_config


def get_effective_ai_settings(available_config=None):
    """按总开关合并可复用配置与手动输入后的 AI 设置。"""
    if available_config is None:
        available_config, _ = build_available_ai_settings()

    manual_settings = {
        "base_url": str(st.session_state.get('ai_base_url', '') or '').strip(),
        "api_key": str(st.session_state.get('ai_api_key', '') or '').strip(),
        "model": str(st.session_state.get('ai_model', '') or '').strip(),
    }
    available_flags = st.session_state.get('ai_secrets_fields', {}) or {}
    use_reserved_api = st.session_state.get('ai_use_secrets', False)

    return {
        "base_url": str(available_config.get("base_url", "") or "").strip()
        if use_reserved_api and available_flags.get('base_url')
        else manual_settings['base_url'],
        "api_key": str(available_config.get("api_key", "") or "").strip()
        if use_reserved_api and available_flags.get('api_key')
        else manual_settings['api_key'],
        "model": str(available_config.get("model", "") or "").strip()
        if use_reserved_api and available_flags.get('model')
        else manual_settings['model'],
    }


def mask_secret(value):
    """掩码显示敏感信息。"""
    text = str(value or "")
    if not text:
        return "未配置"
    if len(text) <= 6:
        return "*" * len(text)
    return f"{text[:3]}***{text[-3:]}"


def render_sidebar_ai_settings(function_choice, secrets_config):
    """渲染侧边栏 AI 配置。"""
    with st.sidebar.expander("AI 设置", expanded=function_choice == "AI 问答助手"):
        secrets_available = st.session_state.get('ai_secrets_available', False)
        secrets_fields = st.session_state.get('ai_secrets_fields', {}) or {}
        settings_source_map = st.session_state.get('ai_settings_source_map', {}) or {}
        source_label_map = {
            'secrets': 'Streamlit secrets',
            'environment': 'Render 环境变量',
            'manual': '手动输入',
        }
        st.checkbox(
            "启用预留api",
            key="ai_use_secrets",
            disabled=not secrets_available,
            help="启用后自动优先使用已托管的 AI 配置；同一字段若同时存在，优先取 Streamlit secrets。"
        )

        if secrets_available:
            st.caption("已检测到可复用配置。开启“启用预留api”后会自动接管已配置字段。")
            with st.container(border=True):
                st.text_input(
                    "预留 Base URL",
                    value=mask_secret(secrets_config.get('base_url', '')) if secrets_fields.get('base_url', False) else '未配置',
                    disabled=True,
                    key="ai_secret_base_url_preview",
                    help=f"当前来源: {source_label_map.get(settings_source_map.get('base_url', 'manual'), '手动输入')}"
                )
                st.text_input(
                    "预留 API Key",
                    value=mask_secret(secrets_config.get('api_key', '')) if secrets_fields.get('api_key', False) else '未配置',
                    disabled=True,
                    key="ai_secret_api_key_preview",
                    help=f"当前来源: {source_label_map.get(settings_source_map.get('api_key', 'manual'), '手动输入')}"
                )
                st.text_input(
                    "预留模型名称",
                    value=mask_secret(secrets_config.get('model', '')) if secrets_fields.get('model', False) else '未配置',
                    disabled=True,
                    key="ai_secret_model_preview",
                    help=f"当前来源: {source_label_map.get(settings_source_map.get('model', 'manual'), '手动输入')}"
                )
        else:
            st.caption("未检测到 Streamlit secrets 或 Render 环境变量，当前继续使用手动输入。")

        manual_disabled = st.session_state.get('ai_use_secrets', False)
        st.text_input(
            "API Base URL",
            key="ai_base_url",
            placeholder="例如: https://api.openai.com",
            disabled=manual_disabled and secrets_fields.get('base_url', False),
        )
        st.text_input(
            "API Key",
            key="ai_api_key",
            type="password",
            placeholder="输入服务商 API Key",
            disabled=manual_disabled and secrets_fields.get('api_key', False),
        )
        st.text_input(
            "模型名称",
            key="ai_model",
            placeholder="例如: gpt-4o-mini 或 deepseek-chat",
            disabled=manual_disabled and secrets_fields.get('model', False),
        )
        st.slider("Temperature", min_value=0.0, max_value=2.0, step=0.1, key="ai_temperature")
        st.number_input("超时时间（秒）", min_value=10, max_value=300, step=5, key="ai_timeout")
        st.text_area("System Prompt", key="ai_system_prompt", height=140)


def build_ai_context(get_stock_name_by_code):
    """构建 AI 对话上下文。"""
    context_parts = []

    if st.session_state.get('ai_include_stock') and st.session_state.get('query_result') is not None:
        stock_df = st.session_state['query_result']
        stock_name = st.session_state.get('query_stock_name') or '未知'
        stock_code = st.session_state.get('query_stock_code') or '未知'
        stock_source = st.session_state.get('query_source') or '未知'
        context_parts.append(
            "当前股票查询结果\n"
            f"股票名称: {stock_name}\n"
            f"股票代码: {stock_code}\n"
            f"数据源: {stock_source}\n"
            f"最近10条数据:\n{stock_df.tail(10).to_csv(index=False)}"
        )

    if st.session_state.get('ai_include_hot') and st.session_state.get('hot_data') is not None:
        hot_data = st.session_state['hot_data']
        if isinstance(hot_data, pd.DataFrame):
            context_parts.append(f"当前热榜数据预览\n{hot_data.head(20).to_csv(index=False)}")
        else:
            context_parts.append(f"当前热榜数据预览\n{hot_data}")

    if st.session_state.get('ai_include_lhb') and st.session_state.get('lhb_data') is not None:
        lhb_data = st.session_state['lhb_data']
        lhb_target_code = st.session_state.get('lhb_target_code') or '未知'
        lhb_target_name = st.session_state.get('lhb_target_name') or get_stock_name_by_code(lhb_target_code)
        lhb_query_type = st.session_state.get('lhb_query_type') or '未知'
        lhb_update_time = st.session_state.get('lhb_data_time')
        lhb_update_time_text = (
            lhb_update_time.strftime('%Y-%m-%d %H:%M:%S')
            if hasattr(lhb_update_time, 'strftime')
            else (str(lhb_update_time) if lhb_update_time else '未知')
        )
        if isinstance(lhb_data, pd.DataFrame):
            context_parts.append(
                "当前龙虎榜数据预览\n"
                f"股票名称: {lhb_target_name}\n"
                f"股票代码: {lhb_target_code}\n"
                f"查询类型: {lhb_query_type}\n"
                f"更新时间: {lhb_update_time_text}\n"
                f"{lhb_data.head(20).to_csv(index=False)}"
            )
        else:
            context_parts.append(
                "当前龙虎榜数据预览\n"
                f"股票名称: {lhb_target_name}\n"
                f"股票代码: {lhb_target_code}\n"
                f"查询类型: {lhb_query_type}\n"
                f"更新时间: {lhb_update_time_text}\n"
                f"{lhb_data}"
            )

    return "\n\n".join(context_parts).strip()


def build_ai_messages(get_stock_name_by_code):
    """构建发送给模型的消息。"""
    messages = []
    system_prompt = st.session_state.get('ai_system_prompt', '').strip()
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})

    context_text = build_ai_context(get_stock_name_by_code)
    if context_text:
        messages.append(
            {
                "role": "system",
                "content": f"以下是用户当前在系统中的可用上下文，可按需参考，不要编造未提供的数据。\n\n{context_text}",
            }
        )

    for item in st.session_state.get('ai_chat_history', []):
        messages.append({"role": item["role"], "content": item["content"]})

    return messages


def render_ai_message(role, content, timestamp=None):
    """渲染聊天消息。"""
    role_map = {"user": "用户", "assistant": "AI", "system": "系统"}
    safe_content = html.escape(str(content or "")).replace("\n", "<br>")
    safe_timestamp = html.escape(str(timestamp or ""))
    time_html = f"<div style='margin-top:8px;color:#666;font-size:12px;'>{safe_timestamp}</div>" if timestamp else ""
    st.markdown(
        f"""
        <div style="padding:12px 14px;margin-bottom:12px;border:1px solid #e6e6e6;border-radius:10px;background:#fafafa;">
            <div style="font-weight:600;margin-bottom:8px;">{role_map.get(role, role)}</div>
            <div>{safe_content}</div>
            {time_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def handle_ai_chat(get_stock_name_by_code):
    """AI 问答助手。"""
    st.header("AI 问答助手")
    st.caption("兼容 OpenAI 风格聊天接口，可在侧边栏配置 Base URL、API Key 和模型。")

    if st.session_state.get('ai_last_error'):
        st.error(st.session_state['ai_last_error'])

    if st.session_state.get('ai_chat_history'):
        st.subheader("对话记录")
        for item in st.session_state['ai_chat_history']:
            render_ai_message(item['role'], item['content'], item.get('timestamp'))
    else:
        st.info("当前还没有对话。先在侧边栏完成接口配置，然后输入问题开始使用。")

    with st.expander("上下文设置", expanded=False):
        st.checkbox("把当前股票查询结果作为上下文", key="ai_include_stock")
        st.checkbox("把当前热榜数据作为上下文", key="ai_include_hot")
        st.checkbox("把当前龙虎榜数据作为上下文", key="ai_include_lhb")
        context_preview = build_ai_context(get_stock_name_by_code)
        if context_preview:
            st.text_area("当前将附带给模型的上下文预览", value=context_preview, height=220, disabled=True, key="ai_context_preview")
        else:
            st.caption("当前没有附加上下文。")

    prompt_key = f"ai_user_prompt_{st.session_state.get('ai_prompt_nonce', 0)}"
    user_prompt = st.text_area(
        "输入你的问题",
        placeholder="例如：结合当前股票走势和热榜数据，帮我做一个简要观察。",
        key=prompt_key,
        height=120
    )

    col1, col2 = st.columns(2)
    with col1:
        send_clicked = st.button("发送给 AI", type="primary", use_container_width=True, key="ai_send_button")
    with col2:
        clear_clicked = st.button("清空当前对话", use_container_width=True, key="ai_clear_button")

    if clear_clicked:
        st.session_state.ai_chat_history = []
        st.session_state.ai_last_error = None
        st.session_state.ai_prompt_nonce = st.session_state.get('ai_prompt_nonce', 0) + 1
        st.rerun()

    if not send_clicked:
        return

    st.session_state.ai_last_error = None
    effective_ai_settings = get_effective_ai_settings()

    if not user_prompt.strip():
        st.warning("请输入问题后再发送。")
        return

    if not effective_ai_settings['base_url']:
        st.warning("请先在侧边栏填写 API Base URL，或启用 Streamlit secrets。")
        return

    if not effective_ai_settings['api_key']:
        st.warning("请先在侧边栏填写 API Key，或启用 Streamlit secrets。")
        return

    if not effective_ai_settings['model']:
        st.warning("请先在侧边栏填写模型名称，或启用 Streamlit secrets。")
        return

    timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    st.session_state.ai_chat_history.append(
        {"role": "user", "content": user_prompt.strip(), "timestamp": timestamp}
    )

    with st.spinner("AI 正在生成回答..."):
        try:
            response = chat_completion(
                base_url=effective_ai_settings['base_url'],
                api_key=effective_ai_settings['api_key'],
                model=effective_ai_settings['model'],
                messages=build_ai_messages(get_stock_name_by_code),
                temperature=st.session_state.get('ai_temperature', 0.7),
                timeout=st.session_state.get('ai_timeout', 60),
            )
            answer_timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            st.session_state.ai_chat_history.append(
                {"role": "assistant", "content": response['content'], "timestamp": answer_timestamp}
            )
            st.session_state.ai_prompt_nonce = st.session_state.get('ai_prompt_nonce', 0) + 1
            st.rerun()
        except AIClientError as e:
            st.session_state.ai_last_error = str(e)
            st.error(f"AI 调用失败: {str(e)}")
        except (ValueError, TypeError, RuntimeError, KeyError) as e:
            st.session_state.ai_last_error = str(e)
            st.error(f"发生未知错误: {str(e)}")
