"""Intelligent Policy Change Detection — Streamlit dashboard."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from comparison import (
    DEFAULT_MODEL_NAME,
    MAX_FILE_SIZE_MB,
    ComparisonResult,
    DocumentExtractionError,
    compare_documents,
    extract_text,
    inline_word_diff_markdown,
)
from database import (
    delete_comparison,
    get_comparison,
    get_database_info,
    list_comparisons,
    save_comparison,
)
from report import build_pdf_report

APP_DIR = Path(__file__).parent
SAMPLE_OLD_PATH = APP_DIR / "samples" / "old_policy.txt"
SAMPLE_NEW_PATH = APP_DIR / "samples" / "new_policy.txt"

st.set_page_config(
    page_title="PolicyLens AI — Policy change detection",
    page_icon=":material/difference:",
    layout="wide",
)

# Initialize session state so results stay visible across reruns and downloads.
st.session_state.setdefault("comparison_result", None)
st.session_state.setdefault("pdf_bytes", None)
st.session_state.setdefault("csv_bytes", None)
st.session_state.setdefault("compared_at", None)
st.session_state.setdefault("saved_id", None)


@st.cache_resource(show_spinner="Loading sentence-transformer model...")
def load_embedding_model(model_name: str = DEFAULT_MODEL_NAME) -> tuple[Any | None, str | None]:
    """Load the SentenceTransformer model once, or return a clear fallback reason."""
    try:
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer(model_name)
        return model, None
    except Exception as exc:
        return None, str(exc)


def _run_comparison(
    old_name: str,
    old_text: str,
    new_name: str,
    new_text: str,
    engine_choice: str,
    threshold: float,
) -> ComparisonResult:
    """Execute comparison using the selected similarity engine with safe fallback."""
    model = None
    engine_label = "TF-IDF cosine (offline)"
    fallback_note = None

    if engine_choice == "Auto (AI model with offline fallback)":
        model, err = load_embedding_model(DEFAULT_MODEL_NAME)
        if model is not None:
            engine_label = f"Sentence-Transformers ({DEFAULT_MODEL_NAME})"
        else:
            fallback_note = (
                "AI embedding model is not available offline yet, so the comparison "
                "used fast TF-IDF cosine similarity instead."
            )
            engine_label = "TF-IDF cosine (offline fallback)"
    elif engine_choice == "Sentence-Transformers (AI)":
        model, err = load_embedding_model(DEFAULT_MODEL_NAME)
        if model is not None:
            engine_label = f"Sentence-Transformers ({DEFAULT_MODEL_NAME})"
        else:
            fallback_note = (
                f"Could not load {DEFAULT_MODEL_NAME} ({err}). "
                "Used TF-IDF cosine similarity instead."
            )
            engine_label = "TF-IDF cosine (offline fallback)"

    return compare_documents(
        old_name=old_name,
        old_text=old_text,
        new_name=new_name,
        new_text=new_text,
        model=model,
        engine_label=engine_label,
        fallback_note=fallback_note,
        match_threshold=threshold,
    )


def _result_to_dataframe(result: ComparisonResult, statuses: set[str] | None = None) -> pd.DataFrame:
    """Build a display-friendly DataFrame for clause changes."""
    rows = []
    for item in result.changes:
        if statuses is not None and item.status not in statuses:
            continue
        rows.append(
            {
                "ID": item.index,
                "Status": item.status,
                "Similarity": item.similarity,
                "Tags": item.tags if item.tags else ["Unchanged"],
                "Old clause": item.old_text or "—",
                "New clause": item.new_text or "—",
            }
        )
    if not rows:
        return pd.DataFrame(
            {
                "ID": pd.Series(dtype="int64"),
                "Status": pd.Series(dtype="string"),
                "Similarity": pd.Series(dtype="float64"),
                "Tags": pd.Series(dtype="object"),
                "Old clause": pd.Series(dtype="string"),
                "New clause": pd.Series(dtype="string"),
            }
        )
    return pd.DataFrame(rows)


def _store_result(
    result: ComparisonResult,
    *,
    persist: bool = True,
    record_id: int | None = None,
    saved_at: str | None = None,
) -> None:
    """Persist comparison output and downloadable reports in session state and DB."""
    st.session_state["comparison_result"] = result
    st.session_state["pdf_bytes"] = build_pdf_report(result)
    export_df = _result_to_dataframe(result).copy()
    export_df["Tags"] = export_df["Tags"].apply(lambda items: ", ".join(items))
    st.session_state["csv_bytes"] = export_df.to_csv(index=False).encode("utf-8")
    if saved_at:
        st.session_state["compared_at"] = saved_at.replace("T", " ").replace("+00:00", " UTC")
    else:
        st.session_state["compared_at"] = datetime.now().strftime("%d %b %Y, %H:%M")

    if persist:
        try:
            saved = save_comparison(result)
            st.session_state["saved_id"] = saved["id"]
        except Exception as exc:
            st.session_state["saved_id"] = None
            st.warning(f"Comparison succeeded, but could not save to history: {exc}", title="History not saved")
    else:
        st.session_state["saved_id"] = record_id


def _reset_results() -> None:
    st.session_state["comparison_result"] = None
    st.session_state["pdf_bytes"] = None
    st.session_state["csv_bytes"] = None
    st.session_state["compared_at"] = None
    st.session_state["saved_id"] = None


def _render_change_table(df: pd.DataFrame, alt: str, key: str) -> None:
    st.dataframe(
        df,
        column_config={
            "ID": st.column_config.NumberColumn("Clause #", width="small"),
            "Status": st.column_config.TextColumn("Status", width="small"),
            "Similarity": st.column_config.ProgressColumn(
                "Similarity",
                min_value=0.0,
                max_value=100.0,
                format="%.1f%%",
            ),
            "Tags": st.column_config.MultiselectColumn(
                "Category",
                options=[
                    "Timeline / %",
                    "Financial",
                    "Obligation",
                    "Data / privacy",
                    "Wording",
                    "Unchanged",
                ],
                color="auto",
            ),
            "Old clause": st.column_config.TextColumn("Old policy text", width="large"),
            "New clause": st.column_config.TextColumn("New policy text", width="large"),
        },
        hide_index=True,
        key=key,
        alt=alt,
    )


# SIDEBAR SETTINGS
with st.sidebar:
    st.header("Settings", anchor=False)
    engine_choice = st.selectbox(
        "Similarity engine",
        [
            "TF-IDF cosine (fast, offline)",
            "Auto (AI model with offline fallback)",
            "Sentence-Transformers (AI)",
        ],
        index=0,
        key="engine_choice",
        help=(
            "TF-IDF works instantly offline. Sentence-Transformers uses AI embeddings "
            "and downloads all-MiniLM-L6-v2 on first run if internet is available."
        ),
    )
    match_threshold = st.slider(
        "Modified match sensitivity",
        min_value=0.25,
        max_value=0.85,
        value=0.45,
        step=0.05,
        key="match_threshold",
        help=(
            "Lower values pair more clauses as Modified. Higher values require "
            "stronger wording similarity before pairing."
        ),
    )

    st.divider()
    st.caption(
        f"Supported formats: PDF, DOCX (including tables), and TXT up to {MAX_FILE_SIZE_MB} MB."
    )
    st.caption("Scanned image-only PDFs require OCR before uploading.")
    db_info = get_database_info()
    st.caption(f"Storage: {db_info['label']}")

    if st.session_state["comparison_result"] is not None:
        st.button(
            "Clear results",
            icon=":material/delete_sweep:",
            width="stretch",
            on_click=_reset_results,
        )


# HEADER
st.title("PolicyLens AI", anchor=False)
st.caption(
    "Intelligent policy change detection — upload two policy versions to measure similarity, classify added, removed, and modified clauses, and export a report."
)

# UPLOAD SECTION
with st.container(border=True):
    col1, col2 = st.columns(2)
    with col1:
        old_file = st.file_uploader(
            "Old policy document",
            type=["pdf", "docx", "txt"],
            key="old_file",
            help="Upload the previous version of the policy.",
        )
    with col2:
        new_file = st.file_uploader(
            "New policy document",
            type=["pdf", "docx", "txt"],
            key="new_file",
            help="Upload the updated version of the policy.",
        )

    with st.container(horizontal=True, vertical_alignment="center"):
        compare_clicked = st.button(
            "Compare documents",
            icon=":material/compare_arrows:",
            type="primary",
            key="compare_btn",
        )
        sample_clicked = st.button(
            "Try sample policies",
            icon=":material/science:",
            key="sample_btn",
            help="Run a quick demo using the built-in sample policy files.",
        )


# ACTIONS
if compare_clicked:
    if old_file is None or new_file is None:
        st.warning(
            "Please upload both the old policy document and the new policy document before comparing.",
            title="Missing document",
        )
    else:
        try:
            with st.spinner("Extracting text and comparing clauses..."):
                old_text = extract_text(old_file)
                new_text = extract_text(new_file)
                result = _run_comparison(
                    old_file.name,
                    old_text,
                    new_file.name,
                    new_text,
                    engine_choice,
                    match_threshold,
                )
                _store_result(result)
        except DocumentExtractionError as exc:
            st.error(str(exc), title="Could not read document")
        except Exception as exc:
            st.error(
                f"An unexpected error occurred while comparing the documents: {exc}",
                title="Comparison error",
            )

if sample_clicked:
    if not SAMPLE_OLD_PATH.exists() or not SAMPLE_NEW_PATH.exists():
        st.error(
            "Sample policy files were not found in the samples/ folder.",
            title="Sample files missing",
        )
    else:
        try:
            with st.spinner("Comparing sample policy documents..."):
                old_text = SAMPLE_OLD_PATH.read_text(encoding="utf-8")
                new_text = SAMPLE_NEW_PATH.read_text(encoding="utf-8")
                result = _run_comparison(
                    SAMPLE_OLD_PATH.name,
                    old_text,
                    SAMPLE_NEW_PATH.name,
                    new_text,
                    engine_choice,
                    match_threshold,
                )
                _store_result(result)
        except Exception as exc:
            st.error(
                f"Could not run the sample comparison: {exc}",
                title="Sample error",
            )


# RESULTS DASHBOARD
result: ComparisonResult | None = st.session_state["comparison_result"]

if result is not None:
    counts = result.counts
    total_changes = counts["Added"] + counts["Removed"] + counts["Modified"]

    st.divider()

    with st.container(horizontal=True, vertical_alignment="center"):
        st.subheader("Comparison summary", anchor=False)
        st.download_button(
            "Download PDF report",
            data=st.session_state["pdf_bytes"],
            file_name="policy_change_report.pdf",
            mime="application/pdf",
            icon=":material/picture_as_pdf:",
            type="primary",
            key="download_pdf",
        )
        st.download_button(
            "Download CSV",
            data=st.session_state["csv_bytes"],
            file_name="policy_changes.csv",
            mime="text/csv",
            icon=":material/download:",
            key="download_csv",
        )

    saved_suffix = (
        f" · Saved #{st.session_state['saved_id']}"
        if st.session_state["saved_id"] is not None
        else ""
    )
    st.caption(
        f"Compared **{result.old_name}** vs **{result.new_name}** "
        f"· Engine: {result.engine_used} "
        f"· {st.session_state['compared_at']}{saved_suffix}"
    )

    if result.fallback_note:
        st.info(result.fallback_note, title="Using offline engine")

    if total_changes == 0:
        st.success(
            "Both policy documents contain identical clauses. No textual changes were detected.",
            title="No changes found",
        )

    # KPI ROW
    with st.container(horizontal=True):
        st.metric(
            "Semantic similarity",
            f"{result.similarity_score:.2f}%",
            border=True,
            height="stretch",
            help="Overall similarity score between the old and new policy documents.",
        )
        st.metric(
            "Added clauses",
            counts["Added"],
            border=True,
            height="stretch",
        )
        st.metric(
            "Removed clauses",
            counts["Removed"],
            border=True,
            height="stretch",
        )
        st.metric(
            "Modified clauses",
            counts["Modified"],
            border=True,
            height="stretch",
        )
        st.metric(
            "Unchanged clauses",
            counts["Unchanged"],
            border=True,
            height="stretch",
        )

    # VISUAL SUMMARY ROW
    chart_df = pd.DataFrame(
        {
            "Status": ["Modified", "Added", "Removed", "Unchanged"],
            "Count": [
                counts["Modified"],
                counts["Added"],
                counts["Removed"],
                counts["Unchanged"],
            ],
        }
    )

    chart_col, gauge_col = st.columns(2)
    with chart_col.card(
        "Change breakdown",
        icon=":material/bar_chart:",
        caption="Clauses grouped by comparison status",
    ):
        st.echarts_chart(
            {
                "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
                "dataset": {"source": chart_df},
                "xAxis": {"type": "category"},
                "yAxis": {"type": "value", "minInterval": 1},
                "series": [
                    {
                        "type": "bar",
                        "name": "Clauses",
                        "encode": {"x": "Status", "y": "Count"},
                        "label": {"show": True, "position": "top"},
                    }
                ],
            },
            height=260,
            alt=(
                f"Clause counts: {counts['Modified']} modified, "
                f"{counts['Added']} added, {counts['Removed']} removed, "
                f"{counts['Unchanged']} unchanged"
            ),
        )

    with gauge_col.card(
        "Similarity meter",
        icon=":material/speed:",
        caption="Overall document match score (0–100%)",
    ):
        st.echarts_chart(
            {
                "tooltip": {"formatter": "{b}: {c}%"},
                "series": [
                    {
                        "type": "gauge",
                        "startAngle": 180,
                        "endAngle": 0,
                        "min": 0,
                        "max": 100,
                        "progress": {"show": True, "width": 16},
                        "axisLine": {"lineStyle": {"width": 16}},
                        "pointer": {"show": False},
                        "axisTick": {"show": False},
                        "splitLine": {"show": False},
                        "axisLabel": {"show": False},
                        "title": {"show": False},
                        "detail": {
                            "valueAnimation": True,
                            "formatter": "{value}%",
                            "fontSize": 28,
                            "offsetCenter": [0, "-10%"],
                        },
                        "data": [
                            {
                                "value": round(result.similarity_score, 2),
                                "name": "Similarity",
                            }
                        ],
                    }
                ],
            },
            height=260,
            alt=f"Overall document similarity is {result.similarity_score:.2f} percent",
        )

    # DETAILED TABS
    st.subheader("Clause-by-clause review", anchor=False)
    tab_all, tab_mod, tab_add, tab_rem, tab_unchanged, tab_preview = st.tabs(
        [
            f"All changes ({total_changes})",
            f"Modified ({counts['Modified']})",
            f"Added ({counts['Added']})",
            f"Removed ({counts['Removed']})",
            f"Unchanged ({counts['Unchanged']})",
            "Document preview",
        ]
    )

    with tab_all:
        changed_df = _result_to_dataframe(result, statuses={"Modified", "Added", "Removed"})
        if changed_df.empty:
            st.info("No modified, added, or removed clauses.")
        else:
            _render_change_table(
                changed_df,
                alt="Table of all modified, added, and removed policy clauses",
                key="tbl_all_changes",
            )

    with tab_mod:
        if not result.modified:
            st.info("No modified clauses detected.")
        else:
            for item in result.modified:
                tag_str = " · ".join(item.tags) if item.tags else "Wording"
                with st.container(border=True):
                    with st.container(horizontal=True, vertical_alignment="center"):
                        st.markdown(f"**Clause #{item.index}** — :orange[Modified] ({item.similarity:.1f}% similar)")
                        st.caption(tag_str)
                    old_md, new_md = inline_word_diff_markdown(item.old_text, item.new_text)
                    left, right = st.columns(2)
                    with left:
                        st.caption("Old policy")
                        st.markdown(old_md)
                    with right:
                        st.caption("New policy")
                        st.markdown(new_md)

    with tab_add:
        if not result.added:
            st.info("No added clauses detected.")
        else:
            for item in result.added:
                tag_str = " · ".join(item.tags) if item.tags else "General"
                st.success(item.new_text, title=f"Clause #{item.index} · Added ({tag_str})")

    with tab_rem:
        if not result.removed:
            st.info("No removed clauses detected.")
        else:
            for item in result.removed:
                tag_str = " · ".join(item.tags) if item.tags else "General"
                st.error(item.old_text, title=f"Clause #{item.index} · Removed ({tag_str})")

    with tab_unchanged:
        unchanged_df = _result_to_dataframe(result, statuses={"Unchanged"})
        if unchanged_df.empty:
            st.info("No unchanged clauses.")
        else:
            _render_change_table(
                unchanged_df,
                alt="Table of unchanged policy clauses",
                key="tbl_unchanged",
            )

    with tab_preview:
        prev_left, prev_right = st.columns(2)
        with prev_left:
            st.caption(f"Old policy — {result.old_name}")
            st.text_area(
                "Old policy extracted text",
                value=result.old_text,
                height=320,
                disabled=True,
                label_visibility="collapsed",
                key="preview_old",
            )
        with prev_right:
            st.caption(f"New policy — {result.new_name}")
            st.text_area(
                "New policy extracted text",
                value=result.new_text,
                height=320,
                disabled=True,
                label_visibility="collapsed",
                key="preview_new",
            )
else:
    with st.container(border=True):
        st.markdown(
            "Upload both policy files above and click **Compare documents**, "
            "or click **Try sample policies** to see a live example right away."
        )

# SAVED COMPARISON HISTORY
history_expander = st.expander(
    "Recent comparisons",
    icon=":material/history:",
    on_change="rerun",
)
if history_expander.open:
    with history_expander:
        try:
            history_rows = list_comparisons(limit=25)
        except Exception as exc:
            st.error(f"Could not load comparison history: {exc}", title="Database error")
            history_rows = []

        if not history_rows:
            st.info("No saved comparisons yet. Run a comparison to store it here.")
        else:
            history_df = pd.DataFrame(
                [
                    {
                        "ID": row["id"],
                        "Saved": str(row["created_at"]).replace("T", " ").replace("+00:00", " UTC"),
                        "Old policy": row["old_name"],
                        "New policy": row["new_name"],
                        "Similarity": float(row["similarity_score"]),
                        "Modified": row["modified_count"],
                        "Added": row["added_count"],
                        "Removed": row["removed_count"],
                    }
                    for row in history_rows
                ]
            )
            st.dataframe(
                history_df,
                hide_index=True,
                column_config={
                    "ID": st.column_config.NumberColumn("ID", width="small"),
                    "Similarity": st.column_config.ProgressColumn(
                        "Similarity", min_value=0.0, max_value=100.0, format="%.1f%%"
                    ),
                },
                alt="Table of recent saved policy comparisons",
                key="tbl_history",
            )
            labels = {
                row["id"]: f"#{row['id']} — {row['old_name']} → {row['new_name']} ({float(row['similarity_score']):.1f}%)"
                for row in history_rows
            }
            with st.container(horizontal=True, vertical_alignment="bottom"):
                selected_id = st.selectbox(
                    "Select saved comparison",
                    options=list(labels.keys()),
                    format_func=lambda rid: labels[rid],
                    key="history_select_id",
                )
                if st.button("Open saved", icon=":material/open_in_new:", key="history_open_btn"):
                    record = get_comparison(selected_id)
                    if record is None:
                        st.warning("That saved comparison is no longer available.", title="Not found")
                    else:
                        meta, loaded_result = record
                        _store_result(
                            loaded_result,
                            persist=False,
                            record_id=meta["id"],
                            saved_at=meta["created_at"],
                        )
                        st.rerun()
                if st.button("Delete saved", icon=":material/delete:", key="history_del_btn"):
                    delete_comparison(selected_id)
                    if st.session_state["saved_id"] == selected_id:
                        st.session_state["saved_id"] = None
                    st.rerun()

st.divider()
st.caption("Intelligent policy change detection system")
