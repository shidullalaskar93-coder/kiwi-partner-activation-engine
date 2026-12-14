"""AI Activation Co-Pilot and Weekly Executive MIS generator for KiwiPulse."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any, Literal

try:
    from google import genai
except ImportError:  # pragma: no cover - optional runtime safeguard
    genai = None  # type: ignore[assignment]

SupportedLanguage = Literal["English", "Hindi", "Bengali", "Marathi", "Tamil"]

SUPPORTED_LANGUAGES: list[str] = [
    "English",
    "Hindi",
    "Bengali",
    "Marathi",
    "Tamil",
]

DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"


def _resolve_api_key(api_key: str | None = None) -> str | None:
    """Return a non-empty Gemini API key from argument or environment."""
    candidate = (api_key or os.getenv("GEMINI_API_KEY") or "").strip()
    return candidate if candidate else None


def _build_fallback_whatsapp_pitch(
    partner_name: str,
    channel_type: str,
    city: str,
    city_tier: str,
    sla_status: str,
    language: str,
) -> str:
    """Create a localized, channel-aware WhatsApp sales pitch script."""
    is_dealership = channel_type == "Auto Dealership"
    is_nbfc = channel_type == "Bancassurance / NBFC"

    if is_dealership:
        hook_en = "instant 90-second showroom policy issuance with Zero-Dep & Return-to-Invoice"
    elif is_nbfc:
        hook_en = "embedded loan-protect + Motor & Family Health cross-sell at disbursal"
    else:
        hook_en = "highest customer-first NCB rewards & multi-policy family bundles"

    urgency_en = (
        "Let's complete your portal activation today so your first policy goes live this week!"
        if sla_status == "Critical Dormancy Risk"
        else "Let's target 5+ customer-first bundles this week across your high-retention buyers!"
    )

    templates: dict[str, str] = {
        "English": (
            f"Namaste {partner_name} team! Kiwi General Insurance ({city} - {city_tier}) brings you "
            f"{hook_en}. With Kiwi's Customer-First Underwriting, safe drivers & multi-policy families "
            f"unlock instant NCB discounts and higher partner earnings per customer. {urgency_en}"
        ),
        "Hindi": (
            f"नमस्ते {partner_name} टीम! Kiwi General Insurance ({city}) आपके ग्राहकों के लिए लाया है "
            f"तुरंत 90-सेकंड पॉलिसी और Customer-First Underwriting। बिना क्लेम वाले सुरक्षित ड्राइवर्स को "
            f"मिलती है विशेष NCB छूट और Family Health + Zero-Dep बंडल। "
            f"{'आइए आज ही आपका पोर्टल एक्टिवेट करें और पहली पॉलिसी जारी करें!' if sla_status == 'Critical Dormancy Risk' else 'इस सप्ताह कम से कम 5 कॉम्प्रिहेंसिव बंडल जारी करके अतिरिक्त इंसेंटिव कमाएं!'}"
        ),
        "Bengali": (
            f"নমস্কার {partner_name} টিম! Kiwi General Insurance ({city}) আপনার কাস্টমারদের জন্য নিয়ে এসেছে "
            f"দ্রুত ডিজিটাল পলিসি এবং Customer-First Underwriting। ভালো ড্রাইভিং রেকর্ড ও একাধিক পলিসি থাকা "
            f"পরিবারগুলোর জন্য থাকছে বিশেষ NCB ডিসকাউন্ট ও Zero-Dep + Family Health কম্বো। "
            f"{'চলুন আজই পোর্টাল অ্যাক্টিভেট করে আপনার প্রথম পলিসি শুরু করি!' if sla_status == 'Critical Dormancy Risk' else 'এই সপ্তাহে ৫+ ফ্যামিলি বান্ডেল ইস্যু করে বাড়তি কমিশন নিশ্চিত করুন!'}"
        ),
        "Marathi": (
            f"नमस्कार {partner_name} टीम! Kiwi General Insurance ({city}) आपल्या ग्राहकांसाठी आणत आहे "
            f"झটपट 90-सेकंड पॉलिसी आणि Customer-First Underwriting. क्लेम-फ्री ग्राहकांना मिळते खास NCB सवलत "
            f"आणि Zero-Dep + Family Health बंडलचे फायदे. "
            f"{'चला आजच पोर्टल अ‍ॅक्टिव्हेट करून पहिली पॉलिसी जारी करूया!' if sla_status == 'Critical Dormancy Risk' else 'या आठवड्यात ५+ बंडल पॉलिसी देऊन अधिक कमिशन मिळवा!'}"
        ),
        "Tamil": (
            f"வணக்கம் {partner_name} குழுவினரே! Kiwi General Insurance ({city}) உங்கள் வாடிக்கையாளர்களுக்கு "
            f"உடனடி டிஜிட்டல் பாலிசி மற்றும் Customer-First Underwriting வழங்குகிறது. க்ளைம் இல்லாத பாதுகாப்பான "
            f"வாடிக்கையாளர்களுக்கு சிறப்பு NCB தள்ளுபடி மற்றும் Zero-Dep + Family Health காம்போ கிடைக்கும். "
            f"{'இன்றே போர்ட்டலை ஆக்டிவேட் செய்து முதல் பாலிசியை தொடங்குவோம்!' if sla_status == 'Critical Dormancy Risk' else 'இந்த வாரம் 5+ காம்போ பாலிசிகள் வழங்கி கூடுதல் வருமானம் பெறுங்கள்!'}"
        ),
    }
    return templates.get(language, templates["English"])


def _build_fallback_7day_plan(
    partner_name: str,
    channel_type: str,
    city: str,
    city_tier: str,
    sla_status: str,
) -> list[str]:
    """Generate a tailored 7-day micro-activation plan based on SLA status & channel."""
    touchpoint = (
        "F&I / Showroom Delivery Desk"
        if channel_type == "Auto Dealership"
        else "Loan Disbursal Officer"
        if channel_type == "Bancassurance / NBFC"
        else "POSP Principal & Top 20 Renewal Leads"
    )

    if sla_status == "Critical Dormancy Risk":
        return [
            f"Day 1: BD Trainee audit call with {partner_name} to clear pending KYC/IRDAI verification blockers.",
            f"Day 2: Live 20-minute screen-share walkthrough of Kiwi Partner Portal for the {touchpoint}.",
            f"Day 3: Co-pilot first live quote & policy issuance using Customer-First Underwriting in {city}.",
            "Day 4: Share co-branded WhatsApp flyers & digital QR standee for walk-in buyers.",
            f"Day 5: Review first 3 customer profiles ({city_tier} mix) and pitch Zero-Dep + Family Health top-up.",
            "Day 6: Mid-week SLA check-in; resolve quote drop-offs or payment gateway friction within 2 hours.",
            "Day 7: Celebrate First Policy milestone & lock weekly target of 5 policies/week for Month 1.",
        ]
    if sla_status == "At Risk":
        return [
            f"Day 1: Diagnostic review with {partner_name} on low 30-day conversion (< 3 policies).",
            f"Day 2: Refresh pitch at {touchpoint} focusing on Kiwi's behavioral NCB advantage over incumbents.",
            "Day 3: Run a 48-hour renewal win-back sprint on expiring motor policies in the partner's book.",
            f"Day 4: Introduce local {city} cashless garage network sheet to build buyer confidence at counter.",
            "Day 5: Joint call/visit on 3 high-ticket quotes to demonstrate Zero-Dep + Personal Accident bundling.",
            "Day 6: Track conversion funnel; trigger automated WhatsApp follow-ups for pending quotes.",
            "Day 7: Weekly review to move partner above the 5-policy monthly floor and unlock Tier-1 incentives.",
        ]
    return [
        f"Day 1: Recognize {partner_name}'s Healthy/Active performance and share monthly GWP leaderboard.",
        f"Day 2: Identify top 10 Platinum Customer-First buyers at {touchpoint} for cross-sell.",
        "Day 3: Launch Family Health Top-Up & Return-to-Invoice add-on challenge for showroom/POSP staff.",
        f"Day 4: Map adjacent {city} PIN codes for referral expansion via partner's sub-agent network.",
        "Day 5: Conduct 15-minute refresher on EV / SUV & multi-policy lifecycle discounts.",
        "Day 6: Audit endorsement/claim turnaround feedback to maintain >95% partner NPS.",
        "Day 7: Set stretch GWP target (+20% MoM) and nominate partner for Kiwi Champions Club.",
    ]


def _build_fallback_objection_handlers(
    channel_type: str,
    city: str,
) -> list[dict[str, str]]:
    """Return top 3 counter-level objection handling responses."""
    return [
        {
            "objection": "Why should I switch from a legacy PSU or larger private insurer?",
            "response": (
                f"Kiwi evaluates the customer, not just the vehicle's depreciation sheet. Safe drivers with "
                f"claim-free years and multi-policy families earn stronger NCB & bundle value, backed by "
                f"cashless servicing across {city} and transparent digital claims."
            ),
        },
        {
            "objection": "The quote is ₹800–₹1,200 higher than a bare-bones online policy.",
            "response": (
                f"Online bare-bones policies strip out Zero-Depreciation, Roadside Assistance, and Personal "
                f"Accident cover—costing ₹18,000+ out-of-pocket during even a minor bumper claim. At the "
                f"{'showroom' if channel_type == 'Auto Dealership' else 'advisory'} counter, Kiwi's bundle "
                f"protects full invoice value with zero surprise deductions."
            ),
        },
        {
            "objection": "Will claim settlement be fast if an accident happens on the highway?",
            "response": (
                "Yes—Kiwi offers instant digital FNOL via WhatsApp/app, 24x7 Pan-India Roadside Assistance, "
                "and real-time claim tracking so both the policyholder and partner stay updated at every step."
            ),
        },
    ]


def generate_partner_activation_kit(
    partner_name: str,
    channel_type: str,
    city: str,
    city_tier: str,
    sla_status: str,
    language: str = "English",
    api_key: str | None = None,
) -> dict[str, Any]:
    """Generate a localized WhatsApp script, 7-day activation plan, and objection handlers."""
    target_lang = language if language in SUPPORTED_LANGUAGES else "English"
    resolved_key = _resolve_api_key(api_key)

    if resolved_key and genai is not None:
        prompt = (
            "You are a Senior Retail Distribution Coach at Kiwi General Insurance in India.\n"
            f"Partner Name: {partner_name}\n"
            f"Channel Type: {channel_type}\n"
            f"City / Tier: {city} ({city_tier})\n"
            f"Current SLA Status: {sla_status}\n"
            f"Target Script Language: {target_lang}\n\n"
            "Return ONLY valid JSON with exact keys:\n"
            "{\n"
            '  "whatsapp_pitch": "A crisp localized WhatsApp message in the target language tailored to Kiwi General Insurance customer-first underwriting",\n'
            '  "seven_day_plan": ["Day 1: ...", "Day 2: ...", "Day 3: ...", "Day 4: ...", "Day 5: ...", "Day 6: ...", "Day 7: ..."],\n'
            '  "objection_handlers": [\n'
            '    {"objection": "...", "response": "..."},\n'
            '    {"objection": "...", "response": "..."},\n'
            '    {"objection": "...", "response": "..."}\n'
            "  ]\n"
            "}"
        )
        try:
            client = genai.Client(api_key=resolved_key)
            response = client.models.generate_content(
                model=DEFAULT_GEMINI_MODEL,
                contents=prompt,
            )
            raw_text = (response.text or "").strip()
            if raw_text.startswith("```"):
                raw_text = raw_text.strip("`")
                if raw_text.lower().startswith("json"):
                    raw_text = raw_text[4:].strip()
            parsed = json.loads(raw_text)
            if (
                isinstance(parsed.get("whatsapp_pitch"), str)
                and isinstance(parsed.get("seven_day_plan"), list)
                and isinstance(parsed.get("objection_handlers"), list)
            ):
                return {
                    "mode": "gemini",
                    "model_used": DEFAULT_GEMINI_MODEL,
                    "partner_name": partner_name,
                    "channel_type": channel_type,
                    "city": city,
                    "city_tier": city_tier,
                    "sla_status": sla_status,
                    "language": target_lang,
                    "whatsapp_pitch": parsed["whatsapp_pitch"],
                    "seven_day_plan": [str(item) for item in parsed["seven_day_plan"][:7]],
                    "objection_handlers": parsed["objection_handlers"][:3],
                }
        except Exception as exc:  # Fallback gracefully on network/quota/parse issues
            fallback_reason = str(exc)
        else:
            fallback_reason = "Incomplete Gemini JSON response"
    else:
        fallback_reason = "No Gemini API key configured"

    return {
        "mode": "deterministic_fallback",
        "model_used": "KiwiPulse Rule-Based Co-Pilot",
        "fallback_reason": fallback_reason,
        "partner_name": partner_name,
        "channel_type": channel_type,
        "city": city,
        "city_tier": city_tier,
        "sla_status": sla_status,
        "language": target_lang,
        "whatsapp_pitch": _build_fallback_whatsapp_pitch(
            partner_name=partner_name,
            channel_type=channel_type,
            city=city,
            city_tier=city_tier,
            sla_status=sla_status,
            language=target_lang,
        ),
        "seven_day_plan": _build_fallback_7day_plan(
            partner_name=partner_name,
            channel_type=channel_type,
            city=city,
            city_tier=city_tier,
            sla_status=sla_status,
        ),
        "objection_handlers": _build_fallback_objection_handlers(
            channel_type=channel_type,
            city=city,
        ),
    }


def _format_inr_crore_lakh(amount_inr: float) -> str:
    """Format INR values cleanly in Crores or Lakhs for Indian leadership MIS."""
    if amount_inr >= 10_000_000:
        return f"₹{amount_inr / 10_000_000:.2f} Cr"
    if amount_inr >= 100_000:
        return f"₹{amount_inr / 100_000:.2f} Lakhs"
    return f"₹{amount_inr:,.0f}"


def generate_weekly_executive_brief(
    kpi_summary_dict: dict[str, Any],
    api_key: str | None = None,
) -> dict[str, Any]:
    """Generate a structured weekly executive MIS brief in Markdown."""
    resolved_key = _resolve_api_key(api_key)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    if resolved_key and genai is not None:
        prompt = (
            "You are preparing a concise Weekly Retail Distribution & Partnerships MIS Brief "
            "for leadership at Kiwi General Insurance.\n"
            f"KPI Data JSON:\n{json.dumps(kpi_summary_dict, indent=2, default=str)}\n\n"
            "Write a structured Markdown brief with sections:\n"
            "1. Executive KPI Snapshot\n"
            "2. GWP & Channel Performance Trends\n"
            "3. Partner Activation & Dormancy SLA Alerts\n"
            "4. Priority White-Space PIN-Code Targets\n"
            "5. Recommended BD Trainee Actions for Next 7 Days\n"
            "Keep numbers exact to the input JSON."
        )
        try:
            client = genai.Client(api_key=resolved_key)
            response = client.models.generate_content(
                model=DEFAULT_GEMINI_MODEL,
                contents=prompt,
            )
            text = (response.text or "").strip()
            if text:
                return {
                    "mode": "gemini",
                    "model_used": DEFAULT_GEMINI_MODEL,
                    "generated_at": generated_at,
                    "markdown_brief": text,
                }
        except Exception as exc:
            fallback_reason = str(exc)
        else:
            fallback_reason = "Empty Gemini response"
    else:
        fallback_reason = "No Gemini API key configured"

    total_gwp = float(kpi_summary_dict.get("total_gwp_inr", 0.0))
    partner_gwp_30d = float(kpi_summary_dict.get("partner_gwp_30d_inr", 0.0))
    total_partners = int(kpi_summary_dict.get("total_partners", 0))
    healthy_partners = int(kpi_summary_dict.get("healthy_partners", 0))
    critical_dormancy = int(kpi_summary_dict.get("critical_dormancy_count", 0))
    at_risk = int(kpi_summary_dict.get("at_risk_count", 0))
    avg_cf_score = float(kpi_summary_dict.get("avg_customer_quality_score", 0.0))
    top_channel = str(kpi_summary_dict.get("top_channel", "Auto Dealership"))
    top_zone = str(kpi_summary_dict.get("top_zone", "West"))
    platinum_share = float(kpi_summary_dict.get("platinum_share_pct", 0.0))

    whitespace_targets = kpi_summary_dict.get("top_whitespace_targets", [])
    whitespace_lines = []
    for item in whitespace_targets[:5]:
        whitespace_lines.append(
            f"- **PIN {item.get('pincode', 'N/A')} ({item.get('city', 'N/A')}, {item.get('zone', 'N/A')})** — "
            f"Gap Score: `{item.get('opportunity_gap_score', 0)}` | "
            f"Monthly Vehicle Registrations: `{item.get('monthly_vehicle_registrations', 0):,}` | "
            f"Active Kiwi Partners: `{item.get('active_kiwi_partners', 0)}`"
        )
    if not whitespace_lines:
        whitespace_lines.append("- No white-space PIN codes matched the current filter.")

    activation_rate = (
        round((healthy_partners / total_partners) * 100.0, 1)
        if total_partners > 0
        else 0.0
    )

    markdown_brief = f"""# KiwiPulse Weekly Retail Distribution MIS Brief
**Generated:** {generated_at} | **Engine:** KiwiPulse Rule-Based Co-Pilot

## 1. Executive KPI Snapshot
- **Portfolio GWP (OLAP Period):** {_format_inr_crore_lakh(total_gwp)}
- **Trailing 30-Day Partner GWP:** {_format_inr_crore_lakh(partner_gwp_30d)}
- **Registered Retail Partners:** {total_partners} (`{activation_rate}%` Healthy / Active)
- **SLA Risk Queue:** **{critical_dormancy}** Critical Dormancy Risk | **{at_risk}** At Risk
- **Average Customer-First Score:** `{avg_cf_score:.1f} / 100` (`{platinum_share:.1f}%` Platinum Customer-First mix)

## 2. GWP & Channel Performance Trends
- **Leading Zone:** **{top_zone}** continues to anchor retail motor & cross-sell volume.
- **Top Performing Channel:** **{top_channel}** drives primary customer acquisition; expanding Zero-Dep + Family Health Top-Up attachment among `Platinum Customer-First` profiles offers immediate ticket-size uplift.

## 3. Partner Activation & Dormancy SLA Alerts
- **Critical Dormancy Risk ({critical_dormancy} partners):** Stuck prior to `First Policy Issued` beyond the 7-day onboarding SLA. Immediate 48-hour KYC/portal unblocking and assisted first-policy issuance required.
- **At Risk ({at_risk} partners):** Active >15 days with `< 3` policies in the last 30 days. Trigger localized WhatsApp pitch scripts and 7-day renewal sprint playbooks.

## 4. Priority White-Space PIN-Code Targets
{chr(10).join(whitespace_lines)}

## 5. Recommended BD Trainee Action Plan (Next 7 Days)
1. **Dormancy Rescue Sprint:** Clear top 10 `Critical Dormancy Risk` partners via joint portal onboarding + Day-3 live policy issuance.
2. **White-Space Dealership Outreach:** Prospect 2 new Auto Dealerships and 5 Independent POSP Agents across the top 3 unserved PIN codes listed above.
3. **Customer-First Bundling Push:** Coach top-producing dealerships to pitch `Family Health Top-Up + Zero-Dep` to every buyer scoring `>= 75` on Kiwi's Customer-First Scorer.
"""
    return {
        "mode": "deterministic_fallback",
        "model_used": "KiwiPulse Rule-Based Co-Pilot",
        "fallback_reason": fallback_reason,
        "generated_at": generated_at,
        "markdown_brief": markdown_brief,
    }
