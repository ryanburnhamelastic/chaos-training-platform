"""SQLite state management for tracking exercises, clusters, and progress."""

import sqlite3
import json
from datetime import datetime
from typing import Optional, List, Dict, Any
from pathlib import Path
import structlog

logger = structlog.get_logger()


class StateManager:
    """Manage exercise and cluster state using SQLite."""

    def __init__(self, db_path: str = ".chaos-platform/state.db"):
        """Initialize state manager with SQLite database."""
        self.db_path = Path(db_path).expanduser()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._init_db()

    def _init_db(self):
        """Create database schema if it doesn't exist."""
        cursor = self.conn.cursor()

        # Settings table for API keys and configuration
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Sessions table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                user_id TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                completed_at TIMESTAMP
            )
        """)

        # Clusters table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS clusters (
                id TEXT PRIMARY KEY,
                session_id TEXT,
                exercise_id TEXT NOT NULL,
                deployment_id TEXT UNIQUE,
                cloud_region TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                deleted_at TIMESTAMP,
                status TEXT CHECK(status IN ('creating', 'ready', 'deleting', 'deleted', 'failed')),
                setup_status TEXT DEFAULT 'pending',
                es_url TEXT,
                kibana_url TEXT,
                username TEXT,
                password TEXT,
                hourly_rate REAL,
                estimated_cost REAL,
                FOREIGN KEY (session_id) REFERENCES sessions(id)
            )
        """)

        # Exercise progress table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS exercise_progress (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT,
                exercise_id TEXT NOT NULL,
                status TEXT CHECK(status IN ('not_started', 'in_progress', 'completed')),
                started_at TIMESTAMP,
                completed_at TIMESTAMP,
                validation_attempts INTEGER DEFAULT 0,
                FOREIGN KEY (session_id) REFERENCES sessions(id)
            )
        """)

        # Validation attempts table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS validation_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                exercise_id TEXT,
                cluster_id TEXT,
                attempt_number INTEGER,
                passed BOOLEAN,
                checks_json TEXT,
                attempted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (cluster_id) REFERENCES clusters(id)
            )
        """)

        self.conn.commit()

        # Migrate clusters table if it's missing the 'failed' status
        self._migrate_clusters_table(cursor)

        logger.info("state_db_initialized", db_path=str(self.db_path))

    def _migrate_clusters_table(self, cursor):
        """Migrate clusters table schema as needed."""
        cursor.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='clusters'")
        row = cursor.fetchone()
        if not row:
            return
        schema_sql = row[0]

        needs_failed = "'failed'" not in schema_sql
        needs_setup_status = "setup_status" not in schema_sql

        if needs_failed or needs_setup_status:
            logger.info("migrating_clusters_table", needs_failed=needs_failed, needs_setup_status=needs_setup_status)
            cursor.executescript("""
                ALTER TABLE clusters RENAME TO clusters_old;
                CREATE TABLE clusters (
                    id TEXT PRIMARY KEY,
                    session_id TEXT,
                    exercise_id TEXT NOT NULL,
                    deployment_id TEXT UNIQUE,
                    cloud_region TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    deleted_at TIMESTAMP,
                    status TEXT CHECK(status IN ('creating', 'ready', 'deleting', 'deleted', 'failed')),
                    setup_status TEXT DEFAULT 'pending',
                    es_url TEXT,
                    kibana_url TEXT,
                    username TEXT,
                    password TEXT,
                    hourly_rate REAL,
                    estimated_cost REAL,
                    FOREIGN KEY (session_id) REFERENCES sessions(id)
                );
                INSERT INTO clusters (id, session_id, exercise_id, deployment_id, cloud_region,
                    created_at, deleted_at, status, es_url, kibana_url, username, password,
                    hourly_rate, estimated_cost)
                SELECT id, session_id, exercise_id, deployment_id, cloud_region,
                    created_at, deleted_at, status, es_url, kibana_url, username, password,
                    hourly_rate, estimated_cost
                FROM clusters_old;
                DROP TABLE clusters_old;
            """)
            self.conn.commit()

    # ===== Settings Operations =====

    def set_setting(self, key: str, value: str) -> None:
        """
        Set a configuration setting.

        Args:
            key: Setting key (e.g., 'ec_api_key')
            value: Setting value
        """
        cursor = self.conn.cursor()
        cursor.execute(
            """
            INSERT INTO settings (key, value, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = CURRENT_TIMESTAMP
            """,
            (key, value),
        )
        self.conn.commit()
        logger.info("setting_updated", key=key)

    def get_setting(self, key: str) -> Optional[str]:
        """
        Get a configuration setting.

        Args:
            key: Setting key

        Returns:
            Setting value or None if not found
        """
        cursor = self.conn.cursor()
        cursor.execute("SELECT value FROM settings WHERE key = ?", (key,))
        row = cursor.fetchone()
        return row["value"] if row else None

    def delete_setting(self, key: str) -> None:
        """
        Delete a configuration setting.

        Args:
            key: Setting key
        """
        cursor = self.conn.cursor()
        cursor.execute("DELETE FROM settings WHERE key = ?", (key,))
        self.conn.commit()
        logger.info("setting_deleted", key=key)

    def is_configured(self) -> bool:
        """
        Check if the app is configured (has API key).

        Returns:
            True if API key is set, False otherwise
        """
        api_key = self.get_setting("ec_api_key")
        return api_key is not None and len(api_key) > 0

    # ===== Cluster Operations =====

    def create_cluster(
        self,
        cluster_id: str,
        exercise_id: str,
        deployment_id: Optional[str],
        region: str,
        hourly_rate: float,
        estimated_cost: float,
    ) -> None:
        """Create a new cluster record."""
        cursor = self.conn.cursor()
        cursor.execute(
            """
            INSERT INTO clusters
                (id, exercise_id, deployment_id, cloud_region, status,
                 hourly_rate, estimated_cost)
            VALUES (?, ?, ?, ?, 'creating', ?, ?)
            """,
            (cluster_id, exercise_id, deployment_id, region, hourly_rate, estimated_cost),
        )
        self.conn.commit()
        logger.info(
            "cluster_created_in_db",
            cluster_id=cluster_id,
            exercise_id=exercise_id,
            deployment_id=deployment_id,
        )

    def update_cluster_status(
        self,
        cluster_id: str,
        status: str,
        deployment_id: Optional[str] = None,
        es_url: Optional[str] = None,
        kibana_url: Optional[str] = None,
        username: Optional[str] = None,
        password: Optional[str] = None,
    ) -> None:
        """Update cluster status and connection info."""
        cursor = self.conn.cursor()

        updates = ["status = ?"]
        params = [status]

        if deployment_id is not None:
            updates.append("deployment_id = ?")
            params.append(deployment_id)
        if es_url:
            updates.append("es_url = ?")
            params.append(es_url)
        if kibana_url:
            updates.append("kibana_url = ?")
            params.append(kibana_url)
        if username:
            updates.append("username = ?")
            params.append(username)
        if password:
            updates.append("password = ?")
            params.append(password)

        params.append(cluster_id)

        cursor.execute(
            f"UPDATE clusters SET {', '.join(updates)} WHERE id = ?",
            params,
        )
        self.conn.commit()
        logger.info("cluster_status_updated", cluster_id=cluster_id, status=status)

    def get_cluster(self, cluster_id: str) -> Optional[Dict[str, Any]]:
        """Get cluster by ID."""
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM clusters WHERE id = ?", (cluster_id,))
        row = cursor.fetchone()
        return dict(row) if row else None

    def get_cluster_by_exercise(self, exercise_id: str) -> Optional[Dict[str, Any]]:
        """Get active (non-failed, non-deleted) cluster for an exercise."""
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT * FROM clusters
            WHERE exercise_id = ? AND deleted_at IS NULL AND status != 'failed'
            ORDER BY created_at DESC LIMIT 1
            """,
            (exercise_id,),
        )
        row = cursor.fetchone()
        return dict(row) if row else None

    def get_active_clusters(self) -> List[Dict[str, Any]]:
        """Get all active (not deleted) clusters."""
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT * FROM clusters
            WHERE deleted_at IS NULL
            ORDER BY created_at DESC
            """
        )
        return [dict(row) for row in cursor.fetchall()]

    def mark_cluster_deleted(self, cluster_id: str) -> None:
        """Mark cluster as deleted."""
        cursor = self.conn.cursor()
        cursor.execute(
            """
            UPDATE clusters
            SET status = 'deleted', deleted_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (cluster_id,),
        )
        self.conn.commit()
        logger.info("cluster_marked_deleted", cluster_id=cluster_id)

    def update_cluster_setup_status(self, cluster_id: str, setup_status: str) -> None:
        """Update cluster setup_status (pending | setting_up | ready | failed)."""
        cursor = self.conn.cursor()
        cursor.execute(
            "UPDATE clusters SET setup_status = ? WHERE id = ?",
            (setup_status, cluster_id),
        )
        self.conn.commit()
        logger.info("cluster_setup_status_updated", cluster_id=cluster_id, setup_status=setup_status)

    # ===== Exercise Progress Operations =====

    def start_exercise(self, exercise_id: str) -> None:
        """Mark exercise as started."""
        cursor = self.conn.cursor()
        cursor.execute(
            """
            INSERT INTO exercise_progress (exercise_id, status, started_at)
            VALUES (?, 'in_progress', CURRENT_TIMESTAMP)
            """,
            (exercise_id,),
        )
        self.conn.commit()
        logger.info("exercise_started", exercise_id=exercise_id)

    def complete_exercise(self, exercise_id: str) -> None:
        """Mark exercise as completed."""
        cursor = self.conn.cursor()
        cursor.execute(
            """
            UPDATE exercise_progress
            SET status = 'completed', completed_at = CURRENT_TIMESTAMP
            WHERE exercise_id = ? AND status = 'in_progress'
            """,
            (exercise_id,),
        )
        self.conn.commit()
        logger.info("exercise_completed", exercise_id=exercise_id)

    def get_exercise_progress(self, exercise_id: str) -> Optional[Dict[str, Any]]:
        """Get exercise progress."""
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT * FROM exercise_progress
            WHERE exercise_id = ?
            ORDER BY started_at DESC LIMIT 1
            """,
            (exercise_id,),
        )
        row = cursor.fetchone()
        return dict(row) if row else None

    def get_all_exercise_progress(self) -> Dict[str, Dict[str, Any]]:
        """
        Get progress for all exercises.

        Returns:
            Dict mapping exercise_id to progress info
        """
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT exercise_id, status, started_at, completed_at, validation_attempts
            FROM exercise_progress
            ORDER BY started_at DESC
            """
        )

        progress = {}
        for row in cursor.fetchall():
            exercise_id = row["exercise_id"]
            # Keep only the most recent entry for each exercise
            if exercise_id not in progress:
                progress[exercise_id] = {
                    "status": row["status"],
                    "started_at": row["started_at"],
                    "completed_at": row["completed_at"],
                    "validation_attempts": row["validation_attempts"],
                }

        return progress

    def get_completion_stats(self) -> Dict[str, Any]:
        """
        Get overall completion statistics.

        Returns:
            Stats about completed, in-progress, and not-started exercises
        """
        cursor = self.conn.cursor()

        # Count by status
        cursor.execute(
            """
            SELECT status, COUNT(DISTINCT exercise_id) as count
            FROM exercise_progress
            WHERE status IN ('in_progress', 'completed')
            GROUP BY status
            """
        )

        stats = {"completed": 0, "in_progress": 0, "not_started": 0, "total": 5}

        for row in cursor.fetchall():
            status = row["status"]
            count = row["count"]
            stats[status] = count

        # Calculate not started (total exercises - exercises with any progress)
        total_with_progress = stats["completed"] + stats["in_progress"]
        stats["not_started"] = stats["total"] - total_with_progress
        stats["completion_percentage"] = (stats["completed"] / stats["total"]) * 100

        return stats

    # ===== Validation Operations =====

    def record_validation_attempt(
        self,
        exercise_id: str,
        cluster_id: str,
        attempt_number: int,
        passed: bool,
        checks: List[Dict[str, Any]],
    ) -> None:
        """Record a validation attempt."""
        cursor = self.conn.cursor()
        cursor.execute(
            """
            INSERT INTO validation_attempts
                (exercise_id, cluster_id, attempt_number, passed, checks_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (exercise_id, cluster_id, attempt_number, passed, json.dumps(checks)),
        )

        # Update validation attempt count
        cursor.execute(
            """
            UPDATE exercise_progress
            SET validation_attempts = validation_attempts + 1
            WHERE exercise_id = ? AND status = 'in_progress'
            """,
            (exercise_id,),
        )

        self.conn.commit()
        logger.info(
            "validation_attempt_recorded",
            exercise_id=exercise_id,
            attempt=attempt_number,
            passed=passed,
        )

    def get_validation_attempts(self, exercise_id: str) -> List[Dict[str, Any]]:
        """Get all validation attempts for an exercise."""
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT * FROM validation_attempts
            WHERE exercise_id = ?
            ORDER BY attempted_at DESC
            """,
            (exercise_id,),
        )
        return [dict(row) for row in cursor.fetchall()]

    # ===== Cost Tracking =====

    def get_cost_summary(self) -> Dict[str, Any]:
        """Get cost summary for all clusters."""
        cursor = self.conn.cursor()

        # Total estimated cost
        cursor.execute("SELECT SUM(estimated_cost) as total FROM clusters")
        total = cursor.fetchone()["total"] or 0.0

        # Active clusters
        cursor.execute(
            "SELECT COUNT(*) as count FROM clusters WHERE deleted_at IS NULL"
        )
        active_count = cursor.fetchone()["count"]

        # Hourly burn rate
        cursor.execute(
            """
            SELECT SUM(hourly_rate) as burn_rate
            FROM clusters
            WHERE deleted_at IS NULL
            """
        )
        burn_rate = cursor.fetchone()["burn_rate"] or 0.0

        return {
            "total_spent": total,
            "active_clusters": active_count,
            "hourly_burn_rate": burn_rate,
        }

    def close(self):
        """Close database connection."""
        self.conn.close()


# Global state manager instance
_state_manager = None


def get_state_manager() -> StateManager:
    """Get global state manager instance."""
    global _state_manager
    if _state_manager is None:
        _state_manager = StateManager()
    return _state_manager
