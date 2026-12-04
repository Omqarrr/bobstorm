from dotenv import load_dotenv
load_dotenv()

import json
import os
import streamlit as st

st.set_page_config(page_title="GitHub Issue -> IBM Bob POC", page_icon="🐙", layout="wide")
st.title("🐙 GitHub Issue Automated Troubleshooting (IBM Bob Shell)")

EVENTS_LOG = "github_events.json"

if not os.path.exists(EVENTS_LOG):
    st.info("Waiting for a new GitHub Issue to be created...")
else:
    with open(EVENTS_LOG, "r") as f:
        events = json.load(f)

    # --- Sidebar Controls & Advanced KB Search ---
    st.sidebar.header("🔍 Knowledge Base & Filters")
    search_query = st.sidebar.text_input("Full-Text Search", placeholder="Search title, body, or AI output...")
    
    # Quick Topic Filters
    st.sidebar.markdown("**Quick Topic Filters**")
    topic_cols = st.sidebar.columns(2)
    filter_nsx = topic_cols[0].checkbox("NSX")
    filter_esxi = topic_cols[1].checkbox("ESXi / PSOD")
    filter_cert = topic_cols[0].checkbox("Certificates")
    filter_disc = topic_cols[1].checkbox("Disconnected")

    st.sidebar.markdown("---")
    st.sidebar.markdown("**Sorting & Thresholds**")
    sort_option = st.sidebar.selectbox("Sort Events By", ["Newest First", "Oldest First", "Highest Cost", "Longest Duration"])
    
    if st.sidebar.button("🔄 Refresh Data"):
        st.rerun()

    st.sidebar.markdown("---")
    st.sidebar.markdown("""
    **About this Dashboard**
    ROI-focused IT Operations & searchable Knowledge Base tracking automated incident triage.
    """)

    # --- Analytics Calculation (on all events) ---
    total_issues = len(events)
    total_cost = 0.0
    total_duration_ms = 0
    cost_history = []
    duration_history = []
    
    for item in events:
        stats = item.get("stats", {})
        cost = stats.get("session_costs") or stats.get("total_cost") or 0.0
        duration = stats.get("duration_ms", 0)
        
        total_cost += cost
        total_duration_ms += duration
        cost_history.append(cost)
        duration_history.append(duration / 1000.0)

    avg_duration = (total_duration_ms / total_issues / 1000.0) if total_issues > 0 else 0

    # --- Metrics Header ---
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total Issues", total_issues)
    m2.metric("Total AI Cost", f"${total_cost:.4f}")
    m3.metric("Avg. Response Time", f"{avg_duration:.2f}s")
    savings = (total_issues * 25.0) - total_cost
    m4.metric("Est. Savings", f"${savings:.2f}", delta=f"{savings/max(total_issues,1):.2f}/issue")

    # --- Performance Charts ---
    st.markdown("### 📊 Performance Insights")
    c1, c2 = st.columns(2)
    with c1:
        st.write("**Cost per Issue ($)**")
        st.bar_chart(cost_history)
    with c2:
        st.write("**Response Time Trend (s)**")
        st.line_chart(duration_history)

    st.markdown("---")

    # --- Filtering & Sorting Logic ---
    filtered_events = []
    for item in events:
        title = item.get('title', '').lower()
        body = item.get('body', '').lower()
        response = item.get('response', '').lower()
        issue_num = str(item.get('issue_number', ''))

        # Full-text search match
        if search_query:
            q = search_query.lower()
            if q not in title and q not in body and q not in response and q not in issue_num:
                continue

        # Quick topic filters
        if filter_nsx and "nsx" not in title and "nsx" not in body and "nsx" not in response:
            continue
        if filter_esxi and "esxi" not in title and "esxi" not in body and "esxi" not in response and "psod" not in title and "psod" not in body:
            continue
        if filter_cert and "certificate" not in title and "certificate" not in body and "certificate" not in response:
            continue
        if filter_disc and "disconnected" not in title and "disconnected" not in body and "disconnected" not in response:
            continue

        filtered_events.append(item)

    # Sorting
    if sort_option == "Newest First":
        filtered_events.sort(key=lambda x: x.get('timestamp', ''), reverse=True)
    elif sort_option == "Oldest First":
        filtered_events.sort(key=lambda x: x.get('timestamp', ''), reverse=False)
    elif sort_option == "Highest Cost":
        filtered_events.sort(key=lambda x: x.get('stats', {}).get('session_costs', 0.0), reverse=True)
    elif sort_option == "Longest Duration":
        filtered_events.sort(key=lambda x: x.get('stats', {}).get('duration_ms', 0), reverse=True)

    st.markdown(f"### 📑 Knowledge Base Incidents ({len(filtered_events)} / {total_issues} shown)")

    if not filtered_events:
        st.warning("No incidents match your current search criteria or filters.")
    else:
        for item in filtered_events:
            with st.expander(f"Issue #{item['issue_number']}: {item['title']} ({item['timestamp']})", expanded=True):
                col1, col2 = st.columns([1, 1.5])
                
                with col1:
                    st.markdown(f"**GitHub Link:** [Open Issue]({item['issue_url']})")
                    
                    # Show individual stats
                    stats = item.get("stats", {})
                    if stats:
                        item_cost = stats.get("session_costs") or stats.get("total_cost") or 0.0
                        st.caption(f"⏱️ {stats.get('duration_ms', 0)/1000.0:.2f}s | 💰 ${item_cost:.4f} | 🎫 Task: {stats.get('task_id', 'N/A')}")
                    
                    st.markdown("**Issue Description:**")
                    st.write(item["body"])
                    for img in item.get("screenshots", []):
                        if os.path.exists(img):
                            st.image(img, caption=os.path.basename(img))
                
                with col2:
                    st.markdown("**Bob Shell Troubleshooting Output:**")
                    st.markdown(item["response"])
