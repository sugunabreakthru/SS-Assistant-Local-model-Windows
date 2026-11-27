"""
Formula-based calculator for the Dashboard Cane Review "Calculated Table".

Keeps all business-formula calculations logically separate from the SQL Server
queries in DashboardReportService so formulas are easy to inspect, verify, and
maintain without altering database-driven queries.
"""

from __future__ import annotations

from typing import Any


CALCULATED_TABLE_TITLE = "Calculated Table"
CALCULATED_TABLE_SUBTITLE = "Formula-Based Area Abstract in Acres"
CALCULATED_TABLE_FORMULA = (
    "Closing = Opening + Registered Plant Crop * + Registered Ratoon Crop * - Plot Over / Harvested"
)


def calculate_closing_balance(
    opening: float,
    registered_plant: float,
    registered_ratoon: float,
    plot_over_harvested: float,
) -> float:
    """
    Calculate month-end closing balance in Acres using the standard Area Abstract formula:
        Closing = Opening + Registered Plant Crop * + Registered Ratoon Crop * - Plot Over / Harvested
    """
    return round(opening + registered_plant + registered_ratoon - plot_over_harvested, 2)


def calculate_next_opening(previous_closing: float) -> float:
    """
    Carry forward the calculated month-end closing balance as the next month's opening balance.
    """
    return round(previous_closing, 2)


def build_calculated_area_abstract(
    area_abstract: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """
    Build the formula-based "Calculated Table" from the database-driven
    Area Abstract in Acres dataset.

    Inputs reused from `area_abstract` (no extra DB queries):
      - Initial Opening (Month 1 Opening fetched from SQL Server)
      - Registered Plant Crop * (monthly DB values)
      - Registered Ratoon Crop * (monthly DB values)
      - Plot Over / Harvested (monthly DB values)

    Formula chain applied across all months:
      - Month[0].Opening = DB Initial Opening
      - Month[t].Closing = Opening + Registered Plant Crop * + Registered Ratoon Crop * - Plot Over / Harvested
      - Month[t + 1].Opening = Month[t].Closing  (formula-calculated closing)
    """
    if not area_abstract:
        return None

    source_months = area_abstract.get("months") or []
    if not source_months:
        return None

    row_labels_by_key = {
        str(r.get("key")): str(r.get("label"))
        for r in (area_abstract.get("rows") or [])
        if r.get("key") and r.get("label")
    }

    calc_months: list[dict[str, Any]] = []
    opening_vals: list[float] = []
    plant_vals: list[float] = []
    ratoon_vals: list[float] = []
    plotover_vals: list[float] = []
    closing_vals: list[float] = []

    running_opening = round(float(source_months[0].get("opening") or 0.0), 2)

    for src in source_months:
        plant_v = round(float(src.get("registered_plant") or 0.0), 2)
        ratoon_v = round(float(src.get("registered_ratoon") or 0.0), 2)
        po_v = round(float(src.get("plot_over_harvested") or 0.0), 2)
        closing_v = calculate_closing_balance(running_opening, plant_v, ratoon_v, po_v)

        calc_months.append(
            {
                "period": src.get("period"),
                "label": src.get("label"),
                "opening": running_opening,
                "registered_plant": plant_v,
                "registered_ratoon": ratoon_v,
                "plot_over_harvested": po_v,
                "closing": closing_v,
            }
        )
        opening_vals.append(running_opening)
        plant_vals.append(plant_v)
        ratoon_vals.append(ratoon_v)
        plotover_vals.append(po_v)
        closing_vals.append(closing_v)

        running_opening = calculate_next_opening(closing_v)

    row_defs = [
        ("opening", row_labels_by_key.get("opening", "Opening"), opening_vals),
        (
            "registered_plant",
            row_labels_by_key.get("registered_plant", "Registered Plant Crop *"),
            plant_vals,
        ),
        (
            "registered_ratoon",
            row_labels_by_key.get("registered_ratoon", "Registered Ratoon Crop *"),
            ratoon_vals,
        ),
        (
            "plot_over_harvested",
            row_labels_by_key.get("plot_over_harvested", "Plot Over / Harvested"),
            plotover_vals,
        ),
        ("closing", row_labels_by_key.get("closing", "Closing"), closing_vals),
    ]

    return {
        "title": CALCULATED_TABLE_TITLE,
        "subtitle": CALCULATED_TABLE_SUBTITLE,
        "formula_summary": CALCULATED_TABLE_FORMULA,
        "footnote": area_abstract.get("footnote", "Note : * Left Over Cane Included"),
        "months": calc_months,
        "rows": [
            {"key": k, "label": lbl, "values": vals}
            for k, lbl, vals in row_defs
        ],
    }
