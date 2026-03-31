"""
app.py — Schema Mapper & Data Transformer (Streamlit UI)
Part of: Schema Mapper & Data Transformer

Main entry point. Run with: streamlit run app.py
8-tab layout:
  1. Source Preview
  2. Target Schema
  3. Column Mapping
  4. Transformations
  5. Validation
  6. Schema Diff
  7. Audit Trail
  8. Export
"""

import streamlit as st
import pandas as pd
import json
from pathlib import Path
from datetime import datetime

from core import (
    load_source, extract_schema_from_df, save_schema, load_schema,
    list_saved_schemas, auto_map_columns, save_mapping, load_mapping,
    list_saved_mappings, apply_transformations, export_output,
    generate_output_filename, get_excel_sheet_names, get_sqlite_table_names,
)
from validators import run_all_validations, generate_validation_report, save_validation_report
from diff_viewer import (
    load_schema_from_json, schema_from_dataframe,
    compare_schemas, assess_mapping_impact, generate_diff_report, save_diff_report,
)
from audit import AuditTrail


# ════════════════════════════════════════════════════════════
# PAGE CONFIG
# ════════════════════════════════════════════════════════════

st.set_page_config(page_title="Schema Mapper", page_icon="\U0001f500", layout="wide")
st.title("\U0001f500 Schema Mapper & Data Transformer")
st.caption("Map, transform, and reshape any dataset to match a target table schema.")


# ════════════════════════════════════════════════════════════
# SESSION STATE INITIALIZATION
# ════════════════════════════════════════════════════════════

def init_state(key, default):
    if key not in st.session_state:
        st.session_state[key] = default

init_state("source_df", None)
init_state("source_meta", {})
init_state("target_schema", None)
init_state("column_mappings", [])
init_state("transforms_config", {})
init_state("output_df", None)
init_state("validation_results", None)
init_state("audit_trail", AuditTrail(level="changes_only"))


# ════════════════════════════════════════════════════════════
# SIDEBAR — SOURCE & TARGET CONFIGURATION
# ════════════════════════════════════════════════════════════

with st.sidebar:
    st.header("\U0001f4c2 Source Data")

    input_method = st.radio("Input method", ["Upload file", "File path"], horizontal=True)

    source_file = None
    source_path = None

    if input_method == "Upload file":
        source_file = st.file_uploader(
            "Drop source file here",
            type=["csv", "xlsx", "xls", "parquet", "db", "sqlite"],
        )
    else:
        source_path = st.text_input("File path", placeholder=r"C:\data\source.csv")

    # Sheet / table selector for multi-source formats
    sheet_name = None
    table_name = None

    if source_file and source_file.name.endswith((".xlsx", ".xls")):
        # Save temp to read sheets
        tmp_path = Path("input") / source_file.name
        tmp_path.parent.mkdir(exist_ok=True)
        tmp_path.write_bytes(source_file.read())
        source_file.seek(0)
        sheets = get_excel_sheet_names(str(tmp_path))
        if len(sheets) > 1:
            sheet_name = st.selectbox("Select sheet", sheets)

    if st.button("\U0001f4e5 Load Source", use_container_width=True):
        try:
            if source_file:
                # Save uploaded file to input/
                tmp_path = Path("input") / source_file.name
                tmp_path.parent.mkdir(exist_ok=True)
                tmp_path.write_bytes(source_file.read())
                df, meta = load_source(str(tmp_path), sheet_name=sheet_name, table_name=table_name)
            elif source_path:
                df, meta = load_source(source_path, sheet_name=sheet_name, table_name=table_name)
            else:
                st.error("No file provided.")
                df, meta = None, {}

            if df is not None:
                st.session_state["source_df"] = df
                st.session_state["source_meta"] = meta
                st.success(f"Loaded: {meta.get('row_count', 0):,} rows, {meta.get('column_count', 0)} columns")
        except Exception as e:
            st.error(f"Load failed: {e}")

    st.divider()

    # ── Target Schema ──
    st.header("\U0001f4d0 Target Schema")
    target_method = st.radio("Define target", ["Upload sample", "Load saved", "Manual"], horizontal=True)

    if target_method == "Upload sample":
        target_file = st.file_uploader("Upload target sample", type=["csv", "xlsx"], key="target_upload")
        if target_file and st.button("Extract schema"):
            try:
                if target_file.name.endswith(".csv"):
                    tdf = pd.read_csv(target_file)
                else:
                    tdf = pd.read_excel(target_file)
                schema = extract_schema_from_df(tdf, name=target_file.name.rsplit(".", 1)[0])
                st.session_state["target_schema"] = schema
                st.success(f"Schema extracted: {len(schema['columns'])} columns")
            except Exception as e:
                st.error(f"Failed: {e}")

    elif target_method == "Load saved":
        saved = list_saved_schemas()
        if saved:
            selected = st.selectbox("Select schema", saved)
            if st.button("Load schema"):
                schema = load_schema(f"schemas/{selected}.json")
                st.session_state["target_schema"] = schema
                st.success(f"Loaded: {selected}")
        else:
            st.info("No saved schemas found in schemas/ folder.")

    elif target_method == "Manual":
        st.info("Use the Target Schema tab to define columns manually.")

    st.divider()

    # ── Audit Level ──
    st.header("\U0001f4cb Audit")
    audit_level = st.selectbox("Audit level", ["changes_only", "full", "summary_only"])
    if audit_level != st.session_state["audit_trail"].level:
        st.session_state["audit_trail"] = AuditTrail(level=audit_level)


# ════════════════════════════════════════════════════════════
# MAIN AREA — 8 TABS
# ════════════════════════════════════════════════════════════

tab1, tab2, tab3, tab4, tab5, tab6, tab7, tab8 = st.tabs([
    "\U0001f4ca Source Preview",
    "\U0001f4d0 Target Schema",
    "\U0001f517 Column Mapping",
    "\u2699\ufe0f Transformations",
    "\u2705 Validation",
    "\U0001f50d Schema Diff",
    "\U0001f4dc Audit Trail",
    "\U0001f4e4 Export",
])


# ── TAB 1: SOURCE PREVIEW ──
with tab1:
    st.subheader("Source Data Preview")
    if st.session_state["source_df"] is not None:
        df = st.session_state["source_df"]
        meta = st.session_state["source_meta"]

        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Rows", f"{meta.get('row_count', len(df)):,}")
        col2.metric("Columns", meta.get("column_count", len(df.columns)))
        col3.metric("File", meta.get("file_name", "?"))
        col4.metric("Encoding", meta.get("encoding", "auto"))

        # Column stats
        st.markdown("**Column Summary**")
        col_stats = pd.DataFrame({
            "Column": df.columns,
            "Type": [str(df[c].dtype) for c in df.columns],
            "Non-Null": [int(df[c].notna().sum()) for c in df.columns],
            "Unique": [int(df[c].nunique()) for c in df.columns],
            "Sample": [str(df[c].dropna().iloc[0]) if df[c].notna().any() else "" for c in df.columns],
        })
        st.dataframe(col_stats, use_container_width=True, hide_index=True)

        st.markdown("**Data Preview (first 100 rows)**")
        st.dataframe(df.head(100), use_container_width=True)
    else:
        st.info("Load a source file using the sidebar.")


# ── TAB 2: TARGET SCHEMA ──
with tab2:
    st.subheader("Target Schema Definition")
    schema = st.session_state.get("target_schema")

    if schema:
        st.success(f"Schema: **{schema.get('name', '?')}** — {len(schema['columns'])} columns")
        schema_df = pd.DataFrame(schema["columns"])
        edited_schema = st.data_editor(
            schema_df,
            use_container_width=True,
            num_rows="dynamic",
            key="schema_editor",
        )

        c1, c2 = st.columns(2)
        with c1:
            schema_name = st.text_input("Schema name", value=schema.get("name", "my_schema"))
        with c2:
            if st.button("\U0001f4be Save Schema"):
                updated = {"name": schema_name, "columns": edited_schema.to_dict("records")}
                save_schema(updated)
                st.session_state["target_schema"] = updated
                st.success(f"Saved to schemas/{schema_name}.json")
    else:
        st.info("Define a target schema using the sidebar or add columns manually below.")
        st.markdown("**Manual Schema Builder**")
        manual_df = pd.DataFrame(columns=["name", "type", "position", "nullable"])
        edited = st.data_editor(manual_df, num_rows="dynamic", key="manual_schema")
        if st.button("Set as target schema") and len(edited) > 0:
            name = st.text_input("Schema name", "manual_schema", key="manual_name")
            schema = {"name": name, "columns": edited.to_dict("records")}
            st.session_state["target_schema"] = schema
            st.success(f"Schema set: {len(schema['columns'])} columns")


# ── TAB 3: COLUMN MAPPING ──
with tab3:
    st.subheader("Column Mapping — Source \u2192 Target")
    source_df = st.session_state.get("source_df")
    target_schema = st.session_state.get("target_schema")

    if source_df is not None and target_schema:
        if st.button("\U0001f504 Auto-Map Columns"):
            source_cols = list(source_df.columns)
            target_cols = [c["name"] for c in target_schema["columns"]]
            result = auto_map_columns(source_cols, target_cols)
            st.session_state["column_mappings"] = result["mappings"]
            if result["unmapped_source"]:
                st.warning(f"Unmapped source columns: {', '.join(result['unmapped_source'])}")
            st.success("Auto-mapping complete!")

        mappings = st.session_state.get("column_mappings", [])
        if mappings:
            st.markdown("**Mapping Table** (edit Source column to override)")
            mapping_df = pd.DataFrame(mappings)
            source_options = [""] + list(source_df.columns)

            edited_mappings = []
            for i, m in enumerate(mappings):
                c1, c2, c3, c4 = st.columns([3, 3, 2, 2])
                with c1:
                    st.text(f"Target: {m['target']}")
                with c2:
                    selected = st.selectbox(
                        f"Source for {m['target']}",
                        source_options,
                        index=source_options.index(m["source"]) if m["source"] in source_options else 0,
                        key=f"map_{i}",
                        label_visibility="collapsed",
                    )
                with c3:
                    match_type = "exact" if selected and selected.lower() == m["target"].lower() else (
                        "manual" if selected else "unmatched"
                    )
                    st.text(match_type)
                with c4:
                    default = st.text_input("Default", value="", key=f"default_{i}", label_visibility="collapsed")

                edited_mappings.append({
                    "target": m["target"],
                    "source": selected if selected else None,
                    "match_type": match_type,
                    "confidence": 100 if match_type == "exact" else (m.get("confidence", 0)),
                    "default": default if default else None,
                })

            st.session_state["column_mappings"] = edited_mappings

            # Save / load mapping
            mc1, mc2 = st.columns(2)
            with mc1:
                map_name = st.text_input("Mapping name", "my_mapping")
                if st.button("\U0001f4be Save Mapping"):
                    save_mapping(edited_mappings, map_name)
                    st.success(f"Saved to mappings/{map_name}.json")
            with mc2:
                saved_maps = list_saved_mappings()
                if saved_maps:
                    sel_map = st.selectbox("Load saved mapping", [""] + saved_maps)
                    if sel_map and st.button("Load"):
                        loaded = load_mapping(f"mappings/{sel_map}.json")
                        st.session_state["column_mappings"] = loaded
                        st.rerun()
        else:
            st.info("Click 'Auto-Map Columns' to start, or load a saved mapping.")
    else:
        st.info("Load a source file and define a target schema first.")


# ── TAB 4: TRANSFORMATIONS ──
with tab4:
    st.subheader("Value Transformations")
    mappings = st.session_state.get("column_mappings", [])
    source_df = st.session_state.get("source_df")

    if mappings and source_df is not None:
        transforms = st.session_state.get("transforms_config", {})

        TRANSFORM_TYPES = [
            "(none)", "type_cast", "value_map", "string", "date_format",
            "null_handler", "conditional", "split", "custom_sql",
        ]

        for m in mappings:
            if not m.get("source"):
                continue
            target = m["target"]
            source = m["source"]

            with st.expander(f"**{source}** \u2192 **{target}**", expanded=False):
                t_type = st.selectbox(
                    "Transform type", TRANSFORM_TYPES,
                    key=f"tt_{target}",
                    index=0,
                )

                rule = {}
                if t_type == "type_cast":
                    rule["type"] = "type_cast"
                    rule["target_type"] = st.selectbox(
                        "Target type", ["text", "integer", "float", "boolean", "date"],
                        key=f"tc_{target}",
                    )
                elif t_type == "value_map":
                    rule["type"] = "value_map"
                    map_text = st.text_area(
                        "Value map (one per line: old=new)",
                        key=f"vm_{target}",
                        placeholder="Active=1\nInactive=2\nGraduated=3",
                    )
                    if map_text:
                        mapping = {}
                        for line in map_text.strip().split("\n"):
                            if "=" in line:
                                k, v = line.split("=", 1)
                                mapping[k.strip()] = v.strip()
                        rule["mapping"] = mapping
                elif t_type == "string":
                    rule["type"] = "string"
                    rule["operation"] = st.selectbox(
                        "Operation",
                        ["upper", "lower", "trim", "replace", "lpad", "rpad", "regex_replace", "substring"],
                        key=f"so_{target}",
                    )
                    if rule["operation"] == "replace":
                        rule["old_str"] = st.text_input("Find", key=f"sr_old_{target}")
                        rule["new_str"] = st.text_input("Replace with", key=f"sr_new_{target}")
                    elif rule["operation"] in ("lpad", "rpad"):
                        rule["width"] = st.number_input("Width", value=10, key=f"sw_{target}")
                        rule["fill_char"] = st.text_input("Fill char", value="0", key=f"sf_{target}")
                elif t_type == "date_format":
                    rule["type"] = "date_format"
                    rule["source_fmt"] = st.text_input("Source format", "%m/%d/%Y", key=f"dfs_{target}")
                    rule["target_fmt"] = st.text_input("Target format", "%Y-%m-%d", key=f"dft_{target}")
                elif t_type == "null_handler":
                    rule["type"] = "null_handler"
                    rule["default_value"] = st.text_input("Default value for nulls", key=f"nh_{target}")
                elif t_type == "custom_sql":
                    rule["type"] = "custom_sql"
                    rule["expression"] = st.text_area(
                        "DuckDB SQL expression",
                        key=f"cs_{target}",
                        placeholder=f'CASE WHEN "{source}" >= 18 THEN \'Adult\' ELSE \'Minor\' END',
                    )
                elif t_type == "split":
                    rule["type"] = "split"
                    rule["delimiter"] = st.text_input("Delimiter", ",", key=f"sd_{target}")
                    rule["index"] = st.number_input("Part index (1-based)", value=1, min_value=1, key=f"si_{target}")

                if t_type != "(none)" and rule.get("type"):
                    transforms[target] = [rule]

                    # Live preview
                    if source in source_df.columns:
                        st.markdown("**Preview (first 5 rows)**")
                        preview = source_df[[source]].head(5).copy()
                        preview.columns = ["Original"]
                        st.dataframe(preview, use_container_width=True)

        st.session_state["transforms_config"] = transforms

        if st.button("\u25b6\ufe0f Run Transformations", type="primary", use_container_width=True):
            audit = st.session_state["audit_trail"]
            audit.reset()
            try:
                result = apply_transformations(
                    source_df,
                    st.session_state["column_mappings"],
                    transforms,
                    audit_trail=audit,
                )
                st.session_state["output_df"] = result
                st.success(f"Transformation complete: {len(result):,} rows, {len(result.columns)} columns")
                st.dataframe(result.head(20), use_container_width=True)
            except Exception as e:
                st.error(f"Transformation failed: {e}")
    else:
        st.info("Complete column mapping first (Tab 3).")


# ── TAB 5: VALIDATION ──
with tab5:
    st.subheader("Validation Report")
    output_df = st.session_state.get("output_df")
    target_schema = st.session_state.get("target_schema")
    source_df = st.session_state.get("source_df")

    if output_df is not None and target_schema:
        if st.button("\u2705 Run Validation", use_container_width=True):
            input_rows = len(source_df) if source_df is not None else 0
            results = run_all_validations(output_df, target_schema, input_rows)
            st.session_state["validation_results"] = results

        results = st.session_state.get("validation_results")
        if results:
            overall = results.get("overall", {})
            if overall.get("pass"):
                st.success("ALL CHECKS PASSED", icon="\u2705")
            else:
                st.warning(f"{overall.get('status', 'ISSUES FOUND')}", icon="\u26a0\ufe0f")

            report = generate_validation_report(
                results,
                st.session_state.get("source_meta", {}).get("file_name", ""),
                target_schema.get("name", ""),
            )
            st.code(report, language="text")

            if st.button("Save validation report"):
                save_validation_report(
                    results,
                    st.session_state.get("source_meta", {}).get("file_name", ""),
                    target_schema.get("name", ""),
                )
                st.success("Saved to output/")
    else:
        st.info("Run transformations first (Tab 4).")


# ── TAB 6: SCHEMA DIFF ──
with tab6:
    st.subheader("Schema Diff Viewer")
    st.markdown("Compare two schemas to see what changed.")

    dc1, dc2 = st.columns(2)
    with dc1:
        st.markdown("**Old Schema**")
        old_method = st.radio("Old source", ["Upload", "Saved"], key="old_method", horizontal=True)
        old_schema = None
        if old_method == "Upload":
            old_file = st.file_uploader("Old schema file", type=["csv", "xlsx", "json"], key="old_diff")
            if old_file:
                if old_file.name.endswith(".json"):
                    old_schema = json.load(old_file)
                else:
                    odf = pd.read_csv(old_file) if old_file.name.endswith(".csv") else pd.read_excel(old_file)
                    old_schema = schema_from_dataframe(odf, old_file.name.rsplit(".", 1)[0])
        else:
            saved = list_saved_schemas()
            if saved:
                sel = st.selectbox("Old schema", saved, key="old_saved")
                old_schema = load_schema(f"schemas/{sel}.json")

    with dc2:
        st.markdown("**New Schema**")
        new_method = st.radio("New source", ["Upload", "Saved"], key="new_method", horizontal=True)
        new_schema = None
        if new_method == "Upload":
            new_file = st.file_uploader("New schema file", type=["csv", "xlsx", "json"], key="new_diff")
            if new_file:
                if new_file.name.endswith(".json"):
                    new_schema = json.load(new_file)
                else:
                    ndf = pd.read_csv(new_file) if new_file.name.endswith(".csv") else pd.read_excel(new_file)
                    new_schema = schema_from_dataframe(ndf, new_file.name.rsplit(".", 1)[0])
        else:
            saved = list_saved_schemas()
            if saved:
                sel = st.selectbox("New schema", saved, key="new_saved")
                new_schema = load_schema(f"schemas/{sel}.json")

    if old_schema and new_schema and st.button("\U0001f50d Compare Schemas", use_container_width=True):
        diff = compare_schemas(old_schema, new_schema)
        report = generate_diff_report(diff, old_schema.get("name", "Old"), new_schema.get("name", "New"))
        st.code(report, language="text")

        s = diff["summary"]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Added", s["added_count"])
        c2.metric("Removed", s["removed_count"])
        c3.metric("Renamed", s["renamed_count"])
        c4.metric("Type Changed", s["type_changed_count"])

        if st.button("Save diff report"):
            save_diff_report(diff, old_schema.get("name", "Old"), new_schema.get("name", "New"))
            st.success("Saved to output/")


# ── TAB 7: AUDIT TRAIL ──
with tab7:
    st.subheader("Audit Trail")
    audit = st.session_state.get("audit_trail")

    if audit and (audit.events or audit.level == "summary_only"):
        summary = audit.summary()
        c1, c2, c3 = st.columns(3)
        c1.metric("Total Transformations", f"{summary.get('total_transformations', 0):,}")
        c2.metric("Rows Affected", f"{summary.get('rows_affected', 0):,}")
        c3.metric("Columns Transformed", summary.get("columns_transformed", 0))

        if audit.events:
            st.markdown("**Transformation Log**")
            events_df = pd.DataFrame(audit.events)

            # Filters
            fc1, fc2 = st.columns(2)
            with fc1:
                filter_col = st.selectbox(
                    "Filter by target column",
                    [""] + sorted(events_df["target_column"].unique().tolist()),
                    key="audit_filter_col",
                )
            with fc2:
                filter_type = st.selectbox(
                    "Filter by transform type",
                    [""] + sorted(events_df["transformation_type"].unique().tolist()),
                    key="audit_filter_type",
                )

            filtered = events_df
            if filter_col:
                filtered = filtered[filtered["target_column"] == filter_col]
            if filter_type:
                filtered = filtered[filtered["transformation_type"] == filter_type]

            st.dataframe(filtered.head(500), use_container_width=True)

        # Export
        ec1, ec2 = st.columns(2)
        with ec1:
            if st.button("Export audit (CSV)"):
                path = audit.export_csv(st.session_state.get("target_schema", {}).get("name", "output"))
                st.success(f"Saved: {path}")
        with ec2:
            if st.button("Export audit (JSON)"):
                path = audit.export_json(st.session_state.get("target_schema", {}).get("name", "output"))
                st.success(f"Saved: {path}")

        # Report
        if st.button("Generate audit report"):
            report = audit.generate_report(
                st.session_state.get("source_meta", {}).get("file_name", ""),
                st.session_state.get("target_schema", {}).get("name", ""),
            )
            st.code(report, language="text")
    else:
        st.info("Run transformations first. Audit events will appear here.")

    # Past audit logs
    st.divider()
    st.markdown("**Past Audit Logs**")
    past = AuditTrail().list_past_audits()
    if past:
        for f in past[:10]:
            st.text(f"{f['filename']}  ({f['size_kb']} KB)  {f['modified']}")
    else:
        st.caption("No past audit logs found in audit/ folder.")


# ── TAB 8: EXPORT ──
with tab8:
    st.subheader("Export Transformed Data")
    output_df = st.session_state.get("output_df")

    if output_df is not None:
        st.dataframe(output_df.head(20), use_container_width=True)
        st.metric("Output rows", f"{len(output_df):,}")

        ec1, ec2 = st.columns(2)
        with ec1:
            export_fmt = st.selectbox("Format", ["csv", "excel", "parquet", "sql_insert"])
        with ec2:
            target_name = st.session_state.get("target_schema", {}).get("name", "output")
            default_name = generate_output_filename(target_name, export_fmt)
            export_name = st.text_input("Filename", value=default_name)

        if st.button("\U0001f4e4 Export", type="primary", use_container_width=True):
            try:
                export_path = Path("output") / export_name
                path = export_output(output_df, str(export_path), export_fmt)
                st.success(f"Exported: {path}")

                # Also offer download
                with open(path, "rb") as f:
                    st.download_button(
                        "\u2b07\ufe0f Download file",
                        f.read(),
                        file_name=path.name,
                        use_container_width=True,
                    )
            except Exception as e:
                st.error(f"Export failed: {e}")
    else:
        st.info("Run transformations first (Tab 4).")