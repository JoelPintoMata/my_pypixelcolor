FROM python:3.12-slim

# bleak talks to BlueZ over D-Bus. The container uses the host's BlueZ through
# the mounted D-Bus socket, so only the client side is needed here.
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY *.py ./

# Runs as root: some distros only let privileged users talk to BlueZ over D-Bus.


# Override the script with: docker run ... my-pypixelcolor my_pypixel_v1.py
ENTRYPOINT ["python"]
CMD ["my_pypixel_v3.py"]
