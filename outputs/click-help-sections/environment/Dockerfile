FROM python:3.12.16

WORKDIR /app

RUN ln -sf /bin/cat /usr/local/bin/less \
    && git clone https://github.com/pallets/click.git /app \
    && git checkout cf19179e8e2fd54c601378cec9e0d21bb12b6fb1 \
    && pip install --no-cache-dir flit_core==3.12.0 pytest==9.0.2 \
    && pip install --no-cache-dir --no-build-isolation -e .
