"""
transformers.py — Value Transformation Functions
Part of: Schema Mapper & Data Transformer

Each function operates on a single value or a DuckDB SQL expression.
Used by core.py to build the transformation pipeline.
All transformers return the transformed value or a SQL expression string.
"""

import re
from datetime import datetime


# ════════════════════════════════════════════════════════════
# TYPE CASTING
# ════════════════════════════════════════════════════════════

def type_cast(value, target_type):
    """
    Cast a Python value to the specified target type.

    Args:
        value:       The value to cast.
        target_type: One of 'text', 'integer', 'float', 'boolean', 'date'.

    Returns:
        The casted value, or None if casting fails.
    """
    if value is None:
        return None

    target_type = target_type.lower().strip()
    try:
        if target_type in ("text", "string", "varchar"):
            return str(value)
        elif target_type in ("integer", "int", "bigint"):
            return int(float(value))  # float first to handle "123.0"
        elif target_type in ("float", "double", "decimal", "numeric"):
            return float(value)
        elif target_type in ("boolean", "bool"):
            if isinstance(value, str):
                return value.strip().lower() in ("true", "1", "yes", "y", "t")
            return bool(value)
        elif target_type == "date":
            if isinstance(value, str):
                # Try common date formats
                for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%Y%m%d",
                             "%m-%d-%Y", "%d-%m-%Y", "%B %d, %Y", "%b %d, %Y"):
                    try:
                        return datetime.strptime(value.strip(), fmt).strftime("%Y-%m-%d")
                    except ValueError:
                        continue
            return str(value)
        else:
            return str(value)
    except (ValueError, TypeError):
        return None


def type_cast_sql(column_expr, target_type):
    """
    Generate a DuckDB CAST SQL expression.

    Args:
        column_expr: The column name or expression (already quoted).
        target_type: DuckDB type string (VARCHAR, INTEGER, etc.).

    Returns:
        SQL expression string.
    """
    type_map = {
        "text": "VARCHAR", "string": "VARCHAR", "varchar": "VARCHAR",
        "integer": "BIGINT", "int": "BIGINT", "bigint": "BIGINT",
        "float": "DOUBLE", "double": "DOUBLE", "decimal": "DOUBLE", "numeric": "DOUBLE",
        "boolean": "BOOLEAN", "bool": "BOOLEAN",
        "date": "DATE", "timestamp": "TIMESTAMP",
    }
    duckdb_type = type_map.get(target_type.lower().strip(), "VARCHAR")
    return f"TRY_CAST({column_expr} AS {duckdb_type})"


# ════════════════════════════════════════════════════════════
# VALUE MAPPING / REPLACEMENT
# ════════════════════════════════════════════════════════════

def value_map(value, mapping, default=None):
    """
    Map a value using a lookup dictionary.

    Args:
        value:   The value to look up.
        mapping: Dict of {source_value: target_value}.
        default: Value to return if not found. None = keep original.

    Returns:
        The mapped value.
    """
    str_value = str(value) if value is not None else None
    if str_value in mapping:
        return mapping[str_value]
    if value in mapping:
        return mapping[value]
    return default if default is not None else value


def value_map_sql(column_expr, mapping, default_expr=None):
    """
    Generate a DuckDB CASE WHEN SQL expression for value mapping.

    Args:
        column_expr:  Column name or expression.
        mapping:      Dict of {source_value: target_value}.
        default_expr: SQL expression for unmatched values. None = keep original.

    Returns:
        SQL CASE expression string.
    """
    if not mapping:
        return column_expr

    cases = []
    for src, tgt in mapping.items():
        src_escaped = str(src).replace("'", "''")
        tgt_escaped = str(tgt).replace("'", "''")
        cases.append(f"WHEN CAST({column_expr} AS VARCHAR) = '{src_escaped}' THEN '{tgt_escaped}'")

    default = default_expr if default_expr else f"CAST({column_expr} AS VARCHAR)"
    case_sql = " ".join(cases)
    return f"CASE {case_sql} ELSE {default} END"


# ════════════════════════════════════════════════════════════
# STRING TRANSFORMATIONS
# ════════════════════════════════════════════════════════════

def string_transform(value, operation, **kwargs):
    """
    Apply string transformations.

    Args:
        value:     The string value.
        operation: One of 'upper', 'lower', 'trim', 'ltrim', 'rtrim',
                   'replace', 'substring', 'regex_replace', 'lpad', 'rpad'.
        **kwargs:  Additional args per operation:
                   - replace: old_str, new_str
                   - substring: start, length
                   - regex_replace: pattern, replacement
                   - lpad/rpad: width, fill_char

    Returns:
        Transformed string.
    """
    if value is None:
        return None
    s = str(value)
    op = operation.lower().strip()

    if op == "upper":
        return s.upper()
    elif op == "lower":
        return s.lower()
    elif op == "trim":
        return s.strip()
    elif op == "ltrim":
        return s.lstrip()
    elif op == "rtrim":
        return s.rstrip()
    elif op == "replace":
        return s.replace(kwargs.get("old_str", ""), kwargs.get("new_str", ""))
    elif op == "substring":
        start = kwargs.get("start", 0)
        length = kwargs.get("length", len(s))
        return s[start:start + length]
    elif op == "regex_replace":
        pattern = kwargs.get("pattern", "")
        replacement = kwargs.get("replacement", "")
        return re.sub(pattern, replacement, s)
    elif op == "lpad":
        width = kwargs.get("width", 10)
        fill = kwargs.get("fill_char", "0")
        return s.rjust(width, fill)
    elif op == "rpad":
        width = kwargs.get("width", 10)
        fill = kwargs.get("fill_char", " ")
        return s.ljust(width, fill)
    else:
        raise ValueError(f"Unknown string operation: {op}")


def string_transform_sql(column_expr, operation, **kwargs):
    """
    Generate DuckDB SQL for string transformations.

    Returns:
        SQL expression string.
    """
    op = operation.lower().strip()

    if op == "upper":
        return f"UPPER(CAST({column_expr} AS VARCHAR))"
    elif op == "lower":
        return f"LOWER(CAST({column_expr} AS VARCHAR))"
    elif op == "trim":
        return f"TRIM(CAST({column_expr} AS VARCHAR))"
    elif op == "ltrim":
        return f"LTRIM(CAST({column_expr} AS VARCHAR))"
    elif op == "rtrim":
        return f"RTRIM(CAST({column_expr} AS VARCHAR))"
    elif op == "replace":
        old = kwargs.get("old_str", "").replace("'", "''")
        new = kwargs.get("new_str", "").replace("'", "''")
        return f"REPLACE(CAST({column_expr} AS VARCHAR), '{old}', '{new}')"
    elif op == "substring":
        start = kwargs.get("start", 1)  # DuckDB is 1-indexed
        length = kwargs.get("length", 100)
        return f"SUBSTRING(CAST({column_expr} AS VARCHAR), {start}, {length})"
    elif op == "regex_replace":
        pattern = kwargs.get("pattern", "").replace("'", "''")
        replacement = kwargs.get("replacement", "").replace("'", "''")
        return f"REGEXP_REPLACE(CAST({column_expr} AS VARCHAR), '{pattern}', '{replacement}')"
    elif op == "lpad":
        width = kwargs.get("width", 10)
        fill = kwargs.get("fill_char", "0").replace("'", "''")
        return f"LPAD(CAST({column_expr} AS VARCHAR), {width}, '{fill}')"
    elif op == "rpad":
        width = kwargs.get("width", 10)
        fill = kwargs.get("fill_char", " ").replace("'", "''")
        return f"RPAD(CAST({column_expr} AS VARCHAR), {width}, '{fill}')"
    else:
        raise ValueError(f"Unknown string operation: {op}")


# ════════════════════════════════════════════════════════════
# DATE FORMATTING
# ════════════════════════════════════════════════════════════

def date_reformat(value, source_fmt, target_fmt="%Y-%m-%d"):
    """
    Parse a date string with source_fmt and reformat to target_fmt.

    Args:
        value:      The date string.
        source_fmt: strftime format of the input (e.g., '%m/%d/%Y').
        target_fmt: strftime format for output (default: '%Y-%m-%d').

    Returns:
        Reformatted date string, or original if parsing fails.
    """
    if value is None:
        return None
    try:
        dt = datetime.strptime(str(value).strip(), source_fmt)
        return dt.strftime(target_fmt)
    except (ValueError, TypeError):
        return str(value)


def date_reformat_sql(column_expr, source_fmt, target_fmt="%Y-%m-%d"):
    """
    Generate DuckDB SQL to parse and reformat a date.

    Uses DuckDB's strftime and strptime functions.
    DuckDB format codes: %Y, %m, %d, %H, %M, %S, etc.
    """
    src = source_fmt.replace("'", "''")
    tgt = target_fmt.replace("'", "''")
    return f"STRFTIME(STRPTIME(CAST({column_expr} AS VARCHAR), '{src}'), '{tgt}')"


# ════════════════════════════════════════════════════════════
# NULL HANDLING
# ════════════════════════════════════════════════════════════

def null_handler(value, default, strategy="replace"):
    """
    Handle null/missing values.

    Args:
        value:    The value to check.
        default:  Default value to use.
        strategy: 'replace' (swap null with default) or 'flag' (append flag text).

    Returns:
        The handled value.
    """
    is_null = (
        value is None
        or (isinstance(value, float) and str(value) == "nan")
        or (isinstance(value, str) and value.strip() == "")
    )
    if is_null:
        if strategy == "flag":
            return f"[NULL -> {default}]"
        return default
    return value


def null_handler_sql(column_expr, default_value):
    """
    Generate DuckDB COALESCE SQL for null handling.
    """
    if isinstance(default_value, str):
        escaped = default_value.replace("'", "''")
        return f"COALESCE(CAST({column_expr} AS VARCHAR), '{escaped}')"
    else:
        return f"COALESCE({column_expr}, {default_value})"


# ════════════════════════════════════════════════════════════
# CONDITIONAL TRANSFORM
# ════════════════════════════════════════════════════════════

def conditional_transform(value, rules):
    """
    Apply IF/CASE logic based on a list of condition rules.

    Args:
        value: The value to evaluate.
        rules: List of dicts:
               [{"condition": "==", "threshold": X, "result": Y}, ...]
               Supported conditions: ==, !=, >, <, >=, <=, contains, startswith, endswith
               Last rule can have condition="else" for default.

    Returns:
        The result of the first matching rule, or the original value.
    """
    for rule in rules:
        cond = rule.get("condition", "").lower()
        threshold = rule.get("threshold")
        result = rule.get("result")

        if cond == "else":
            return result

        try:
            if cond == "==":
                if str(value) == str(threshold):
                    return result
            elif cond == "!=":
                if str(value) != str(threshold):
                    return result
            elif cond == ">":
                if float(value) > float(threshold):
                    return result
            elif cond == "<":
                if float(value) < float(threshold):
                    return result
            elif cond == ">=":
                if float(value) >= float(threshold):
                    return result
            elif cond == "<=":
                if float(value) <= float(threshold):
                    return result
            elif cond == "contains":
                if str(threshold) in str(value):
                    return result
            elif cond == "startswith":
                if str(value).startswith(str(threshold)):
                    return result
            elif cond == "endswith":
                if str(value).endswith(str(threshold)):
                    return result
        except (ValueError, TypeError):
            continue

    return value


def conditional_transform_sql(column_expr, rules):
    """
    Generate DuckDB CASE WHEN SQL from conditional rules.

    Args:
        column_expr: Column name or expression.
        rules:       List of dicts with condition, threshold, result.

    Returns:
        SQL CASE expression string.
    """
    cases = []
    default = column_expr

    for rule in rules:
        cond = rule.get("condition", "").lower()
        threshold = rule.get("threshold")
        result = str(rule.get("result", "")).replace("'", "''")

        if cond == "else":
            default = f"'{result}'"
            continue

        thr_escaped = str(threshold).replace("'", "''")

        if cond == "==":
            cases.append(f"WHEN CAST({column_expr} AS VARCHAR) = '{thr_escaped}' THEN '{result}'")
        elif cond == "!=":
            cases.append(f"WHEN CAST({column_expr} AS VARCHAR) != '{thr_escaped}' THEN '{result}'")
        elif cond in (">", "<", ">=", "<="):
            cases.append(f"WHEN TRY_CAST({column_expr} AS DOUBLE) {cond} {threshold} THEN '{result}'")
        elif cond == "contains":
            cases.append(f"WHEN CAST({column_expr} AS VARCHAR) LIKE '%{thr_escaped}%' THEN '{result}'")
        elif cond == "startswith":
            cases.append(f"WHEN CAST({column_expr} AS VARCHAR) LIKE '{thr_escaped}%' THEN '{result}'")
        elif cond == "endswith":
            cases.append(f"WHEN CAST({column_expr} AS VARCHAR) LIKE '%{thr_escaped}' THEN '{result}'")

    if not cases:
        return column_expr
    return f"CASE {' '.join(cases)} ELSE {default} END"


# ════════════════════════════════════════════════════════════
# CONCATENATE / SPLIT
# ════════════════════════════════════════════════════════════

def concatenate_values(values, separator=" "):
    """
    Combine multiple values into one string.

    Args:
        values:    List of values to concatenate.
        separator: Separator between values (default: space).

    Returns:
        Concatenated string.
    """
    return separator.join(str(v) for v in values if v is not None)


def concatenate_sql(column_exprs, separator=" "):
    """
    Generate DuckDB CONCAT_WS SQL.

    Args:
        column_exprs: List of column expressions.
        separator:    Separator string.

    Returns:
        SQL expression string.
    """
    sep_escaped = separator.replace("'", "''")
    cols = ", ".join(column_exprs)
    return f"CONCAT_WS('{sep_escaped}', {cols})"


def split_value(value, delimiter=",", index=0):
    """
    Split a value by delimiter and return the part at index.

    Args:
        value:     The string to split.
        delimiter: Character to split on.
        index:     0-based index of the part to return.

    Returns:
        The requested part, or None if index is out of range.
    """
    if value is None:
        return None
    parts = str(value).split(delimiter)
    if index < len(parts):
        return parts[index].strip()
    return None


def split_sql(column_expr, delimiter=",", index=1):
    """
    Generate DuckDB STRING_SPLIT SQL.
    Note: DuckDB uses 1-based indexing for list access.
    """
    delim_escaped = delimiter.replace("'", "''")
    return f"TRIM(STRING_SPLIT(CAST({column_expr} AS VARCHAR), '{delim_escaped}')[{index}])"


# ════════════════════════════════════════════════════════════
# PADDING / FORMATTING
# ════════════════════════════════════════════════════════════

def pad_value(value, width=10, fill_char="0", side="left"):
    """
    Pad a value to a fixed width.

    Args:
        value:     The value to pad.
        width:     Target width.
        fill_char: Character to pad with.
        side:      'left' or 'right'.

    Returns:
        Padded string.
    """
    if value is None:
        return None
    s = str(value)
    if side == "left":
        return s.rjust(width, fill_char)
    return s.ljust(width, fill_char)


# ════════════════════════════════════════════════════════════
# CUSTOM SQL EXPRESSION (PASS-THROUGH)
# ════════════════════════════════════════════════════════════

def custom_sql(expression):
    """
    Return a raw DuckDB SQL expression as-is.
    Used for advanced transformations written directly by the user.

    Args:
        expression: Raw DuckDB SQL expression string.

    Returns:
        The expression unchanged (for use in query building).
    """
    return expression


# ════════════════════════════════════════════════════════════
# TRANSFORMATION REGISTRY — maps type names to SQL generators
# ════════════════════════════════════════════════════════════

TRANSFORM_REGISTRY = {
    "type_cast":    type_cast_sql,
    "value_map":    value_map_sql,
    "string":       string_transform_sql,
    "date_format":  date_reformat_sql,
    "null_handler": null_handler_sql,
    "conditional":  conditional_transform_sql,
    "concatenate":  concatenate_sql,
    "split":        split_sql,
    "custom_sql":   custom_sql,
}


def build_sql_expression(column_expr, transform_type, **kwargs):
    """
    Route a transformation request to the correct SQL generator.

    Args:
        column_expr:    Column name or expression.
        transform_type: Key from TRANSFORM_REGISTRY.
        **kwargs:       Arguments for the specific transformer.

    Returns:
        SQL expression string.
    """
    func = TRANSFORM_REGISTRY.get(transform_type)
    if func is None:
        raise ValueError(f"Unknown transform type: {transform_type}. "
                         f"Available: {list(TRANSFORM_REGISTRY.keys())}")
    return func(column_expr, **kwargs)