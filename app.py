import json
import os
import subprocess
import sys
import html
import re
from pathlib import Path

import pandas as pd
import streamlit as st

INBOX = Path(r"D:\FHIR\ui_inbox")
OUTROOT = Path(r"D:\FHIR\ui_out")
SAMPLE = Path(r"D:\FHIR\release\Medical-Records-to-FHIR\sample\sample_packet.pdf")
CONFIG = r"D:\FHIR\paths_local.json"

OUT = None  # set once a run has finished


def load(name):
    return json.loads((OUT / name).read_text(encoding="utf-8"))


def show(v):
    return len(v) if isinstance(v, (list, dict)) else v


def norm(s):
    return re.sub(r"\s+", " ", str(s)).strip()

def section(title):
    st.divider()
    st.header(title)


def value_text(v):
    if not isinstance(v, dict):
        return str(v)
    parts = [str(v.get(k)) for k in ("value", "strength", "unit") if v.get(k) not in (None, "")]
    return " ".join([str(v.get("name", ""))] + parts).strip()


def run_pipeline(pdf):
    OUTROOT.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, FHIR_PATHS=CONFIG)
    with st.spinner("Running the pipeline. This takes a few minutes."):
        proc = subprocess.run(
            [sys.executable, "src\\run.py", str(pdf), "--out", str(OUTROOT)],
            cwd=Path(__file__).parent, env=env, capture_output=True, text=True)
    if proc.returncode != 0:
        st.error("The run failed.")
        st.code((proc.stderr or proc.stdout)[-2000:])
        return
    newest = max(OUTROOT.iterdir(), key=lambda p: p.stat().st_mtime)
    st.session_state["run_dir"] = str(newest)
    st.rerun()


st.title("Medical Records to FHIR: results")

# Upload section (top of the page)
section("Upload a PDF")
up = st.file_uploader("Choose a PDF", type=["pdf"], key="packet_upload")
sample_clicked = st.button("Try the sample")
if up is not None and st.button("Run the pipeline on this file"):
    INBOX.mkdir(parents=True, exist_ok=True)
    target = INBOX / Path(up.name).name
    target.write_bytes(up.getbuffer())
    run_pipeline(target)
elif sample_clicked:
    run_pipeline(SAMPLE)

if "run_dir" not in st.session_state:
    st.info("Upload a PDF, or try the sample, to see its results.")
    st.stop()
OUT = Path(st.session_state["run_dir"])

# Results
run = load("run.json")
val = load("validation.json")

col_a, col_b = st.columns(2)
with col_a:
    section("Run summary")
    st.write({k: show(run.get(k)) for k in ["pages", "documents", "facts", "review_queue", "failures", "seconds"]})
with col_b:
    section("Validation")
    st.write({k: show(val.get(k)) for k in ["ran", "valid", "errors", "warnings"]})

section("Download")
col1, col2 = st.columns(2)
for col, name, label in [
    (col1, "bundle.json", "FHIR bundle (accepted facts)"),
    (col2, "review_bundle.json", "Review bundle (waiting facts)"),
]:
    data = (OUT / name).read_bytes()
    with col:
        st.markdown(f"**{label}**")
        with st.container(height=250):
            st.code(data.decode("utf-8"), language="json")
        st.download_button(f"Download {name}", data, file_name=name, mime="application/json")

section("Facts waiting for review")
queue = pd.read_csv(OUT / "review_queue.csv", dtype=str).fillna("")
cols = ["kind", "page", "source_text", "value", "status", "review_reasons"]
st.dataframe(queue[cols], width="stretch")

section("Documents")
docs = load("documents.json")
doc_rows = [
    {
        "doc_id": d["doc_id"],
        "pages": ", ".join(str(p) for p in d["pages"]),
        "type": d["type"],
        "type_confidence": d["type_confidence"],
        "boundary_confidence": d["boundary_confidence"],
        "doubts": "; ".join(d.get("doubts", [])),
    }
    for d in docs
]
st.dataframe(pd.DataFrame(doc_rows), width="stretch")

section("Pages set aside")
q = load("quarantine.json")
st.dataframe(pd.DataFrame(q["pages"]), width="stretch")
st.write(f"Facts held back from these pages: {len(q['facts'])}")



# Page view
section("Page view")
pages = load("pages.json")
quarantined = {x["page"] for x in load("quarantine.json")["pages"]}

choice = st.selectbox("Page", [p["page"] for p in pages], index=None, placeholder="Select a page")
if choice is None:
    st.info("Select a page above to see its text, facts and highlights.")
    st.stop()

page = next(p for p in pages if p["page"] == choice)
text = norm(page["text"])
if choice in quarantined:
    st.warning("This page is set aside: it belongs to another patient. Its text is not shown.")
    st.stop()

section("Facts on this page")
all_facts = load("facts.json")
here = [f for f in all_facts if f["page"] == choice]
if not here:
    st.write("No facts on this page.")
for f in here:
    reasons = list(f.get("review_reasons") or []) + list(f.get("marks") or [])
    why = "; ".join(reasons) if reasons else "none"
    st.write(f"**{f['kind']}**: {value_text(f['value'])} · {f['status']} · reason: {why}")

section("Highlight a fact")
if here:
    labels = [f"{f['kind']}: {value_text(f['value'])}" for f in here]
    pick = st.selectbox("Fact", range(len(here)), format_func=lambda i: labels[i])
    target_phrase = norm(here[pick]["source_text"])
    if target_phrase in text:
        marked = html.escape(text).replace(
            html.escape(target_phrase), f"<mark>{html.escape(target_phrase)}</mark>", 1)
        st.markdown(marked, unsafe_allow_html=True)
    else:
        st.info("The words of this fact could not be found in the page text.")