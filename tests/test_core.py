"""Unit and integration tests for KiwiPulse Phase 1 core modules."""

from __future__ import annotations

from pathlib import Path
import re

import pytest
from pydantic import ValidationError

from src.ai_copilot import (
    SUPPORTED_LANGUAGES,
    generate_partner_activation_kit,
    generate_weekly_executive_brief,
)
from src.database import AnalyticsDB, OperationalDB
from src.export_handout import (
    build_interview_handout_pdf,
    generate_weekly_mis_brief_markdown,
)
from src.models import (
    CustomerUnderwritingInput,
    PartnerCreate,
    PartnerRecord,
)
from src.seed_data import CITY_CATALOG, calculate_opportunity_gap_score, seed_all


def _make_partner(**overrides: object) -> PartnerCreate:
    """Construct a valid baseline PartnerCreate instance with optional overrides."""
    payload: dict[str, object] = {
        "partner_id": "KW-TEST-0001",
        "partner_name": "Apex Maruti Suzuki Arena - Mumbai",
        "channel_type": "Auto Dealership",
        "zone": "West",
        "city": "Mumbai",
        "city_tier": "Metro",
        "pincode": "400053",
        "pan_number": "ABCDE1234F",
        "irdai_posp_code": "IRDAI-POSP-KW-99001",
        "onboarding_stage": "First Policy Issued",
        "days_since_onboarding": 20,
        "policies_issued_30d": 10,
        "gwp_inr": 145000.0,
    }
    payload.update(overrides)
    return PartnerCreate(**payload)


def test_partner_valid_pan_and_pincode_creation() -> None:
    partner = _make_partner()
    record = PartnerRecord(**partner.model_dump())

    assert record.pan_number == "ABCDE1234F"
    assert record.pincode == "400053"
    assert record.sla_status == "Healthy / Active"


@pytest.mark.parametrize(
    "bad_pan",
    [
        "abcde1234f",   # lowercase not allowed
        "ABCD12345F",   # 4 letters + 5 digits invalid
        "12345ABCDE",   # inverted order
        "ABCDE123F",    # too short
        "ABCDE12345F",  # too long
    ],
)
def test_partner_invalid_pan_rejected(bad_pan: str) -> None:
    with pytest.raises(ValidationError):
        _make_partner(pan_number=bad_pan)


@pytest.mark.parametrize(
    "bad_pin",
    [
        "011001",  # leading zero invalid in India
        "40005",   # 5 digits
        "4000501", # 7 digits
        "40A050",  # alphanumeric
    ],
)
def test_partner_invalid_pincode_rejected(bad_pin: str) -> None:
    with pytest.raises(ValidationError):
        _make_partner(pincode=bad_pin)


def test_sla_critical_dormancy_risk_and_day_7_boundary() -> None:
    dormant = _make_partner(
        onboarding_stage="Portal Active",
        days_since_onboarding=8,
        policies_issued_30d=0,
    )
    assert dormant.sla_status == "Critical Dormancy Risk"

    # Exactly 7 days is still within onboarding grace window
    within_grace = _make_partner(
        onboarding_stage="IRDAI Verified",
        days_since_onboarding=7,
        policies_issued_30d=0,
    )
    assert within_grace.sla_status == "Healthy / Active"


def test_sla_at_risk_and_boundaries() -> None:
    at_risk = _make_partner(
        onboarding_stage="First Policy Issued",
        days_since_onboarding=16,
        policies_issued_30d=2,
    )
    assert at_risk.sla_status == "At Risk"

    # Boundary: days_since_onboarding == 15 is not > 15
    day_15 = _make_partner(
        onboarding_stage="First Policy Issued",
        days_since_onboarding=15,
        policies_issued_30d=2,
    )
    assert day_15.sla_status == "Healthy / Active"

    # Boundary: policies_issued_30d == 3 is not < 3
    three_policies = _make_partner(
        onboarding_stage="First Policy Issued",
        days_since_onboarding=30,
        policies_issued_30d=3,
    )
    assert three_policies.sla_status == "Healthy / Active"


def test_underwriting_platinum_customer_first_modest_vehicle() -> None:
    customer = CustomerUnderwritingInput(
        customer_age=36,
        claim_free_years=8,
        family_members=4,
        annual_km_driven=7_500,
        existing_policies_count=2,
        vehicle_segment="Hatchback/Sedan",
        asset_value_inr=650_000.0,
    )
    rec = customer.evaluate_customer()

    assert rec.customer_quality_score >= 75.0
    assert rec.tier == "Platinum Customer-First"
    assert rec.cross_sell_priority == "High"
    assert "Family Health Top-Up" in rec.recommended_bundle
    assert rec.suggested_ncb_discount_pct == 50


def test_underwriting_behavioral_signals_outweigh_raw_asset_value() -> None:
    safe_loyal_hatchback = CustomerUnderwritingInput(
        customer_age=40,
        claim_free_years=9,
        family_members=4,
        annual_km_driven=8_000,
        existing_policies_count=3,
        vehicle_segment="Hatchback/Sedan",
        asset_value_inr=550_000.0,
    ).evaluate_customer()

    high_risk_luxury_suv = CustomerUnderwritingInput(
        customer_age=21,
        claim_free_years=0,
        family_members=1,
        annual_km_driven=32_000,
        existing_policies_count=0,
        vehicle_segment="SUV/EV",
        asset_value_inr=4_500_000.0,
    ).evaluate_customer()

    assert safe_loyal_hatchback.customer_quality_score > high_risk_luxury_suv.customer_quality_score + 40
    assert safe_loyal_hatchback.tier == "Platinum Customer-First"
    assert high_risk_luxury_suv.tier == "Standard Asset-Based"
    assert high_risk_luxury_suv.asset_signal_score <= 10.0


def test_underwriting_gold_and_commercial_bundles() -> None:
    gold_two_wheeler = CustomerUnderwritingInput(
        customer_age=29,
        claim_free_years=3,
        family_members=2,
        annual_km_driven=11_000,
        existing_policies_count=1,
        vehicle_segment="Two-Wheeler",
        asset_value_inr=120_000.0,
    ).evaluate_customer()

    assert 50.0 <= gold_two_wheeler.customer_quality_score < 75.0
    assert gold_two_wheeler.tier == "Gold Balanced"
    assert "Two-Wheeler" in gold_two_wheeler.recommended_bundle

    standard_commercial = CustomerUnderwritingInput(
        customer_age=24,
        claim_free_years=0,
        family_members=1,
        annual_km_driven=45_000,
        existing_policies_count=0,
        vehicle_segment="Commercial",
        asset_value_inr=1_800_000.0,
    ).evaluate_customer()

    assert standard_commercial.tier == "Standard Asset-Based"
    assert "Commercial Liability" in standard_commercial.recommended_bundle


def test_operational_db_upsert_and_sla_queries(tmp_path: Path) -> None:
    db = OperationalDB(tmp_path / "ops.db")

    p1 = _make_partner(
        partner_id="KW-001",
        pan_number="AAAAA1111A",
        irdai_posp_code="IRDAI-001",
        onboarding_stage="KYC Submitted",
        days_since_onboarding=12,
        policies_issued_30d=0,
        gwp_inr=0.0,
    )
    p2 = _make_partner(
        partner_id="KW-002",
        pan_number="BBBBB2222B",
        irdai_posp_code="IRDAI-002",
        onboarding_stage="First Policy Issued",
        days_since_onboarding=22,
        policies_issued_30d=1,
        gwp_inr=9000.0,
    )
    p3 = _make_partner(
        partner_id="KW-003",
        pan_number="CCCCC3333C",
        irdai_posp_code="IRDAI-003",
        onboarding_stage="First Policy Issued",
        days_since_onboarding=40,
        policies_issued_30d=18,
        gwp_inr=240000.0,
    )

    db.bulk_upsert_partners([p1, p2, p3])
    assert db.get_partner_count() == 3

    summary = db.get_sla_summary()
    assert summary["Critical Dormancy Risk"] == 1
    assert summary["At Risk"] == 1
    assert summary["Healthy / Active"] == 1

    alerts = db.get_dormancy_alerts()
    assert [a.partner_id for a in alerts] == ["KW-001", "KW-002"]

    # Upsert update transitions KW-001 to active
    p1_updated = _make_partner(
        partner_id="KW-001",
        pan_number="AAAAA1111A",
        irdai_posp_code="IRDAI-001",
        onboarding_stage="First Policy Issued",
        days_since_onboarding=13,
        policies_issued_30d=5,
        gwp_inr=62000.0,
    )
    rec = db.upsert_partner(p1_updated)
    assert rec.sla_status == "Healthy / Active"
    assert db.get_sla_summary()["Healthy / Active"] == 2


def test_seed_all_idempotency_and_duckdb_whitespace_queries(tmp_path: Path) -> None:
    sqlite_path = tmp_path / "kiwipulse.db"
    duckdb_path = tmp_path / "analytics.duckdb"

    first_run = seed_all(sqlite_path=sqlite_path, duckdb_path=duckdb_path)
    second_run = seed_all(sqlite_path=sqlite_path, duckdb_path=duckdb_path)

    assert first_run["partners_seeded"] == 150
    assert second_run["partners_seeded"] == 150
    assert first_run["analytics_records_seeded"] == 10_000
    assert second_run["analytics_records_seeded"] == 10_000

    op_db = OperationalDB(sqlite_path)
    assert op_db.get_partner_count() == 150

    partners = op_db.list_partners()
    seeded_cities = {p.city for p in partners}
    expected_cities = {c["city"] for c in CITY_CATALOG}
    assert seeded_cities == expected_cities

    sla_summary = op_db.get_sla_summary()
    assert sum(sla_summary.values()) == 150
    assert sla_summary["Critical Dormancy Risk"] > 0
    assert sla_summary["At Risk"] > 0
    assert sla_summary["Healthy / Active"] > 0

    analytics_db = AnalyticsDB(duckdb_path)
    assert analytics_db.get_record_count() == 10_000

    whitespace_df = analytics_db.get_whitespace_opportunities(limit=15)
    assert len(whitespace_df) == 15
    assert whitespace_df["opportunity_gap_score"].between(0.0, 100.0).all()
    assert whitespace_df["opportunity_gap_score"].is_monotonic_decreasing

    west_whitespace = analytics_db.get_whitespace_opportunities(
        limit=10,
        zone="West",
        min_registrations=500,
    )
    assert not west_whitespace.empty
    assert (west_whitespace["zone"] == "West").all()
    assert (west_whitespace["monthly_vehicle_registrations"] >= 500).all()

    zone_channel_df = analytics_db.get_zone_channel_performance()
    assert not zone_channel_df.empty
    assert set(zone_channel_df["zone"]) == {"North", "South", "East", "West"}

    uw_mix_df = analytics_db.get_underwriting_mix()
    assert set(uw_mix_df["underwriting_tier"]) == {
        "Platinum Customer-First",
        "Gold Balanced",
        "Standard Asset-Based",
    }


def test_operational_db_filtering_and_missing_partner(tmp_path: Path) -> None:
    db = OperationalDB(tmp_path / "filter.db")
    p_west = _make_partner(
        partner_id="KW-F-01",
        zone="West",
        city="Pune",
        pincode="411001",
        pan_number="DDDDD4444D",
        irdai_posp_code="IRDAI-F-01",
    )
    p_south = _make_partner(
        partner_id="KW-F-02",
        zone="South",
        city="Kochi",
        city_tier="Tier-1",
        pincode="682001",
        pan_number="EEEEE5555E",
        irdai_posp_code="IRDAI-F-02",
        onboarding_stage="Portal Active",
        days_since_onboarding=10,
        policies_issued_30d=0,
    )
    db.bulk_upsert_partners([p_west, p_south])

    assert len(db.list_partners(zone="West")) == 1
    assert len(db.list_partners(city="Kochi")) == 1
    assert len(db.list_partners(sla_status="Critical Dormancy Risk")) == 1
    assert db.get_partner("NON-EXISTENT") is None


def test_underwriting_validation_bounds_enforced() -> None:
    with pytest.raises(ValidationError):
        CustomerUnderwritingInput(
            customer_age=17,
            claim_free_years=2,
            family_members=2,
            annual_km_driven=10_000,
            existing_policies_count=1,
            vehicle_segment="Two-Wheeler",
            asset_value_inr=90_000.0,
        )

    with pytest.raises(ValidationError):
        CustomerUnderwritingInput(
            customer_age=30,
            claim_free_years=11,
            family_members=2,
            annual_km_driven=10_000,
            existing_policies_count=1,
            vehicle_segment="Hatchback/Sedan",
            asset_value_inr=500_000.0,
        )


def test_opportunity_gap_score_rewards_high_demand_low_coverage() -> None:
    unserved_high_demand = calculate_opportunity_gap_score(
        monthly_vehicle_registrations=1100,
        active_kiwi_partners=0,
    )
    saturated_low_demand = calculate_opportunity_gap_score(
        monthly_vehicle_registrations=220,
        active_kiwi_partners=10,
    )
    assert unserved_high_demand == 100.0
    assert 0.0 <= saturated_low_demand < 25.0
    assert unserved_high_demand > saturated_low_demand


@pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
def test_ai_copilot_activation_kit_fallback_all_languages(language: str) -> None:
    kit = generate_partner_activation_kit(
        partner_name="Apex Maruti Suzuki Arena - Mumbai",
        channel_type="Auto Dealership",
        city="Mumbai",
        city_tier="Metro",
        sla_status="Critical Dormancy Risk",
        language=language,
        api_key=None,
    )

    assert kit["mode"] == "deterministic_fallback"
    assert kit["language"] == language
    assert "Apex Maruti Suzuki Arena - Mumbai" in kit["whatsapp_pitch"]
    assert len(kit["seven_day_plan"]) == 7
    assert len(kit["objection_handlers"]) == 3
    assert "Day 1:" in kit["seven_day_plan"][0]


def test_ai_copilot_weekly_executive_brief_fallback() -> None:
    result = generate_weekly_executive_brief(
        {
            "total_gwp_inr": 25_000_000.0,
            "partner_gwp_30d_inr": 4_500_000.0,
            "total_partners": 150,
            "healthy_partners": 80,
            "critical_dormancy_count": 32,
            "at_risk_count": 38,
            "avg_customer_quality_score": 61.4,
            "platinum_share_pct": 24.5,
            "top_channel": "Auto Dealership",
            "top_zone": "West",
            "top_whitespace_targets": [
                {
                    "pincode": "400601",
                    "city": "Mumbai",
                    "zone": "West",
                    "monthly_vehicle_registrations": 1350,
                    "active_kiwi_partners": 0,
                    "opportunity_gap_score": 100.0,
                }
            ],
        },
        api_key=None,
    )

    assert result["mode"] == "deterministic_fallback"
    md = result["markdown_brief"]
    assert "KiwiPulse Weekly Retail Distribution MIS Brief" in md
    assert "₹2.50 Cr" in md
    assert "**32** Critical Dormancy Risk" in md
    assert "PIN 400601 (Mumbai, West)" in md


def test_export_handout_generates_exact_2_page_pdf_and_mis(tmp_path: Path) -> None:
    sqlite_path = tmp_path / "kiwipulse.db"
    duckdb_path = tmp_path / "analytics.duckdb"
    seed_all(sqlite_path=sqlite_path, duckdb_path=duckdb_path)

    pdf_file = tmp_path / "KiwiPulse_Interview_Brief.pdf"
    pdf_bytes = build_interview_handout_pdf(
        output_path=pdf_file,
        sqlite_path=sqlite_path,
        duckdb_path=duckdb_path,
        streamlit_url="https://kiwipulse-test.streamlit.app",
    )

    assert pdf_file.exists()
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 5_000
    page_count = len(re.findall(rb"/Type\s*/Page\b", pdf_bytes))
    assert page_count == 2

    mis = generate_weekly_mis_brief_markdown(
        sqlite_path=sqlite_path,
        duckdb_path=duckdb_path,
        api_key=None,
    )
    assert "150" in mis["markdown_brief"]
    assert "Critical Dormancy Risk" in mis["markdown_brief"]


