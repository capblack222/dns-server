FROM python:3.12-slim

# Print server logs immediately instead of buffering them.
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# Install the Redis client before copying the code, so this layer is cached
# when only the Python files change.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Run as a non-root user.
RUN useradd --create-home --shell /usr/sbin/nologin dnsuser

# COPY server.py client.py headless.py zone.txt ./
COPY --chown=dnsuser:dnsuser server.py client.py headless.py zone.txt ./

USER dnsuser

# The server listens on 0.0.0.0:5454 inside the container.
EXPOSE 5454

CMD ["python", "server.py"]
