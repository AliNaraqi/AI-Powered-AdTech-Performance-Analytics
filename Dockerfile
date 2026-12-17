FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8501

# Builds a local synthetic warehouse, then serves the dashboard.
# No paid API key is required.
CMD ["bash", "-lc", "python -m src.data.generate_synthetic --seed 42 --demo && python -m src.data.ingest --source synthetic && streamlit run app/Home.py --server.address=0.0.0.0 --server.port=8501"]
