"""Pydantic v2 domain models and business rules for KiwiPulse."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field

ChannelType = Literal[
    "Auto Dealership",
    "Independent POSP Agent",
    "Bancassurance / NBFC",
]
ZoneType = Literal["North", "South", "East", "West"]
CityTierType = Literal["Metro", "Tier-1", "Tier-2/3"]
OnboardingStage = Literal[
    "KYC Submitted",
    "IRDAI Verified",
    "Portal Active",
    "First Policy Issued",
]
SLAStatus = Literal[
    "Critical Dormancy Risk",
    "At Risk",
    "Healthy / Active",
]
VehicleSegment = Literal[
    "Two-Wheeler",
    "Hatchback/Sedan",
    "SUV/EV",
    "Commercial",
]
UnderwritingTier = Literal[
    "Platinum Customer-First",
    "Gold Balanced",
    "Standard Asset-Based",
]


class PartnerCreate(BaseModel):
    """Input schema for onboarding and updating a retail distribution partner."""

    model_config = ConfigDict(str_strip_whitespace=True)

    partner_id: str = Field(..., min_length=3, max_length=32)
    partner_name: str = Field(..., min_length=2, max_length=120)
    channel_type: ChannelType
    zone: ZoneType
    city: str = Field(..., min_length=2, max_length=60)
    city_tier: CityTierType
    pincode: str = Field(
        ...,
        pattern=r"^[1-9][0-9]{5}$",
        description="6-digit Indian PIN code (cannot start with 0)",
    )
    pan_number: str = Field(
        ...,
        pattern=r"^[A-Z]{5}[0-9]{4}[A-Z]{1}$",
        description="10-character uppercase Indian PAN",
    )
    irdai_posp_code: str = Field(..., min_length=5, max_length=32)
    onboarding_stage: OnboardingStage
    days_since_onboarding: int = Field(default=0, ge=0)
    policies_issued_30d: int = Field(default=0, ge=0)
    gwp_inr: float = Field(default=0.0, ge=0.0)

    @computed_field
    @property
    def sla_status(self) -> SLAStatus:
        """Compute partner activation and dormancy SLA risk status."""
        if (
            self.onboarding_stage != "First Policy Issued"
            and self.days_since_onboarding > 7
        ):
            return "Critical Dormancy Risk"
        if self.policies_issued_30d < 3 and self.days_since_onboarding > 15:
            return "At Risk"
        return "Healthy / Active"


class PartnerRecord(PartnerCreate):
    """Persisted partner record stored in the operational SQLite database."""

    model_config = ConfigDict(from_attributes=True, str_strip_whitespace=True)

    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class UnderwritingRecommendation(BaseModel):
    """Output recommendation from Kiwi's customer-first underwriting engine."""

    customer_quality_score: float = Field(..., ge=0.0, le=100.0)
    tier: UnderwritingTier
    recommended_bundle: str
    behavioral_score: float = Field(..., ge=0.0, le=53.0)
    lifecycle_score: float = Field(..., ge=0.0, le=37.0)
    asset_signal_score: float = Field(..., ge=0.0, le=10.0)
    suggested_ncb_discount_pct: int = Field(..., ge=0, le=50)
    cross_sell_priority: Literal["High", "Medium", "Standard"]
    rationale: list[str] = Field(default_factory=list)


class CustomerUnderwritingInput(BaseModel):
    """Customer profile inputs for Kiwi General Insurance's customer-based underwriting."""

    customer_age: int = Field(..., ge=18, le=100)
    claim_free_years: int = Field(..., ge=0, le=10)
    family_members: int = Field(..., ge=1, le=8)
    annual_km_driven: int = Field(..., ge=0)
    existing_policies_count: int = Field(..., ge=0)
    vehicle_segment: VehicleSegment
    asset_value_inr: float = Field(..., ge=0.0)

    def evaluate_customer(self) -> UnderwritingRecommendation:
        """Score customer quality prioritizing behavioral & lifecycle signals over asset value."""
        rationale: list[str] = []

        # 1. Behavioral Signals (53 points max)
        claim_score = round(self.claim_free_years * 3.5, 2)
        if self.claim_free_years >= 5:
            rationale.append(
                f"Strong claims discipline ({self.claim_free_years} claim-free years)"
            )
        elif self.claim_free_years == 0:
            rationale.append("No prior claim-free bonus history")

        if self.annual_km_driven <= 8_000:
            mileage_score = 18.0
            rationale.append("Low annual driving exposure (<= 8,000 km/yr)")
        elif self.annual_km_driven <= 12_000:
            mileage_score = 15.0
            rationale.append("Moderate annual driving exposure (<= 12,000 km/yr)")
        elif self.annual_km_driven <= 18_000:
            mileage_score = 10.0
        elif self.annual_km_driven <= 25_000:
            mileage_score = 5.0
        else:
            mileage_score = 2.0
            rationale.append("High annual road exposure (> 25,000 km/yr)")

        behavioral_score = round(claim_score + mileage_score, 2)

        # 2. Lifecycle & Loyalty Signals (37 points max)
        if self.existing_policies_count >= 3:
            loyalty_score = 22.0
            rationale.append(
                f"High multi-policy relationship ({self.existing_policies_count} active policies)"
            )
        elif self.existing_policies_count == 2:
            loyalty_score = 16.0
            rationale.append("Multi-policy household (2 existing policies)")
        elif self.existing_policies_count == 1:
            loyalty_score = 10.0
        else:
            loyalty_score = 0.0

        if self.family_members >= 4:
            family_score = 9.0
            rationale.append(
                f"High family protection need ({self.family_members} dependents)"
            )
        elif self.family_members >= 2:
            family_score = 6.0
        else:
            family_score = 3.0

        if 26 <= self.customer_age <= 60:
            age_score = 6.0
        elif 22 <= self.customer_age <= 25 or 61 <= self.customer_age <= 70:
            age_score = 4.0
        else:
            age_score = 2.0

        lifecycle_score = round(loyalty_score + family_score + age_score, 2)

        # 3. Raw Asset & Vehicle Segment Signal (10 points max — intentionally minor weight)
        if self.asset_value_inr >= 1_500_000:
            value_score = 6.0
        elif self.asset_value_inr >= 700_000:
            value_score = 5.0
        elif self.asset_value_inr >= 250_000:
            value_score = 4.0
        else:
            value_score = 3.0

        segment_scores: dict[VehicleSegment, float] = {
            "Hatchback/Sedan": 4.0,
            "SUV/EV": 4.0,
            "Two-Wheeler": 3.0,
            "Commercial": 1.0,
        }
        asset_signal_score = round(value_score + segment_scores[self.vehicle_segment], 2)

        total_score = round(
            min(100.0, max(0.0, behavioral_score + lifecycle_score + asset_signal_score)),
            2,
        )

        # Tier assignment & cross-sell bundle recommendation
        if total_score >= 75.0:
            tier: UnderwritingTier = "Platinum Customer-First"
            cross_sell_priority: Literal["High", "Medium", "Standard"] = "High"
            if self.family_members >= 3:
                bundle = (
                    "Comprehensive Motor + Zero-Dep + "
                    "Family Health Top-Up + Personal Accident"
                )
            else:
                bundle = (
                    "Comprehensive Motor + Zero-Dep + "
                    "Return-to-Invoice + Personal Accident"
                )
        elif total_score >= 50.0:
            tier = "Gold Balanced"
            cross_sell_priority = "Medium"
            if self.family_members >= 3:
                bundle = (
                    "Comprehensive Motor + Roadside Assistance + "
                    "Family Health Floater"
                )
            elif self.vehicle_segment == "Two-Wheeler":
                bundle = (
                    "Long-Term Two-Wheeler Comprehensive + "
                    "Personal Accident + Roadside Assistance"
                )
            else:
                bundle = (
                    "Comprehensive Motor + Engine Protect + Personal Accident"
                )
        else:
            tier = "Standard Asset-Based"
            cross_sell_priority = "Standard"
            if self.vehicle_segment == "Commercial":
                bundle = (
                    "Commercial Liability + Goods-in-Transit + "
                    "Driver Personal Accident"
                )
            else:
                bundle = (
                    "Standard Motor Package + Mandatory Third-Party + "
                    "Basic Personal Accident"
                )

        ncb_map = {
            0: 0,
            1: 20,
            2: 25,
            3: 35,
            4: 45,
        }
        suggested_ncb = ncb_map.get(self.claim_free_years, 50)

        return UnderwritingRecommendation(
            customer_quality_score=total_score,
            tier=tier,
            recommended_bundle=bundle,
            behavioral_score=behavioral_score,
            lifecycle_score=lifecycle_score,
            asset_signal_score=asset_signal_score,
            suggested_ncb_discount_pct=suggested_ncb,
            cross_sell_priority=cross_sell_priority,
            rationale=rationale,
        )


class TerritoryOpportunity(BaseModel):
    """Analytical summary for white-space PIN-code territory expansion."""

    pincode: str = Field(..., pattern=r"^[1-9][0-9]{5}$")
    city: str
    zone: ZoneType
    city_tier: CityTierType
    monthly_vehicle_registrations: int = Field(..., ge=0)
    active_kiwi_partners: int = Field(..., ge=0)
    policies_issued: int = Field(..., ge=0)
    total_gwp_inr: float = Field(..., ge=0.0)
    opportunity_gap_score: float = Field(..., ge=0.0, le=100.0)
