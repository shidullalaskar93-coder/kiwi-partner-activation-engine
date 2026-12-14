"""KiwiPulse: Retail Distribution & Partner Activation Engine (Streamlit Dashboard)."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from pydantic import ValidationError

from src.ai_copilot import (
    SUPPORTED_LANGUAGES,
    generate_partner_activation_kit,
)
from src.database import (
    DEFAULT_DUCKDB_PATH,
    DEFAULT_SQLITE_PATH,
    AnalyticsDB,
    OperationalDB,
)
from src.export_handout import (
    DEFAULT_PDF_FILENAME,
    DEFAULT_STREAMLIT_URL,
    GITHUB_REPO_URL,
    build_interview_handout_pdf,
    generate_weekly_mis_brief_markdown,
)
from src.models import CustomerUnderwritingInput, PartnerCreate
from src.seed_data import seed_all

st.set_page_config(
    page_title="KiwiPulse | Retail Distribution & Partner Activation Engine",
    page_icon="🥝",
    layout="wide",
    initial_sidebar_state="expanded",
)

CUSTOM_CSS = """
<style>
    .block-container {
        padding-top: 1.4rem;
        padding-bottom: 2rem;
    }
    .kpi-card {
        background: linear-gradient(135deg, #ffffff 0%, #f0fdfa 100%);
        border: 1px solid #cbd5e1;
        border-left: 5px solid #0f766e;
        border-radius: 10px;
        padding: 0.9rem 1.1rem;
        box-shadow: 0 1px 3px rgba(15, 23, 42, 0.06);
    }
    .kpi-card.risk {
        background: linear-gradient(135deg, #ffffff 0%, #fef2f2 100%);
        border-left-color: #dc2626;
    }
    .kpi-label {
        font-size: 0.78rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        color: #475569;
        margin-bottom: 0.25rem;
    }
    .kpi-value {
        font-size: 1.65rem;
        font-weight: 700;
        color: #0f172a;
        line-height: 1.2;
    }
    .kpi-sub {
        font-size: 0.78rem;
        color: #0f766e;
        margin-top: 0.2rem;
        font-weight: 500;
    }
    .kpi-card.risk .kpi-sub {
        color: #b91c1c;
    }
    .hero-banner {
        background: linear-gradient(90deg, #0f172a 0%, #0f766e 100%);
        color: #ffffff;
        padding: 1.1rem 1.4rem;
        border-radius: 12px;
        margin-bottom: 1rem;
    }
    .hero-banner h1 {
        margin: 0;
        font-size: 1.55rem;
        color: #ffffff;
    }
    .hero-banner p {
        margin: 0.25rem 0 0 0;
        font-size: 0.9rem;
        color: #ccfbf1;
    }
    .tier-badge {
        display: inline-block;
        padding: 0.35rem 0.75rem;
        border-radius: 999px;
        font-weight: 700;
        font-size: 0.85rem;
    }
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


def _ensure_databases_ready() -> None:
    """Seed SQLite and DuckDB automatically if running on a fresh environment."""
    if not DEFAULT_SQLITE_PATH.exists() or not DEFAULT_DUCKDB_PATH.exists():
        seed_all()


def _format_inr_crore_lakh(amount_inr: float) -> str:
    """Format INR values cleanly in Crores or Lakhs."""
    if amount_inr >= 10_000_000:
        return f"₹{amount_inr / 10_000_000:.2f} Cr"
    if amount_inr >= 100_000:
        return f"₹{amount_inr / 100_000:.2f} L"
    return f"₹{amount_inr:,.0f}"


def _sla_action_recommendation(sla_status: str, stage: str) -> str:
    """Return concrete next-best BD action for a partner's SLA state."""
    if sla_status == "Critical Dormancy Risk":
        return f"48h unblock ({stage} -> Policy #1) + Day-3 co-piloted quote"
    if sla_status == "At Risk":
        return "Trigger 7-day renewal sprint & localized WhatsApp counter pitch"
    return "Maintain Champions Club cadence & pitch Family Health Top-Up"


def _load_partners_df(
    zone_filter: str,
    tier_filter: str,
    channel_filter: str,
) -> pd.DataFrame:
    """Load partner records from SQLite and apply global sidebar filters."""
    op_db = OperationalDB(DEFAULT_SQLITE_PATH)
    records = op_db.list_partners()
    df = pd.DataFrame([r.model_dump() for r in records])
    if df.empty:
        return df
    if zone_filter != "All":
        df = df[df["zone"] == zone_filter]
    if tier_filter != "All":
        df = df[df["city_tier"] == tier_filter]
    if channel_filter != "All":
        df = df[df["channel_type"] == channel_filter]
    df["recommended_action"] = df.apply(
        lambda row: _sla_action_recommendation(
            str(row["sla_status"]), str(row["onboarding_stage"])
        ),
        axis=1,
    )
    return df.reset_index(drop=True)


def _load_olap_views(
    zone_filter: str,
    tier_filter: str,
    channel_filter: str,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, float]]:
    """Query filtered territory white-space, underwriting mix, and headline KPIs from DuckDB."""
    analytics_db = AnalyticsDB(DEFAULT_DUCKDB_PATH)
    clauses = ["1=1"]
    params: list[object] = []
    if zone_filter != "All":
        clauses.append("zone = ?")
        params.append(zone_filter)
    if tier_filter != "All":
        clauses.append("city_tier = ?")
        params.append(tier_filter)
    if channel_filter != "All":
        clauses.append("channel_type = ?")
        params.append(channel_filter)
    where_sql = " AND ".join(clauses)

    with analytics_db.connect() as conn:
        territory_df = conn.execute(
            f"""
            SELECT
                pincode,
                ANY_VALUE(city) AS city,
                ANY_VALUE(zone) AS zone,
                ANY_VALUE(city_tier) AS city_tier,
                MAX(monthly_vehicle_registrations) AS monthly_vehicle_registrations,
                MAX(active_kiwi_partners) AS active_kiwi_partners,
                SUM(policies_issued) AS policies_issued,
                ROUND(SUM(gwp_inr), 2) AS total_gwp_inr,
                ROUND(AVG(customer_quality_score), 2) AS avg_customer_quality_score,
                ROUND(AVG(opportunity_gap_score), 2) AS opportunity_gap_score
            FROM policy_territory_opportunities
            WHERE {where_sql}
            GROUP BY pincode
            ORDER BY opportunity_gap_score DESC, monthly_vehicle_registrations DESC;
            """,
            params,
        ).df()

        uw_breakdown_df = conn.execute(
            f"""
            SELECT
                underwriting_tier,
                vehicle_segment,
                COUNT(*) AS policy_records,
                SUM(policies_issued) AS policies_issued,
                ROUND(SUM(gwp_inr), 2) AS total_gwp_inr,
                ROUND(AVG(customer_quality_score), 2) AS avg_customer_quality_score
            FROM policy_territory_opportunities
            WHERE {where_sql}
            GROUP BY underwriting_tier, vehicle_segment
            ORDER BY avg_customer_quality_score DESC;
            """,
            params,
        ).df()

        kpi_row = conn.execute(
            f"""
            SELECT
                COALESCE(SUM(gwp_inr), 0.0) AS total_gwp_inr,
                COALESCE(SUM(policies_issued), 0) AS total_policies,
                COALESCE(AVG(customer_quality_score), 0.0) AS avg_cf_score,
                COUNT(*) AS record_count
            FROM policy_territory_opportunities
            WHERE {where_sql};
            """,
            params,
        ).fetchone()

    summary = {
        "total_gwp_inr": float(kpi_row[0]) if kpi_row else 0.0,
        "total_policies": float(kpi_row[1]) if kpi_row else 0.0,
        "avg_cf_score": float(kpi_row[2]) if kpi_row else 0.0,
        "record_count": float(kpi_row[3]) if kpi_row else 0.0,
    }
    return territory_df, uw_breakdown_df, summary


def main() -> None:
    _ensure_databases_ready()

    # ==================== SIDEBAR ====================
    with st.sidebar:
        st.markdown("### 🥝 KiwiPulse Controls")
        st.caption("Retail Distribution & Partner Activation")

        zone_filter = st.selectbox(
            "Zone",
            options=["All", "North", "South", "East", "West"],
            index=0,
        )
        tier_filter = st.selectbox(
            "City Tier",
            options=["All", "Metro", "Tier-1", "Tier-2/3"],
            index=0,
        )
        channel_filter = st.selectbox(
            "Channel Type",
            options=[
                "All",
                "Auto Dealership",
                "Independent POSP Agent",
                "Bancassurance / NBFC",
            ],
            index=0,
        )

        st.divider()
        st.markdown("### 🤖 AI & Handout Settings")
        gemini_api_key = st.text_input(
            "Gemini API Key (Optional)",
            type="password",
            help="Leave blank to run KiwiPulse's deterministic rule-based co-pilot.",
        )
        live_app_url = st.text_input(
            "Live App URL (for PDF QR Code)",
            value=DEFAULT_STREAMLIT_URL,
        )

        pdf_bytes = build_interview_handout_pdf(
            output_path=None,
            github_url=GITHUB_REPO_URL,
            streamlit_url=live_app_url.strip() or DEFAULT_STREAMLIT_URL,
        )
        st.download_button(
            label="📄 Download 2-Page Interview Brief (PDF + QR)",
            data=pdf_bytes,
            file_name=DEFAULT_PDF_FILENAME,
            mime="application/pdf",
            type="primary",
            width="stretch",
        )
        st.caption(
            "Includes live SQLite/DuckDB KPIs, Strategic Alignment Matrix, "
            "Architecture Flow & QR codes."
        )

    # ==================== LOAD DATA ====================
    partners_df = _load_partners_df(zone_filter, tier_filter, channel_filter)
    territory_df, uw_breakdown_df, olap_summary = _load_olap_views(
        zone_filter, tier_filter, channel_filter
    )

    # ==================== HEADER & KPI CARDS ====================
    st.markdown(
        """
        <div class="hero-banner">
            <h1>KiwiPulse: Retail Distribution & Partner Activation Engine</h1>
            <p>Pan-India White-Space Expansion • Day-7 Dormancy SLA Automation • Customer-First Underwriting Co-Pilot</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    total_partners = len(partners_df)
    critical_count = (
        int((partners_df["sla_status"] == "Critical Dormancy Risk").sum())
        if not partners_df.empty
        else 0
    )
    at_risk_count = (
        int((partners_df["sla_status"] == "At Risk").sum())
        if not partners_df.empty
        else 0
    )
    healthy_count = (
        int((partners_df["sla_status"] == "Healthy / Active").sum())
        if not partners_df.empty
        else 0
    )
    partner_30d_gwp = (
        float(partners_df["gwp_inr"].sum()) if not partners_df.empty else 0.0
    )

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        st.markdown(
            f"""
            <div class="kpi-card">
                <div class="kpi-label">Portfolio GWP (OLAP)</div>
                <div class="kpi-value">{_format_inr_crore_lakh(olap_summary['total_gwp_inr'])}</div>
                <div class="kpi-sub">30d Partner Book: {_format_inr_crore_lakh(partner_30d_gwp)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with k2:
        active_pct = (healthy_count / total_partners * 100.0) if total_partners else 0.0
        st.markdown(
            f"""
            <div class="kpi-card">
                <div class="kpi-label">Total Retail Partners</div>
                <div class="kpi-value">{total_partners}</div>
                <div class="kpi-sub">{healthy_count} Healthy / Active ({active_pct:.1f}%)</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with k3:
        st.markdown(
            f"""
            <div class="kpi-card risk">
                <div class="kpi-label">Critical Dormancy Alerts</div>
                <div class="kpi-value">{critical_count}</div>
                <div class="kpi-sub">+ {at_risk_count} At Risk (&lt;3 policies / 30d)</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with k4:
        st.markdown(
            f"""
            <div class="kpi-card">
                <div class="kpi-label">Avg Customer-First Score</div>
                <div class="kpi-value">{olap_summary['avg_cf_score']:.1f} / 100</div>
                <div class="kpi-sub">{int(olap_summary['total_policies']):,} issued policies analyzed</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.write("")

    # ==================== 4-TAB WORKSPACE ====================
    tab1, tab2, tab3, tab4 = st.tabs(
        [
            "🗺️ Territory & White-Space Explorer",
            "🚦 Partner Onboarding & SLA Tracker",
            "🛡️ Customer-First Underwriting Scorer",
            "🤖 AI Activation Co-Pilot & Weekly MIS",
        ]
    )

    # ---------- TAB 1: TERRITORY & WHITE-SPACE EXPLORER ----------
    with tab1:
        st.subheader("PIN-Code Vehicle Demand vs. Active Kiwi Partner Coverage")
        if territory_df.empty:
            st.info("No territory records match the active filters.")
        else:
            fig_ws = px.scatter(
                territory_df,
                x="active_kiwi_partners",
                y="monthly_vehicle_registrations",
                size="opportunity_gap_score",
                color="opportunity_gap_score",
                hover_name="pincode",
                hover_data={
                    "city": True,
                    "zone": True,
                    "city_tier": True,
                    "policies_issued": True,
                    "total_gwp_inr": ":,.0f",
                    "opportunity_gap_score": ":.1f",
                },
                color_continuous_scale="Tealgrn",
                labels={
                    "active_kiwi_partners": "Active Kiwi Partners in PIN Code",
                    "monthly_vehicle_registrations": "Monthly Vehicle Registrations (Demand)",
                    "opportunity_gap_score": "Opportunity Gap Score",
                },
                title="White-Space Expansion Matrix (Top-Left = High Demand, Low Kiwi Coverage)",
                height=440,
            )
            fig_ws.update_layout(
                margin=dict(l=20, r=20, t=48, b=20),
                plot_bgcolor="#f8fafc",
            )
            st.plotly_chart(fig_ws, width="stretch")

            st.markdown("#### Top 15 High-Opportunity White-Space PIN Codes for BD Outreach")
            top15 = territory_df.head(15).copy()
            st.dataframe(
                top15[
                    [
                        "pincode",
                        "city",
                        "zone",
                        "city_tier",
                        "monthly_vehicle_registrations",
                        "active_kiwi_partners",
                        "policies_issued",
                        "total_gwp_inr",
                        "opportunity_gap_score",
                    ]
                ],
                width="stretch",
                hide_index=True,
                column_config={
                    "pincode": "PIN Code",
                    "city": "City",
                    "zone": "Zone",
                    "city_tier": "City Tier",
                    "monthly_vehicle_registrations": st.column_config.NumberColumn(
                        "Monthly Registrations", format="%d"
                    ),
                    "active_kiwi_partners": st.column_config.NumberColumn(
                        "Active Kiwi Partners", format="%d"
                    ),
                    "policies_issued": st.column_config.NumberColumn(
                        "Policies Issued", format="%d"
                    ),
                    "total_gwp_inr": st.column_config.NumberColumn(
                        "GWP (₹)", format="₹%,.0f"
                    ),
                    "opportunity_gap_score": st.column_config.ProgressColumn(
                        "Opportunity Gap Score",
                        min_value=0.0,
                        max_value=100.0,
                        format="%.1f",
                    ),
                },
            )

    # ---------- TAB 2: PARTNER ONBOARDING & SLA TRACKER ----------
    with tab2:
        col_funnel, col_form = st.columns([1.25, 1.0], gap="large")

        with col_funnel:
            st.subheader("Onboarding Stage Funnel")
            stage_order = [
                "KYC Submitted",
                "IRDAI Verified",
                "Portal Active",
                "First Policy Issued",
            ]
            if not partners_df.empty:
                stage_counts = (
                    partners_df["onboarding_stage"]
                    .value_counts()
                    .reindex(stage_order, fill_value=0)
                )
                # Cumulative reach through funnel stages
                cumulative_counts = [
                    int(stage_counts.iloc[i:].sum()) for i in range(len(stage_order))
                ]
                fig_funnel = go.Figure(
                    go.Funnel(
                        y=stage_order,
                        x=cumulative_counts,
                        textinfo="value+percent initial",
                        marker={
                            "color": ["#0f766e", "#0d9488", "#14b8a6", "#10b981"]
                        },
                    )
                )
                fig_funnel.update_layout(
                    margin=dict(l=10, r=10, t=20, b=10),
                    height=330,
                )
                st.plotly_chart(fig_funnel, width="stretch")

                stage_dist_df = pd.DataFrame(
                    {
                        "Current Stage": stage_order,
                        "Partners Currently At Stage": [
                            int(stage_counts[s]) for s in stage_order
                        ],
                    }
                )
                st.dataframe(stage_dist_df, width="stretch", hide_index=True)
            else:
                st.info("No partners match the active filters.")

        with col_form:
            st.subheader("Onboard New Dealership / POSP")
            with st.form("onboard_partner_form", clear_on_submit=True):
                new_partner_id = st.text_input(
                    "Partner ID",
                    placeholder="KW-PTR-0151",
                )
                new_partner_name = st.text_input(
                    "Partner / Dealership Name",
                    placeholder="Surya Kia Motors - Pune",
                )
                f_c1, f_c2 = st.columns(2)
                with f_c1:
                    new_channel = st.selectbox(
                        "Channel Type",
                        [
                            "Auto Dealership",
                            "Independent POSP Agent",
                            "Bancassurance / NBFC",
                        ],
                    )
                    new_zone = st.selectbox(
                        "Zone", ["West", "North", "South", "East"]
                    )
                    new_city = st.text_input("City", value="Pune")
                    new_pincode = st.text_input(
                        "6-Digit Indian PIN", placeholder="411001"
                    )
                with f_c2:
                    new_tier = st.selectbox(
                        "City Tier", ["Metro", "Tier-1", "Tier-2/3"]
                    )
                    new_pan = st.text_input(
                        "PAN Number (Uppercase)", placeholder="ABCDE1234F"
                    )
                    new_irdai = st.text_input(
                        "IRDAI POSP Code", placeholder="IRDAI-POSP-KW-10151"
                    )
                    new_stage = st.selectbox(
                        "Onboarding Stage",
                        [
                            "KYC Submitted",
                            "IRDAI Verified",
                            "Portal Active",
                            "First Policy Issued",
                        ],
                    )
                f_n1, f_n2, f_n3 = st.columns(3)
                with f_n1:
                    new_days = st.number_input(
                        "Days Since Onboarding", min_value=0, max_value=365, value=2
                    )
                with f_n2:
                    new_policies = st.number_input(
                        "Policies (30d)", min_value=0, max_value=500, value=0
                    )
                with f_n3:
                    new_gwp = st.number_input(
                        "30d GWP (₹)", min_value=0.0, value=0.0, step=1000.0
                    )

                submitted = st.form_submit_button(
                    "Validate & Save Partner to SQLite",
                    type="primary",
                    width="stretch",
                )
                if submitted:
                    try:
                        candidate = PartnerCreate(
                            partner_id=new_partner_id,
                            partner_name=new_partner_name,
                            channel_type=new_channel,
                            zone=new_zone,
                            city=new_city,
                            city_tier=new_tier,
                            pincode=new_pincode,
                            pan_number=new_pan,
                            irdai_posp_code=new_irdai,
                            onboarding_stage=new_stage,
                            days_since_onboarding=int(new_days),
                            policies_issued_30d=int(new_policies),
                            gwp_inr=float(new_gwp),
                        )
                        saved = OperationalDB(DEFAULT_SQLITE_PATH).upsert_partner(
                            candidate
                        )
                        st.success(
                            f"Saved {saved.partner_name} ({saved.partner_id}) — "
                            f"SLA Status: {saved.sla_status}"
                        )
                        st.rerun()
                    except ValidationError as err:
                        st.error(f"Validation failed:\n{err}")
                    except Exception as exc:
                        st.error(f"Could not save partner (check unique PAN/IRDAI code): {exc}")

        st.divider()
        st.subheader("Partner SLA & Dormancy Watchlist")
        sla_filter = st.multiselect(
            "Filter by SLA Status",
            options=["Critical Dormancy Risk", "At Risk", "Healthy / Active"],
            default=["Critical Dormancy Risk", "At Risk", "Healthy / Active"],
        )
        filtered_sla_df = (
            partners_df[partners_df["sla_status"].isin(sla_filter)]
            if not partners_df.empty
            else partners_df
        )
        if not filtered_sla_df.empty:
            st.dataframe(
                filtered_sla_df[
                    [
                        "partner_id",
                        "partner_name",
                        "channel_type",
                        "city",
                        "pincode",
                        "onboarding_stage",
                        "days_since_onboarding",
                        "policies_issued_30d",
                        "gwp_inr",
                        "sla_status",
                        "recommended_action",
                    ]
                ],
                width="stretch",
                hide_index=True,
                column_config={
                    "partner_id": "Partner ID",
                    "partner_name": "Partner Name",
                    "channel_type": "Channel",
                    "city": "City",
                    "pincode": "PIN",
                    "onboarding_stage": "Stage",
                    "days_since_onboarding": "Days Since Onboard",
                    "policies_issued_30d": "Policies (30d)",
                    "gwp_inr": st.column_config.NumberColumn("GWP (₹)", format="₹%,.0f"),
                    "sla_status": "SLA Status",
                    "recommended_action": "Recommended BD Action",
                },
            )

    # ---------- TAB 3: CUSTOMER-BASED UNDERWRITING SCORER ----------
    with tab3:
        st.subheader("Customer-First Underwriting & Cross-Sell Simulator")
        st.caption(
            "Operationalizes Kiwi General Insurance's shift from asset-value pricing to "
            "behavioral & lifecycle quality scoring (90% behavioral/loyalty weight, 10% asset signal)."
        )
        sim_left, sim_right = st.columns([1.0, 1.15], gap="large")

        with sim_left:
            s_c1, s_c2 = st.columns(2)
            with s_c1:
                age = st.slider("Customer Age", min_value=18, max_value=80, value=35)
                claim_free = st.slider(
                    "Claim-Free Years", min_value=0, max_value=10, value=6
                )
                family_members = st.slider(
                    "Family Members", min_value=1, max_value=8, value=4
                )
                existing_policies = st.slider(
                    "Existing Policies Count", min_value=0, max_value=6, value=2
                )
            with s_c2:
                annual_km = st.slider(
                    "Annual Km Driven",
                    min_value=1_000,
                    max_value=50_000,
                    value=8_500,
                    step=500,
                )
                vehicle_segment = st.selectbox(
                    "Vehicle Segment",
                    options=["Two-Wheeler", "Hatchback/Sedan", "SUV/EV", "Commercial"],
                    index=1,
                )
                asset_value = st.number_input(
                    "Vehicle IDV / Asset Value (₹)",
                    min_value=40_000.0,
                    max_value=10_000_000.0,
                    value=750_000.0,
                    step=50_000.0,
                )

            uw_input = CustomerUnderwritingInput(
                customer_age=age,
                claim_free_years=claim_free,
                family_members=family_members,
                annual_km_driven=annual_km,
                existing_policies_count=existing_policies,
                vehicle_segment=vehicle_segment,
                asset_value_inr=float(asset_value),
            )
            recommendation = uw_input.evaluate_customer()

        with sim_right:
            fig_gauge = go.Figure(
                go.Indicator(
                    mode="gauge+number",
                    value=recommendation.customer_quality_score,
                    title={"text": "Customer-First Quality Score (0–100)"},
                    gauge={
                        "axis": {"range": [0, 100]},
                        "bar": {"color": "#0f766e"},
                        "steps": [
                            {"range": [0, 50], "color": "#fee2e2"},
                            {"range": [50, 75], "color": "#fef3c7"},
                            {"range": [75, 100], "color": "#d1fae5"},
                        ],
                        "threshold": {
                            "line": {"color": "#0f172a", "width": 3},
                            "thickness": 0.75,
                            "value": 75,
                        },
                    },
                )
            )
            fig_gauge.update_layout(height=250, margin=dict(l=20, r=20, t=40, b=10))
            st.plotly_chart(fig_gauge, width="stretch")

            tier_bg = (
                "#d1fae5"
                if recommendation.tier == "Platinum Customer-First"
                else "#fef3c7"
                if recommendation.tier == "Gold Balanced"
                else "#fee2e2"
            )
            st.markdown(
                f"<span class='tier-badge' style='background:{tier_bg}; color:#0f172a;'>"
                f"Tier: {recommendation.tier} | Cross-Sell Priority: {recommendation.cross_sell_priority} | "
                f"Suggested NCB: {recommendation.suggested_ncb_discount_pct}%</span>",
                unsafe_allow_html=True,
            )
            st.info(f"**Recommended Bundle:** {recommendation.recommended_bundle}")

            b1, b2, b3 = st.columns(3)
            b1.metric("Behavioral (Max 53)", f"{recommendation.behavioral_score:.1f}")
            b2.metric("Lifecycle (Max 37)", f"{recommendation.lifecycle_score:.1f}")
            b3.metric("Asset Signal (Max 10)", f"{recommendation.asset_signal_score:.1f}")

            if recommendation.rationale:
                st.markdown(
                    "**Underwriting Signals:** "
                    + " • ".join(recommendation.rationale)
                )

        st.divider()
        st.subheader("Customer-First vs. Asset-Based Mix Across 10,000 Policy Records")
        if not uw_breakdown_df.empty:
            fig_uw = px.bar(
                uw_breakdown_df,
                x="vehicle_segment",
                y="policy_records",
                color="underwriting_tier",
                barmode="group",
                text_auto=True,
                color_discrete_map={
                    "Platinum Customer-First": "#0f766e",
                    "Gold Balanced": "#f59e0b",
                    "Standard Asset-Based": "#64748b",
                },
                labels={
                    "vehicle_segment": "Vehicle Segment",
                    "policy_records": "Policy Opportunity Records",
                    "underwriting_tier": "Underwriting Tier",
                },
                title="Customer-First Tier Distribution by Vehicle Segment",
                height=380,
            )
            st.plotly_chart(fig_uw, width="stretch")

    # ---------- TAB 4: AI ACTIVATION CO-PILOT & WEEKLY MIS EXPORT ----------
    with tab4:
        st.subheader("Localized Partner Activation Co-Pilot & Executive MIS")
        ai_left, ai_right = st.columns([1.15, 1.0], gap="large")

        with ai_left:
            if partners_df.empty:
                st.warning("No partners available under current sidebar filters.")
            else:
                partner_options = partners_df.apply(
                    lambda r: f"{r['partner_id']} | {r['partner_name']} ({r['sla_status']})",
                    axis=1,
                ).tolist()
                selected_label = st.selectbox(
                    "Select Partner from SQLite Database",
                    options=partner_options,
                )
                selected_idx = partner_options.index(selected_label)
                selected_partner = partners_df.iloc[selected_idx]

                target_language = st.selectbox(
                    "Localized WhatsApp Pitch Language",
                    options=SUPPORTED_LANGUAGES,
                    index=0,
                )

                if st.button(
                    "🚀 Generate Partner Activation Kit",
                    type="primary",
                    width="stretch",
                ):
                    kit = generate_partner_activation_kit(
                        partner_name=str(selected_partner["partner_name"]),
                        channel_type=str(selected_partner["channel_type"]),
                        city=str(selected_partner["city"]),
                        city_tier=str(selected_partner["city_tier"]),
                        sla_status=str(selected_partner["sla_status"]),
                        language=target_language,
                        api_key=gemini_api_key,
                    )
                    st.session_state["activation_kit"] = kit

                kit = st.session_state.get("activation_kit")
                if kit:
                    st.caption(
                        f"Generated via **{kit['model_used']}** (`{kit['mode']}`) • "
                        f"Language: **{kit['language']}**"
                    )
                    st.markdown("##### 1. Localized WhatsApp Sales Pitch")
                    st.success(kit["whatsapp_pitch"])

                    st.markdown("##### 2. 7-Day Micro-Activation Plan")
                    for step in kit["seven_day_plan"]:
                        st.markdown(f"- {step}")

                    st.markdown("##### 3. Top 3 Counter Objection Handlers")
                    for idx_obj, obj in enumerate(kit["objection_handlers"], start=1):
                        with st.expander(
                            f"Objection {idx_obj}: {obj.get('objection', '')}",
                            expanded=(idx_obj == 1),
                        ):
                            st.write(obj.get("response", ""))

        with ai_right:
            st.markdown("#### Weekly Leadership MIS Brief")
            st.caption(
                "Synthesizes live SQLite dormancy counts, 30-day GWP, and DuckDB "
                "white-space PIN targets into an executive Markdown briefing."
            )
            if st.button(
                "📝 Generate Weekly Leadership MIS Brief",
                type="secondary",
                width="stretch",
            ):
                mis_result = generate_weekly_mis_brief_markdown(
                    sqlite_path=DEFAULT_SQLITE_PATH,
                    duckdb_path=DEFAULT_DUCKDB_PATH,
                    api_key=gemini_api_key,
                )
                st.session_state["weekly_mis"] = mis_result

            mis_result = st.session_state.get("weekly_mis")
            if mis_result is None:
                # Pre-populate cleanly so one-click download is immediately ready
                mis_result = generate_weekly_mis_brief_markdown(
                    sqlite_path=DEFAULT_SQLITE_PATH,
                    duckdb_path=DEFAULT_DUCKDB_PATH,
                    api_key=gemini_api_key,
                )
                st.session_state["weekly_mis"] = mis_result

            st.download_button(
                label="⬇️ Download Weekly Leadership MIS Brief (Markdown)",
                data=mis_result["markdown_brief"],
                file_name="KiwiPulse_Weekly_Leadership_MIS.md",
                mime="text/markdown",
                type="primary",
                width="stretch",
            )
            with st.expander("Preview Weekly Leadership MIS Brief", expanded=True):
                st.markdown(mis_result["markdown_brief"])


if __name__ == "__main__":
    main()
