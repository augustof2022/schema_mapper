"""
diff_viewer.py — Schema Diff Comparison Engine
Part of: Schema Mapper & Data Transformer

Compares two schema definitions column-by-column.
Detects: added, removed, renamed (fuzzy), type changed, reordered, unchanged.
Assesses impact on existing column mappings.
"""

import json
from datetime import datetime
from pathlib import Path
from thefuzz import fuzz


# ════════════════════════════════════════════════════════════
# SCHEMA LOADING HELPERS
# ════════════════════════════════════════════════════════════

def load_schema_from_json(filepath):
    """
    Load a schema definition from a JSON file.

    Expected format:
    {
        "name": "tbl_employees",
        "columns": [
            {"name": "emp_id", "type": "integer", "position": 0, "nullable": false},
            {"name": "first_name", "type": "text", "position": 1, "nullable": true},
            ...
        ]
    }
    """
    path = Path(filepath)
    if not path.exists():
        raise FileNotFoundError(f"Schema file not found: {path}")
    with open(path, "r", encoding="utf-8") as f:
        schema = json.load(f)
    # Ensure positions are set if missing
    for i, col in enumerate(schema.get("columns", [])):
        if "position" not in col:
            col["position"] = i
    return schema


def schema_from_dataframe(df, name="uploaded_schema"):
    """
    Build a schema dict from a pandas DataFrame (e.g., from an uploaded sample file).
    """
    import pandas as pd

    def infer_type(dtype):
        dtype_str = str(dtype).lower()
        if "int" in dtype_str:
            return "integer"
        elif "float" in dtype_str or "double" in dtype_str:
            return "float"
        elif "bool" in dtype_str:
            return "boolean"
        elif "datetime" in dtype_str or "date" in dtype_str:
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


# ════════════════════════════════════════════════════════════
# CORE DIFF ENGINE
# ════════════════════════════════════════════════════════════

def compare_schemas(old_schema, new_schema, rename_threshold=80):
    """
    Compare two schema definitions and return a structured diff.

    Args:
        old_schema:        Schema dict with 'columns' list.
        new_schema:        Schema dict with 'columns' list.
        rename_threshold:  Fuzzy match score (0-100) to consider a column renamed.
                           Default 80 = fairly confident match.

    Returns:
        dict with categorized changes:
        {
            "added":     [{column_def}, ...],
            "removed":   [{column_def}, ...],
            "renamed":   [{"old": column_def, "new": column_def, "score": int}, ...],
            "type_changed": [{"column": str, "old_type": str, "new_type": str}, ...],
            "reordered": [{"column": str, "old_pos": int, "new_pos": int}, ...],
            "unchanged": [{column_def}, ...],
            "summary":   {"total_old": int, "total_new": int, ...}
        }
    """
    old_cols = {c["name"]: c for c in old_schema.get("columns", [])}
    new_cols = {c["name"]: c for c in new_schema.get("columns", [])}

    old_names = set(old_cols.keys())
    new_names = set(new_cols.keys())

    # ── Step 1: Exact matches ──
    common_names = old_names & new_names
    only_in_old = old_names - new_names
    only_in_new = new_names - old_names

    # ── Step 2: Fuzzy match to detect renames ──
    renamed = []
    matched_old = set()
    matched_new = set()

    if only_in_old and only_in_new:
        for old_name in sorted(only_in_old):
            best_score = 0
            best_match = None
            for new_name in sorted(only_in_new):
                if new_name in matched_new:
                    continue
                score = fuzz.ratio(old_name.lower(), new_name.lower())
                # Also check token sort for reordered words
                token_score = fuzz.token_sort_ratio(old_name.lower(), new_name.lower())
                max_score = max(score, token_score)
                if max_score > best_score:
                    best_score = max_score
                    best_match = new_name

            if best_score >= rename_threshold and best_match:
                renamed.append({
                    "old": old_cols[old_name],
                    "new": new_cols[best_match],
                    "score": best_score,
                })
                matched_old.add(old_name)
                matched_new.add(best_match)

    # ── Step 3: Categorize remaining ──
    added = [new_cols[n] for n in sorted(only_in_new - matched_new)]
    removed = [old_cols[n] for n in sorted(only_in_old - matched_old)]

    # ── Step 4: Check for type changes and reordering in common columns ──
    type_changed = []
    reordered = []
    unchanged = []

    for name in sorted(common_names):
        old_c = old_cols[name]
        new_c = new_cols[name]
        old_type = old_c.get("type", "text").lower()
        new_type = new_c.get("type", "text").lower()
        old_pos = old_c.get("position", -1)
        new_pos = new_c.get("position", -1)

        is_type_changed = old_type != new_type
        is_reordered = old_pos != new_pos

        if is_type_changed:
            type_changed.append({
                "column": name,
                "old_type": old_type,
                "new_type": new_type,
                "old_position": old_pos,
                "new_position": new_pos,
            })
        if is_reordered and not is_type_changed:
            reordered.append({
                "column": name,
                "old_pos": old_pos,
                "new_pos": new_pos,
            })
        if not is_type_changed and not is_reordered:
            unchanged.append(old_c)

    # Also check renamed columns for type changes
    for r in renamed:
        old_type = r["old"].get("type", "text").lower()
        new_type = r["new"].get("type", "text").lower()
        if old_type != new_type:
            r["type_also_changed"] = True
            r["old_type"] = old_type
            r["new_type"] = new_type

    return {
        "added": added,
        "removed": removed,
        "renamed": renamed,
        "type_changed": type_changed,
        "reordered": reordered,
        "unchanged": unchanged,
        "summary": {
            "total_old": len(old_cols),
            "total_new": len(new_cols),
            "added_count": len(added),
            "removed_count": len(removed),
            "renamed_count": len(renamed),
            "type_changed_count": len(type_changed),
            "reordered_count": len(reordered),
            "unchanged_count": len(unchanged),
            "has_breaking_changes": len(removed) > 0 or len(type_changed) > 0,
        },
    }


# ════════════════════════════════════════════════════════════
# MAPPING IMPACT ANALYSIS
# ════════════════════════════════════════════════════════════

def assess_mapping_impact(diff, existing_mapping):
    """
    Given a schema diff and an existing mapping config, identify which mappings break.

    Args:
        diff:             Output of compare_schemas().
        existing_mapping: dict of {target_column: source_column} pairs.

    Returns:
        list of impact dicts:
        [
            {
                "target_column": str,
                "source_column": str,
                "impact_type": "target_removed" | "target_renamed" | "target_type_changed",
                "severity": "breaking" | "warning",
                "detail": str,
                "suggestion": str,
            },
            ...
        ]
    """
    impacts = []

    removed_names = {c["name"] for c in diff.get("removed", [])}
    renamed_map = {
        r["old"]["name"]: r["new"]["name"]
        for r in diff.get("renamed", [])
    }
    type_changed_names = {tc["column"] for tc in diff.get("type_changed", [])}
    type_change_details = {
        tc["column"]: (tc["old_type"], tc["new_type"])
        for tc in diff.get("type_changed", [])
    }

    for target_col, source_col in existing_mapping.items():
        # Check if target was removed
        if target_col in removed_names:
            impacts.append({
                "target_column": target_col,
                "source_column": source_col,
                "impact_type": "target_removed",
                "severity": "breaking",
                "detail": f"Target column '{target_col}' was removed from the schema.",
                "suggestion": "Remove this mapping or map to a different target column.",
            })
        # Check if target was renamed
        elif target_col in renamed_map:
            new_name = renamed_map[target_col]
            impacts.append({
                "target_column": target_col,
                "source_column": source_col,
                "impact_type": "target_renamed",
                "severity": "warning",
                "detail": f"Target column '{target_col}' was renamed to '{new_name}'.",
                "suggestion": f"Update mapping to target '{new_name}' instead.",
            })
        # Check if target type changed
        elif target_col in type_changed_names:
            old_t, new_t = type_change_details[target_col]
            impacts.append({
                "target_column": target_col,
                "source_column": source_col,
                "impact_type": "target_type_changed",
                "severity": "warning",
                "detail": f"Target column '{target_col}' type changed: {old_t} -> {new_t}.",
                "suggestion": "Review transformation rules — type cast may need updating.",
            })

    return impacts


# ════════════════════════════════════════════════════════════
# DIFF REPORT GENERATION
# ════════════════════════════════════════════════════════════

def generate_diff_report(diff, old_name="Old Schema", new_name="New Schema"):
    """
    Generate a formatted schema diff report string.

    Args:
        diff:     Output of compare_schemas().
        old_name: Display name for the old schema.
        new_name: Display name for the new schema.

    Returns:
        Formatted report string.
    """
    s = diff.get("summary", {})
    lines = []
    lines.append("=" * 62)
    lines.append("  SCHEMA DIFF REPORT")
    lines.append(f"  Old: {old_name} ({s.get('total_old', '?')} columns)")
    lines.append(f"  New: {new_name} ({s.get('total_new', '?')} columns)")
    lines.append(f"  Compared: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append("=" * 62)
    lines.append("")

    # Added
    added = diff.get("added", [])
    if added:
        lines.append(f"  [ADDED] ({len(added)})")
        for c in added:
            nullable = "nullable" if c.get("nullable", True) else "NOT NULL"
            lines.append(f"    + {c['name']} ({c.get('type', '?')}, position {c.get('position', '?')}, {nullable})")
        lines.append("")

    # Removed
    removed = diff.get("removed", [])
    if removed:
        lines.append(f"  [REMOVED] ({len(removed)})")
        for c in removed:
            lines.append(f"    - {c['name']} ({c.get('type', '?')}, was position {c.get('position', '?')})")
        lines.append("")

    # Renamed
    renamed = diff.get("renamed", [])
    if renamed:
        lines.append(f"  [RENAMED] ({len(renamed)})")
        for r in renamed:
            old_n = r['old']['name']
            new_n = r['new']['name']
            score = r.get('score', '?')
            extra = ""
            if r.get("type_also_changed"):
                extra = f" (type also changed: {r['old_type']} -> {r['new_type']})"
            lines.append(f"    ~ {old_n} -> {new_n} (confidence: {score}%){extra}")
        lines.append("")

    # Type changed
    type_changed = diff.get("type_changed", [])
    if type_changed:
        lines.append(f"  [TYPE CHANGED] ({len(type_changed)})")
        for tc in type_changed:
            lines.append(f"    != {tc['column']}: {tc['old_type']} -> {tc['new_type']} (position {tc.get('new_position', '?')})")
        lines.append("")

    # Reordered
    reordered = diff.get("reordered", [])
    if reordered:
        lines.append(f"  [REORDERED] ({len(reordered)})")
        for ro in reordered:
            lines.append(f"    <> {ro['column']}: position {ro['old_pos']} -> {ro['new_pos']}")
        lines.append("")

    # Unchanged
    unchanged = diff.get("unchanged", [])
    if unchanged:
        names = ", ".join(c["name"] for c in unchanged)
        lines.append(f"  [UNCHANGED] ({len(unchanged)})")
        lines.append(f"    {names}")
        lines.append("")

    # Breaking changes warning
    if s.get("has_breaking_changes"):
        lines.append("  !! BREAKING CHANGES DETECTED !!")
        lines.append("  Review removed columns and type changes before updating mappings.")
        lines.append("")

    lines.append("=" * 62)
    return "\n".join(lines)


def save_diff_report(diff, old_name, new_name, output_dir="output", fmt="txt"):
    """
    Save the diff report to a file.

    Args:
        diff:       Output of compare_schemas().
        old_name:   Display name for old schema.
        new_name:   Display name for new schema.
        output_dir: Folder to save into.
        fmt:        'txt' or 'md'.

    Returns:
        Path to the saved file.
    """
    report = generate_diff_report(diff, old_name, new_name)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    ext = "md" if fmt == "md" else "txt"
    path = Path(output_dir) / f"schema_diff_{ts}.{ext}"
    path.parent.mkdir(parents=True, exist_ok=True)

    if fmt == "md":
        # Wrap in code block for markdown
        report = f"```\n{report}\n```"

    path.write_text(report, encoding="utf-8")
    print(report)
    print(f"\n  [DIFF] Report saved: {path}")
    return path