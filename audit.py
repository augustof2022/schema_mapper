"""
audit.py — Audit Trail Logger
Part of: Schema Mapper & Data Transformer

Tracks every transformation applied to every row.
Supports three granularity levels: full, changes_only, summary_only.
Exports to CSV and JSON in the audit/ folder.
"""

import csv
import json
from datetime import datetime
from pathlib import Path
from collections import defaultdict


class AuditTrail:
    """Collects transformation events and exports them as CSV/JSON."""

    LEVELS = ("full", "changes_only", "summary_only")

    def __init__(self, audit_dir="audit", level="changes_only"):
        """
        Initialize the audit trail.

        Args:
            audit_dir: Folder to save audit log files.
            level:
                - "full"         — log every row × every column transformation
                - "changes_only" — only log rows where value actually changed (default)
                - "summary_only" — aggregate counts only, no row-level detail
        """
        if level not in self.LEVELS:
            raise ValueError(f"Invalid audit level '{level}'. Choose from {self.LEVELS}")
        self.audit_dir = Path(audit_dir)
        self.audit_dir.mkdir(parents=True, exist_ok=True)
        self.level = level
        self.events = []
        # Used only in summary_only mode
        self._summary_counts = defaultdict(lambda: {"type": "", "count": 0, "changed": 0})

    # ── LOGGING ─────────────────────────────────────────────

    def log(self, row_index, source_column, target_column,
            original_value, transformed_value,
            transformation_rule, transformation_type):
        """
        Log a single transformation event.

        Args:
            row_index:            Row number in the source data.
            source_column:        Original column name from source.
            target_column:        Mapped target column name.
            original_value:       Value before transformation.
            transformed_value:    Value after transformation.
            transformation_rule:  Human-readable rule description.
            transformation_type:  Category (type_cast, value_map, string, date, null, etc.)
        """
        changed = str(original_value) != str(transformed_value)

        # ── Summary mode: track counts only, no row-level storage ──
        if self.level == "summary_only":
            key = f"{source_column} -> {target_column}"
            self._summary_counts[key]["type"] = transformation_type
            self._summary_counts[key]["count"] += 1
            if changed:
                self._summary_counts[key]["changed"] += 1
            return

        # ── Changes-only mode: skip rows where nothing changed ──
        if self.level == "changes_only" and not changed:
            return

        # ── Full mode OR changes_only with actual change ──
        self.events.append({
            "row_index": row_index,
            "source_column": source_column,
            "target_column": target_column,
            "original_value": str(original_value),
            "transformed_value": str(transformed_value),
            "transformation_rule": transformation_rule,
            "transformation_type": transformation_type,
            "value_changed": changed,
            "timestamp": datetime.now().isoformat(),
        })

    def log_batch(self, events_list):
        """
        Log a batch of transformation events at once.

        Args:
            events_list: List of dicts, each with keys:
                row_index, source_column, target_column,
                original_value, transformed_value,
                transformation_rule, transformation_type
        """
        for event in events_list:
            self.log(**event)

    # ── EXPORT ──────────────────────────────────────────────

    def export_csv(self, target_schema_name):
        """Export audit trail to CSV. Returns the file path."""
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = self.audit_dir / f"audit_{target_schema_name}_{ts}.csv"
        if not self.events:
            # Write empty file with headers only
            headers = [
                "row_index", "source_column", "target_column",
                "original_value", "transformed_value",
                "transformation_rule", "transformation_type",
                "value_changed", "timestamp"
            ]
            with open(path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(headers)
            return path
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=self.events[0].keys())
            writer.writeheader()
            writer.writerows(self.events)
        print(f"  [AUDIT] CSV exported: {path}")
        return path

    def export_json(self, target_schema_name):
        """Export audit trail to JSON. Returns the file path."""
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = self.audit_dir / f"audit_{target_schema_name}_{ts}.json"
        payload = {
            "metadata": {
                "target_schema": target_schema_name,
                "export_time": datetime.now().isoformat(),
                "audit_level": self.level,
                "total_events": len(self.events),
            },
            "events": self.events,
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        print(f"  [AUDIT] JSON exported: {path}")
        return path

    # ── SUMMARY & REPORTING ─────────────────────────────────

    def summary(self):
        """Generate summary statistics of the audit trail."""
        if self.level == "summary_only":
            total = sum(v["count"] for v in self._summary_counts.values())
            total_changed = sum(v["changed"] for v in self._summary_counts.values())
            return {
                "total_transformations": total,
                "total_changed": total_changed,
                "columns_transformed": len(self._summary_counts),
                "per_column": dict(self._summary_counts),
            }

        if not self.events:
            return {"total_transformations": 0, "rows_affected": 0, "columns_transformed": 0, "per_column": {}}

        cols = {}
        for e in self.events:
            key = f"{e['source_column']} -> {e['target_column']}"
            if key not in cols:
                cols[key] = {"type": e["transformation_type"], "count": 0, "changed": 0}
            cols[key]["count"] += 1
            if e.get("value_changed"):
                cols[key]["changed"] += 1

        return {
            "total_transformations": len(self.events),
            "rows_affected": len(set(e["row_index"] for e in self.events)),
            "columns_transformed": len(cols),
            "per_column": cols,
        }

    def generate_report(self, source_file="", target_name=""):
        """
        Generate the ISA-format audit summary report string.
        Suitable for console output and saving to .txt file.
        """
        s = self.summary()
        lines = []
        lines.append("=" * 62)
        lines.append("  AUDIT TRAIL SUMMARY -- Schema Mapper Run")
        lines.append(f"  Run: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append(f"  Source: {source_file}")
        lines.append(f"  Target: {target_name}")
        lines.append(f"  Audit level: {self.level}")
        lines.append("=" * 62)
        lines.append("")
        lines.append("  TRANSFORMATIONS APPLIED")
        lines.append(f"    Total transformations:    {s.get('total_transformations', 0):,}")
        if "rows_affected" in s:
            lines.append(f"    Rows affected:            {s['rows_affected']:,}")
        lines.append(f"    Columns transformed:      {s.get('columns_transformed', 0)}")
        lines.append("")
        lines.append("  PER-COLUMN BREAKDOWN")
        for col_key, info in s.get("per_column", {}).items():
            t = info.get("type", "?")
            c = info.get("count", 0)
            ch = info.get("changed", 0)
            lines.append(f"    {col_key:<40} {t:<16} {c:>6,} applied, {ch:>6,} changed")
        lines.append("")
        lines.append("=" * 62)
        return "\n".join(lines)

    def save_report(self, source_file, target_name, output_dir="output"):
        """Save the audit summary report to a .txt file."""
        report = self.generate_report(source_file, target_name)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = Path(output_dir) / f"audit_report_{ts}.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(report, encoding="utf-8")
        print(report)
        print(f"\n  [AUDIT] Report saved: {path}")
        return path

    # ── HISTORY ─────────────────────────────────────────────

    def list_past_audits(self):
        """List all past audit files in the audit directory."""
        files = sorted(self.audit_dir.glob("audit_*.*"), reverse=True)
        return [
            {
                "filename": f.name,
                "path": str(f),
                "size_kb": round(f.stat().st_size / 1024, 1),
                "modified": datetime.fromtimestamp(f.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
            }
            for f in files
        ]

    def load_past_audit(self, filepath):
        """Load a past audit JSON file and return its events."""
        path = Path(filepath)
        if not path.exists():
            raise FileNotFoundError(f"Audit file not found: {path}")
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and "events" in data:
            return data["events"]
        return data  # Legacy format: list of events directly

    # ── RESET ───────────────────────────────────────────────

    def reset(self):
        """Clear all events and counters for a fresh run."""
        self.events = []
        self._summary_counts = defaultdict(lambda: {"type": "", "count": 0, "changed": 0})