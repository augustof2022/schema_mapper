"""
validators.py — Schema & Data Validation Logic
Part of: Schema Mapper & Data Transformer

ISA-grade quality gates applied before export.
Validates column names, order, data types, null constraints,
value validity, row integrity, duplicates, and sample comparison.
"""

import pandas as pd
import duckdb
from datetime import datetime
from pathlib import Path


# ════════════════════════════════════════════════════════════
# INDIVIDUAL VALIDATION CHECKS
# ════════════════════════════════════════════════════════════

def validate_column_names(output_cols, target_cols):
    """
    Check if output column names exactly match target (case-sensitive).

    Returns:
        dict with 'pass', 'matched', 'total', 'mismatches' (list of details).
    """
    mismatches = []
    matched = 0
    for i, (out, tgt) in enumerate(zip(output_cols, target_cols)):
        if out == tgt:
            matched += 1
        else:
            mismatches.append({"position": i, "output": out, "expected": tgt})

    # Check for extra or missing columns
    if len(output_cols) > len(target_cols):
        for i in range(len(target_cols), len(output_cols)):
            mismatches.append({"position": i, "output": output_cols[i], "expected": "[MISSING IN TARGET]"})
    elif len(target_cols) > len(output_cols):
        for i in range(len(output_cols), len(target_cols)):
            mismatches.append({"position": i, "output": "[MISSING IN OUTPUT]", "expected": target_cols[i]})

    return {
        "pass": len(mismatches) == 0,
        "matched": matched,
        "total": len(target_cols),
        "mismatches": mismatches,
    }


def validate_column_order(output_cols, target_cols):
    """
    Check if columns are in the correct positional order.

    Returns:
        dict with 'pass' and 'details'.
    """
    out_of_order = []
    for i, (out, tgt) in enumerate(zip(output_cols, target_cols)):
        if out != tgt:
            out_of_order.append({"position": i, "output": out, "expected": tgt})
    return {
        "pass": output_cols == target_cols,
        "out_of_order": out_of_order,
    }


def validate_data_types(df, target_types):
    """
    Check if each column's actual type matches the target type.

    Args:
        df:           pandas DataFrame of the output data.
        target_types: dict of {column_name: expected_type_string}.
                      Types: 'text', 'integer', 'float', 'boolean', 'date'.

    Returns:
        dict with 'pass', 'matched', 'total', 'mismatches'.
    """
    # Map pandas dtypes to simplified type names
    def simplify_dtype(dtype):
        dtype_str = str(dtype).lower()
        if "int" in dtype_str:
            return "integer"
        elif "float" in dtype_str or "double" in dtype_str:
            return "float"
        elif "bool" in dtype_str:
            return "boolean"
        elif "datetime" in dtype_str or "date" in dtype_str:
            return "date"
        else:
            return "text"

    # Map target type aliases to canonical names
    def canonical_type(t):
        t = t.lower().strip()
        if t in ("text", "string", "varchar", "char"):
            return "text"
        elif t in ("integer", "int", "bigint", "smallint"):
            return "integer"
        elif t in ("float", "double", "decimal", "numeric", "real"):
            return "float"
        elif t in ("boolean", "bool"):
            return "boolean"
        elif t in ("date", "timestamp", "datetime"):
            return "date"
        return t

    mismatches = []
    matched = 0

    for col, expected in target_types.items():
        if col not in df.columns:
            mismatches.append({"column": col, "actual": "[MISSING]", "expected": expected})
            continue
        actual = simplify_dtype(df[col].dtype)
        expected_canonical = canonical_type(expected)
        if actual == expected_canonical:
            matched += 1
        else:
            mismatches.append({"column": col, "actual": actual, "expected": expected_canonical})

    return {
        "pass": len(mismatches) == 0,
        "matched": matched,
        "total": len(target_types),
        "mismatches": mismatches,
    }


def validate_nulls(df, non_nullable_columns):
    """
    Check for null/missing values in non-nullable columns.

    Args:
        df:                   pandas DataFrame.
        non_nullable_columns: list of column names that must not have nulls.

    Returns:
        dict with 'pass' and 'violations' (column: null_count).
    """
    violations = {}
    for col in non_nullable_columns:
        if col not in df.columns:
            violations[col] = -1  # Column missing entirely
            continue
        null_count = int(df[col].isnull().sum())
        blank_count = 0
        if df[col].dtype == object:
            blank_count = int((df[col].str.strip() == "").sum())
        total_empty = null_count + blank_count
        if total_empty > 0:
            violations[col] = total_empty
    return {
        "pass": len(violations) == 0,
        "violations": violations,
    }


def validate_row_count(input_count, output_count):
    """
    Reconcile input vs output row counts.

    Returns:
        dict with 'pass', 'input', 'output', 'difference'.
    """
    return {
        "pass": input_count == output_count,
        "input": input_count,
        "output": output_count,
        "difference": output_count - input_count,
    }


def validate_duplicates(df, key_columns):
    """
    Check for duplicate rows based on key columns.

    Args:
        df:          pandas DataFrame.
        key_columns: list of column names to check for uniqueness.

    Returns:
        dict with 'pass', 'duplicate_count', 'duplicate_rows' (first 20 row indices).
    """
    if not key_columns:
        return {"pass": True, "duplicate_count": 0, "duplicate_rows": []}

    # Filter to only columns that exist
    valid_keys = [k for k in key_columns if k in df.columns]
    if not valid_keys:
        return {"pass": True, "duplicate_count": 0, "duplicate_rows": [], "note": "No valid key columns found"}

    duplicated_mask = df.duplicated(subset=valid_keys, keep=False)
    dup_count = int(duplicated_mask.sum())
    dup_rows = df[duplicated_mask].index.tolist()[:20]  # First 20 for display

    return {
        "pass": dup_count == 0,
        "duplicate_count": dup_count,
        "duplicate_rows": dup_rows,
    }


def validate_value_ranges(df, range_rules):
    """
    Check if values are within expected ranges or allowed sets.

    Args:
        df:          pandas DataFrame.
        range_rules: dict of {column_name: rule_dict}.
                     rule_dict can contain:
                       - 'min': minimum value (numeric)
                       - 'max': maximum value (numeric)
                       - 'allowed': list of allowed values
                       - 'pattern': regex pattern for string validation

    Returns:
        dict with 'pass' and 'violations' per column.
    """
    violations = {}
    for col, rules in range_rules.items():
        if col not in df.columns:
            continue
        col_violations = []

        if "min" in rules:
            try:
                below_min = df[pd.to_numeric(df[col], errors="coerce") < rules["min"]].index.tolist()
                if below_min:
                    col_violations.append({"type": "below_min", "min": rules["min"], "rows": below_min[:10]})
            except Exception:
                pass

        if "max" in rules:
            try:
                above_max = df[pd.to_numeric(df[col], errors="coerce") > rules["max"]].index.tolist()
                if above_max:
                    col_violations.append({"type": "above_max", "max": rules["max"], "rows": above_max[:10]})
            except Exception:
                pass

        if "allowed" in rules:
            invalid = df[~df[col].isin(rules["allowed"]) & df[col].notna()].index.tolist()
            if invalid:
                invalid_values = df.loc[invalid[:10], col].unique().tolist()
                col_violations.append({"type": "not_in_allowed", "rows": invalid[:10], "values": invalid_values})

        if "pattern" in rules:
            import re
            mask = df[col].astype(str).apply(lambda x: not bool(re.match(rules["pattern"], x)))
            invalid_pattern = df[mask & df[col].notna()].index.tolist()
            if invalid_pattern:
                col_violations.append({"type": "pattern_mismatch", "pattern": rules["pattern"], "rows": invalid_pattern[:10]})

        if col_violations:
            violations[col] = col_violations

    return {
        "pass": len(violations) == 0,
        "violations": violations,
    }


def validate_sample_comparison(output_df, sample_df, key_columns=None):
    """
    Compare output data against a sample target file.

    Args:
        output_df:   pandas DataFrame of transformed output.
        sample_df:   pandas DataFrame of expected sample.
        key_columns: columns to join on. If None, compare by row index.

    Returns:
        dict with 'pass', 'total_compared', 'matches', 'mismatches'.
    """
    if key_columns:
        # Join on key columns and compare
        merged = output_df.merge(sample_df, on=key_columns, how="inner",
                                  suffixes=("_output", "_sample"))
        mismatches = []
        value_cols = [c for c in sample_df.columns if c not in key_columns]
        for col in value_cols:
            out_col = f"{col}_output" if f"{col}_output" in merged.columns else col
            smp_col = f"{col}_sample" if f"{col}_sample" in merged.columns else col
            if out_col in merged.columns and smp_col in merged.columns:
                diff = merged[merged[out_col].astype(str) != merged[smp_col].astype(str)]
                if len(diff) > 0:
                    mismatches.append({"column": col, "mismatch_count": len(diff)})
        total = len(merged)
    else:
        # Compare row by row up to the length of the shorter DataFrame
        n = min(len(output_df), len(sample_df))
        common_cols = [c for c in sample_df.columns if c in output_df.columns]
        mismatches = []
        for col in common_cols:
            diff_count = (output_df[col].iloc[:n].astype(str) != sample_df[col].iloc[:n].astype(str)).sum()
            if diff_count > 0:
                mismatches.append({"column": col, "mismatch_count": int(diff_count)})
        total = n

    return {
        "pass": len(mismatches) == 0,
        "total_compared": total,
        "matches": total - len(mismatches),
        "mismatches": mismatches,
    }


# ════════════════════════════════════════════════════════════
# FULL VALIDATION RUNNER
# ════════════════════════════════════════════════════════════

def run_all_validations(output_df, target_schema, input_row_count,
                        sample_df=None, key_columns=None, range_rules=None):
    """
    Run all validation checks and return a combined results dict.

    Args:
        output_df:       The transformed DataFrame.
        target_schema:   dict with 'columns' list (each: name, type, nullable, position).
        input_row_count: Row count of the original source.
        sample_df:       Optional sample DataFrame for comparison.
        key_columns:     Optional key columns for duplicate check and sample comparison.
        range_rules:     Optional value range rules dict.

    Returns:
        dict of all validation results.
    """
    target_cols = [c["name"] for c in target_schema["columns"]]
    target_types = {c["name"]: c.get("type", "text") for c in target_schema["columns"]}
    non_nullable = [c["name"] for c in target_schema["columns"] if not c.get("nullable", True)]
    output_cols = list(output_df.columns)

    results = {
        "column_names": validate_column_names(output_cols, target_cols),
        "column_order": validate_column_order(output_cols, target_cols),
        "data_types": validate_data_types(output_df, target_types),
        "nulls": validate_nulls(output_df, non_nullable),
        "row_count": validate_row_count(input_row_count, len(output_df)),
        "duplicates": validate_duplicates(output_df, key_columns or []),
    }

    if range_rules:
        results["value_ranges"] = validate_value_ranges(output_df, range_rules)

    if sample_df is not None:
        results["sample_comparison"] = validate_sample_comparison(
            output_df, sample_df, key_columns
        )

    # Overall status
    all_pass = all(r.get("pass", True) for r in results.values())
    warnings = sum(1 for r in results.values() if not r.get("pass", True))
    results["overall"] = {
        "pass": all_pass,
        "warnings": warnings,
        "status": "PASS" if all_pass else f"{warnings} WARNING(S)",
    }

    return results


# ════════════════════════════════════════════════════════════
# REPORT GENERATION
# ════════════════════════════════════════════════════════════

def generate_validation_report(results, source_file="", target_name=""):
    """
    Generate the ISA-format validation report string.

    Args:
        results:     Output of run_all_validations().
        source_file: Source filename for display.
        target_name: Target schema name for display.

    Returns:
        Formatted report string.
    """
    lines = []
    lines.append("=" * 62)
    lines.append("  SCHEMA MAPPER -- VALIDATION REPORT")
    lines.append(f"  Run: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append("=" * 62)
    lines.append(f"  Source file:      {source_file}")
    lines.append(f"  Target schema:    {target_name}")

    rc = results.get("row_count", {})
    lines.append(f"  Input rows:       {rc.get('input', '?'):,}")
    status = "MATCH" if rc.get("pass") else "MISMATCH"
    lines.append(f"  Output rows:      {rc.get('output', '?'):,}  {'[OK]' if rc.get('pass') else '[FAIL]'} {status}")
    lines.append("")

    # Column validation
    lines.append("  COLUMN VALIDATION")
    cn = results.get("column_names", {})
    lines.append(f"    Names match:        {cn.get('matched', '?')}/{cn.get('total', '?')}  {'[OK]' if cn.get('pass') else '[FAIL]'}")
    for m in cn.get("mismatches", [])[:5]:
        lines.append(f"      pos {m['position']}: got '{m['output']}', expected '{m['expected']}'")

    co = results.get("column_order", {})
    lines.append(f"    Order match:        {'[OK]' if co.get('pass') else '[FAIL]'}")

    dt = results.get("data_types", {})
    lines.append(f"    Type match:         {dt.get('matched', '?')}/{dt.get('total', '?')}  {'[OK]' if dt.get('pass') else '[WARN]'}")
    for m in dt.get("mismatches", [])[:5]:
        lines.append(f"      '{m['column']}' -- expected {m['expected']}, got {m['actual']}")
    lines.append("")

    # Value validation
    lines.append("  VALUE VALIDATION")
    nl = results.get("nulls", {})
    if nl.get("pass"):
        lines.append("    Null violations:    0      [OK]")
    else:
        for col, count in nl.get("violations", {}).items():
            lines.append(f"    Null violations:    {count} in '{col}'  [FAIL]")

    vr = results.get("value_ranges", {})
    if vr:
        if vr.get("pass"):
            lines.append("    Value ranges:       [OK]")
        else:
            for col, issues in vr.get("violations", {}).items():
                for issue in issues:
                    lines.append(f"    Range issue:        '{col}' -- {issue['type']}  [WARN]")
    lines.append("")

    # Integrity
    lines.append("  INTEGRITY")
    lines.append(f"    Row count:          {'[OK]' if rc.get('pass') else '[FAIL]'} ({rc.get('input', '?'):,} -> {rc.get('output', '?'):,})")
    dup = results.get("duplicates", {})
    lines.append(f"    Duplicates on key:  {dup.get('duplicate_count', 0)}  {'[OK]' if dup.get('pass') else '[WARN]'}")

    # Sample comparison
    sc = results.get("sample_comparison")
    if sc:
        lines.append("")
        lines.append("  SAMPLE COMPARISON")
        lines.append(f"    Rows compared:      {sc.get('total_compared', 0)}")
        if sc.get("pass"):
            lines.append("    Result:             [OK] All values match")
        else:
            for m in sc.get("mismatches", [])[:5]:
                lines.append(f"    Mismatch:           '{m['column']}' -- {m['mismatch_count']} rows differ  [WARN]")
    lines.append("")

    # Overall
    overall = results.get("overall", {})
    if overall.get("pass"):
        lines.append("  OVERALL: [OK] ALL CHECKS PASSED")
    else:
        lines.append(f"  OVERALL: [WARN] {overall.get('status', 'ISSUES FOUND')} -- review before import")
    lines.append("=" * 62)

    return "\n".join(lines)


def save_validation_report(results, source_file, target_name, output_dir="output"):
    """Save validation report to .txt file and print to console."""
    report = generate_validation_report(results, source_file, target_name)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = Path(output_dir) / f"validation_report_{ts}.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report, encoding="utf-8")
    print(report)
    print(f"\n  [VALIDATION] Report saved: {path}")
    return path