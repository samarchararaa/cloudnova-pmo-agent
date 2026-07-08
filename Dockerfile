# Set the base image to a lightweight Python version
FROM python:3.10-slim

# Set the working directory inside the container
WORKDIR /app

# Copy the requirements file and install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the rest of your project files (database, tools, router, web app)
COPY . .

# Streamlit runs on port 8501 by default, so we expose it
EXPOSE 8501

# Container health check (single line): verify Streamlit's health endpoint responds
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')" || exit 1

# Launch via python -m so it works regardless of PATH or the volume mount
ENTRYPOINT ["python", "-m", "streamlit", "run", "web_app.py", "--server.port=8501", "--server.address=0.0.0.0"]