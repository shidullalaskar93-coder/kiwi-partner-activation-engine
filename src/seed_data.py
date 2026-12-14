"""Idempotent synthetic dataset generator for KiwiPulse (SQLite + DuckDB)."""

from __future__ import annotations

import argparse
import random
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src.database import (
    DEFAULT_DUCKDB_PATH,
    DEFAULT_SQLITE_PATH,
    AnalyticsDB,
    OperationalDB,
)
from src.models import (
    ChannelType,
    CityTierType,
    CustomerUnderwritingInput,
    OnboardingStage,
    PartnerCreate,
    VehicleSegment,
    ZoneType,
)

CITY_CATALOG: list[dict[str, Any]] = [
    {
        "city": "Mumbai",
        "zone": "West",
        "city_tier": "Metro",
        "pincodes": ["400001", "400050", "400053", "400069", "400076", "400080", "400101", "400601"],
        "base_registrations": 1150,
    },
    {
        "city": "Delhi NCR",
        "zone": "North",
        "city_tier": "Metro",
        "pincodes": ["110001", "110017", "110025", "110058", "122001", "122002", "201301", "201309"],
        "base_registrations": 1200,
    },
    {
        "city": "Bengaluru",
        "zone": "South",
        "city_tier": "Metro",
        "pincodes": ["560001", "560034", "560038", "560048", "560066", "560078", "560100", "560103"],
        "base_registrations": 1050,
    },
    {
        "city": "Kolkata",
        "zone": "East",
        "city_tier": "Metro",
        "pincodes": ["700001", "700019", "700029", "700054", "700064", "700091", "700107", "700156"],
        "base_registrations": 820,
    },
    {
        "city": "Chennai",
        "zone": "South",
        "city_tier": "Metro",
        "pincodes": ["600001", "600017", "600020", "600040", "600042", "600083", "600097", "600119"],
        "base_registrations": 880,
    },
    {
        "city": "Pune",
        "zone": "West",
        "city_tier": "Tier-1",
        "pincodes": ["411001", "411004", "411014", "411028", "411038", "411045", "411057"],
        "base_registrations": 790,
    },
    {
        "city": "Ahmedabad",
        "zone": "West",
        "city_tier": "Tier-1",
        "pincodes": ["380001", "380009", "380015", "380054", "380058", "380061", "382421"],
        "base_registrations": 740,
    },
    {
        "city": "Jaipur",
        "zone": "North",
        "city_tier": "Tier-1",
        "pincodes": ["302001", "302004", "302015", "302018", "302020", "302021", "302033"],
        "base_registrations": 640,
    },
    {
        "city": "Lucknow",
        "zone": "North",
        "city_tier": "Tier-1",
        "pincodes": ["226001", "226010", "226012", "226016", "226020", "226024"],
        "base_registrations": 580,
    },
    {
        "city": "Guwahati",
        "zone": "East",
        "city_tier": "Tier-2/3",
        "pincodes": ["781001", "781005", "781007", "781014", "781022", "781028"],
        "base_registrations": 460,
    },
    {
        "city": "Indore",
        "zone": "West",
        "city_tier": "Tier-1",
        "pincodes": ["452001", "452007", "452010", "452012", "452016", "452020"],
        "base_registrations": 610,
    },
    {
        "city": "Kochi",
        "zone": "South",
        "city_tier": "Tier-1",
        "pincodes": ["682001", "682011", "682018", "682020", "682024", "682030"],
        "base_registrations": 540,
    },
]

DEALERSHIP_BRANDS = [
    "Maruti Suzuki Arena",
    "Hyundai Motor Plaza",
    "Tata Motors Hub",
    "Mahindra Auto World",
    "Kia Mobility",
    "Honda Two-Wheelers",
    "Hero MotoCorp Hub",
    "TVS Motors Point",
    "Bajaj Auto Junction",
    "Toyota Drive Center",
]

DEALERSHIP_PREFIXES = [
    "Apex",
    "Crest",
    "Vanguard",
    "Nandi",
    "Surya",
    "Horizon",
    "Deccan",
    "Bharat",
    "Zenith",
    "Kaveri",
    "Sagar",
    "Aarav",
]

POSP_FIRST_NAMES = [
    "Rajesh",
    "Priya",
    "Ananya",
    "Vikram",
    "Meera",
    "Arjun",
    "Sneha",
    "Karthik",
    "Rohan",
    "Divya",
    "Siddharth",
    "Neha",
    "Amit",
    "Pooja",
    "Nikhil",
    "Kavita",
]

POSP_LAST_NAMES = [
    "Sharma",
    "Nair",
    "Chatterjee",
    "Kulkarni",
    "Deshmukh",
    "Iyer",
    "Patel",
    "Verma",
    "Gupta",
    "Reddy",
    "Joshi",
    "Bhattacharya",
    "Menon",
    "Mehta",
    "Malhotra",
    "Rao",
]

NBFC_NAMES = [
    "Indus FinServe Distribution",
    "Sahyadri Auto Credit",
    "Pragati Retail Finance",
    "Navaratna NBFC Partners",
    "Dakshin Bancassurance Desk",
]


def _generate_pan(index: int, entity_letter: str, rng: random.Random) -> str:
    """Generate a deterministic valid Indian PAN matching ^[A-Z]{5}[0-9]{4}[A-Z]{1}$."""
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    first_three = "".join(rng.choice(letters) for _ in range(3))
    fifth = letters[index % 26]
    digits = f"{1000 + ((index * 73) % 9000):04d}"
    last = letters[(index * 7 + 3) % 26]
    return f"{first_three}{entity_letter}{fifth}{digits}{last}"


def calculate_opportunity_gap_score(
    monthly_vehicle_registrations: int,
    active_kiwi_partners: int,
) -> float:
    """Compute a 0-100 white-space opportunity score from demand vs. partner coverage."""
    expected_partner_capacity = max(1.0, monthly_vehicle_registrations / 110.0)
    unmet_demand_ratio = max(
        0.0, 1.0 - (active_kiwi_partners / expected_partner_capacity)
    )
    demand_weight = min(1.0, monthly_vehicle_registrations / 950.0)
    score = (0.68 * unmet_demand_ratio + 0.32 * demand_weight) * 100.0
    return round(min(100.0, max(0.0, score)), 2)


def generate_partners(count: int = 150, seed: int = 42) -> list[PartnerCreate]:
    """Generate synthetic Pan-India retail partners across 12 cities."""
    rng = random.Random(seed)
    partners: list[PartnerCreate] = []

    # Distribute partners across all 12 cities, keeping ~25% of PINs deliberately
    # partner-free or under-served so DuckDB white-space queries reveal real gaps.
    city_pincodes_active: dict[str, list[str]] = {}
    for entry in CITY_CATALOG:
        pins = list(entry["pincodes"])
        # Reserve the last 2 PIN codes per city as white-space / low-coverage zones
        city_pincodes_active[entry["city"]] = pins[:-2]

    channel_choices: list[ChannelType] = [
        "Auto Dealership",
        "Independent POSP Agent",
        "Bancassurance / NBFC",
    ]
    channel_weights = [0.46, 0.44, 0.10]

    for idx in range(1, count + 1):
        city_info = CITY_CATALOG[(idx - 1) % len(CITY_CATALOG)]
        city_name: str = city_info["city"]
        zone: ZoneType = city_info["zone"]
        city_tier: CityTierType = city_info["city_tier"]

        # 90% in core active PINs, 10% in peripheral PINs (still leaving true zero-partner PINs)
        if rng.random() < 0.90:
            pincode = rng.choice(city_pincodes_active[city_name])
        else:
            pincode = city_info["pincodes"][-2]

        channel_type = rng.choices(channel_choices, weights=channel_weights, k=1)[0]

        if channel_type == "Auto Dealership":
            prefix = DEALERSHIP_PREFIXES[(idx + rng.randint(0, 5)) % len(DEALERSHIP_PREFIXES)]
            brand = DEALERSHIP_BRANDS[idx % len(DEALERSHIP_BRANDS)]
            partner_name = f"{prefix} {brand} - {city_name}"
            entity_letter = "C"
        elif channel_type == "Independent POSP Agent":
            first = POSP_FIRST_NAMES[(idx * 3) % len(POSP_FIRST_NAMES)]
            last = POSP_LAST_NAMES[(idx * 5) % len(POSP_LAST_NAMES)]
            partner_name = f"{first} {last} Insurance Advisory"
            entity_letter = "P"
        else:
            base = NBFC_NAMES[idx % len(NBFC_NAMES)]
            partner_name = f"{base} ({city_name})"
            entity_letter = "C"

        # Construct realistic activation cohort mix covering all SLA statuses
        bucket = rng.random()
        if bucket < 0.22:
            # Critical Dormancy Risk: stuck before First Policy Issued for > 7 days
            stage: OnboardingStage = rng.choice(
                ["KYC Submitted", "IRDAI Verified", "Portal Active"]
            )
            days_since_onboarding = rng.randint(8, 35)
            policies_issued_30d = 0
            gwp_inr = 0.0
        elif bucket < 0.42:
            # At Risk: First Policy Issued, > 15 days, but < 3 policies in 30 days
            stage = "First Policy Issued"
            days_since_onboarding = rng.randint(16, 90)
            policies_issued_30d = rng.randint(1, 2)
            gwp_inr = round(policies_issued_30d * rng.uniform(6500.0, 14500.0), 2)
        elif bucket < 0.55:
            # Freshly onboarded within 7 days (still Healthy / Active)
            stage = rng.choice(["KYC Submitted", "IRDAI Verified", "Portal Active"])
            days_since_onboarding = rng.randint(1, 7)
            policies_issued_30d = 0
            gwp_inr = 0.0
        else:
            # Healthy / Active producer
            stage = "First Policy Issued"
            days_since_onboarding = rng.randint(10, 180)
            if channel_type == "Auto Dealership":
                policies_issued_30d = rng.randint(12, 65)
            elif channel_type == "Bancassurance / NBFC":
                policies_issued_30d = rng.randint(10, 45)
            else:
                policies_issued_30d = rng.randint(3, 24)
            avg_ticket = rng.uniform(5200.0, 18500.0)
            gwp_inr = round(policies_issued_30d * avg_ticket, 2)

        partners.append(
            PartnerCreate(
                partner_id=f"KW-PTR-{idx:04d}",
                partner_name=partner_name,
                channel_type=channel_type,
                zone=zone,
                city=city_name,
                city_tier=city_tier,
                pincode=pincode,
                pan_number=_generate_pan(idx, entity_letter, rng),
                irdai_posp_code=f"IRDAI-POSP-KW-{1000 + idx:05d}",
                onboarding_stage=stage,
                days_since_onboarding=days_since_onboarding,
                policies_issued_30d=policies_issued_30d,
                gwp_inr=gwp_inr,
            )
        )
    return partners


def generate_policy_territory_records(
    active_partner_counts: dict[str, int],
    record_count: int = 10_000,
    seed: int = 42,
) -> pd.DataFrame:
    """Generate 10,000 policy & PIN-code opportunity records for DuckDB OLAP."""
    rng = random.Random(seed + 100)
    np_rng = np.random.default_rng(seed + 100)

    # Precompute PIN-level demand & coverage table so all records in a PIN share
    # consistent territory demand and active Kiwi partner coverage.
    pin_metadata: list[dict[str, Any]] = []
    for city_info in CITY_CATALOG:
        base_reg = int(city_info["base_registrations"])
        for pin_idx, pincode in enumerate(city_info["pincodes"]):
            factor = 1.0 + ((pin_idx % 4) - 1.5) * 0.14
            if pin_idx >= len(city_info["pincodes"]) - 2:
                # High-growth outer corridor with strong registrations & low coverage
                factor += 0.18
            monthly_reg = max(180, int(round(base_reg * factor)))
            active_partners = active_partner_counts.get(pincode, 0)
            gap_score = calculate_opportunity_gap_score(monthly_reg, active_partners)
            pin_metadata.append(
                {
                    "city": city_info["city"],
                    "zone": city_info["zone"],
                    "city_tier": city_info["city_tier"],
                    "pincode": pincode,
                    "monthly_vehicle_registrations": monthly_reg,
                    "active_kiwi_partners": active_partners,
                    "opportunity_gap_score": gap_score,
                }
            )

    segments: list[VehicleSegment] = [
        "Two-Wheeler",
        "Hatchback/Sedan",
        "SUV/EV",
        "Commercial",
    ]
    segment_weights = [0.38, 0.36, 0.18, 0.08]
    channels: list[ChannelType] = [
        "Auto Dealership",
        "Independent POSP Agent",
        "Bancassurance / NBFC",
    ]
    channel_weights = [0.52, 0.36, 0.12]

    start_date = date(2026, 6, 1)
    rows: list[dict[str, Any]] = []

    pin_indices = np_rng.integers(0, len(pin_metadata), size=record_count)
    day_offsets = np_rng.integers(0, 195, size=record_count)

    for i in range(record_count):
        pin_info = pin_metadata[int(pin_indices[i])]
        policy_dt = start_date + timedelta(days=int(day_offsets[i]))
        segment = rng.choices(segments, weights=segment_weights, k=1)[0]
        channel = rng.choices(channels, weights=channel_weights, k=1)[0]

        if segment == "Two-Wheeler":
            asset_val = float(round(rng.uniform(75_000, 190_000), 2))
            base_gwp = rng.uniform(2_200, 5_500)
        elif segment == "Hatchback/Sedan":
            asset_val = float(round(rng.uniform(550_000, 1_350_000), 2))
            base_gwp = rng.uniform(11_000, 26_000)
        elif segment == "SUV/EV":
            asset_val = float(round(rng.uniform(1_400_000, 3_600_000), 2))
            base_gwp = rng.uniform(24_000, 58_000)
        else:
            asset_val = float(round(rng.uniform(900_000, 2_800_000), 2))
            base_gwp = rng.uniform(22_000, 48_000)

        uw_input = CustomerUnderwritingInput(
            customer_age=rng.randint(22, 65),
            claim_free_years=rng.choices(
                list(range(0, 11)),
                weights=[14, 10, 10, 11, 11, 12, 10, 8, 6, 4, 4],
                k=1,
            )[0],
            family_members=rng.randint(1, 6),
            annual_km_driven=rng.randint(4_000, 30_000),
            existing_policies_count=rng.choices([0, 1, 2, 3, 4], weights=[32, 30, 20, 12, 6], k=1)[0],
            vehicle_segment=segment,
            asset_value_inr=asset_val,
        )
        uw_result = uw_input.evaluate_customer()

        policies_issued = 1 if pin_info["active_kiwi_partners"] > 0 else rng.choices([0, 1], weights=[65, 35], k=1)[0]
        gwp_inr = round(base_gwp * (1.15 if uw_result.tier == "Platinum Customer-First" else 1.0), 2) if policies_issued > 0 else 0.0

        rows.append(
            {
                "record_id": f"KW-POL-{i + 1:06d}",
                "policy_date": policy_dt.isoformat(),
                "zone": pin_info["zone"],
                "city": pin_info["city"],
                "city_tier": pin_info["city_tier"],
                "pincode": pin_info["pincode"],
                "channel_type": channel,
                "vehicle_segment": segment,
                "monthly_vehicle_registrations": pin_info["monthly_vehicle_registrations"],
                "active_kiwi_partners": pin_info["active_kiwi_partners"],
                "policies_issued": policies_issued,
                "gwp_inr": gwp_inr,
                "customer_quality_score": uw_result.customer_quality_score,
                "underwriting_tier": uw_result.tier,
                "opportunity_gap_score": pin_info["opportunity_gap_score"],
            }
        )

    return pd.DataFrame(rows)


def seed_all(
    sqlite_path: Path | str = DEFAULT_SQLITE_PATH,
    duckdb_path: Path | str = DEFAULT_DUCKDB_PATH,
    partner_count: int = 150,
    policy_record_count: int = 10_000,
    seed: int = 42,
) -> dict[str, Any]:
    """Idempotently initialize and populate both SQLite and DuckDB databases."""
    op_db = OperationalDB(sqlite_path)
    op_db.reset_tables()

    partners = generate_partners(count=partner_count, seed=seed)
    inserted_partners = op_db.bulk_upsert_partners(partners)
    sla_summary = op_db.get_sla_summary()
    active_counts = op_db.get_active_partner_counts_by_pincode()

    analytics_db = AnalyticsDB(duckdb_path)
    opportunity_df = generate_policy_territory_records(
        active_partner_counts=active_counts,
        record_count=policy_record_count,
        seed=seed,
    )
    loaded_records = analytics_db.load_opportunity_records(opportunity_df, replace=True)

    return {
        "partners_seeded": inserted_partners,
        "sla_summary": sla_summary,
        "analytics_records_seeded": loaded_records,
        "sqlite_path": str(Path(sqlite_path)),
        "duckdb_path": str(Path(duckdb_path)),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Seed KiwiPulse SQLite and DuckDB databases idempotently."
    )
    parser.add_argument("--partners", type=int, default=150)
    parser.add_argument("--records", type=int, default=10_000)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    summary = seed_all(
        partner_count=args.partners,
        policy_record_count=args.records,
        seed=args.seed,
    )
    print(
        f"Seeded {summary['partners_seeded']} partners into {summary['sqlite_path']} "
        f"and {summary['analytics_records_seeded']} records into {summary['duckdb_path']}."
    )
    print(f"SLA Breakdown: {summary['sla_summary']}")


if __name__ == "__main__":
    main()
