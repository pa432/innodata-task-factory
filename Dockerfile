FROM python:3.12.16

WORKDIR /workspace

COPY requirements.txt /workspace/requirements.txt
RUN pip install --no-cache-dir -r /workspace/requirements.txt

COPY . /workspace

# Ensure local clone exists inside container if not copied with repos/click
RUN if [ ! -d /workspace/repos/click/.git ]; then \
      git clone https://github.com/pallets/click.git /workspace/repos/click \
      && git -C /workspace/repos/click checkout cf19179e8e2fd54c601378cec9e0d21bb12b6fb1; \
    fi \
    && pip install --no-cache-dir --no-build-isolation -e /workspace/repos/click

ENTRYPOINT ["python", "run_pipeline.py"]
