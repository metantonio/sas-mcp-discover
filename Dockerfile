# Standalone Remote MCP Server for GKE / Cloud Run / Kubernetes
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MCP_HOST=0.0.0.0 \
    MCP_PORT=8000 \
    MCP_TRANSPORT=streamable-http \
    MCP_STATELESS=true \
    DEFAULT_MARKET=US

WORKDIR /app

# Install server-only dependencies (no PyInstaller / Tkinter needed)
COPY requirements-server.txt .
RUN pip install --no-cache-dir -r requirements-server.txt

# Copy headless core engines & editable rule/skill/formula directories
COPY mcp_server.py auth.py market_skills.py formula_manager.py meal_pricing.py data_sources.py demo_mcp.py excel_bridge.py ./
COPY markets/ ./markets/
COPY skills/ ./skills/

# Create writable formulas directory and run as non-root user
RUN mkdir -p /app/formulas && useradd -m -u 10001 mcpuser && chown -R mcpuser:mcpuser /app
USER mcpuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)" || exit 1

CMD ["python", "mcp_server.py"]
