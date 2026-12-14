"""2-page A4 Interview Brief PDF generator (with QR codes) and Weekly MIS exporter."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Any

import qrcode
from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from src.ai_copilot import (
    generate_partner_activation_kit,
    generate_weekly_executive_brief,
)
from src.database import (
    DEFAULT_DUCKDB_PATH,
    DEFAULT_SQLITE_PATH,
    AnalyticsDB,
    OperationalDB,
)

GITHUB_REPO_URL = (
    "https://github.com/shidullalaskar93-coder/kiwi-partner-activation-engine"
)
DEFAULT_STREAMLIT_URL = "https://kiwipulse-partner-engine.streamlit.app"
DEFAULT_PDF_FILENAME = "KiwiPulse_Interview_Brief.pdf"

BRAND_PRIMARY = colors.HexColor("#0F766E")  # Deep Kiwi Teal
BRAND_DARK = colors.HexColor("#0F172A")     # Executive Slate
BRAND_ACCENT = colors.HexColor("#10B981")   # Kiwi Emerald
BRAND_LIGHT = colors.HexColor("#F0FDFA")    # Soft Mint Tint
BRAND_BORDER = colors.HexColor("#CBD5E1")
RISK_RED = colors.HexColor("#B91C1C")


def _format_inr_ascii(amount_inr: float) -> str:
    """Format INR values cleanly for ReportLab standard Helvetica fonts."""
    if amount_inr >= 10_000_000:
        return f"INR {amount_inr / 10_000_000:.2f} Cr"
    if amount_inr >= 100_000:
        return f"INR {amount_inr / 100_000:.2f} Lakhs"
    return f"INR {amount_inr:,.0f}"


def _make_qr_flowable(url: str, size_mm: float = 24.0) -> Image:
    """Generate a crisp scannable QR code image flowable in memory."""
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(url)
    qr.make(fit=True)
    pil_img = qr.make_image(fill_color="#0F172A", back_color="white").convert("RGB")
    buf = BytesIO()
    pil_img.save(buf, format="PNG")
    buf.seek(0)
    return Image(buf, width=size_mm * mm, height=size_mm * mm)


def _build_data_flow_diagram() -> Drawing:
    """Draw a vector system architecture & data-flow diagram for Page 1."""
    width = 176 * mm
    height = 38 * mm
    d = Drawing(width, height)

    boxes = [
        ("1. Ingestion & Rules", "Pydantic v2 Validation\nPAN / PIN / SLA Engine"),
        ("2. Dual Storage", "SQLite (150 Partners)\nDuckDB (10K Policies)"),
        ("3. Scoring & OLAP", "Customer-First Scorer\nWhite-Space Gap Index"),
        ("4. Activation Output", "4-Tab Streamlit Cockpit\nGemini Co-Pilot & PDF"),
    ]

    box_w = 38 * mm
    box_h = 26 * mm
    gap = 7 * mm
    y_pos = 6 * mm

    for idx, (title, subtitle) in enumerate(boxes):
        x = idx * (box_w + gap) + 1 * mm
        d.add(
            Rect(
                x,
                y_pos,
                box_w,
                box_h,
                rx=3,
                ry=3,
                fillColor=BRAND_LIGHT,
                strokeColor=BRAND_PRIMARY,
                strokeWidth=1.1,
            )
        )
        d.add(
            Rect(
                x,
                y_pos + box_h - 7.5 * mm,
                box_w,
                7.5 * mm,
                rx=2,
                ry=2,
                fillColor=BRAND_PRIMARY,
                strokeColor=BRAND_PRIMARY,
                strokeWidth=0,
            )
        )
        d.add(
            String(
                x + box_w / 2,
                y_pos + box_h - 5.2 * mm,
                title,
                textAnchor="middle",
                fontName="Helvetica-Bold",
                fontSize=7.5,
                fillColor=colors.white,
            )
        )
        lines = subtitle.split("\n")
        for line_idx, line in enumerate(lines):
            d.add(
                String(
                    x + box_w / 2,
                    y_pos + 11.5 * mm - (line_idx * 4.8 * mm),
                    line,
                    textAnchor="middle",
                    fontName="Helvetica",
                    fontSize=7.0,
                    fillColor=BRAND_DARK,
                )
            )

        if idx < len(boxes) - 1:
            ax1 = x + box_w + 1.2 * mm
            ax2 = x + box_w + gap - 1.5 * mm
            ay = y_pos + box_h / 2
            d.add(Line(ax1, ay, ax2, ay, strokeColor=BRAND_DARK, strokeWidth=1.2))
            d.add(
                Polygon(
                    [ax2 - 2.0 * mm, ay + 1.4 * mm, ax2, ay, ax2 - 2.0 * mm, ay - 1.4 * mm],
                    fillColor=BRAND_DARK,
                    strokeColor=BRAND_DARK,
                )
            )

    return d


def collect_live_kpi_summary(
    sqlite_path: Path | str = DEFAULT_SQLITE_PATH,
    duckdb_path: Path | str = DEFAULT_DUCKDB_PATH,
) -> dict[str, Any]:
    """Query live operational SQLite and analytical DuckDB metrics."""
    op_db = OperationalDB(sqlite_path)
    analytics_db = AnalyticsDB(duckdb_path)

    partners = op_db.list_partners()
    sla_summary = op_db.get_sla_summary()
    total_partners = len(partners)
    partner_gwp_30d = sum(p.gwp_inr for p in partners)

    whitespace_df = analytics_db.get_whitespace_opportunities(limit=5)
    zone_channel_df = analytics_db.get_zone_channel_performance()
    uw_mix_df = analytics_db.get_underwriting_mix()

    total_gwp_olap = (
        float(zone_channel_df["total_gwp_inr"].sum())
        if not zone_channel_df.empty
        else 0.0
    )
    total_policies_olap = (
        int(zone_channel_df["total_policies"].sum())
        if not zone_channel_df.empty
        else 0
    )

    if not uw_mix_df.empty and uw_mix_df["record_count"].sum() > 0:
        total_records = float(uw_mix_df["record_count"].sum())
        avg_cf_score = float(
            (
                uw_mix_df["avg_customer_quality_score"] * uw_mix_df["record_count"]
            ).sum()
            / total_records
        )
        platinum_row = uw_mix_df[
            uw_mix_df["underwriting_tier"] == "Platinum Customer-First"
        ]
        platinum_share = (
            float(platinum_row["record_count"].iloc[0]) / total_records * 100.0
            if not platinum_row.empty
            else 0.0
        )
    else:
        avg_cf_score = 0.0
        platinum_share = 0.0

    top_channel = (
        str(zone_channel_df.iloc[0]["channel_type"])
        if not zone_channel_df.empty
        else "Auto Dealership"
    )
    top_zone = (
        str(zone_channel_df.iloc[0]["zone"])
        if not zone_channel_df.empty
        else "West"
    )

    top_whitespace_targets = (
        whitespace_df[
            [
                "pincode",
                "city",
                "zone",
                "monthly_vehicle_registrations",
                "active_kiwi_partners",
                "opportunity_gap_score",
            ]
        ].to_dict(orient="records")
        if not whitespace_df.empty
        else []
    )

    # Pick a representative partner needing activation for sample AI script
    dormancy_alerts = op_db.get_dormancy_alerts()
    sample_partner = (
        dormancy_alerts[0]
        if dormancy_alerts
        else (partners[0] if partners else None)
    )

    return {
        "total_partners": total_partners,
        "healthy_partners": sla_summary.get("Healthy / Active", 0),
        "critical_dormancy_count": sla_summary.get("Critical Dormancy Risk", 0),
        "at_risk_count": sla_summary.get("At Risk", 0),
        "partner_gwp_30d_inr": round(partner_gwp_30d, 2),
        "total_gwp_inr": round(total_gwp_olap, 2),
        "total_policies_olap": total_policies_olap,
        "avg_customer_quality_score": round(avg_cf_score, 2),
        "platinum_share_pct": round(platinum_share, 2),
        "top_channel": top_channel,
        "top_zone": top_zone,
        "top_whitespace_targets": top_whitespace_targets,
        "uw_mix": uw_mix_df.to_dict(orient="records") if not uw_mix_df.empty else [],
        "sample_partner": sample_partner.model_dump() if sample_partner else None,
    }


def generate_weekly_mis_brief_markdown(
    sqlite_path: Path | str = DEFAULT_SQLITE_PATH,
    duckdb_path: Path | str = DEFAULT_DUCKDB_PATH,
    api_key: str | None = None,
) -> dict[str, Any]:
    """Collect live database KPIs and generate the Weekly Leadership MIS Brief."""
    kpis = collect_live_kpi_summary(sqlite_path=sqlite_path, duckdb_path=duckdb_path)
    return generate_weekly_executive_brief(kpis, api_key=api_key)


def build_interview_handout_pdf(
    output_path: Path | str | None = None,
    sqlite_path: Path | str = DEFAULT_SQLITE_PATH,
    duckdb_path: Path | str = DEFAULT_DUCKDB_PATH,
    github_url: str = GITHUB_REPO_URL,
    streamlit_url: str = DEFAULT_STREAMLIT_URL,
) -> bytes:
    """Build the 2-page A4 print-ready Interview Leave-Behind PDF and return bytes."""
    kpis = collect_live_kpi_summary(sqlite_path=sqlite_path, duckdb_path=duckdb_path)
    sample_partner = kpis.get("sample_partner") or {
        "partner_name": "Apex Maruti Suzuki Arena - Mumbai",
        "channel_type": "Auto Dealership",
        "city": "Mumbai",
        "city_tier": "Metro",
        "sla_status": "Critical Dormancy Risk",
    }

    activation_kit = generate_partner_activation_kit(
        partner_name=str(sample_partner["partner_name"]),
        channel_type=str(sample_partner["channel_type"]),
        city=str(sample_partner["city"]),
        city_tier=str(sample_partner["city_tier"]),
        sla_status=str(sample_partner["sla_status"]),
        language="English",
        api_key=None,  # Always deterministic, clean ASCII script for PDF print reliability
    )

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
        title="KiwiPulse Interview Brief",
        author="Shidulla Laskar",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "KiwiTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=15.5,
        leading=19,
        textColor=colors.white,
        spaceAfter=2,
    )
    subtitle_style = ParagraphStyle(
        "KiwiSubtitle",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#CCFBF1"),
    )
    candidate_style = ParagraphStyle(
        "CandidateHeader",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9.2,
        leading=12,
        textColor=BRAND_DARK,
    )
    section_hdr = ParagraphStyle(
        "SectionHeader",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=10.5,
        leading=13,
        textColor=BRAND_PRIMARY,
        spaceBefore=6,
        spaceAfter=4,
    )
    body_small = ParagraphStyle(
        "BodySmall",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.3,
        leading=11.2,
        textColor=BRAND_DARK,
    )
    cell_style = ParagraphStyle(
        "CellStyle",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.8,
        leading=10.2,
        textColor=BRAND_DARK,
    )
    cell_bold = ParagraphStyle(
        "CellBold",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7.8,
        leading=10.2,
        textColor=BRAND_DARK,
    )
    script_box_style = ParagraphStyle(
        "ScriptBox",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.2,
        leading=11.5,
        textColor=BRAND_DARK,
    )
    footer_style = ParagraphStyle(
        "FooterNote",
        parent=styles["Normal"],
        fontName="Helvetica-Oblique",
        fontSize=7.5,
        leading=9.5,
        textColor=colors.HexColor("#475569"),
    )

    story: list[Any] = []

    # ==================== PAGE 1: BUSINESS CASE & ARCHITECTURE ====================
    banner = Table(
        [
            [
                Paragraph(
                    "KiwiPulse: Retail Distribution & Partner Activation Engine",
                    title_style,
                )
            ],
            [
                Paragraph(
                    "Automated White-Space Territory Intelligence, SLA Activation & Customer-First Underwriting Co-Pilot",
                    subtitle_style,
                )
            ],
        ],
        colWidths=[178 * mm],
    )
    banner.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), BRAND_PRIMARY),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (0, 0), 8),
                ("BOTTOMPADDING", (0, 1), (0, 1), 8),
            ]
        )
    )
    story.append(banner)
    story.append(Spacer(1, 3.5 * mm))

    # Candidate Header + Two QR Codes
    qr_repo = _make_qr_flowable(github_url, size_mm=22.0)
    qr_app = _make_qr_flowable(streamlit_url or DEFAULT_STREAMLIT_URL, size_mm=22.0)

    header_info = [
        Paragraph(
            "Shidulla Laskar | MBA Marketing & IB<br/>"
            "Candidate for Business Development Trainee - Partnerships, Kiwi General Insurance",
            candidate_style,
        ),
        Spacer(1, 2 * mm),
        Paragraph(
            "<b>Problem Solved:</b> Converts reactive dealership & POSP onboarding into a proactive, "
            "data-backed activation engine—eliminating Day-7 dormancy, prioritizing high-demand "
            "white-space PIN codes, and operationalizing Kiwi's shift from asset-based to "
            "customer-first underwriting.",
            body_small,
        ),
    ]

    qr_panel = Table(
        [
            [qr_repo, qr_app],
            [
                Paragraph("<b>GitHub Repository</b><br/>Source & Tests", ParagraphStyle("QR1", fontName="Helvetica", fontSize=6.8, leading=8.5, alignment=1)),
                Paragraph("<b>Live Dashboard</b><br/>Streamlit App", ParagraphStyle("QR2", fontName="Helvetica", fontSize=6.8, leading=8.5, alignment=1)),
            ],
        ],
        colWidths=[26 * mm, 26 * mm],
    )
    qr_panel.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )

    top_grid = Table([[header_info, qr_panel]], colWidths=[124 * mm, 54 * mm])
    top_grid.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.75, BRAND_BORDER),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(top_grid)
    story.append(Spacer(1, 3 * mm))

    # 4-Row Strategic Alignment Table
    story.append(
        Paragraph("Strategic Alignment: Kiwi General Insurance Priorities", section_hdr)
    )
    alignment_rows = [
        [
            Paragraph("<b>Kiwi Strategic Pillar</b>", ParagraphStyle("TH", fontName="Helvetica-Bold", fontSize=8, textColor=colors.white)),
            Paragraph("<b>Operational Bottleneck</b>", ParagraphStyle("TH", fontName="Helvetica-Bold", fontSize=8, textColor=colors.white)),
            Paragraph("<b>KiwiPulse Automated Workflow</b>", ParagraphStyle("TH", fontName="Helvetica-Bold", fontSize=8, textColor=colors.white)),
        ],
        [
            Paragraph("1. Market Expansion", cell_bold),
            Paragraph("Blind dealership/POSP prospecting without PIN-level vehicle demand signals.", cell_style),
            Paragraph("DuckDB OLAP ranks 10,000 territory records by <b>Opportunity Gap Score (0-100)</b> comparing monthly registrations vs. active Kiwi partners.", cell_style),
        ],
        [
            Paragraph("2. Partner SLA Onboarding", cell_bold),
            Paragraph("Newly signed dealers stall after KYC/IRDAI verification without issuing Policy #1.", cell_style),
            Paragraph("Pydantic v2 + SQLite engine flags <b>Critical Dormancy Risk</b> (&gt;7 days pre-first policy) and <b>At Risk</b> (&lt;3 policies in 30d) automatically.", cell_style),
        ],
        [
            Paragraph("3. Customer-Based Underwriting", cell_bold),
            Paragraph("Legacy asset-value quoting misses high-retention, low-claim retail families.", cell_style),
            Paragraph("Behavioral scorer (90% behavioral/lifecycle weight) assigns <b>Platinum Customer-First</b> tiers &amp; Family Health + Zero-Dep bundles.", cell_style),
        ],
        [
            Paragraph("4. Channel Activations", cell_bold),
            Paragraph("Generic English pitch decks underperform at regional Tier-1/2/3 counters.", cell_style),
            Paragraph("Gemini Co-Pilot generates localized WhatsApp scripts (5 Indian languages), 7-day micro-activation plans &amp; counter objection handlers.", cell_style),
        ],
    ]
    alignment_table = Table(alignment_rows, colWidths=[38 * mm, 62 * mm, 78 * mm])
    alignment_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), BRAND_PRIMARY),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, BRAND_LIGHT]),
                ("GRID", (0, 0), (-1, -1), 0.5, BRAND_BORDER),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
            ]
        )
    )
    story.append(alignment_table)
    story.append(Spacer(1, 3 * mm))

    # System Data-Flow Diagram
    story.append(Paragraph("System Architecture & End-to-End Data Flow", section_hdr))
    story.append(_build_data_flow_diagram())
    story.append(Spacer(1, 2 * mm))
    story.append(
        Paragraph(
            f"Repo: {github_url}  |  Live App: {streamlit_url or DEFAULT_STREAMLIT_URL}  |  Page 1 of 2",
            footer_style,
        )
    )

    story.append(PageBreak())

    # ==================== PAGE 2: LIVE SYSTEM METRICS & SAMPLE AI OUTPUT ====================
    page2_banner = Table(
        [
            [
                Paragraph(
                    "KiwiPulse Live Telemetry & AI Partner Activation Sample",
                    ParagraphStyle(
                        "P2Title",
                        fontName="Helvetica-Bold",
                        fontSize=13,
                        leading=16,
                        textColor=colors.white,
                    ),
                )
            ]
        ],
        colWidths=[178 * mm],
    )
    page2_banner.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), BRAND_DARK),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(page2_banner)
    story.append(Spacer(1, 3 * mm))

    # Live KPI Scorecard from SQLite & DuckDB
    story.append(
        Paragraph(
            "Live KPI Scorecard (Queried from kiwipulse.db & analytics.duckdb)",
            section_hdr,
        )
    )

    kpi_cards = [
        [
            Paragraph("<b>Portfolio GWP (OLAP)</b>", cell_bold),
            Paragraph("<b>30-Day Partner GWP</b>", cell_bold),
            Paragraph("<b>Active vs. Dormancy Risk</b>", cell_bold),
            Paragraph("<b>Avg Customer-First Score</b>", cell_bold),
        ],
        [
            Paragraph(
                f"<font size=11><b>{_format_inr_ascii(kpis['total_gwp_inr'])}</b></font><br/>"
                f"{kpis['total_policies_olap']:,} issued policies",
                cell_style,
            ),
            Paragraph(
                f"<font size=11><b>{_format_inr_ascii(kpis['partner_gwp_30d_inr'])}</b></font><br/>"
                f"Across {kpis['total_partners']} partners",
                cell_style,
            ),
            Paragraph(
                f"<font size=11><b>{kpis['healthy_partners']} Healthy</b></font><br/>"
                f"<font color='#B91C1C'><b>{kpis['critical_dormancy_count']} Critical</b></font> | {kpis['at_risk_count']} At Risk",
                cell_style,
            ),
            Paragraph(
                f"<font size=11><b>{kpis['avg_customer_quality_score']:.1f} / 100</b></font><br/>"
                f"{kpis['platinum_share_pct']:.1f}% Platinum tier",
                cell_style,
            ),
        ],
    ]
    kpi_table = Table(kpi_cards, colWidths=[44.5 * mm] * 4)
    kpi_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), BRAND_LIGHT),
                ("BACKGROUND", (0, 1), (-1, 1), colors.white),
                ("BOX", (0, 0), (-1, -1), 0.75, BRAND_PRIMARY),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, BRAND_BORDER),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(kpi_table)
    story.append(Spacer(1, 3 * mm))

    # Top White-Space Cities & Cross-Sell Mix side-by-side tables
    ws_rows = [
        [
            Paragraph("<b>Top White-Space PIN Targets</b>", cell_bold),
            Paragraph("<b>City (Zone)</b>", cell_bold),
            Paragraph("<b>Demand / Mo</b>", cell_bold),
            Paragraph("<b>Gap</b>", cell_bold),
        ]
    ]
    for target in kpis.get("top_whitespace_targets", [])[:5]:
        ws_rows.append(
            [
                Paragraph(str(target["pincode"]), cell_style),
                Paragraph(f"{target['city']} ({target['zone']})", cell_style),
                Paragraph(
                    f"{int(target['monthly_vehicle_registrations']):,} ({int(target['active_kiwi_partners'])} ptr)",
                    cell_style,
                ),
                Paragraph(f"<b>{target['opportunity_gap_score']:.1f}</b>", cell_style),
            ]
        )

    ws_table = Table(ws_rows, colWidths=[24 * mm, 33 * mm, 24 * mm, 13 * mm])
    ws_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), BRAND_LIGHT),
                ("GRID", (0, 0), (-1, -1), 0.5, BRAND_BORDER),
                ("LEFTPADDING", (0, 0), (-1, -1), 3.5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3.5),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
            ]
        )
    )

    uw_rows = [
        [
            Paragraph("<b>Customer-First Tier Mix</b>", cell_bold),
            Paragraph("<b>Records</b>", cell_bold),
            Paragraph("<b>Avg Score</b>", cell_bold),
        ]
    ]
    for tier_row in kpis.get("uw_mix", []):
        uw_rows.append(
            [
                Paragraph(str(tier_row["underwriting_tier"]), cell_style),
                Paragraph(f"{int(tier_row['record_count']):,}", cell_style),
                Paragraph(f"{float(tier_row['avg_customer_quality_score']):.1f}", cell_style),
            ]
        )

    uw_table = Table(uw_rows, colWidths=[42 * mm, 18 * mm, 20 * mm])
    uw_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), BRAND_LIGHT),
                ("GRID", (0, 0), (-1, -1), 0.5, BRAND_BORDER),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )

    dual_tables = Table([[ws_table, uw_table]], colWidths=[96 * mm, 82 * mm])
    dual_tables.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    story.append(dual_tables)
    story.append(Spacer(1, 3 * mm))

    # Sample AI Partner Activation Script & 7-Day Micro-Plan
    story.append(
        Paragraph(
            f"Sample Localized Partner Activation Kit — {sample_partner['partner_name']} "
            f"({sample_partner['sla_status']})",
            section_hdr,
        )
    )

    whatsapp_box = Table(
        [
            [
                Paragraph(
                    f"<b>WhatsApp Outreach Script (English / Pan-India Ready):</b><br/>"
                    f"<i>\"{activation_kit['whatsapp_pitch']}\"</i>",
                    script_box_style,
                )
            ]
        ],
        colWidths=[178 * mm],
    )
    whatsapp_box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), BRAND_LIGHT),
                ("BOX", (0, 0), (-1, -1), 0.75, BRAND_PRIMARY),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(whatsapp_box)
    story.append(Spacer(1, 2.5 * mm))

    plan_items = activation_kit["seven_day_plan"][:4]
    plan_text = "<br/>".join(f"- {step}" for step in plan_items)
    objection_sample = activation_kit["objection_handlers"][0]
    action_box = Table(
        [
            [
                Paragraph(
                    f"<b>7-Day Activation Sprint (Days 1-4 Excerpt):</b><br/>{plan_text}<br/><br/>"
                    f"<b>Top Counter Objection Handler:</b> <i>\"{objection_sample['objection']}\"</i><br/>"
                    f"<b>Response:</b> {objection_sample['response']}",
                    script_box_style,
                )
            ]
        ],
        colWidths=[178 * mm],
    )
    action_box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                ("BOX", (0, 0), (-1, -1), 0.5, BRAND_BORDER),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(action_box)
    story.append(Spacer(1, 2.5 * mm))
    story.append(
        Paragraph(
            "Generated live by KiwiPulse (Python 3.11+ | Pydantic v2 | SQLite | DuckDB | Streamlit | ReportLab)  |  Page 2 of 2",
            footer_style,
        )
    )

    doc.build(story)
    pdf_bytes = buffer.getvalue()
    buffer.close()

    if output_path is not None:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(pdf_bytes)

    return pdf_bytes


if __name__ == "__main__":
    pdf_data = build_interview_handout_pdf(output_path=DEFAULT_PDF_FILENAME)
    print(f"Generated {DEFAULT_PDF_FILENAME} ({len(pdf_data):,} bytes)")
