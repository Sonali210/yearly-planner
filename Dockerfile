# For running your own private copy on the web. See "Put it on the web" in README.md.
FROM python:3.12-slim
WORKDIR /app
COPY . .
ENV PLANNER_HOST=0.0.0.0 PORT=2027 PYTHONUNBUFFERED=1
VOLUME /app/data
EXPOSE 2027
CMD ["python3", "planner.py", "--no-open"]
