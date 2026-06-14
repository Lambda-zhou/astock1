# Render 部署说明

## 1. 前置条件
- GitHub 仓库建议设为 Private。
- Render 账号已开通并可连接 GitHub。

## 2. 一键部署（推荐）
1. 把当前代码推送到 GitHub。
2. 在 Render 中选择 `New +` -> `Blueprint`。
3. 选择该仓库，Render 会读取根目录的 `render.yaml` 自动创建服务。

## 3. 手动部署（可选）
1. 在 Render 中选择 `New +` -> `Web Service`。
2. 选择该仓库。
3. 配置：
   - Runtime: `Python`
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `streamlit run lhb_streamlit.py --server.address 0.0.0.0 --server.port $PORT`

## 4. 环境变量（Render Dashboard -> Environment）
至少配置以下变量：
- `DB_USER`
- `DB_PASSWORD`
- `DB_HOST`（可选，默认 `mysql2.sqlpub.com`）
- `DB_PORT`（可选，默认 `3307`）
- `DB_NAME`（可选，默认 `all_stock`）
- `AI_BASE_URL`
- `AI_API_KEY`
- `AI_MODEL`

## 5. 安全建议
- 不要在前端页面输出密钥。
- 不要提供源码下载接口。
- 不要把 `.streamlit/secrets.toml`、`.env` 提交到仓库。

## 6. 本地验证
```bash
pip install -r requirements.txt
streamlit run lhb_streamlit.py
```
