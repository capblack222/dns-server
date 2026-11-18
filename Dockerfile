FROM python:3.12-slim

# Print server logs immediately instead of buffering them.
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# Run as a non-root user.
RUN useradd --create-home --shell /usr/sbin/nologin dnsuser

COPY server.py client.py headless.py zone.txt ./

USER dnsuser

# The server listens on 0.0.0.0:5454 inside the container.
EXPOSE 5454

CMD ["python", "server.py"]
