import streamlit as st
import zipfile
import os
import io
import json
import uuid
import random
import string
import boto3
import requests
import pandas as pd
from dotenv import load_dotenv
from botocore.exceptions import NoCredentialsError, PartialCredentialsError
from datetime import datetime

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

AWS_ACCESS_KEY = os.getenv("AWS_ACCESS_KEY_ID", "")
AWS_SECRET_KEY = os.getenv("AWS_SECRET_ACCESS_KEY", "")
AWS_REGION     = os.getenv("AWS_REGION", "ap-south-1")
S3_BUCKET      = os.getenv("S3_BUCKET", "")
S3_PREFIX      = os.getenv("S3_PREFIX", "")

st.set_page_config(page_title="S3 Uploader", page_icon="☁️", layout="centered")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&display=swap');

html, body, [class*="css"] { font-family: 'Inter', sans-serif; }

.upload-header {
    text-align: center;
    padding: 2rem 0 1rem 0;
}
.upload-header h1 {
    font-size: 2.2rem;
    font-weight: 700;
    color: #FF9900;
    margin-bottom: 0.2rem;
}
.upload-header p {
    color: #888;
    font-size: 0.95rem;
}
.step-label {
    font-size: 0.72rem;
    font-weight: 600;
    letter-spacing: 1.5px;
    color: #FF9900;
    text-transform: uppercase;
    margin-bottom: 0.4rem;
}
.log-box {
    background: #0a0a0a;
    color: #c8f135;
    font-family: 'Courier New', monospace;
    font-size: 12.5px;
    padding: 14px;
    border-radius: 8px;
    height: 260px;
    overflow-y: auto;
    border: 1px solid #222;
    white-space: pre-wrap;
}
.result-success {
    background: #0d2e1a;
    border: 1px solid #4ade80;
    border-radius: 8px;
    padding: 1rem 1.2rem;
    color: #4ade80;
    font-size: 0.9rem;
    margin-top: 1rem;
}
.result-error {
    background: #2e0d0d;
    border: 1px solid #f87171;
    border-radius: 8px;
    padding: 1rem 1.2rem;
    color: #f87171;
    font-size: 0.9rem;
    margin-top: 1rem;
}
.url-pill {
    background: #111;
    border: 1px solid #333;
    border-radius: 6px;
    padding: 6px 12px;
    font-family: monospace;
    font-size: 11.5px;
    color: #aaa;
    word-break: break-all;
    margin: 4px 0;
}
div[data-testid="stFileUploader"] {
    border: 2px dashed #333;
    border-radius: 10px;
    padding: 1rem;
}
.stButton > button {
    background: #FF9900 !important;
    color: #000 !important;
    font-weight: 700 !important;
    font-size: 1rem !important;
    border: none !important;
    border-radius: 8px !important;
    padding: 0.7rem 2rem !important;
    width: 100% !important;
    transition: background 0.2s;
}
.stButton > button:hover { background: #e68a00 !important; }
</style>
""", unsafe_allow_html=True)

st.markdown("""
<div class="upload-header">
    <h1>☁️ S3 Uploader</h1>
    <p>Upload your zip → auto-extracts, uploads to S3, generates IDESessions CSV</p>
</div>
""", unsafe_allow_html=True)

with st.sidebar:
    st.markdown("### 📂 S3 Folder Prefix")
    s3_prefix = st.text_input("Folder Prefix", value=S3_PREFIX, placeholder="placement-happenings/")
    st.caption("Files will be uploaded to: `s3://bucket/prefix/filename`")

uploaded_zip = st.file_uploader(
    "Drop your zip here",
    type=["zip"],
    label_visibility="collapsed"
)

if uploaded_zip:
    st.success(f"✅ Received: **{uploaded_zip.name}** ({round(uploaded_zip.size/1024, 1)} KB)")

st.markdown("<br>", unsafe_allow_html=True)

run_btn = st.button("🚀 Extract, Upload & Generate CSV")

# ── Logic ──────────────────────────────────────────────────────────────────────

def ts():
    return datetime.now().strftime("%H:%M:%S")

def generate_session_display_id():
    try:
        resp = requests.get(
            "https://www.random.org/strings/",
            params={"num": 1, "len": 5, "digits": "on", "upperalpha": "on",
                    "unique": "on", "format": "plain", "rnd": "new"},
            timeout=5
        )
        resp.raise_for_status()
        suffix = resp.text.strip()
    except Exception:
        suffix = ''.join(random.choices(string.ascii_uppercase + string.digits, k=5))
    return 'RJSCE' + suffix

def extract_zip_contents(zip_bytes):
    results = {}
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as outer:
        for fname in outer.namelist():
            lower = fname.lower()

            # IDE_BASED_CODING as a zip — unzip it and find the json inside
            if fname.endswith('.zip') and 'ide_based' in lower:
                inner_bytes = outer.read(fname)
                with zipfile.ZipFile(io.BytesIO(inner_bytes)) as inner:
                    for inner_fname in inner.namelist():
                        if inner_fname.endswith('.json'):
                            results['ide_json'] = json.loads(inner.read(inner_fname))
                            break
                continue

            # IDE_BASED_CODING as a folder — find json files directly inside it
            if 'ide_based' in lower and fname.endswith('.json'):
                results['ide_json'] = json.loads(outer.read(fname))
                continue

            if not fname.endswith('.zip'):
                continue
            if 'solution' in lower:
                continue

            file_bytes = outer.read(fname)
            if '_tests' in lower or '_test' in lower:
                results['tests'] = (fname, file_bytes)
            else:
                results['prefilled'] = (fname, file_bytes)
    return results

def upload_to_s3(file_bytes, file_name, prefix):
    s3 = boto3.client(
        's3',
        aws_access_key_id=AWS_ACCESS_KEY,
        aws_secret_access_key=AWS_SECRET_KEY,
        region_name=AWS_REGION
    )
    s3_key = f"{prefix}{file_name}"
    s3.put_object(
        Bucket=S3_BUCKET,
        Key=s3_key,
        Body=file_bytes,
        ContentType='application/zip',
        ACL='public-read'
    )
    return f"https://{S3_BUCKET}.s3.{AWS_REGION}.amazonaws.com/{s3_key}"

def build_idesessions_df(prefilled_name, tests_name, prefilled_url, tests_url, question_id, session_id):
    question_name = os.path.splitext(prefilled_name)[0]
    row = {
        "session_id":              session_id,
        "session_display_id":      generate_session_display_id(),
        "boilerplate_code_s3_url": prefilled_url,
        "user_directory_path":     "/home/nxtwave/ide-exam",
        "is_submit_enabled":       True,
        "tests_download_url":      tests_url,
        "test_type":               "DEFAULT",
        "metadata":                json.dumps({
                                       "session_type": "QUESTION",
                                       "question_id":  question_id,
                                       "runtime":      "REACTJS"
                                   }),
        "resource_id":             "",
        "is_deploy_enabled":       False,
        "session_url":             "",
        "ide_type":                "CCBP_IDE_V2",
        "is_reuseable":            False,
    }
    return pd.DataFrame([row]), question_name

# ── Run on button click ────────────────────────────────────────────────────────
if run_btn:
    if not uploaded_zip:
        st.markdown('<div class="result-error">❌ Please upload a zip file first.</div>', unsafe_allow_html=True)
    else:
        logs = []
        log_ph    = st.empty()
        result_ph = st.empty()

        def add_log(msg):
            logs.append(f"[{ts()}] {msg}")
            log_ph.markdown(
                f'<div class="log-box">{"<br>".join(logs[-25:])}</div>',
                unsafe_allow_html=True
            )

        add_log("📦 Reading uploaded zip...")
        zip_bytes = uploaded_zip.read()
        add_log(f"✅ Zip loaded ({round(len(zip_bytes)/1024,1)} KB)")

        add_log("🔍 Extracting zip contents...")
        try:
            extracted = extract_zip_contents(zip_bytes)
        except Exception as e:
            add_log(f"❌ Extraction failed: {e}")
            st.stop()

        if 'prefilled' not in extracted:
            add_log("❌ Could not find prefilled zip (e.g. Ecommerce.zip)")
            st.stop()
        if 'tests' not in extracted:
            add_log("❌ Could not find test zip (e.g. Ecommerce_Tests.zip)")
            st.stop()
        if 'ide_json' not in extracted:
            add_log("❌ Could not find IDE_BASED_CODING JSON file")
            st.stop()

        prefilled_name, prefilled_bytes = extracted['prefilled']
        tests_name,     tests_bytes     = extracted['tests']
        ide_json = extracted['ide_json']
        ide_data = ide_json[0] if isinstance(ide_json, list) else ide_json
        add_log(f"✅ Prefilled: {prefilled_name} ({round(len(prefilled_bytes)/1024,1)} KB)")
        add_log(f"✅ Tests:     {tests_name} ({round(len(tests_bytes)/1024,1)} KB)")
        add_log(f"✅ IDE JSON:  question_id={ide_data.get('question_id')} | ide_session_id={ide_data.get('ide_session_id')}")

        add_log(f"⬆️  Uploading {prefilled_name} to S3...")
        try:
            prefilled_url = upload_to_s3(prefilled_bytes, prefilled_name, s3_prefix)
            add_log(f"✅ Uploaded! → {prefilled_url}")
        except (NoCredentialsError, PartialCredentialsError):
            add_log("❌ AWS credentials missing or invalid in .env")
            st.stop()
        except Exception as e:
            add_log(f"❌ Upload failed: {e}")
            st.stop()

        add_log(f"⬆️  Uploading {tests_name} to S3...")
        try:
            tests_url = upload_to_s3(tests_bytes, tests_name, s3_prefix)
            add_log(f"✅ Uploaded! → {tests_url}")
        except (NoCredentialsError, PartialCredentialsError):
            add_log("❌ AWS credentials missing or invalid in .env")
            st.stop()
        except Exception as e:
            add_log(f"❌ Upload failed: {e}")
            st.stop()

        add_log("📄 Generating IDESessions CSV...")
        df, question_name = build_idesessions_df(
            prefilled_name, tests_name, prefilled_url, tests_url,
            ide_data.get('question_id', str(uuid.uuid4())),
            ide_data.get('ide_session_id', str(uuid.uuid4()))
        )
        csv_bytes    = df.to_csv(index=False).encode("utf-8")
        csv_filename = f"{question_name}_IDESessions.csv"
        add_log(f"✅ CSV ready: {csv_filename}")
        add_log("🎉 All done!")

        result_ph.markdown(f"""
<div class="result-success">
    ✅ <strong>Upload complete!</strong><br><br>
    <b>Prefilled S3 URL:</b><br>
    <div class="url-pill">{prefilled_url}</div><br>
    <b>Tests S3 URL:</b><br>
    <div class="url-pill">{tests_url}</div>
</div>
""", unsafe_allow_html=True)

        st.download_button(
            label=f"⬇️ Download {csv_filename}",
            data=csv_bytes,
            file_name=csv_filename,
            mime="text/csv",
            use_container_width=True
        )

        st.dataframe(df, use_container_width=True)
