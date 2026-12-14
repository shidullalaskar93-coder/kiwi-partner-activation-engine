"""Operational SQLite and analytical DuckDB storage engines for KiwiPulse."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional, Sequence

import duckdb
import pandas as pd

from src.models import PartnerCreate, PartnerRecord

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SQLITE_PATH = PROJECT_ROOT / "data" / "kiwipulse.db"
DEFAULT_DUCKDB_PATH = PROJECT_ROOT / "data" / "analytics.duckdb"


class OperationalDB:
    """SQLite operational datastore for retail partners and SLA tracking."""

    def __init__(self, db_path: Path | str = DEFAULT_SQLITE_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Yield a SQLite connection configured with row factory and WAL mode."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        """Create operational tables and indexes if they do not exist."""
        with self.connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS partners (
                    partner_id TEXT PRIMARY KEY,
                    partner_name TEXT NOT NULL,
                    channel_type TEXT NOT NULL,
                    zone TEXT NOT NULL,
                    city TEXT NOT NULL,
                    city_tier TEXT NOT NULL,
                    pincode TEXT NOT NULL,
                    pan_number TEXT NOT NULL UNIQUE,
                    irdai_posp_code TEXT NOT NULL UNIQUE,
                    onboarding_stage TEXT NOT NULL,
                    days_since_onboarding INTEGER NOT NULL CHECK (days_since_onboarding >= 0),
                    policies_issued_30d INTEGER NOT NULL CHECK (policies_issued_30d >= 0),
                    gwp_inr REAL NOT NULL CHECK (gwp_inr >= 0),
                    sla_status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_partners_zone ON partners (zone);"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_partners_city ON partners (city);"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_partners_pincode ON partners (pincode);"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_partners_sla ON partners (sla_status);"
            )

    def reset_tables(self) -> None:
        """Clear all operational partner records for clean idempotent reseeding."""
        with self.connect() as conn:
            conn.execute("DELETE FROM partners;")

    def upsert_partner(self, partner: PartnerCreate) -> PartnerRecord:
        """Validate and insert or update a single partner record."""
        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT created_at FROM partners WHERE partner_id = ?;",
                (partner.partner_id,),
            ).fetchone()
            created_at_iso = existing["created_at"] if existing else now_iso

            conn.execute(
                """
                INSERT INTO partners (
                    partner_id, partner_name, channel_type, zone, city, city_tier,
                    pincode, pan_number, irdai_posp_code, onboarding_stage,
                    days_since_onboarding, policies_issued_30d, gwp_inr,
                    sla_status, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(partner_id) DO UPDATE SET
                    partner_name = excluded.partner_name,
                    channel_type = excluded.channel_type,
                    zone = excluded.zone,
                    city = excluded.city,
                    city_tier = excluded.city_tier,
                    pincode = excluded.pincode,
                    pan_number = excluded.pan_number,
                    irdai_posp_code = excluded.irdai_posp_code,
                    onboarding_stage = excluded.onboarding_stage,
                    days_since_onboarding = excluded.days_since_onboarding,
                    policies_issued_30d = excluded.policies_issued_30d,
                    gwp_inr = excluded.gwp_inr,
                    sla_status = excluded.sla_status,
                    updated_at = excluded.updated_at;
                """,
                (
                    partner.partner_id,
                    partner.partner_name,
                    partner.channel_type,
                    partner.zone,
                    partner.city,
                    partner.city_tier,
                    partner.pincode,
                    partner.pan_number,
                    partner.irdai_posp_code,
                    partner.onboarding_stage,
                    partner.days_since_onboarding,
                    partner.policies_issued_30d,
                    partner.gwp_inr,
                    partner.sla_status,
                    created_at_iso,
                    now_iso,
                ),
            )
        record = self.get_partner(partner.partner_id)
        if record is None:
            raise RuntimeError(f"Failed to retrieve upserted partner {partner.partner_id}")
        return record

    def bulk_upsert_partners(self, partners: Sequence[PartnerCreate]) -> int:
        """Upsert a batch of validated partners in a single transaction."""
        now_iso = datetime.now(timezone.utc).isoformat()
        rows = [
            (
                p.partner_id,
                p.partner_name,
                p.channel_type,
                p.zone,
                p.city,
                p.city_tier,
                p.pincode,
                p.pan_number,
                p.irdai_posp_code,
                p.onboarding_stage,
                p.days_since_onboarding,
                p.policies_issued_30d,
                p.gwp_inr,
                p.sla_status,
                now_iso,
                now_iso,
            )
            for p in partners
        ]
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO partners (
                    partner_id, partner_name, channel_type, zone, city, city_tier,
                    pincode, pan_number, irdai_posp_code, onboarding_stage,
                    days_since_onboarding, policies_issued_30d, gwp_inr,
                    sla_status, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(partner_id) DO UPDATE SET
                    partner_name = excluded.partner_name,
                    channel_type = excluded.channel_type,
                    zone = excluded.zone,
                    city = excluded.city,
                    city_tier = excluded.city_tier,
                    pincode = excluded.pincode,
                    pan_number = excluded.pan_number,
                    irdai_posp_code = excluded.irdai_posp_code,
                    onboarding_stage = excluded.onboarding_stage,
                    days_since_onboarding = excluded.days_since_onboarding,
                    policies_issued_30d = excluded.policies_issued_30d,
                    gwp_inr = excluded.gwp_inr,
                    sla_status = excluded.sla_status,
                    updated_at = excluded.updated_at;
                """,
                rows,
            )
        return len(rows)

    def get_partner(self, partner_id: str) -> Optional[PartnerRecord]:
        """Fetch a single partner record by ID."""
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM partners WHERE partner_id = ?;",
                (partner_id,),
            ).fetchone()
        if row is None:
            return None
        return PartnerRecord.model_validate(dict(row))

    def list_partners(
        self,
        zone: Optional[str] = None,
        sla_status: Optional[str] = None,
        city: Optional[str] = None,
    ) -> list[PartnerRecord]:
        """List partners filtered optionally by zone, SLA status, or city."""
        query = "SELECT * FROM partners WHERE 1=1"
        params: list[str] = []
        if zone is not None:
            query += " AND zone = ?"
            params.append(zone)
        if sla_status is not None:
            query += " AND sla_status = ?"
            params.append(sla_status)
        if city is not None:
            query += " AND city = ?"
            params.append(city)
        query += " ORDER BY days_since_onboarding DESC, partner_id ASC;"

        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [PartnerRecord.model_validate(dict(r)) for r in rows]

    def get_dormancy_alerts(self) -> list[PartnerRecord]:
        """Return partners flagged as Critical Dormancy Risk or At Risk."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM partners
                WHERE sla_status IN ('Critical Dormancy Risk', 'At Risk')
                ORDER BY
                    CASE sla_status
                        WHEN 'Critical Dormancy Risk' THEN 1
                        ELSE 2
                    END,
                    days_since_onboarding DESC;
                """
            ).fetchall()
        return [PartnerRecord.model_validate(dict(r)) for r in rows]

    def get_sla_summary(self) -> dict[str, int]:
        """Aggregate partner counts by SLA status."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT sla_status, COUNT(*) AS cnt
                FROM partners
                GROUP BY sla_status;
                """
            ).fetchall()
        summary = {
            "Critical Dormancy Risk": 0,
            "At Risk": 0,
            "Healthy / Active": 0,
        }
        for row in rows:
            summary[row["sla_status"]] = int(row["cnt"])
        return summary

    def get_partner_count(self) -> int:
        """Return total number of partners stored in SQLite."""
        with self.connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM partners;").fetchone()
        return int(row["cnt"]) if row else 0

    def get_active_partner_counts_by_pincode(self) -> dict[str, int]:
        """Return count of active/onboarded Kiwi partners per PIN code."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT pincode, COUNT(*) AS cnt
                FROM partners
                WHERE onboarding_stage IN ('Portal Active', 'First Policy Issued')
                GROUP BY pincode;
                """
            ).fetchall()
        return {row["pincode"]: int(row["cnt"]) for row in rows}


class AnalyticsDB:
    """DuckDB OLAP engine for retail policy trends and white-space territory analysis."""

    def __init__(self, db_path: Path | str = DEFAULT_DUCKDB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    @contextmanager
    def connect(self) -> Iterator[duckdb.DuckDBPyConnection]:
        """Yield a DuckDB connection and ensure clean closure."""
        conn = duckdb.connect(str(self.db_path))
        try:
            yield conn
        finally:
            conn.close()

    def init_schema(self) -> None:
        """Create analytical tables in DuckDB if they do not exist."""
        with self.connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS policy_territory_opportunities (
                    record_id VARCHAR PRIMARY KEY,
                    policy_date DATE NOT NULL,
                    zone VARCHAR NOT NULL,
                    city VARCHAR NOT NULL,
                    city_tier VARCHAR NOT NULL,
                    pincode VARCHAR NOT NULL,
                    channel_type VARCHAR NOT NULL,
                    vehicle_segment VARCHAR NOT NULL,
                    monthly_vehicle_registrations INTEGER NOT NULL,
                    active_kiwi_partners INTEGER NOT NULL,
                    policies_issued INTEGER NOT NULL,
                    gwp_inr DOUBLE NOT NULL,
                    customer_quality_score DOUBLE NOT NULL,
                    underwriting_tier VARCHAR NOT NULL,
                    opportunity_gap_score DOUBLE NOT NULL
                );
                """
            )

    def load_opportunity_records(self, df: pd.DataFrame, replace: bool = True) -> int:
        """Load policy and territory opportunity records into DuckDB."""
        with self.connect() as conn:
            if replace:
                conn.execute("DELETE FROM policy_territory_opportunities;")
            conn.register("incoming_df", df)
            conn.execute(
                """
                INSERT INTO policy_territory_opportunities
                SELECT
                    record_id,
                    CAST(policy_date AS DATE),
                    zone,
                    city,
                    city_tier,
                    pincode,
                    channel_type,
                    vehicle_segment,
                    CAST(monthly_vehicle_registrations AS INTEGER),
                    CAST(active_kiwi_partners AS INTEGER),
                    CAST(policies_issued AS INTEGER),
                    CAST(gwp_inr AS DOUBLE),
                    CAST(customer_quality_score AS DOUBLE),
                    underwriting_tier,
                    CAST(opportunity_gap_score AS DOUBLE)
                FROM incoming_df;
                """
            )
            conn.unregister("incoming_df")
            count_row = conn.execute(
                "SELECT COUNT(*) FROM policy_territory_opportunities;"
            ).fetchone()
        return int(count_row[0]) if count_row else 0

    def get_record_count(self) -> int:
        """Return total row count in the DuckDB analytical table."""
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM policy_territory_opportunities;"
            ).fetchone()
        return int(row[0]) if row else 0

    def get_whitespace_opportunities(
        self,
        limit: int = 20,
        zone: Optional[str] = None,
        city_tier: Optional[str] = None,
        min_registrations: int = 0,
    ) -> pd.DataFrame:
        """Rank PIN codes by white-space opportunity gap (demand vs. active partners)."""
        filters = ["1=1"]
        params: list[object] = []
        if zone is not None:
            filters.append("zone = ?")
            params.append(zone)
        if city_tier is not None:
            filters.append("city_tier = ?")
            params.append(city_tier)

        where_clause = " AND ".join(filters)
        params.extend([min_registrations, limit])

        query = f"""
            WITH pin_summary AS (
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
                WHERE {where_clause}
                GROUP BY pincode
            )
            SELECT *
            FROM pin_summary
            WHERE monthly_vehicle_registrations >= ?
            ORDER BY opportunity_gap_score DESC, monthly_vehicle_registrations DESC
            LIMIT ?;
        """
        with self.connect() as conn:
            return conn.execute(query, params).df()

    def get_zone_channel_performance(self) -> pd.DataFrame:
        """Aggregate policies, GWP, and average customer quality by zone and channel."""
        query = """
            SELECT
                zone,
                channel_type,
                COUNT(*) AS policy_records,
                SUM(policies_issued) AS total_policies,
                ROUND(SUM(gwp_inr), 2) AS total_gwp_inr,
                ROUND(AVG(customer_quality_score), 2) AS avg_customer_quality_score,
                ROUND(AVG(opportunity_gap_score), 2) AS avg_opportunity_gap_score
            FROM policy_territory_opportunities
            GROUP BY zone, channel_type
            ORDER BY total_gwp_inr DESC;
        """
        with self.connect() as conn:
            return conn.execute(query).df()

    def get_underwriting_mix(self) -> pd.DataFrame:
        """Summarize distribution across Kiwi's customer-first underwriting tiers."""
        query = """
            SELECT
                underwriting_tier,
                COUNT(*) AS record_count,
                SUM(policies_issued) AS total_policies,
                ROUND(SUM(gwp_inr), 2) AS total_gwp_inr,
                ROUND(AVG(customer_quality_score), 2) AS avg_customer_quality_score
            FROM policy_territory_opportunities
            GROUP BY underwriting_tier
            ORDER BY avg_customer_quality_score DESC;
        """
        with self.connect() as conn:
            return conn.execute(query).df()
