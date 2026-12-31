import os

import pandas as pd
from checks import (
    check_inconsistent_casing,
    count_blank_like,
    duplicate_row_summary,
    duplicate_value_summary,
    safe_float,
)
from clean import CommandLine, open_table, resolve_input_path, run_command
from meanings import meaning_of


def profile_file(path):
    return profile_table(path, *open_table(path))


def profile_table(path, df, duplicate_column_names, notes):
    if len(df) == 0:
        return {
            "file": path,
            "row_count": 0,
            "column_count": len(df.columns),
            "warning": "This file has columns but zero data rows - there is nothing to profile yet.",
            "columns": {},
            **notes,
        }

    result = {
        "file": path,
        "row_count": len(df),
        "column_count": len(df.columns),
        "duplicate_column_names": duplicate_column_names,
        "duplicate_rows": duplicate_row_summary(df),
        "columns": {}
    }

    result.update(notes)

    for col in df.columns:
        series = df[col]
        col_info = {
            "dtype": str(series.dtype),
            "null_count": int(series.isnull().sum()),
            "null_percent": round(float(series.isnull().mean() * 100), 2),
            "unique_count": int(series.nunique())
        }
        if meaning := meaning_of(col, path):
            col_info["meaning"] = meaning

        if col_info["null_percent"] == 100.0:
            col_info["all_values_null"] = True
            col_info["note"] = "Every value in this column is missing. Consider whether this column is still needed."

        if pd.api.types.is_numeric_dtype(series):
            col_info["mean"] = safe_float(series.mean())
            col_info["median"] = safe_float(series.median())
            col_info["min"] = safe_float(series.min())
            col_info["max"] = safe_float(series.max())
        else:
            top_values = series.value_counts().head(5)
            col_info["top_values"] = {str(k): int(v) for k, v in top_values.items()}

            blank_like_count = count_blank_like(series)
            if blank_like_count > 0:
                col_info["blank_like_count"] = blank_like_count
                col_info["blank_like_note"] = (
                    "Values like empty strings, 'N/A', '-', or 'null' as text were found. "
                    "These are not counted in null_count above but likely represent missing data."
                )

            inconsistent_casing = check_inconsistent_casing(series)
            if inconsistent_casing:
                col_info["inconsistent_casing_example"] = inconsistent_casing

        dup_check = duplicate_value_summary(series, str(col))
        if dup_check:
            col_info["duplicate_values"] = dup_check

        result["columns"][str(col)] = col_info

    return result


def main(argv):
    files = CommandLine("profile.py", "<path-to-file>").parse_args(argv).files
    path = resolve_input_path(files, os.getcwd(), script_name="profile.py")
    report = profile_file(path)
    if not files:
        report["used_last_gathered_file"] = path
    return report


if __name__ == "__main__":
    run_command(main)
