FROM python:3.12-slim

RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends nmap traceroute iproute2 ca-certificates snmp tzdata \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ /app/app/
COPY static/ /app/static/
COPY entrypoint.sh /app/entrypoint.sh
RUN chmod 755 /app/entrypoint.sh && python -m compileall -q /app/app

ENV PYTHONUNBUFFERED=1
EXPOSE 8088
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request,os; urllib.request.urlopen('http://127.0.0.1:%s/health' % os.environ.get('COCKPIT_PORT','8088'), timeout=4)"

WORKDIR /app/app
# Root only for the first second: entrypoint.sh hands over the volumes, then starts the cockpit as an ordinary user
ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["python", "main.py"]
