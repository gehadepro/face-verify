import pandas as pd
import streamlit as st

from api_client import ApiError, call

st.set_page_config(page_title="Review queue", layout="wide")
st.title("Review queue")

STATUSES = ["pending_review", "retry", "rejected", "verified", "retry_requested", "draft", "(all)"]
status = st.selectbox("Status", STATUSES)

try:
    sessions = call("GET", "/sessions", reviewer=True,
                    params=None if status == "(all)" else {"status": status}).json()
except ApiError as exc:
    st.error(str(exc))
    st.stop()

if not sessions:
    st.info("No sessions with this status.")
    st.stop()

labels = {s["id"]: f"{s['created_at'][:16]} · {s['document_type']} · {s['test_label']} · {s['status']} · {s['id'][:8]}"
          for s in sessions}
sid = st.selectbox("Session", list(labels), format_func=labels.get)
detail = call("GET", f"/sessions/{sid}", reviewer=True).json()

st.markdown(f"**Automated decision:** `{detail['decision']}` · **Status:** `{detail['status']}` · "
            f"**Run:** {detail['current_run']} · **Fields source:** {detail['fields_source']}")
for reason in detail.get("decision_reasons") or []:
    st.write("- " + reason)

# ---- Evidence
st.subheader("Evidence")
live = [e for e in detail["evidence"] if not e["deleted_at"]]
if not live:
    st.caption("No evidence stored (deleted or never uploaded).")
cols = st.columns(max(len(live), 1))
for col, ev in zip(cols, live):
    img = call("GET", f"/sessions/{sid}/evidence/{ev['id']}", reviewer=True).content
    col.image(img, caption=f"{ev['kind']} ({ev['width']}x{ev['height']})", use_container_width=True)

# ---- Fields and checks
c1, c2 = st.columns([1, 2])
with c1:
    st.subheader("Fields")
    st.json(detail.get("fields") or {})
    if detail.get("corrected_fields"):
        st.caption("Corrected after Copilot: " + ", ".join(detail["corrected_fields"]))
with c2:
    st.subheader("Checks (latest run)")
    if detail["checks"]:
        df = pd.DataFrame(detail["checks"])[["name", "status", "severity", "score", "reason", "model_version"]]
        st.dataframe(df, use_container_width=True, hide_index=True)

# ---- Decision
st.subheader("Reviewer decision")
with st.form("review"):
    decision = st.radio("Decision", ["verified", "rejected", "retry_requested"], horizontal=True)
    reason = st.text_area("Reason (required, stored in the audit log)")
    if st.form_submit_button("Save decision", type="primary"):
        try:
            call("POST", f"/sessions/{sid}/review", reviewer=True, json={"decision": decision, "reason": reason})
            st.success("Saved.")
            st.rerun()
        except ApiError as exc:
            st.error(str(exc))

if detail["reviews"]:
    st.dataframe(pd.DataFrame(detail["reviews"]), use_container_width=True, hide_index=True)

# ---- Deletion and audit
with st.expander("Delete evidence"):
    st.write("Deletes all images and the extracted fields for this session. Check results and the audit log are kept.")
    if st.checkbox("I understand this cannot be undone") and st.button("Delete evidence now"):
        r = call("DELETE", f"/sessions/{sid}/evidence", reviewer=True).json()
        st.success(f"Deleted: {', '.join(r['deleted']) or 'nothing'}")
        st.rerun()

with st.expander("Audit trail"):
    st.dataframe(pd.DataFrame(call("GET", "/audit", reviewer=True, params={"session_id": sid}).json()),
                 use_container_width=True, hide_index=True)
