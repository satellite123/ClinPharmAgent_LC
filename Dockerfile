FROM public.ecr.aws/docker/library/python:3.13-slim

WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ app/
COPY rules/ rules/
COPY eval/fixtures/ eval/fixtures/
ENV LLM_BACKEND=fake LLM_RECORD=0
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
