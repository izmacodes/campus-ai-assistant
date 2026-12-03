import httpx
import streamlit as st

API_BASE = "http://127.0.0.1:8000"

st.set_page_config(
    page_title="Office of Academic Policy • Helpdesk",
    page_icon="🏛️",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Newsreader:opsz,wght@6..72,500;6..72,600&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap');

    :root {
        --bg-canvas: #F8F7F4;
        --bg-card: #FFFFFF;
        --ink-primary: #18221D;
        --ink-secondary: #526058;
        --accent-forest: #1B4332;
        --accent-forest-hover: #2D6A4F;
        --accent-amber: #B45309;
        --bg-amber-soft: #FEF3C7;
        --bg-green-soft: #DCFCE7;
        --border-subtle: #E4E2DC;
    }

    .stApp {
        background-color: var(--bg-canvas);
        color: var(--ink-primary);
        font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
    }

    .masthead {
        background: var(--bg-card);
        border: 1px solid var(--border-subtle);
        border-radius: 16px;
        padding: 1.75rem 2rem;
        margin-bottom: 1.5rem;
        box-shadow: 0 4px 20px rgba(24, 34, 29, 0.04);
        animation: fadeSlideDown 0.55s cubic-bezier(0.16, 1, 0.3, 1) forwards;
    }
    .masthead-kicker {
        font-size: 0.75rem;
        font-weight: 700;
        letter-spacing: 0.12em;
        text-transform: uppercase;
        color: var(--accent-forest);
        margin-bottom: 0.35rem;
    }
    .masthead-title {
        font-family: 'Newsreader', Georgia, serif;
        font-size: 2.1rem;
        font-weight: 600;
        color: var(--ink-primary);
        line-height: 1.15;
        margin: 0;
    }
    .masthead-sub {
        color: var(--ink-secondary);
        font-size: 0.95rem;
        margin-top: 0.45rem;
    }

    .pipeline-grid {
        display: grid;
        grid-template-columns: repeat(4, 1fr);
        gap: 0.85rem;
        margin: 1.1rem 0 1.5rem 0;
    }
    .pipe-step {
        background: var(--bg-card);
        border: 1px solid var(--border-subtle);
        border-radius: 12px;
        padding: 0.9rem 1rem;
        transition: transform 0.25s ease, box-shadow 0.25s ease, border-color 0.25s ease;
        animation: cardRise 0.5s cubic-bezier(0.16, 1, 0.3, 1) both;
    }
    .pipe-step:nth-child(1) { animation-delay: 0.05s; }
    .pipe-step:nth-child(2) { animation-delay: 0.12s; }
    .pipe-step:nth-child(3) { animation-delay: 0.19s; }
    .pipe-step:nth-child(4) { animation-delay: 0.26s; }
    .pipe-step:hover {
        transform: translateY(-3px);
        box-shadow: 0 8px 22px rgba(27, 67, 50, 0.08);
        border-color: var(--accent-forest);
    }
    .pipe-num {
        font-size: 0.72rem;
        font-weight: 700;
        color: var(--accent-forest);
        text-transform: uppercase;
        letter-spacing: 0.08em;
    }
    .pipe-label {
        font-weight: 600;
        font-size: 0.92rem;
        margin-top: 0.2rem;
        color: var(--ink-primary);
    }
    .pipe-desc {
        font-size: 0.78rem;
        color: var(--ink-secondary);
        margin-top: 0.15rem;
    }

    .dossier-card {
        background: var(--bg-card);
        border: 1px solid var(--border-subtle);
        border-radius: 14px;
        padding: 1.4rem 1.6rem;
        margin-bottom: 1rem;
        box-shadow: 0 2px 12px rgba(24, 34, 29, 0.03);
        animation: cardRise 0.45s cubic-bezier(0.16, 1, 0.3, 1) forwards;
    }
    .badge-conflict {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        background: var(--bg-amber-soft);
        color: var(--accent-amber);
        font-weight: 700;
        font-size: 0.78rem;
        padding: 0.3rem 0.75rem;
        border-radius: 999px;
        border: 1px solid #FCD34D;
    }
    .badge-verified {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        background: var(--bg-green-soft);
        color: var(--accent-forest);
        font-weight: 700;
        font-size: 0.78rem;
        padding: 0.3rem 0.75rem;
        border-radius: 999px;
        border: 1px solid #86EFAC;
    }
    .cite-chip {
        display: inline-block;
        background: #F1F0EB;
        border: 1px solid #DCD9D0;
        color: #2B3A33;
        font-size: 0.78rem;
        font-weight: 600;
        padding: 0.25rem 0.65rem;
        border-radius: 8px;
        margin: 0.2rem 0.35rem 0.2rem 0;
        transition: background 0.2s ease;
    }
    .cite-chip:hover {
        background: #E5E3DA;
    }

    div.stButton > button[kind="primary"] {
        background-color: var(--accent-forest);
        color: #FFFFFF;
        border: none;
        border-radius: 10px;
        padding: 0.55rem 1.25rem;
        font-weight: 600;
        transition: all 0.2s ease;
    }
    div.stButton > button[kind="primary"]:hover {
        background-color: var(--accent-forest-hover);
        transform: translateY(-1px);
        box-shadow: 0 6px 16px rgba(27, 67, 50, 0.2);
    }

    @keyframes fadeSlideDown {
        from { opacity: 0; transform: translateY(-10px); }
        to { opacity: 1; transform: translateY(0); }
    }
    @keyframes cardRise {
        from { opacity: 0; transform: translateY(12px); }
        to { opacity: 1; transform: translateY(0); }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

with st.sidebar:
    st.markdown("### Scenario Presets")
    st.caption("Select a test case to verify RAG grounding, A2A conflict auditing, and staff escalation:")

    if st.button("1. Standard Rule (Library Fines)", use_container_width=True):
        st.session_state["preset_q"] = "How many books can an undergraduate borrow and what is the overdue fine per day?"
    if st.button("2. Conflicting Circulars (Fee Waiver)", use_container_width=True):
        st.session_state["preset_q"] = "What is the late exam fee penalty and can I get a waiver for bank gateway delay?"
    if st.button("3. Missing Rule (Hostel Curfew)", use_container_width=True):
        st.session_state["preset_q"] = "What is the weekend curfew timing for first-year hostel residents?"

    st.divider()
    st.markdown("**Active Endpoints**")
    st.caption("Orchestrator: `127.0.0.1:8000`")
    st.caption("A2A Specialist: `127.0.0.1:8001`")

st.markdown(
    """
    <div class="masthead">
        <div class="masthead-kicker">Academic Administration • Policy Desk</div>
        <h1 class="masthead-title">Campus Policy & Circular Helpdesk</h1>
        <div class="masthead-sub">
            Evidence-grounded student advisory powered by ChromaDB RAG, CrewAI verification, and an external A2A Policy Specialist.
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

tab_student, tab_staff = st.tabs(["Student Enquiry Desk", "Staff Approval & Audit Queue"])

with tab_student:
    col_form, col_info = st.columns([1.65, 1], gap="large")

    with col_form:
        student_email = st.text_input("Student Email Address", value="student.test@example.com")
        default_q = st.session_state.get(
            "preset_q",
            "What is the late exam fee penalty and can I get a waiver for bank gateway delay?",
        )
        question = st.text_area("Policy Question", value=default_q, height=110)

        submitted = st.button("Submit Policy Enquiry", type="primary")

    with col_info:
        st.markdown(
            """
            <div class="dossier-card">
                <div class="pipe-num">Indexed Handbooks & Circulars</div>
                <p style="font-size:0.86rem; color:#526058; margin-top:0.4rem; line-height:1.5;">
                    • <strong>attendance_rules.md</strong> — 75% rule & medical condonation<br>
                    • <strong>exam_rules.md</strong> — Hall tickets & re-evaluation<br>
                    • <strong>fee_circular_2024.md</strong> — INR 250 / bank waiver<br>
                    • <strong>fee_circular_2026.md</strong> — INR 500 / scholarship waiver<br>
                    • <strong>library_rules.md</strong> — Borrowing limits & fines
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    if submitted:
        with st.status("Executing Multi-Agent Verification Pipeline...", expanded=True) as status_box:
            st.write("1. Retrieving ranked policy sections from ChromaDB...")
            st.write("2. Drafting citation-backed response via CrewAI Enquiry Agent...")
            st.write("3. Consulting external A2A Policy Specialist on port 8001...")
            st.write("4. Auditing claims & evaluating staff escalation rules...")

            resp = httpx.post(
                f"{API_BASE}/api/enquiry",
                json={"student_email": student_email, "question": question},
                timeout=120.0,
            )
            resp.raise_for_status()
            result = resp.json()
            status_box.update(label="Pipeline Execution Complete", state="complete", expanded=False)

        st.session_state["last_result"] = result

    if "last_result" in st.session_state:
        data = st.session_state["last_result"]
        state = data["state"]
        needs_hitl = state.get("needs_human_approval", False)

        st.markdown(
            f"""
            <div class="pipeline-grid">
                <div class="pipe-step">
                    <div class="pipe-num">Stage 01 • RAG</div>
                    <div class="pipe-label">{len(state.get('passages', []))} Sections Retrieved</div>
                    <div class="pipe-desc">ChromaDB semantic match</div>
                </div>
                <div class="pipe-step">
                    <div class="pipe-num">Stage 02 • CrewAI</div>
                    <div class="pipe-label">Enquiry Drafted</div>
                    <div class="pipe-desc">Inline [Source, Section] tags</div>
                </div>
                <div class="pipe-step">
                    <div class="pipe-num">Stage 03 • A2A</div>
                    <div class="pipe-label">Specialist Audited</div>
                    <div class="pipe-desc">{'Conflict / Gap Flagged' if needs_hitl else 'No Rule Contradiction'}</div>
                </div>
                <div class="pipe-step">
                    <div class="pipe-num">Stage 04 • LangGraph</div>
                    <div class="pipe-label">{'Held for Staff' if needs_hitl else 'Auto-Cleared'}</div>
                    <div class="pipe-desc">Ticket {data['ticket_id']}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        badge_html = (
            '<span class="badge-conflict">⚠️ Escalated — Staff Approval Required</span>'
            if needs_hitl
            else '<span class="badge-verified">✓ Verified & Grounded</span>'
        )
        cites_html = "".join(
            f'<span class="cite-chip">📄 {p["source"]} • {p["section"]}</span>'
            for p in state.get("passages", [])
        )

        st.markdown(
            f"""
            <div class="dossier-card">
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.8rem;">
                    <strong>Ticket Reference: {data['ticket_id']}</strong>
                    {badge_html}
                </div>
                <div style="font-size:0.85rem; color:#526058; margin-bottom:0.85rem;">
                    <strong>Routing Note:</strong> {state.get('escalation_reason', '')}
                </div>
                <div style="margin-bottom:0.6rem;">{cites_html}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown("#### Reviewed Response")
        st.write(state.get("final_answer") or state.get("reviewed_answer", ""))

        with st.expander("Inspect Raw A2A Specialist Verdict & Retrieved Passages"):
            st.json({
                "a2a_specialist_verdict": state.get("specialist_verdict", {}),
                "retrieved_passages": state.get("passages", []),
            })

with tab_staff:
    top_l, top_r = st.columns([3, 1])
    with top_l:
        st.markdown("#### Staff Review & Escalation Console")
        st.caption("Approve, edit, or escalate flagged tickets before final dispatch to the student inbox.")
    with top_r:
        if st.button("Refresh Queue", use_container_width=True):
            st.rerun()

    try:
        tickets = httpx.get(f"{API_BASE}/api/tickets", timeout=15.0).json()
    except Exception as exc:
        st.error(f"Could not connect to Orchestrator API on port 8000: {exc}")
        tickets = []

    if not tickets:
        st.info("No enquiries logged yet. Submit a question from the Student Enquiry Desk tab.")

    for item in reversed(tickets):
        state = item["state"]
        is_pending = item["status"] == "awaiting_human_approval"
        with st.container(border=True):
            h1, h2 = st.columns([3, 1])
            h1.markdown(f"**{item['ticket_id']}** — `{state.get('student_email')}`")
            h2.markdown(
                f"{'🟠 **AWAITING APPROVAL**' if is_pending else '🟢 **COMPLETED**'}"
            )
            st.write(f"**Enquiry:** {state.get('question')}")
            st.caption(f"Audit Finding: {state.get('escalation_reason')}")

            if is_pending:
                edited_text = st.text_area(
                    "Edit Official Response Before Release:",
                    value=state.get("reviewed_answer", ""),
                    key=f"edit_{item['ticket_id']}",
                    height=130,
                )
                staff_notes = st.text_input(
                    "Administrative Note (optional):",
                    placeholder="e.g., 2026 circular supersedes 2024 circular effective July 2026.",
                    key=f"note_{item['ticket_id']}",
                )
                b1, b2, _ = st.columns([1, 1, 2])
                if b1.button("Approve & Finalize", key=f"app_{item['ticket_id']}", type="primary"):
                    httpx.post(
                        f"{API_BASE}/api/tickets/{item['ticket_id']}/approve",
                        json={
                            "decision": "approved",
                            "edited_answer": edited_text,
                            "staff_notes": staff_notes,
                        },
                        timeout=60.0,
                    )
                    st.rerun()
                if b2.button("Reject & Escalate", key=f"rej_{item['ticket_id']}"):
                    httpx.post(
                        f"{API_BASE}/api/tickets/{item['ticket_id']}/approve",
                        json={
                            "decision": "rejected",
                            "edited_answer": edited_text,
                            "staff_notes": staff_notes,
                        },
                        timeout=60.0,
                    )
                    st.rerun()
            else:
                st.markdown("**Dispatched Final Answer:**")
                st.write(state.get("final_answer", ""))
