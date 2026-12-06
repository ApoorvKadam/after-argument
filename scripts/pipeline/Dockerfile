# The image the data scripts run in. Build: docker build -t aa-pipeline scripts/pipeline
# Run each step from the repository: docker run --rm -v "$PWD":/srv -w /srv -v <work folder>:/w -v <model cache>:/hf aa-pipeline \
#   python scripts/pipeline/<step>.py ...
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir faster-whisper==1.1.1 praat-parselmouth pypdf numpy requests
ENV TZ=America/New_York
