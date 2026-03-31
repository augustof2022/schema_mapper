# ════════════════════════════════════════════════════════════
# 01_setup.py — Schema Mapper & Data Transformer
# Creates project folder structure and empty module files
# ════════════════════════════════════════════════════════════

from pathlib import Path

# ── CONFIG ──────────────────────────────────────────────────
PROJECT_DIR = Path(__file__).parent  # C:\PythonScripts\apps\schema_mapper\
# ────────────────────────────────────────────────────────────

# Folders to create
folders = [
    PROJECT_DIR / "schemas",
    PROJECT_DIR / "mappings",
    PROJECT_DIR / "input",
    PROJECT_DIR / "output",
    PROJECT_DIR / "audit",
    PROJECT_DIR / "logs",
]

# Module files to create (empty stubs with docstrings)
module_stubs = {
    "app.py": '"""Schema Mapper & Data Transformer — Streamlit UI."""\n\nimport streamlit as st\n\nst.set_page_config(page_title="Schema Mapper", page_icon="🔀", layout="wide")\nst.title("🔀 Schema Mapper & Data Transformer")\nst.info("App scaffold ready. Build out tabs and logic here.")\n',
    "core.py": '"""Core processing engine — DuckDB-powered ingestion, mapping, transformation, export."""\n\nimport duckdb\nimport pandas as pd\nfrom pathlib import Path\n\n\ndef load_source(file_path: str, file_type: str = "csv") -> pd.DataFrame:\n    """Load a source file into a DuckDB relation and return as DataFrame."""\n    con = duckdb.connect()\n    # TODO: Implement per-format loading (CSV, Excel, Parquet, SQLite)\n    raise NotImplementedError("Implement source loading")\n\n\ndef load_target_schema(file_path: str = None, manual_config: dict = None) -> dict:\n    """Load or build a target schema definition."""\n    # TODO: Implement schema extraction from sample file or manual config\n    raise NotImplementedError("Implement schema loading")\n\n\ndef auto_map_columns(source_columns: list, target_columns: list) -> dict:\n    """Auto-map source to target columns using exact + fuzzy matching."""\n    # TODO: Implement exact match, then fuzzy match with thefuzz\n    raise NotImplementedError("Implement auto-mapping")\n\n\ndef apply_transformations(df: pd.DataFrame, mapping: dict, transforms: dict) -> pd.DataFrame:\n    """Apply column mapping and value transformations via DuckDB SQL."""\n    # TODO: Implement transformation pipeline\n    raise NotImplementedError("Implement transformations")\n\n\ndef export_output(df: pd.DataFrame, output_path: str, fmt: str = "csv"):\n    """Export transformed DataFrame to the specified format."""\n    # TODO: Implement export (CSV, Excel, Parquet, SQL INSERT)\n    raise NotImplementedError("Implement export")\n',
    "transformers.py": '"""Value transformation functions — type cast, value map, string ops, date parse, etc."""\n\n\ndef type_cast(value, target_type: str):\n    """Cast a value to the specified target type."""\n    # TODO: Implement type casting\n    raise NotImplementedError\n\n\ndef value_map(value, mapping: dict):\n    """Map a value using a lookup dictionary."""\n    return mapping.get(value, value)\n\n\ndef string_transform(value: str, operation: str, **kwargs) -> str:\n    """Apply string transformations: UPPER, LOWER, TRIM, REPLACE, etc."""\n    # TODO: Implement string operations\n    raise NotImplementedError\n\n\ndef date_reformat(value: str, source_fmt: str, target_fmt: str) -> str:\n    """Parse a date string and reformat it."""\n    # TODO: Implement date reformatting\n    raise NotImplementedError\n\n\ndef null_handler(value, default, strategy: str = "replace"):\n    """Handle null/missing values with a default or strategy."""\n    if value is None or (isinstance(value, float) and str(value) == "nan"):\n        return default\n    return value\n\n\ndef conditional_transform(value, rules: list):\n    """Apply IF/CASE logic based on a list of condition-action rules."""\n    # TODO: Implement conditional evaluation\n    raise NotImplementedError\n',
    "validators.py": '"""Schema and data validation logic — ISA quality gates."""\n\nimport pandas as pd\nfrom datetime import datetime\n\n\ndef validate_column_names(output_cols: list, target_cols: list) -> dict:\n    """Check if output column names exactly match target (case-sensitive)."""\n    matched = [o == t for o, t in zip(output_cols, target_cols)]\n    return {"pass": all(matched), "matched": sum(matched), "total": len(target_cols)}\n\n\ndef validate_column_order(output_cols: list, target_cols: list) -> dict:\n    """Check if columns are in the correct positional order."""\n    return {"pass": output_cols == target_cols}\n\n\ndef validate_data_types(df: pd.DataFrame, target_types: dict) -> dict:\n    """Check if each column\'s actual type matches the target type."""\n    # TODO: Implement type validation\n    raise NotImplementedError\n\n\ndef validate_nulls(df: pd.DataFrame, non_nullable: list) -> dict:\n    """Check for null values in non-nullable columns."""\n    violations = {}\n    for col in non_nullable:\n        null_count = df[col].isnull().sum()\n        if null_count > 0:\n            violations[col] = int(null_count)\n    return {"pass": len(violations) == 0, "violations": violations}\n\n\ndef validate_row_count(input_count: int, output_count: int) -> dict:\n    """Reconcile input vs output row counts."""\n    return {"pass": input_count == output_count, "input": input_count, "output": output_count}\n\n\ndef generate_validation_report(results: dict, source_file: str, target_name: str) -> str:\n    """Generate the ISA-format validation report string."""\n    # TODO: Implement full report generation\n    raise NotImplementedError\n',
    "diff_viewer.py": '"""Schema diff comparison engine — detect added, removed, renamed, type-changed columns."""\n\nfrom thefuzz import fuzz\n\n\ndef compare_schemas(old_schema: dict, new_schema: dict, rename_threshold: int = 80) -> dict:\n    """\n    Compare two schema definitions and return a structured diff.\n    Each schema is a dict: {"columns": [{"name": str, "type": str, "position": int, "nullable": bool}, ...]}\n    """\n    # TODO: Implement column-by-column comparison\n    # Detect: added, removed, renamed (fuzzy), type changed, reordered, unchanged\n    raise NotImplementedError\n\n\ndef assess_mapping_impact(diff: dict, existing_mapping: dict) -> list:\n    """Given a schema diff and an existing mapping config, identify which mappings break."""\n    # TODO: Implement impact analysis\n    raise NotImplementedError\n\n\ndef generate_diff_report(diff: dict, old_name: str, new_name: str) -> str:\n    """Generate a formatted schema diff report string."""\n    # TODO: Implement diff report generation\n    raise NotImplementedError\n',
    "audit.py": '"""Audit trail logger — tracks every transformation applied to every row."""\n\nimport csv\nimport json\nfrom datetime import datetime\nfrom pathlib import Path\n\n\nclass AuditTrail:\n    """Collects transformation events and exports them as CSV/JSON."""\n\n    def __init__(self, audit_dir: str = "audit", level: str = "changes_only"):\n        """\n        Initialize the audit trail.\n        level: "full" | "changes_only" | "summary_only"\n        """\n        self.audit_dir = Path(audit_dir)\n        self.audit_dir.mkdir(parents=True, exist_ok=True)\n        self.level = level\n        self.events = []\n\n    def log(self, row_index: int, source_column: str, target_column: str,\n            original_value, transformed_value, transformation_rule: str,\n            transformation_type: str):\n        """Log a single transformation event."""\n        if self.level == "changes_only" and original_value == transformed_value:\n            return  # Skip unchanged values\n        self.events.append({\n            "row_index": row_index,\n            "source_column": source_column,\n            "target_column": target_column,\n            "original_value": str(original_value),\n            "transformed_value": str(transformed_value),\n            "transformation_rule": transformation_rule,\n            "transformation_type": transformation_type,\n            "timestamp": datetime.now().isoformat(),\n        })\n\n    def export_csv(self, target_schema_name: str) -> Path:\n        """Export audit trail to CSV."""\n        ts = datetime.now().strftime("%Y%m%d_%H%M%S")\n        path = self.audit_dir / f"audit_{target_schema_name}_{ts}.csv"\n        if not self.events:\n            return path\n        with open(path, "w", newline="", encoding="utf-8") as f:\n            writer = csv.DictWriter(f, fieldnames=self.events[0].keys())\n            writer.writeheader()\n            writer.writerows(self.events)\n        return path\n\n    def export_json(self, target_schema_name: str) -> Path:\n        """Export audit trail to JSON."""\n        ts = datetime.now().strftime("%Y%m%d_%H%M%S")\n        path = self.audit_dir / f"audit_{target_schema_name}_{ts}.json"\n        with open(path, "w", encoding="utf-8") as f:\n            json.dump(self.events, f, indent=2, ensure_ascii=False)\n        return path\n\n    def summary(self) -> dict:\n        """Generate summary statistics of the audit trail."""\n        if not self.events:\n            return {"total_transformations": 0}\n        cols = {}\n        for e in self.events:\n            key = f"{e[\"source_column\"]} → {e[\"target_column\"]}"\n            if key not in cols:\n                cols[key] = {"type": e["transformation_type"], "count": 0}\n            cols[key]["count"] += 1\n        return {\n            "total_transformations": len(self.events),\n            "rows_affected": len(set(e["row_index"] for e in self.events)),\n            "columns_transformed": len(cols),\n            "per_column": cols,\n        }\n',
}

print("═" * 60)
print("  SCHEMA MAPPER — PROJECT SETUP")
print("═" * 60)

# Create folders
for folder in folders:
    folder.mkdir(parents=True, exist_ok=True)
    print(f"  📁 Created: {folder.relative_to(PROJECT_DIR)}")

print()

# Create module stubs
for filename, content in module_stubs.items():
    filepath = PROJECT_DIR / filename
    if filepath.exists():
        print(f"  ⏭️  Skipped (exists): {filename}")
    else:
        filepath.write_text(content, encoding="utf-8")
        print(f"  📄 Created: {filename}")

print()
print("═" * 60)
print("  ✅ Project scaffold ready!")
print(f"  📂 Location: {PROJECT_DIR}")
print()
print("  Next steps:")
print("  1. pip install streamlit duckdb pandas openpyxl thefuzz")
print("  2. Drop source files into input/")
print("  3. streamlit run app.py")
print("═" * 60)