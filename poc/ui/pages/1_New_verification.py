import json

import pandas as pd
import streamlit as st

from api_client import ApiError, call, extract_from_copilot

st.set_page_config(page_title="New verification", layout="wide")
st.title("New verification")

FIELDS = ["full_name", "document_number", "date_of_birth", "expiry_date", "nationality", "sex", "mrz_line1", "mrz_line2"]
for f in FIELDS:
    st.session_state.setdefault(f"f_{f}", "")
st.session_state.setdefault("extracted", None)

# ---- 1. Document type and test label
c1, c2, c3 = st.columns(3)
doc_type = c1.selectbox("Document type", ["saudi_national_id", "passport"],
                        format_func=lambda v: {"saudi_national_id": "Saudi national ID", "passport": "Passport"}[v])
issuing = c2.text_input("Issuing country (ISO-3)", value="SAU", max_chars=3, disabled=doc_type != "passport")
label = c3.selectbox("Test label (ground truth)", ["genuine", "impostor", "attack_print", "attack_screen", "unknown"],
                     help="genuine = the selfie is the document holder; impostor = a different person; "
                          "attack_* = selfie is a photo of a print or a screen")
note = st.text_input("Note (no personal data)", max_chars=500)

# ---- 2. Images
st.subheader("Images")
c1, c2 = st.columns(2)
if doc_type == "saudi_national_id":
    doc_front = c1.file_uploader("ID front (with photo)", type=["jpg", "jpeg", "png", "webp"])
    doc_back = c1.file_uploader("ID back (optional)", type=["jpg", "jpeg", "png", "webp"])
    passport_page = None
else:
    passport_page = c1.file_uploader("Passport identity page (with MRZ)", type=["jpg", "jpeg", "png", "webp"])
    doc_front = doc_back = None
selfie_file = c2.file_uploader("Selfie (file)", type=["jpg", "jpeg", "png", "webp"])
selfie_cam = c2.camera_input("...or take a selfie now")
selfie = selfie_file or selfie_cam

# ---- 3. Fields
st.subheader("Document fields")
with st.expander("Paste Copilot JSON output (optional)", expanded=False):
    raw = st.text_area("Copilot response", height=180, key="copilot_raw")
    if st.button("Prefill fields from JSON"):
        try:
            found = extract_from_copilot(raw)
            for f in FIELDS:
                st.session_state[f"f_{f}"] = found.get(f, "")
            st.session_state["extracted"] = found
            st.success(f"Prefilled {len(found)} field(s). Check and correct them below.")
        except (json.JSONDecodeError, ValueError) as exc:
            st.error(f"Could not parse JSON: {exc}")

c1, c2 = st.columns(2)
c1.text_input("Full name", key="f_full_name")
c1.text_input("Document number", key="f_document_number")
c1.text_input("Nationality (ISO-3)", key="f_nationality")
c1.text_input("Sex (M/F)", key="f_sex")
c2.text_input("Date of birth (YYYY-MM-DD)", key="f_date_of_birth")
dob_cal = c2.radio("DOB calendar", ["gregorian", "hijri"], horizontal=True)
c2.text_input("Expiry date (YYYY-MM-DD)", key="f_expiry_date")
exp_cal = c2.radio("Expiry calendar", ["gregorian", "hijri"], horizontal=True)
if doc_type == "passport":
    st.text_input("MRZ line 1 (44 chars)", key="f_mrz_line1")
    st.text_input("MRZ line 2 (44 chars)", key="f_mrz_line2")

# ---- 4. Submit
if st.button("Submit and run checks", type="primary"):
    try:
        body = {"document_type": doc_type, "test_label": label, "note": note or None}
        if doc_type == "passport":
            body["issuing_country"] = issuing.upper()
        sid = call("POST", "/sessions", json=body).json()["id"]

        uploads = [("doc_front", doc_front), ("doc_back", doc_back), ("passport_page", passport_page), ("selfie", selfie)]
        for kind, f in uploads:
            if f is not None:
                call("POST", f"/sessions/{sid}/evidence", data={"kind": kind},
                     files={"file": (f.name or f"{kind}.jpg", f.getvalue(), f.type or "image/jpeg")})

        fields = {f: (st.session_state[f"f_{f}"] or None) for f in FIELDS}
        fields["dob_calendar"], fields["expiry_calendar"] = dob_cal, exp_cal
        extracted = st.session_state["extracted"]
        call("PUT", f"/sessions/{sid}/fields", json={
            "fields": fields,
            "source": "copilot_manual" if extracted else "typed",
            "extracted": extracted,
            "copilot_raw": st.session_state.get("copilot_raw") or None,
        })
        result = call("POST", f"/sessions/{sid}/run").json()
    except ApiError as exc:
        st.error(str(exc))
        st.stop()

    colour = {"manual_review": "orange", "retry": "blue", "reject": "red"}.get(result["decision"], "gray")
    st.markdown(f"### Decision: :{colour}[{result['decision']}]  \nSession `{sid}`")
    for reason in result["decision_reasons"]:
        st.write("- " + reason)
    df = pd.DataFrame(result["checks"])[["name", "status", "severity", "score", "reason"]]
    st.dataframe(df, use_container_width=True, hide_index=True)
    if result["corrected_fields"]:
        st.caption("Fields corrected after Copilot: " + ", ".join(result["corrected_fields"]))
