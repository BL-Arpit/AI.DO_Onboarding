# Build the standalone Python workflow service.
FROM python:3.12-slim
WORKDIR /project
COPY agent/requirements.lock ./agent/requirements.lock
RUN pip install --no-cache-dir -r agent/requirements.lock
COPY agent/*.py ./agent/
COPY config/agent.md config/runtime.json ./config/
RUN useradd --uid 10001 --create-home agent
USER agent
EXPOSE 8001
CMD ["python","-m","uvicorn","pipeline:app","--app-dir","agent","--host","0.0.0.0","--port","8001"]
