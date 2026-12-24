林智巡 - Render 部署版

项目入口：server.py
运行命令：python server.py
运行环境：Python 3.11 或 3.12
依赖：仅使用 Python 标准库，无需额外安装第三方包。

Render 创建 Web Service 时建议：
- Runtime: Python 3
- Build Command: pip install -r requirements.txt
- Start Command: python server.py
- Health Check Path: /api/health

说明：本版本已调整为监听 0.0.0.0，并优先读取 Render 提供的 PORT 环境变量。
本系统默认使用内置林学知识库和规则辅助分析，不配置大模型 API Key 也能运行。
如需启用兼容 OpenAI Chat Completions 的大模型服务，请在 Render 环境变量中设置：
LINZHI_API_BASE = 兼容接口的基础地址（通常以 /v1 结尾）
LINZHI_API_KEY = 对应密钥
LINZHI_MODEL = 模型名称（可选，默认 gpt-4o-mini）
不要把 API Key 写进代码、公开仓库或提交文档。

注意：这是课程演示系统，不构成林木病虫害确诊或防治处方。
