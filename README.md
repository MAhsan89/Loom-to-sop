# Video to SOP (Streamlit + Gemini)

Upload an MP4 video and generate a step-by-step SOP in Markdown using Gemini 2.5 Flash.

The app supports long videos by splitting into chunks, generating SOP per chunk, and combining everything into one downloadable Markdown file.

## Features

- Streamlit web UI with MP4 uploader
- Gemini File API upload and processing
- Chunked processing for long videos via `ffmpeg`
- Download final SOP as `.md`
- Users can provide their own API key in the sidebar

## Local Run

```bash
cd "/home/workstation/My AI Projects/loom-to-sop"
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8502
```

Open `http://127.0.0.1:8502`.

## API Key

You can provide your Gemini key in either of these ways:

1. Paste it in the sidebar field `Gemini API Key`
2. Export it in terminal:

```bash
export GEMINI_API_KEY="YOUR_API_KEY"
```

Do not hardcode API keys in source code.

## Deploy Notes

- Python dependencies are in `requirements.txt`
- System dependency `ffmpeg` is in `packages.txt`
- On Streamlit Community Cloud, set entrypoint file to `app.py`

## Limitations

- Very long videos can take time and consume more quota
- `google-generativeai` currently shows a deprecation warning; migration to `google.genai` can be done later
