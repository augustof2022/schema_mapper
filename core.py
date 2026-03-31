"""
core.py — DuckDB Processing Engine
Part of: Schema Mapper & Data Transformer

Handles:
- File ingestion (CSV, Excel, Parquet, SQLite)
- Encoding detection and UTF-8 pre-conversion
- Schema extraction from source and sample files
- Auto-mapping (exact + fuzzy) of source -> target columns
- Transformation pipeline via DuckDB SQL
- Export to CSV, Excel, Parquet, SQL INSERT
"""

import duckdb
import pandas as pd
import json
import tempfile
import shutil
from datetime import datetime
from pathlib import Path
from thefuzz import fuzz

from audit import AuditTrail
from transformers import build_sql_expression


# ════════════════════════════════════════════════════════════
# CONFIG
# ════════════════════════════════════════════════════════════

SUPPORTED_FORMATS = ("csv", "xlsx", "xls", "parquet", "db", "sqlite")
DEFAULT_ENCODING = "utf-8"
FALLBACK_ENCODINGS = ["utf-8", "cp1252", "latin-1", "utf-16"]


# ════════════════════════════════════════════════════════════
# ENCODING HELPERS
# ════════════════════════════════════════════════════════════

def detect_and_convert_encoding(filepath, target_encoding="utf-8"):
    """
    Try reading a file with multiple encodings.
    If it's not UTF-8, create a temp UTF-8 copy and return its path.

    Returns:
        (usable_path, detected_encoding, was_converted)
    """
    path = Path(filepath)
    for enc in FALLBACK_ENCODINGS:
        try:
            with open(path, "r", encoding=enc) as f:
                f.read(4096)  # Test read
            if enc == target_encoding:
                return str(path), enc, False
            # Convert to UTF-8 temp file
            tmp = Path(tempfile.mktemp(suffix=path.suffix))
            with open(path, "r", encoding=enc) as src, \
                 open(tmp, "w", encoding=target_encoding) as dst:
                shutil.copyfileobj(src, dst)
            print(f"  [ENCODING] Converted {enc} -> {target_encoding}: {tmp.name}")
            return str(tmp), enc, True
        except (UnicodeDecodeError, UnicodeError):
            continue
    raise ValueError(f"Cannot detect encoding for {filepath}. Tried: {FALLBACK_ENCODINGS}")


# ════════════════════════════════════════════════════════════
# FILE INGESTION
# ════════════════════════════════════════════════════════════

def detect_file_type(filepath):
    """Detect file type from extension."""
    ext = Path(filepath).suffix.lower().lstrip(".")
    if ext in ("xlsx", "xls"):
        return "excel"
    elif ext == "parquet":
        return "parquet"
    elif ext in ("db", "sqlite", "sqlite3"):
        return "sqlite"
    elif ext == "csv":
        return "csv"
    else:
        return "csv"  # Default fallback


def load_source(filepath, file_type=None, sheet_name=None, table_name=None):
    """
    Load a source file into a pandas DataFrame via DuckDB.

    Args:
        filepath:   Path to the source file.
        file_type:  'csv', 'excel', 'parquet', 'sqlite'. Auto-detected if None.
        sheet_name: For Excel files, which sheet to load.
        table_name: For SQLite files, which table to load.

    Returns:
        (DataFrame, metadata_dict)
    """
    path = Path(filepath)
    if not path.exists():
        raise FileNotFoundError(f"Source file not found: {path}")

    ft = file_type or detect_file_type(filepath)
    con = duckdb.connect()
    metadata = {
        "file_name": path.name,
        "file_type": ft,
        "file_size_mb": round(path.stat().st_size / (1024 * 1024), 2),
    }

    try:
        if ft == "csv":
            usable_path, encoding, converted = detect_and_convert_encoding(filepath)
            metadata["encoding"] = encoding
            metadata["encoding_converted"] = converted
            df = con.execute(f"SELECT * FROM read_csv_auto('{usable_path}')").fetchdf()

        elif ft == "excel":
            # DuckDB doesn't natively read Excel — use pandas
            if sheet_name:
                df = pd.read_excel(filepath, sheet_name=sheet_name)
            else:
                df = pd.read_excel(filepath)
            metadata["sheet_name"] = sheet_name or "(default)"

        elif ft == "parquet":
            df = con.execute(f"SELECT * FROM read_parquet('{filepath}')").fetchdf()

        elif ft == "sqlite":
            if not table_name:
                # List available tables
                tables = con.execute(
                    f"SELECT name FROM sqlite_scan('{filepath}', 'sqlite_master') "
                    f"WHERE type='table'"
                ).fetchdf()["name"].tolist()
                if not tables:
                    raise ValueError(f"No tables found in {filepath}")
                table_name = tables[0]
                metadata["available_tables"] = tables
            df = con.execute(
                f"SELECT * FROM sqlite_scan('{filepath}', '{table_name}')"
            ).fetchdf()
            metadata["table_name"] = table_name

        else:
            raise ValueError(f"Unsupported file type: {ft}")

    finally:
        con.close()

    metadata["row_count"] = len(df)
    metadata["column_count"] = len(df.columns)
    metadata["columns"] = list(df.columns)
    print(f"  [LOAD] {metadata['file_name']}: {metadata['row_count']:,} rows, {metadata['column_count']} columns")
    return df, metadata


def get_excel_sheet_names(filepath):
    """Return list of sheet names in an Excel file."""
    import openpyxl
    wb = openpyxl.load_workbook(filepath, read_only=True)
    names = wb.sheetnames
    wb.close()
    return names


def get_sqlite_table_names(filepath):
    """Return list of table names in a SQLite database file."""
    con = duckdb.connect()
    try:
        tables = con.execute(
            f"SELECT name FROM sqlite_scan('{filepath}', 'sqlite_master') WHERE type='table'"
        ).fetchdf()["name"].tolist()
    finally:
        con.close()
    return tables


# ════════════════════════════════════════════════════════════
# SCHEMA EXTRACTION
# ════════════════════════════════════════════════════════════

def extract_schema_from_df(df, name="source"):
    """
    Extract a schema definition from a DataFrame.

    Returns:
        Schema dict: {"name": str, "columns": [{"name", "type", "position", "nullable"}, ...]}
    """
    def infer_type(dtype):
        d = str(dtype).lower()
        if "int" in d:
            return "integer"
        elif "float" in d or "double" in d:
            return "float"
        elif "bool" in d:
            return "boolean"
        elif "datetime" in d or "date" in d:
            return "date"
        return "text"

    columns = []
    for i, col in enumerate(df.columns):
        columns.append({
            "name": col,
            "type": infer_type(df[col].dtype),
            "position": i,
            "nullable": bool(df[col].isnull().any()),
        })
    return {"name": name, "columns": columns}


def save_schema(schema, schemas_dir="schemas"):
    """Save a schema definition to a JSON file."""
    path = Path(schemas_dir)
    path.mkdir(parents=True, exist_ok=True)
    filename = f"{schema['name']}.json"
    filepath = path / filename
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(schema, f, indent=2, ensure_ascii=False)
    print(f"  [SCHEMA] Saved: {filepath}")
    return filepath


def load_schema(filepath):
    """Load a schema definition from a JSON file."""
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


def list_saved_schemas(schemas_dir="schemas"):
    """List all saved schema JSON files."""
    path = Path(schemas_dir)
    if not path.exists():
        return []
    return sorted([f.stem for f in path.glob("*.json")])


# ════════════════════════════════════════════════════════════
# COLUMN AUTO-MAPPING
# ════════════════════════════════════════════════════════════

def auto_map_columns(source_columns, target_columns, fuzzy_threshold=75):
    """
    Auto-map source columns to target columns using exact + fuzzy matching.

    Args:
        source_columns:  List of source column names.
        target_columns:  List of target column names.
        fuzzy_threshold: Minimum fuzzy score to suggest a match (0-100).

    Returns:
        dict:
        {
            "mappings": [
                {
                    "target": str,
                    "source": str or None,
                    "match_type": "exact" | "fuzzy" | "unmatched",
                    "confidence": int (0-100),
                },
                ...
            ],
            "unmapped_source": [str, ...],  # Source cols not mapped to any target
        }
    """
    source_set = set(source_columns)
    used_sources = set()
    mappings = []

    for target in target_columns:
        # Try exact match (case-insensitive)
        exact = None
        for src in source_columns:
            if src.lower() == target.lower() and src not in used_sources:
                exact = src
                break

        if exact:
            mappings.append({
                "target": target,
                "source": exact,
                "match_type": "exact",
                "confidence": 100,
            })
            used_sources.add(exact)
            continue

        # Try fuzzy match
        best_score = 0
        best_source = None
        for src in source_columns:
            if src in used_sources:
                continue
            score = max(
                fuzz.ratio(src.lower(), target.lower()),
                fuzz.token_sort_ratio(src.lower(), target.lower()),
            )
            if score > best_score:
                best_score = score
                best_source = src

        if best_score >= fuzzy_threshold and best_source:
            mappings.append({
                "target": target,
                "source": best_source,
                "match_type": "fuzzy",
                "confidence": best_score,
            })
            used_sources.add(best_source)
        else:
            mappings.append({
                "target": target,
                "source": None,
                "match_type": "unmatched",
                "confidence": 0,
            })

    unmapped = [s for s in source_columns if s not in used_sources]
    return {"mappings": mappings, "unmapped_source": unmapped}


# ════════════════════════════════════════════════════════════
# MAPPING PERSISTENCE
# ════════════════════════════════════════════════════════════

def save_mapping(mapping_config, name, mappings_dir="mappings"):
    """Save a mapping configuration to JSON."""
    path = Path(mappings_dir)
    path.mkdir(parents=True, exist_ok=True)
    filepath = path / f"{name}.json"
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(mapping_config, f, indent=2, ensure_ascii=False)
    print(f"  [MAPPING] Saved: {filepath}")
    return filepath


def load_mapping(filepath):
    """Load a mapping configuration from JSON."""
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


def list_saved_mappings(mappings_dir="mappings"):
    """List all saved mapping JSON files."""
    path = Path(mappings_dir)
    if not path.exists():
        return []
    return sorted([f.stem for f in path.glob("*.json")])


# ════════════════════════════════════════════════════════════
# TRANSFORMATION PIPELINE
# ════════════════════════════════════════════════════════════

def apply_transformations(source_df, mapping_config, transforms_config, audit_trail=None):
    """
    Apply column mapping and value transformations via DuckDB SQL.

    Args:
        source_df:         Source pandas DataFrame.
        mapping_config:    List of {"target": str, "source": str | None, "default": any}.
        transforms_config: Dict of {target_column: [transform_rule, ...]}.
                           Each rule: {"type": str, ...params}.
        audit_trail:       Optional AuditTrail instance for logging.

    Returns:
        Transformed pandas DataFrame with target column names and order.
    """
    con = duckdb.connect()
    con.register("source_data", source_df)

    select_exprs = []

    for mapping in mapping_config:
        target_col = mapping["target"]
        source_col = mapping.get("source")
        default_val = mapping.get("default")

        if source_col and source_col in source_df.columns:
            # Start with the source column reference
            expr = f'"source_data"."{source_col}"'

            # Apply chained transformations if any
            col_transforms = transforms_config.get(target_col, [])
            for t_rule in col_transforms:
                t_type = t_rule.get("type", "")
                t_params = {k: v for k, v in t_rule.items() if k != "type"}
                expr = build_sql_expression(expr, t_type, **t_params)

                # Audit logging (row-level done below after SQL execution)

            select_exprs.append(f'{expr} AS "{target_col}"')
        elif default_val is not None:
            # No source column — use default value
            if isinstance(default_val, str):
                escaped = default_val.replace("'", "''")
                select_exprs.append(f"'{escaped}' AS \"{target_col}\"")
            else:
                select_exprs.append(f"{default_val} AS \"{target_col}\"")
        else:
            # No source, no default — NULL
            select_exprs.append(f'NULL AS "{target_col}"')

    # Build and execute the transformation SQL
    select_clause = ",\n    ".join(select_exprs)
    sql = f"SELECT\n    {select_clause}\nFROM source_data"

    try:
        result_df = con.execute(sql).fetchdf()
    except Exception as e:
        print(f"  [ERROR] Transformation SQL failed: {e}")
        print(f"  [SQL]\n{sql}")
        raise
    finally:
        con.close()

    # Audit trail: log transformations per row (if audit enabled and not summary-only)
    if audit_trail and audit_trail.level != "summary_only":
        for mapping in mapping_config:
            target_col = mapping["target"]
            source_col = mapping.get("source")
            col_transforms = transforms_config.get(target_col, [])
            if source_col and source_col in source_df.columns and col_transforms:
                for i in range(len(source_df)):
                    original = source_df[source_col].iloc[i]
                    transformed = result_df[target_col].iloc[i]
                    rule_desc = " -> ".join(t.get("type", "?") for t in col_transforms)
                    audit_trail.log(
                        row_index=i,
                        source_column=source_col,
                        target_column=target_col,
                        original_value=original,
                        transformed_value=transformed,
                        transformation_rule=rule_desc,
                        transformation_type=col_transforms[0].get("type", "unknown"),
                    )
    elif audit_trail and audit_trail.level == "summary_only":
        # Just log summary counts
        for mapping in mapping_config:
            target_col = mapping["target"]
            source_col = mapping.get("source")
            col_transforms = transforms_config.get(target_col, [])
            if source_col and col_transforms:
                for i in range(len(source_df)):
                    audit_trail.log(
                        row_index=i,
                        source_column=source_col,
                        target_column=target_col,
                        original_value=source_df[source_col].iloc[i],
                        transformed_value=result_df[target_col].iloc[i],
                        transformation_rule=col_transforms[0].get("type", "?"),
                        transformation_type=col_transforms[0].get("type", "unknown"),
                    )

    print(f"  [TRANSFORM] Complete: {len(result_df):,} rows, {len(result_df.columns)} columns")
    return result_df


# ════════════════════════════════════════════════════════════
# EXPORT
# ════════════════════════════════════════════════════════════

def export_output(df, output_path, fmt="csv"):
    """
    Export transformed DataFrame to the specified format.

    Args:
        df:          pandas DataFrame to export.
        output_path: Full path for the output file.
        fmt:         'csv', 'excel', 'parquet', 'sql_insert'.

    Returns:
        Path to the created file.
    """
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    if fmt == "csv":
        df.to_csv(path, index=False, encoding="utf-8")
    elif fmt in ("excel", "xlsx"):
        path = path.with_suffix(".xlsx")
        df.to_excel(path, index=False, engine="openpyxl")
    elif fmt == "parquet":
        path = path.with_suffix(".parquet")
        df.to_parquet(path, index=False)
    elif fmt == "sql_insert":
        path = path.with_suffix(".sql")
        table_name = path.stem
        lines = []
        for _, row in df.iterrows():
            values = []
            for v in row:
                if pd.isna(v):
                    values.append("NULL")
                elif isinstance(v, str):
                    values.append(f"'{v.replace(chr(39), chr(39)+chr(39))}'")
                else:
                    values.append(str(v))
            vals_str = ", ".join(values)
            lines.append(f"INSERT INTO {table_name} VALUES ({vals_str});")
        path.write_text("\n".join(lines), encoding="utf-8")
    else:
        raise ValueError(f"Unsupported export format: {fmt}")

    size_kb = round(path.stat().st_size / 1024, 1)
    print(f"  [EXPORT] {path.name} ({size_kb} KB, {len(df):,} rows)")
    return path


def generate_output_filename(target_name, fmt="csv"):
    """Generate a timestamped output filename."""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    ext = {"csv": "csv", "excel": "xlsx", "xlsx": "xlsx", "parquet": "parquet", "sql_insert": "sql"}.get(fmt, "csv")
    return f"{target_name}_transformed_{ts}.{ext}"