import os
import shutil
import subprocess
import tempfile
import time
from datetime import datetime

import google.generativeai as genai
import streamlit as st


APP_TITLE = "Video to SOP Generator"
MODEL_NAME = "gemini-2.5-flash"
DEFAULT_PROMPT = (
    "Act as a technical writer. Watch this video and create a detailed SOP. "
    "For every major action, provide a timestamp, a clear instruction, and "
    "describe what is happening on the screen."
)


def configure_gemini() -> str:
    """Configure Gemini API client from env or sidebar input."""
    env_key = os.getenv("GEMINI_API_KEY", "").strip()

    with st.sidebar:
        st.header("Settings")
        api_key_input = st.text_input(
            "Gemini API Key",
            value=env_key,
            type="password",
            help="Prefer setting GEMINI_API_KEY in your terminal environment.",
        ).strip()

    api_key = api_key_input or env_key
    if not api_key:
        st.error(
            "Missing API key. Set GEMINI_API_KEY in your environment or enter it in the sidebar."
        )
        st.stop()

    genai.configure(api_key=api_key)
    return api_key


def ensure_ffmpeg_tools() -> None:
    """Ensure ffmpeg and ffprobe exist for video chunking."""
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError(
            "Missing ffmpeg/ffprobe. Install them first (example: sudo apt install ffmpeg)."
        )


def seconds_to_hhmmss(total_seconds: float) -> str:
    """Convert seconds to HH:MM:SS."""
    seconds = int(max(total_seconds, 0))
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def get_video_duration_seconds(video_path: str) -> float:
    """Read video duration using ffprobe."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        video_path,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return float(result.stdout.strip())


def split_video_into_chunks(
    input_video_path: str, chunk_minutes: int, output_dir: str
) -> list[dict]:
    """Split input video into MP4 chunks with ffmpeg."""
    duration = get_video_duration_seconds(input_video_path)
    chunk_seconds = max(60, chunk_minutes * 60)
    chunks: list[dict] = []

    start = 0.0
    index = 1
    while start < duration:
        current_duration = min(chunk_seconds, duration - start)
        out_path = os.path.join(output_dir, f"chunk_{index:03d}.mp4")
        cmd = [
            "ffmpeg",
            "-y",
            "-ss",
            str(start),
            "-i",
            input_video_path,
            "-t",
            str(current_duration),
            "-c",
            "copy",
            "-avoid_negative_ts",
            "make_zero",
            out_path,
        ]
        subprocess.run(cmd, capture_output=True, text=True, check=True)

        chunks.append(
            {
                "path": out_path,
                "index": index,
                "start_sec": start,
                "end_sec": start + current_duration,
            }
        )

        start += current_duration
        index += 1

    return chunks


def upload_video_to_gemini(video_bytes: bytes, filename: str, mime_type: str):
    """Upload video bytes to Gemini File API and wait until ready."""
    suffix = os.path.splitext(filename)[1] or ".mp4"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(video_bytes)
        temp_path = tmp.name

    try:
        uploaded = genai.upload_file(path=temp_path, mime_type=mime_type)

        # Files can remain in PROCESSING state for a short time.
        while getattr(uploaded.state, "name", "") == "PROCESSING":
            time.sleep(2)
            uploaded = genai.get_file(uploaded.name)

        state_name = getattr(uploaded.state, "name", "")
        if state_name == "FAILED":
            raise RuntimeError("Gemini failed to process the uploaded video.")

        return uploaded
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


def generate_sop_markdown(video_file, prompt: str) -> str:
    """Generate SOP markdown from uploaded Gemini video file."""
    model = genai.GenerativeModel(MODEL_NAME)
    response = model.generate_content([prompt, video_file], request_options={"timeout": 900})

    if not response or not getattr(response, "text", None):
        raise RuntimeError("Gemini returned an empty response.")

    return response.text.strip()


def generate_chunk_prompt(base_prompt: str, chunk: dict) -> str:
    """Create a chunk-aware prompt for better structured output."""
    start_label = seconds_to_hhmmss(chunk["start_sec"])
    end_label = seconds_to_hhmmss(chunk["end_sec"])
    return (
        f"{base_prompt}\n\n"
        f"This clip is part {chunk['index']} of a longer training video.\n"
        f"Clip range in the full video: {start_label} to {end_label}.\n"
        "If possible, express timestamps relative to the full video range above.\n"
        "Use clear step numbers and concise technical instructions."
    )


def build_combined_markdown(all_chunks_markdown: list[dict], original_filename: str) -> str:
    """Combine chunk-level SOPs into one clean markdown file."""
    now_label = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    sections = [
        f"# Standard Operating Procedure (SOP)\n\n"
        f"- Source video: `{original_filename}`\n"
        f"- Generated at: {now_label}\n"
        f"- Model: `{MODEL_NAME}`\n"
    ]

    for item in all_chunks_markdown:
        start_label = seconds_to_hhmmss(item["start_sec"])
        end_label = seconds_to_hhmmss(item["end_sec"])
        sections.append(
            f"## Segment {item['index']} ({start_label} - {end_label})\n\n{item['markdown']}\n"
        )

    return "\n".join(sections).strip()


def main():
    st.set_page_config(page_title=APP_TITLE, page_icon="🎬", layout="centered")
    st.title("🎬 Video to SOP (Gemini 2.5 Flash)")
    st.write(
        "Upload an MP4 video, then generate a step-by-step SOP with timestamps and clear instructions."
    )

    configure_gemini()

    uploaded_file = st.file_uploader(
        "Upload a video file",
        type=["mp4"],
        accept_multiple_files=False,
        help="Only MP4 is accepted in this app.",
    )

    custom_prompt = st.text_area(
        "Prompt",
        value=DEFAULT_PROMPT,
        height=140,
    )
    chunk_minutes = st.slider(
        "Chunk size (minutes)",
        min_value=2,
        max_value=20,
        value=8,
        help="Long videos are split into these segment lengths before analysis.",
    )

    generate_clicked = st.button("Generate SOP", type="primary", disabled=uploaded_file is None)

    if generate_clicked:
        if uploaded_file is None:
            st.warning("Please upload an MP4 video first.")
            st.stop()

        try:
            ensure_ffmpeg_tools()
        except RuntimeError as err:
            st.error(str(err))
            st.stop()

        progress = st.progress(0, text="Preparing uploaded video...")
        status = st.empty()

        with tempfile.TemporaryDirectory() as work_dir:
            input_path = os.path.join(work_dir, uploaded_file.name)
            with open(input_path, "wb") as f:
                f.write(uploaded_file.getvalue())

            try:
                chunks = split_video_into_chunks(
                    input_video_path=input_path,
                    chunk_minutes=chunk_minutes,
                    output_dir=work_dir,
                )
            except subprocess.CalledProcessError as err:
                st.error("Failed while splitting video with ffmpeg.")
                st.code((err.stderr or err.stdout or "Unknown ffmpeg error").strip())
                st.stop()
            except Exception as err:
                st.error(f"Could not split video: {err}")
                st.stop()

            if not chunks:
                st.error("No video chunks were produced.")
                st.stop()

            total_steps = len(chunks) * 2
            completed_steps = 0
            uploaded_files = []
            all_chunks_markdown = []

            for chunk in chunks:
                start_label = seconds_to_hhmmss(chunk["start_sec"])
                end_label = seconds_to_hhmmss(chunk["end_sec"])
                status.info(
                    f"Uploading segment {chunk['index']}/{len(chunks)} ({start_label} - {end_label})..."
                )

                with open(chunk["path"], "rb") as cfile:
                    chunk_bytes = cfile.read()

                try:
                    chunk_file = upload_video_to_gemini(
                        video_bytes=chunk_bytes,
                        filename=os.path.basename(chunk["path"]),
                        mime_type="video/mp4",
                    )
                except Exception as err:
                    st.error(f"Failed to upload segment {chunk['index']}: {err}")
                    st.stop()

                uploaded_files.append(chunk_file)
                completed_steps += 1
                progress.progress(
                    min(completed_steps / total_steps, 1.0),
                    text=f"Processed {completed_steps}/{total_steps} steps",
                )

                status.info(f"Generating SOP for segment {chunk['index']}/{len(chunks)}...")
                try:
                    chunk_md = generate_sop_markdown(
                        chunk_file,
                        generate_chunk_prompt(custom_prompt, chunk),
                    )
                except Exception as err:
                    st.error(f"Gemini failed on segment {chunk['index']}: {err}")
                    st.stop()

                all_chunks_markdown.append(
                    {
                        "index": chunk["index"],
                        "start_sec": chunk["start_sec"],
                        "end_sec": chunk["end_sec"],
                        "markdown": chunk_md,
                    }
                )

                completed_steps += 1
                progress.progress(
                    min(completed_steps / total_steps, 1.0),
                    text=f"Processed {completed_steps}/{total_steps} steps",
                )

            sop_md = build_combined_markdown(all_chunks_markdown, uploaded_file.name)

            status.success("SOP generated for all segments.")
            st.subheader("Generated SOP")
            st.markdown(sop_md)

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            output_name = f"sop_{timestamp}.md"
            st.download_button(
                label="Download as Markdown",
                data=sop_md,
                file_name=output_name,
                mime="text/markdown",
            )

            for file_ref in uploaded_files:
                try:
                    genai.delete_file(file_ref.name)
                except Exception:
                    pass


if __name__ == "__main__":
    main()
