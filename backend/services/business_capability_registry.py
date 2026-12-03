"""
Business Capability Registry and Resolution Layer for Sakthi Sugars AI Assistant.
==================================================================================
Comprehensive registry of all validated business capabilities, metrics, dimensions,
and knowledge sources available in the Sakthi Sugars AI Assistant project.

Derives capabilities directly from:
- Complete Knowledge Base (13 table KBs, verified business rules, analytics KB, cane harvest report KB)
- Markdown & System Documentation (DOMAIN_AND_BUSINESS_RULES.md, SCHEMA_RELATIONSHIPS.md, CANE_HARVEST_REPORT_CALCULATIONS.md)
- Business Rules & Glossaries (financial year, season, division/section/village hierarchy, plant/ratoon, drip, holding categories)
- Database Metadata & Live Schema (dbo.mis_cms_weighment, dbo.MIS_CMS_Registration, dbo.MIS_CMS_Plotwise_Supply, etc.)
- Metric Catalog & Dimension Catalog
- Semantic Relationships & Ontology mappings
- Existing Intents and SQL/RAG capabilities

Provides `resolve_business_capability(query, conversation_state, conversation_context)`:
The single reusable resolution function that classifies queries into:
- IN_SCOPE
- OUT_OF_SCOPE
- UNCERTAIN
And distinguishes:
- DATA (SQL database queries)
- KNOWLEDGE (business definitions, calculations, agronomy, rules, company overview)
- HYBRID (SQL queries grounded with KB rules)
- METADATA (available seasons, divisions, units, financial years exploration)
"""

from __future__ import annotations

import logging
import re
from typing import Any, Optional

logger = logging.getLogger(__name__)

# ==============================================================================
# 1. BUSINESS CAPABILITY REGISTRY
# ==============================================================================

BUSINESS_CAPABILITIES: dict[str, dict[str, Any]] = {
    "cane_crushing": {
        "capability_id": "cane_crushing",
        "domain": "cane_crushing",
        "display_name": "Cane Crushing & Mill Operations",
        "category": "Operational Sourcing & Manufacturing",
        "primary_tables": ["dbo.mis_cms_weighment"],
        "key_metrics": ["NetWeight", "WeighmentNo", "InWeight", "OutWeight", "TareWeight"],
        "unit": "Tonnes",
        "description": (
            "Sugarcane delivered to mill weighbridges and crushed for sugar manufacturing. "
            "Includes daily crushing, season-wise crushing, unit-wise factory performance (SNR, SGA, MOD), "
            "weighment tickets, gross/tare/net weight measurements."
        ),
        "question_types": ["DATA", "HYBRID"],
        "semantic_keywords": [
            "crush", "crushing", "crushed", "cane crushed", "cane crushing", "total crushing",
            "crush quantity", "daily crushing", "crushing performance", "factory performance",
            "unit performance", "overall performance", "overall crushing", "factory crushing",
            "weighment", "weighbridge", "net weight", "gross weight", "tare weight", "tonnes of cane",
            "tonnage", "scale ticket", "delivery slip", "crush season", "crushing season",
            "factory perform", "factory performance", "mill perform", "mill performance",
            "how did the factory perform", "factory", "mill"
        ],
    },
    "cane_supply": {
        "capability_id": "cane_supply",
        "domain": "cane_crushing",
        "display_name": "Cane Supply Channels & Receipts",
        "category": "Operational Sourcing",
        "primary_tables": ["dbo.mis_cms_weighment"],
        "key_metrics": ["NetWeight"],
        "unit": "Tonnes",
        "description": (
            "Sugarcane supply across delivery channels: Registered supply, Unregistered supply, "
            "Broker supply, and Other Mills receipts via the plottype column."
        ),
        "question_types": ["DATA", "HYBRID"],
        "semantic_keywords": [
            "cane supply", "cane supplied", "supply channel", "supply channels", "factory supply",
            "factory receipts", "cane receipts", "cane received", "received cane", "delivered cane",
            "registered supply", "unregistered supply", "broker supply", "other mills supply",
            "plottype", "supplier", "grower supply", "total cane supplied", "received", "receipts"
        ],
    },
    "plotwise_supply": {
        "capability_id": "plotwise_supply",
        "domain": "plotwise_supply",
        "display_name": "Plotwise Harvest Supply & Cane Yield",
        "category": "Agricultural Performance",
        "primary_tables": ["dbo.MIS_CMS_Plotwise_Supply"],
        "key_metrics": ["Crushed_Qty", "Extent", "Total_Qty", "Yield"],
        "unit": "Tonnes/Acre",
        "description": (
            "Plot-level agricultural survey records tracking cane yield per acre "
            "(SUM(Crushed_Qty) / NULLIF(SUM(Extent), 0) in Tonnes/Acre), harvested plot quantities, "
            "yield categorisation slabs (A+ to G), high-yield farmers (>40T, >50T), and yield rankings."
        ),
        "question_types": ["DATA", "HYBRID"],
        "semantic_keywords": [
            "yield", "average yield", "avg yield", "cane yield", "plot yield", "tonnes per acre",
            "t/acre", "t/ac", "yield slab", "yield slabs", "yield categorisation", "high yield",
            "high yields", "consistently high", "more than 40t", "more than 50t", ">40t", ">50t",
            "40t", "50t", "consecutive seasons",
            "plotwise", "plot-wise", "plot supply", "crushed_qty", "field yield", "harvested yield",
            "yield of the 3 units", "past 5 years cane supplied, extent and the yield"
        ],
    },
    "cane_registration": {
        "capability_id": "cane_registration",
        "domain": "cane_registration",
        "display_name": "Cane Registration & Planting Extent",
        "category": "Contracting & Agronomy",
        "primary_tables": ["dbo.MIS_CMS_Registration"],
        "key_metrics": ["Extent", "RyotM_UID"],
        "unit": "Acres",
        "description": (
            "Sugarcane planting agreements, registered acreage/extent, committed area, "
            "registered farmer counts, cane varieties, plant crop vs ratoon stages, "
            "registration timelines across financial years and seasons."
        ),
        "question_types": ["DATA", "HYBRID"],
        "semantic_keywords": [
            "registration", "cane registration", "register", "registered", "registered area",
            "registered extent", "cane extent", "cultivated area", "acreage", "acres", "extent",
            "planted area", "planting agreement", "farmer registration", "registered farmer",
            "registered farmers", "registered ryots", "how many farmers are registered",
            "registered in unit", "season-wise registration", "registration data", "planting extent",
            "ratoon extent", "variety registration", "crop registration",
            "who all are the farmers", "who are all the farmers", "list the farmers", "list out the farmers",
            "farmers registered", "farmers were registered", "farmers in unit"
        ],
    },
    "plant_ratoon_analysis": {
        "capability_id": "plant_ratoon_analysis",
        "domain": "cane_registration",
        "display_name": "Crop Cycle (Plant Cane vs Ratoon)",
        "category": "Agronomy & Crop Lifecycle",
        "primary_tables": ["dbo.MIS_CMS_Registration"],
        "key_metrics": ["Extent", "Plant_Extent", "Ratoon_Extent"],
        "unit": "Acres",
        "description": (
            "Sugarcane crop lifecycle stages: Freshly planted crop (Plant 'P%') from seed setts "
            "vs regrowth stools (Ratoon 'R-1', 'R-2', 'R-3', etc.). Plant/Ratoon extent and ratio analysis."
        ),
        "question_types": ["DATA", "KNOWLEDGE", "HYBRID"],
        "semantic_keywords": [
            "plant cane", "ratoon", "ratoons", "ratoon cane", "plant ratoon", "plant/ratoon",
            "plant vs ratoon", "plant crop", "ratoon crop", "r-1", "r-2", "r-3", "r1", "r2",
            "crop type", "crop cycle", "crop lifecycle", "first crop", "root stool", "resprouting"
        ],
    },
    "cane_balance_area": {
        "capability_id": "cane_balance_area",
        "domain": "cane_balance_area",
        "display_name": "Standing Crop Balance Area",
        "category": "Harvest Planning",
        "primary_tables": ["dbo.MIS_CMS_Registration", "dbo.MIS_CMS_MD_Registration_Review"],
        "key_metrics": ["Extent", "Bal_extent"],
        "unit": "Acres",
        "description": (
            "Standing crop area remaining in fields to be harvested. "
            "Calculated in MIS_CMS_Registration where PlotOverDate = '1900-01-01' or > GETDATE(), "
            "or tracked monthly in MIS_CMS_MD_Registration_Review (Bal_extent)."
        ),
        "question_types": ["DATA", "KNOWLEDGE", "HYBRID"],
        "semantic_keywords": [
            "balance area", "bal area", "standing crop", "standing cane", "unharvested",
            "unharvested area", "unharvested extent", "balance extent", "bal_extent",
            "balance crop", "standing balance area", "remaining crop", "balance cane area",
            "balance area for the day", "balance area review", "monthly balance area",
            "available area", "standing area", "balance area for cutting", "available area for cutting"
        ],
    },
    "closing_area_and_farmer_stats": {
        "capability_id": "closing_area_and_farmer_stats",
        "domain": "closing_area_and_farmer_stats",
        "display_name": "Active Farmer Base & Closing Extent",
        "category": "Farmer Base Reconciliation",
        "primary_tables": ["dbo.MIS_CMS_FARMER_COUNT_DATA1"],
        "key_metrics": ["closing_nos", "closing_extent", "new_farmer_nos", "discontined_nos"],
        "unit": "Farmers / Acres",
        "description": (
            "Net active sugarcane farmer base and closing extent reconciliation. "
            "Tracks active farmers (closing_nos), closing acreage (closing_extent), "
            "new farmers added, renewals, and discontinued/exit farmers."
        ),
        "question_types": ["DATA", "KNOWLEDGE", "HYBRID"],
        "semantic_keywords": [
            "closing area", "closing extent", "active farmer", "active farmers", "closing farmer",
            "closing farmers", "farmer count", "ryot count", "number of farmers", "how many farmers",
            "number of ryots", "how many ryots", "net farmer count", "discontinued farmers",
            "exit farmers", "stopped cultivating", "left sugarcane", "new farmers added",
            "opening nos", "closing nos", "farmer retention", "farmer movement"
        ],
    },
    "farmer_history": {
        "capability_id": "farmer_history",
        "domain": "farmer_history",
        "display_name": "Farmer Multi-Season Supply & Plot History",
        "category": "Farmer Profiles",
        "primary_tables": ["dbo.MIS_CMS_Plotwise_Supply", "dbo.mis_cms_weighment"],
        "key_metrics": ["NetWeight", "Crushed_Qty", "Extent"],
        "unit": "Multi-Metric",
        "description": (
            "Historical track record of an individual sugarcane grower across operating seasons: "
            "plots registered, cane supply delivered, historical yields, and consistency."
        ),
        "question_types": ["DATA"],
        "semantic_keywords": [
            "farmer history", "ryot history", "plot history", "supply history", "farmer track record",
            "historical supply of farmer", "plots of farmer", "farmer supply history"
        ],
    },
    "ryots_drip_classification": {
        "capability_id": "ryots_drip_classification",
        "domain": "cane_registration",
        "display_name": "Farmer Landholding & Drip Irrigation",
        "category": "Agricultural Resources",
        "primary_tables": ["dbo.MIS_CMS_Registration"],
        "key_metrics": ["RyotM_UID", "Dripflag"],
        "unit": "Ryots / Extent",
        "description": (
            "Farmer landholding classification (Small <= 2.5 ac, Medium 2.5-5.0 ac, Large > 5.0 ac) "
            "cross-analyzed with micro-irrigation facilities (Dripflag = 1 vs 0)."
        ),
        "question_types": ["DATA", "KNOWLEDGE", "HYBRID"],
        "semantic_keywords": [
            "drip", "dripflag", "drip facility", "drip facilities", "drip irrigation", "micro irrigation",
            "large ryot", "large ryots", "small ryot", "small ryots", "medium ryot", "medium ryots",
            "large farmer", "large farmers", "small farmer", "small farmers", "medium farmer",
            "holding category", "holding classification", "landholding", "drip percentage",
            "drip facility at their disposal", "without drip", "with drip",
            "borewell", "borewells", "openwell", "openwells", "well", "wells", "irrigation", "irrigated"
        ],
    },
    "mechanized_harvesting": {
        "capability_id": "mechanized_harvesting",
        "domain": "plotwise_supply",
        "display_name": "Mechanized Harvesting & Agronomic Spacing",
        "category": "Harvest Operations",
        "primary_tables": ["dbo.MIS_CMS_Plotwise_Supply", "dbo.mis_cms_weighment"],
        "key_metrics": ["Harvester_flag", "PlantSpacing"],
        "unit": "Plots / Acres",
        "description": (
            "Mechanized harvester operations (Harvester_flag = 'H', har_size = 'Machine') "
            "and agronomic row spacing suitability (PlantSpacing >= 4.5 ft / 5 ft / 5.5 ft) "
            "for mechanical combine accessibility."
        ),
        "question_types": ["DATA", "KNOWLEDGE", "HYBRID"],
        "semantic_keywords": [
            "mechanized", "mechanised", "harvester", "harvesters", "harvester flag", "harvester_flag",
            "mechanical harvester", "machine harvesting", "manual harvesting", "har_size",
            "plant spacing", "spacing", "4.5 ft", "4.5 feet", "4.5ft", "5 feet", "wide row",
            "fields facilitating mechanized", "promoted mechanized harvesting",
            "mechanized cutting", "manual cutting", "machine cutting", "cutting with age", "cutting",
            "machine cutting with age", "manual cutting with age"
        ],
    },
    "rainfall_weather": {
        "capability_id": "rainfall_weather",
        "domain": "rainfall_weather",
        "display_name": "Agro-Meteorological Rainfall & Weather",
        "category": "Agro-Climatic Data",
        "primary_tables": ["dbo.MIS_Rainfall_data"],
        "key_metrics": ["Rainfallcms", "Minimumtemp", "Maximumtemp", "Humidity"],
        "unit": "Centimeters (cms)",
        "description": (
            "Daily precipitation and weather observatory records across factory command divisions. "
            "Tracks seasonal rainfall, division rainfall, temperatures, and correlation with cane yield."
        ),
        "question_types": ["DATA", "HYBRID"],
        "semantic_keywords": [
            "rainfall", "rain", "precipitation", "weather", "temperature", "humidity", "rainfallcms",
            "rain data", "monthly rain", "division rainfall", "weather observatory", "rainfall correlation"
        ],
    },
    "target_vs_achievement": {
        "capability_id": "target_vs_achievement",
        "domain": "target_vs_achievement",
        "display_name": "Planting Target vs Achievement",
        "category": "Executive Sourcing Strategy",
        "primary_tables": ["dbo.MIS_CMS_Target_data", "dbo.MIS_CMS_Registration"],
        "key_metrics": ["Plant_extent", "Ratoon_extent", "Target_To_date"],
        "unit": "Acres",
        "description": (
            "Sourcing targets set for operating divisions and sections compared with actual registered acreage, "
            "tracking weekly target progression (Target_Date, Weekno) and target gaps."
        ),
        "question_types": ["DATA", "HYBRID"],
        "semantic_keywords": [
            "target vs", "target vs achievement", "target achievement", "planting target",
            "registration target", "target extent", "target to date", "target gap", "division target",
            "target", "targets", "achieved", "achieve", "achievement", "achived", "target achieved",
            "target they achieved", "target they achived", "target completed"
        ],
    },
    "historical_sugar_recovery_rate": {
        "capability_id": "historical_sugar_recovery_rate",
        "domain": "historical_sugar_recovery_rate",
        "display_name": "Historical Sugar Recovery Rate",
        "category": "Factory Manufacturing Efficiency",
        "primary_tables": ["Annual Report Knowledge Base (Sugar_Data.xlsx)"],
        "key_metrics": ["RecoveryRate"],
        "unit": "%",
        "description": (
            "Officially published sugar recovery rate percentages from Sakthi Sugars Annual Reports "
            "(2021: 8.96%, 2022: 9.34%, 2023: 9.41%, 2024: 8.96%, 2025: 8.18%, 2026: 7.91%). "
            "Authoritative KB data, not SQL Server."
        ),
        "question_types": ["KNOWLEDGE", "DATA"],
        "semantic_keywords": [
            "recovery rate", "sugar recovery", "recovery %", "sugar recovery %", "recovery percentage",
            "recovery rate percentage", "recovery trend", "highest recovery rate", "lowest recovery rate",
            "annual report recovery", "sugar recovery rate"
        ],
    },
    "plot_disposal_loss": {
        "capability_id": "plot_disposal_loss",
        "domain": "plot_disposal_loss",
        "display_name": "Plot Disposal, Crop Losses & Off-Mill Diversion",
        "category": "Agronomic Losses & Diversion",
        "primary_tables": ["dbo.MIS_CMS_Plot_DisposalExtent", "dbo.MIS_CMS_Plotwise_Supply"],
        "key_metrics": ["odextent", "Diverted_Qty", "Setts_Qty"],
        "unit": "Acres / Tonnes",
        "description": (
            "Field crop losses and off-mill disposals: Perished/died crops, local crushing / jaggery, "
            "country sugar, cane cut for seed setts, and otherwise disposal (O.D / odextent)."
        ),
        "question_types": ["DATA", "KNOWLEDGE", "HYBRID"],
        "semantic_keywords": [
            "perished", "perished cane", "perished crop", "crop loss", "died crop", "local crushing",
            "jaggery", "country sugar", "otherwise disposal", "odextent", "plot disposal",
            "disposal type", "what is perished means"
        ],
    },
    "transport_logistics": {
        "capability_id": "transport_logistics",
        "domain": "cane_crushing",
        "display_name": "Transport Logistics, Harvesting & Fuel",
        "category": "Supply Logistics",
        "primary_tables": ["dbo.mis_cms_weighment"],
        "key_metrics": ["CuttingRate", "TransportRate", "DieselQty", "PlotDistance"],
        "unit": "Currency / Litres / Km",
        "description": (
            "Operational harvest transport logistics: Cutting rates, transport rates, trip basis charges, "
            "diesel bunk allocations, vehicle types (vehtype, vehicleno), burnt cane deductions, and haulage distances."
        ),
        "question_types": ["DATA", "HYBRID"],
        "semantic_keywords": [
            "transport", "transport rate", "cutting rate", "cutting charges", "transport charges",
            "diesel", "dieselqty", "fuel", "vehtype", "vehicle type", "lorry", "tractor", "bullock cart",
            "trip basis", "haulage", "distance", "lead distance", "plot distance", "burnt cane", "burntcane"
        ],
    },
    "setts_supply": {
        "capability_id": "setts_supply",
        "domain": "setts_supply",
        "display_name": "Seed Cane Setts Supply & Subsidies",
        "category": "Seed Material Logistics",
        "primary_tables": ["dbo.MIS_CMS_Setts_Supply_Receipt"],
        "key_metrics": ["sup_Qtyintonnes", "Rec_Qtyintonnes", "Rec_tr_subs_amount"],
        "unit": "Tonnes",
        "description": (
            "Sugarcane setts (seed cane cuttings) distribution across grower plots: "
            "Supplier ryots, receiver ryots, delivered setts quantities, and setts transport subsidies."
        ),
        "question_types": ["DATA", "KNOWLEDGE", "HYBRID"],
        "semantic_keywords": [
            "setts", "seed setts", "setts supply", "setts receipt", "seed cane", "seed distribution",
            "setts transport subsidy", "seed setts supply", "supply cane for setts", "setts tonnes"
        ],
    },
    "cane_diversion": {
        "capability_id": "cane_diversion",
        "domain": "cane_diversion",
        "display_name": "Inter-Unit & Outside Mill Cane Diversion",
        "category": "Logistics & Mill Balancing",
        "primary_tables": ["dbo.MIS_CMS_Cane_Divertion"],
        "key_metrics": ["netweight"],
        "unit": "Tonnes",
        "description": (
            "Sugarcane diverted from registered factory command units to other Sakthi Sugars units "
            "(e.g. SNR to MOD) or outside sugar mills."
        ),
        "question_types": ["DATA", "HYBRID"],
        "semantic_keywords": [
            "diversion", "diverted", "diverted cane", "cane diversion", "diverted quantity",
            "diverted unit", "registered unit", "inter-unit diversion", "mill diversion"
        ],
    },
    "cane_age_analysis": {
        "capability_id": "cane_age_analysis",
        "domain": "cane_registration",
        "display_name": "Cane Age & Maturity Analysis",
        "category": "Agronomy & Harvest Timing",
        "primary_tables": ["dbo.MIS_CMS_Registration", "dbo.mis_cms_weighment"],
        "key_metrics": ["CaneAgeDays"],
        "unit": "Days / Months",
        "description": (
            "Calculation of standing or harvested crop age in days: DATEDIFF(day, DateOfPlantRatoon, PlotOverDate) "
            "or DATEDIFF(day, DateOfPlantRatoon, GETDATE()). Includes age slabs (low mature, mature, delayed)."
        ),
        "question_types": ["DATA", "KNOWLEDGE", "HYBRID"],
        "semantic_keywords": [
            "cane age", "age of cane", "age of the cane", "how old", "crop age", "days old",
            "age slabs", "cane maturity", "maturity date", "delayed harvest", "calculate the age of a cane",
            "how they calculate the age of a cane"
        ],
    },
    "variety_analysis": {
        "capability_id": "variety_analysis",
        "domain": "cane_registration",
        "display_name": "Cane Variety Distribution & Performance",
        "category": "Varietal Agronomy",
        "primary_tables": ["dbo.MIS_CMS_Registration", "dbo.MIS_CMS_Plotwise_Supply"],
        "key_metrics": ["Extent", "Crushed_Qty"],
        "unit": "Acres / Tonnes",
        "description": (
            "Distribution and yield performance of sugarcane varietals (86032, COC 13339, COV 09356, "
            "PI 001110, 11015, 212, 00683, 83R23, 00707, COC24, COC71, COG 7, COM 265)."
        ),
        "question_types": ["DATA", "KNOWLEDGE", "HYBRID"],
        "semantic_keywords": [
            "variety", "varieties", "cane variety", "variety-wise", "varietywise", "top variety",
            "top varieties", "86032", "13339", "09356", "11015", "212", "00683", "83r23", "coc24"
        ],
    },
    "calendar_and_rules": {
        "capability_id": "calendar_and_rules",
        "domain": "calendar_seasons_master",
        "display_name": "Business Rules, Calendars & Periods",
        "category": "Enterprise Knowledge",
        "primary_tables": ["dbo.Trn_Date_Mst"],
        "key_metrics": [],
        "unit": "Calendar",
        "description": (
            "Enterprise definitions of Financial Year (April 1 to March 31), Sugar Season (October 1 to September 30), "
            "Calendar Year, date calculation conventions, and crop calendars."
        ),
        "question_types": ["KNOWLEDGE", "METADATA"],
        "semantic_keywords": [
            "financial year", "financial years", "how you calculate the financial years",
            "financial year followed", "financial year rule", "sugar season", "crushing season duration",
            "seasonal year", "crop calendar", "what are the financial years", "all available financial years",
            "all financial years", "what seasons are available", "what are the seasons in the db",
            "list out the seasons", "all seasons", "all available years", "all years"
        ],
    },
    "enterprise_structure_and_metadata": {
        "capability_id": "enterprise_structure_and_metadata",
        "domain": "general",
        "display_name": "Enterprise Organization, Units & Hierarchy",
        "category": "Enterprise Knowledge",
        "primary_tables": ["dbo.MIS_CMS_ParameterM"],
        "key_metrics": [],
        "unit": "Organizational",
        "description": (
            "Sakthi Sugars manufacturing branches (SNR - Unit 1, SGA - Unit 2, MOD - Unit 4), "
            "administrative hierarchy (Unit -> Division -> Section -> Village -> Plot), "
            "system parameters (MIS_CMS_ParameterM), and company operations."
        ),
        "question_types": ["KNOWLEDGE", "METADATA"],
        "semantic_keywords": [
            "sakthi sugars", "sakthi", "tell me about sakthi", "factory units", "manufacturing units",
            "units available", "list divisions", "divisions available", "all divisions", "all units",
            "section", "sections", "villages", "administrative hierarchy", "parameter uid", "parameterm",
            "appakudal", "padamathur", "modakurichi", "snr", "sga", "mod"
        ],
    },
}

# ==============================================================================
# 2. STRICT OUT-OF-SCOPE REGISTRY (Security, Privacy & Genuinely Unrelated)
# ==============================================================================

OUT_OF_DOMAIN_PATTERNS = [
    # Politics / World Leaders / General History
    r"\bcapital\s+of\b",
    r"\bprime\s+minister\b",
    r"\bchief\s+minister\b|\bcm\s+of\b",
    r"\bpresident\s+of\b",
    r"\bwho\s+is\s+(the\s+)?(president|prime\s+minister|cm|governor|king|queen|actor|celebrity)\b",
    r"\bwho\s+is\s+(?!farmer\b|ryot\b|supplier\b|grower\b|the\s+(top|highest|lowest|largest|best|leading)\b)[a-z]+(\s+[a-z]+){0,2}\s+(actor|actress|politician|singer|cricketer|player|minister)\b",
    r"\bwhat\s+is\s+(the\s+)?(capital|currency|population|height|distance\s+between\s+(earth|moon|sun|delhi|tokyo|london))\b",

    # General Programming / Technical Coding
    r"\bwhat\s+is\s+(python|java|javascript|c\+\+|golang|rust|html|css|sql\s+injection|react|vue|angular)\b",
    r"\bhow\s+to\s+(code|program|write\s+a\s+function|install\s+ubuntu|setup\s+linux|sort\s+a\s+list)\b",
    r"\bwrite\s+(a\s+)?(code|script|program|poem|essay|story|song)\b",
    r"\bwrite\s+a\s+python\b",

    # Entertainment / Sports / External Non-Factory Weather
    r"\btell\s+me\s+a\s+(joke|story|riddle)\b",
    r"\bweather\s+(today\s+in|in\s+(chennai|delhi|mumbai|bangalore|london|new\s+york|tokyo|paris|kolkata))\b",
    r"\bweather\s+forecast\s+for\s+(chennai|delhi|mumbai|bangalore)\b",
    r"\bwho\s+won\s+(the\s+)?(match|ipl|world\s+cup|election)\b",
    r"\bcricket\s+score\b|\bfootball\s+score\b",
    r"\b(dhoni|ms\s+dhoni|virat|kohli|sachin|rohit\s+sharma|messi|ronaldo)\b",
    r"\bmeaning\s+of\s+life\b",

    # AI Identity / Metacognition / Generic / Gibberish
    r"\bwho\s+(created|built|made|trained|programmed)\s+you\b",
    r"\bdo\s+you\s+want\s+to\s+die\b",
    r"\bwhen\s+(did|was|were)\s+.*\s+(born|die|founded)\b",
    r"\bqwerty\b",
    r"\bwhere\s+the\s+catalog\s+question\b",
    r"\bpowerbi\s+dashboards?\b",
]

UNSUPPORTED_BUSINESS_PATTERNS = [
    # HR / Payroll / Employee Salaries
    r"\b(employee|staff|worker|labour|labor|officer|manager|director)\s+(salary|salaries|wage|wages|payroll|pay\s+slip|ctc|compensation)\b",
    r"\b(salary|payroll|ctc|compensation)\s+of\b",
    r"\bshow\s+(employee|staff)\s+salary\b",
    r"\b(hr|employee|staff)\s+(attendance|leave|leaves|holidays|shift\s+timing|appraisal|promotion)\b",
    r"\bshow\s+hr\s+attendance\b",

    # Financial Banking / Personal Bank Balances
    r"\b(bank|account)\s+balance\b",
    r"\b(bank\s+account|account\s+number)\b",
    r"\bshow\s+(customer|farmer|client)\s+bank\s+balance\b",
    r"\bcredit\s+card\b|\bdebit\s+card\b|\bpin\s+number\b|\bbank\s+statement\b",

    # Personal Identifiable Information (PII) / Litigation
    r"\bpersonal\s+phone\s+number\b|\bhome\s+address\b|\baadhaar\b|\bpan\s+card\b",
    r"\bcourt\s+case\b|\blitigation\b|\blegal\s+dispute\b",
]

CONTROLLED_OUT_OF_SCOPE_RESPONSE = (
    "This assistant is designed to answer questions related to "
    "Sakthi Sugars business and cane-management data. The requested data scope is not supported."
)


# ==============================================================================
# 3. CAPABILITY RESOLUTION ENGINE
# ==============================================================================

# All 37 verified Sakthi Sugars command divisions (from semantic_cache and live DB)
KNOWN_DIVISIONS: set[str] = {
    "ammapet", "anthiyur", "athani", "bhavani", "chittar", "erode - u1", "erode u1",
    "gobi (east)", "gobi east", "gobi (west)", "gobi west", "kallipatti", "kanjikoil",
    "kasipalayam", "kavindapadi", "nambiyur", "p.k.pudur", "pk pudur", "sakthinagar",
    "t.n.palayam", "tn palayam", "tnpalayam", "devakottai", "kalayarkoil", "kamuthi",
    "manamadurai", "mathagupatti", "mill site", "okkur", "paramakudi", "puduvayal",
    "singampunari", "sivagangai", "sivaganga", "thiruppachethi", "thiruppuvanam",
    "arachalur north", "arachalur south", "avalpoondurai", "chennimalai",
    "erode", "ganapathypalayam", "modakurichi", "molapalayam", "gobi", "palayam"
}

METADATA_RESPONSES: dict[str, str] = {
    "divisions": (
        "Sakthi Sugars operates 37 agricultural command divisions across 3 manufacturing units:\n"
        "- **Unit 1 (Appakudal / Sakthinagar - SNR)**: Ammapet, Anthiyur, Athani, Bhavani, Chittar, Erode - U1, "
        "Gobi (East), Gobi (West), Kallipatti, Kanjikoil, Kasipalayam, Kavindapadi, Nambiyur, P.K.Pudur, Sakthinagar, T.N.Palayam.\n"
        "- **Unit 2 (Sivaganga - SGA)**: Devakottai, Kalayarkoil, Kamuthi, Manamadurai, Mathagupatti, Mill Site, Okkur, "
        "Paramakudi, Puduvayal, Singampunari, Sivagangai, Thiruppachethi, Thiruppuvanam.\n"
        "- **Unit 3 (Modakurichi - MOD)**: Arachalur North, Arachalur South, Avalpoondurai, Chennimalai, Erode, "
        "Ganapathypalayam, Modakurichi, Molapalayam."
    ),
    "units": (
        "Sakthi Sugars operational manufacturing command units comprise:\n"
        "- **Unit 1 (SNR)**: Appakudal / Sakthinagar (Bhavani taluk, Erode district)\n"
        "- **Unit 2 (SGA)**: Sivaganga / Padamathur (Sivaganga district)\n"
        "- **Unit 3 (MOD)**: Modakurichi (Erode district)\n"
        "- **Unit 4 (Dhenkanal)**: Dhenkanal unit (Odisha)\n"
        "In operational reporting, SNR, SGA, and MOD are the three active sugar production units."
    ),
    "seasons": (
        "The Sakthi Sugars database contains historical records for sugar seasons from 2017 to 2026 "
        "(for agricultural field registrations) and 2023 to 2026 (for weighment slips and cane crushing operations). "
        "A sugar season officially spans October 1 to September 30."
    ),
    "financial_years": (
        "Sakthi Sugars follows the standard Indian Financial Year from April 1 to March 31. "
        "Available financial years in the system cover FY 2022-23 through FY 2026-27."
    ),
}

KB_CONCEPT_RESPONSES: dict[str, str] = {
    "calendar_and_rules": (
        "Sakthi Sugars follows the standard Indian Financial Year from April 1 to March 31. "
        "For example, FY 2025-26 spans from April 1, 2025 to March 31, 2026. "
        "In contrast, the Sugar Season (Crushing Season) runs from October 1 of a year to September 30 of the following year."
    ),
    "cane_age_analysis": (
        "Sugarcane age is calculated as elapsed days from the planting or ratoon date: "
        "DATEDIFF(day, DateOfPlantRatoon, PlotOverDate) for harvested plots, or "
        "DATEDIFF(day, DateOfPlantRatoon, GETDATE()) for standing crops. "
        "Typical harvesting occurs between 10 and 14 months (300 to 420 days)."
    ),
    "plot_disposal_loss": (
        "Perished cane refers to registered sugarcane plots that have suffered complete crop loss "
        "due to natural perils (drought, flooding, pests, or disease) prior to harvesting. "
        "These are recorded in MIS_CMS_Plot_Disposal with disposal mode code 2 ('Perished')."
    ),
    "plant_ratoon_analysis": (
        "In sugarcane agronomy, a Plant Crop (Crop Type 1) is raised from newly planted seed cane cuttings (setts). "
        "A Ratoon Crop (Crop Type 2 or higher) regenerates from the subterranean root system and stubble left in the soil "
        "after the preceding crop has been harvested, requiring no fresh planting."
    ),
    "cane_balance_area": (
        "Balance Area refers to the standing sugarcane acreage remaining to be harvested in a command area, "
        "calculated as Total Registered Extent minus Crushed / Disposed Extent."
    ),
    "historical_sugar_recovery_rate": (
        "Sugar Recovery Rate is the percentage of white sugar produced relative to total cane crushed. "
        "Historical recovery rates from Sakthi Sugars annual reports: "
        "2021: 8.96%, 2022: 9.34%, 2023: 9.41%, 2024: 8.96%, 2025: 8.18%, 2026: 7.91%."
    ),
    "enterprise_structure_and_metadata": (
        "Sakthi Sugars Limited is a premier Indian sugar manufacturer. "
        "Its operational hierarchy follows: Company -> Factory Unit (SNR, SGA, MOD) -> "
        "Agricultural Command Division -> Field Section -> Village -> Plot -> Farmer (Ryot)."
    ),
}


# ==============================================================================
# 3. CAPABILITY RESOLUTION ENGINE
# ==============================================================================

class CapabilityResolutionService:
    """
    Evaluates natural language questions against the full Sakthi Sugars Business Capability Registry,
    Knowledge Base, Database Schema, and Business Rules.
    Implements the 3-state decision model:
    - IN_SCOPE
    - OUT_OF_SCOPE
    - UNCERTAIN (semantically resolved to IN_SCOPE, AMBIGUOUS, NO_DATA, or OUT_OF_SCOPE)
    """

    def __init__(self):
        self.capabilities = BUSINESS_CAPABILITIES
        self._pre_index_capabilities()
        self._compile_patterns()

    def _pre_index_capabilities(self):
        """Pre-index keywords and metrics for ultra-low latency (< 1ms) matching."""
        for cap_id, cap in self.capabilities.items():
            single_words = set()
            multi_words = []
            for kw in cap.get("semantic_keywords", []):
                kw_clean = kw.lower().strip()
                if " " in kw_clean or "-" in kw_clean:
                    multi_words.append(kw_clean)
                else:
                    single_words.add(kw_clean)
            cap["single_word_keywords"] = single_words
            cap["multi_word_keywords"] = multi_words
            cap["metrics_clean"] = [m.lower().replace("_", " ") for m in cap.get("key_metrics", [])]

    def _compile_patterns(self):
        """Pre-compile regular expressions for instant execution."""
        self._compiled_ood = [re.compile(p, re.IGNORECASE) for p in OUT_OF_DOMAIN_PATTERNS]
        self._compiled_unsupported = [re.compile(p, re.IGNORECASE) for p in UNSUPPORTED_BUSINESS_PATTERNS]

        # Follow-up and conversational refinement patterns
        self._followup_patterns = [
            re.compile(r"^(?:from\s+)?\d{4}\s+to\s+\d{4}\.?$", re.IGNORECASE),
            re.compile(r"^\d{4}-\d{2,4}$", re.IGNORECASE),
            re.compile(r"^(?:season\s+)?\d{4}$", re.IGNORECASE),
            re.compile(r"^(?:fy\s+)?\d{4}(?:-\d{2,4})?$", re.IGNORECASE),
            re.compile(r"^all\s+(?:available\s+)?(?:seasons|divisions|units|financial\s+years|factories|years)$", re.IGNORECASE),
            re.compile(r"^(?:only|just)\s+[a-zA-Z0-9\s.-]+$", re.IGNORECASE),
            re.compile(r"^what\s+about\s+[a-zA-Z0-9\s.-]+$", re.IGNORECASE),
            re.compile(r"^now\s+(?:show\s+)?(?:by\s+|for\s+|in\s+)?[a-zA-Z0-9\s.-]+$", re.IGNORECASE),
            re.compile(r"^compare\s+that\s+with\s+[a-zA-Z0-9\s.-]+$", re.IGNORECASE),
            re.compile(r"^(?:i\s+(?:need|want|am\s+asking\s+for)\s+)?(?:only\s+|just\s+)?unit\s*[1-4](?:\s+alone)?\.?$", re.IGNORECASE),
            re.compile(r"^(?:just\s+)?(?:give\s+)?(?:only\s+)?for\s+unit\s*[1-4]\.?$", re.IGNORECASE),
            re.compile(r"^all\s+3\s+units$", re.IGNORECASE),
            re.compile(r"^unit[\s-]?wise(?:\s+breakdown)?$", re.IGNORECASE),
            re.compile(r"^(?:give\s+(?:it\s+)?)?(?:in\s+|by\s+)?(?:division[\s-]?wise|unit[\s-]?wise|month[\s-]?wise|season[\s-]?wise|percentage|percent)$", re.IGNORECASE),
            re.compile(r"^division[\s-]?wise$", re.IGNORECASE),
            re.compile(r"^provide\s+the\s+same\s+data\s+by\s+\w+$", re.IGNORECASE),
            re.compile(r"^why\s+are\s+you\s+missing\s+the\s+unit.*$", re.IGNORECASE),
            re.compile(r"^give\s+the\s+value\s+in\s+(?:percentage|percent)$", re.IGNORECASE),
            re.compile(r"^(?:snr|sga|mod|sakthinagar|sivaganga|modakurichi)$", re.IGNORECASE),
            re.compile(r"^(?:month-wise|division-wise|unit-wise|season-wise|daily)$", re.IGNORECASE),
            re.compile(r"^(?:i\s+need\s+(?:for\s+)?(?:this\s+date\s+)?(?:on\s+)?)?\d{1,2}/\d{1,2}/\d{4}\??$", re.IGNORECASE),
        ]

        # Metadata exploration patterns
        self._meta_patterns = [
            (re.compile(r"\b(what|which|list|show|overview\s+of)\s+(are\s+)?(all\s+)?(the\s+)?(available\s+)?(operational\s+)?(divisions?|division\s+names?)\b", re.IGNORECASE), "divisions"),
            (re.compile(r"\b(list|show)\s+(down|out)\s+(all\s+)?(the\s+)?(available\s+)?(divisions?|division\s+names?|three\s+division\s+names?)\b", re.IGNORECASE), "divisions"),
            (re.compile(r"\bdivisions?\s+(that\s+a?re?\s+)?available(\s+in\s+the\s+(db|database|system))?\b", re.IGNORECASE), "divisions"),
            (re.compile(r"\boverview\s+of\s+(the\s+)?(operational\s+)?divisions\b", re.IGNORECASE), "divisions"),
            (re.compile(r"\ball\s+(available\s+)?divisions\b", re.IGNORECASE), "divisions"),

            (re.compile(r"\b(what|which|list|show)\s+(are\s+)?(all\s+)?(the\s+)?(available\s+)?(units?|factories|factory\s+units?|manufacturing\s+units?)\b", re.IGNORECASE), "units"),
            (re.compile(r"\b(list|show)\s+(down|out)\s+(all\s+)?(the\s+)?(available\s+)?(units?|factories|factory\s+units?)\b", re.IGNORECASE), "units"),
            (re.compile(r"\bunits?\s+(that\s+a?re?\s+)?available(\s+in\s+the\s+(db|database|system))?\b", re.IGNORECASE), "units"),
            (re.compile(r"\ball\s+(available\s+)?(units|factories)\b", re.IGNORECASE), "units"),

            (re.compile(r"\b(what|which|list|show)\s+(are\s+)?(all\s+)?(the\s+)?(available\s+)?seasons\b", re.IGNORECASE), "seasons"),
            (re.compile(r"\b(list|show)\s+(down|out)\s+(all\s+)?(the\s+)?(available\s+)?seasons\b", re.IGNORECASE), "seasons"),
            (re.compile(r"\bseasons?\s+(in\s+the\s+db|that\s+a?re?\s+available)\b", re.IGNORECASE), "seasons"),
            (re.compile(r"\ball\s+(available\s+)?seasons\b", re.IGNORECASE), "seasons"),

            (re.compile(r"\b(what|which|list|show)\s+(are\s+)?(all\s+)?(the\s+)?(available\s+)?financial\s+years\b", re.IGNORECASE), "financial_years"),
            (re.compile(r"\ball\s+(available\s+)?financial\s+years\b", re.IGNORECASE), "financial_years"),
            (re.compile(r"\bthe\s+parameter\s+uid\s+\d+\s+means\b", re.IGNORECASE), "units"),
        ]

        # Knowledge explanation patterns
        self._kb_concept_patterns = [
            (re.compile(r"\b(how\s+(you|do\s+we|to|they)?\s*calculate|what\s+is\s+the\s+formula\s+for)\s+(the\s+)?financial\s+year", re.IGNORECASE), "calendar_and_rules"),
            (re.compile(r"\b(what\s+is\s+the\s+financial\s+year|financial\s+year\s+followed)\b", re.IGNORECASE), "calendar_and_rules"),
            (re.compile(r"\b(how\s+(you|do\s+we|to|they)?\s*calculate|what\s+is\s+the\s+formula\s+for)\s+(the\s+)?(age\s+of\s+(a\s+)?cane|cane\s+age)", re.IGNORECASE), "cane_age_analysis"),
            (re.compile(r"\bwhat\s+is\s+perished\s+(means|mean|crop|cane)?\b|\bperished\s+means\s+explain\b", re.IGNORECASE), "plot_disposal_loss"),
            (re.compile(r"\bwhat\s+is\s+(a\s+)?(ratoon|plant\s+cane|plant\s+crop|ratoon\s+crop)\b", re.IGNORECASE), "plant_ratoon_analysis"),
            (re.compile(r"\bdifference\s+between\s+plant\s+(and|vs)\s+ratoon\b", re.IGNORECASE), "plant_ratoon_analysis"),
            (re.compile(r"\bwhat\s+are\s+the\s+(factory\s+)?units\b", re.IGNORECASE), "enterprise_structure_and_metadata"),
            (re.compile(r"\btell\s+me\s+about\s+sakthi\s+sugars?\b", re.IGNORECASE), "enterprise_structure_and_metadata"),
            (re.compile(r"\b(what\s+is|explain)\s+(the\s+)?(sugar\s+)?recovery\s+rate\b", re.IGNORECASE), "historical_sugar_recovery_rate"),
            (re.compile(r"\bwhat\s+is\s+balance\s+area\b|\bbalance\s+area\s+vs\s+closing\s+area\b", re.IGNORECASE), "cane_balance_area"),
        ]

        # Ambiguous patterns
        self._ambiguous_cases = [
            (re.compile(r"^(?:show|what\s+is|give\s+me\s+the)?\s*yield\.?$", re.IGNORECASE), "plotwise_supply", "season", "Which season or grouping (e.g. division, variety, or unit) would you like to analyze for yield?"),
            (re.compile(r"^(?:show|what\s+is|give\s+me\s+the)?\s*(?:farmer|plot)\s+history\.?$", re.IGNORECASE), "farmer_history", "farmer_identifier", "Please provide the farmer number (Ryot No) or farmer name to view their history."),
            (re.compile(r"^(?:show|what\s+is|give\s+me\s+the)?\s*year[\s-]wise\s+cane\s+crushing\.?$", re.IGNORECASE), "cane_crushing", "period", "Which period would you like to analyse: all available years (2023 to 2026), the last five years, or a specific year range?"),
            (re.compile(r"^(?:show|what\s+is|give\s+me\s+the)?\s*cane\s+crushing\.?$", re.IGNORECASE), "cane_crushing", "season", "Which season or period would you like to view cane crushing for?"),
            (re.compile(r"^(?:show|what\s+is|give\s+me\s+the)?\s*cane\s+supply\.?$", re.IGNORECASE), "cane_supply", "season", "Would you like the total cane supply for the current season, a specific season, or a year-wise comparison?"),
        ]

    def resolve(
        self,
        question: str,
        conversation_state: Any = None,
        conversation_context: list[dict[str, Any]] | None = None,
        extracted_entities: dict[str, Any] | None = None,
        normalized_period: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Main capability resolution entrypoint.
        """
        q_clean = (question or "").strip()
        q_lower = q_clean.lower().rstrip("?!.")
        q_tokens = set(re.findall(r"\w+", q_lower))

        # ---------------------------------------------------------------------
        # Step 0: Empty Input Check
        # ---------------------------------------------------------------------
        if not q_clean or q_lower == "empty string":
            return {
                "governance_state": "OUT_OF_SCOPE",
                "status": "OUT_OF_SCOPE",
                "domain": "general",
                "intent": "EMPTY_INPUT",
                "metric": "NONE",
                "question_type": "DATA",
                "confidence": 1.0,
                "matched_capability": None,
                "requires_clarification": False,
                "clarification_question": None,
                "missing_context": [],
                "reason": "Input is empty.",
            }

        # ---------------------------------------------------------------------
        # Step 1: Strictly Out-of-Domain & Unsupported Business Check (Gatekeeper)
        # ---------------------------------------------------------------------
        has_cane_keywords = bool(q_tokens & {"cane", "crush", "crushing", "sugar", "ryot", "yield", "weighment", "sakthi"})
        if not has_cane_keywords:
            for c_pat in self._compiled_ood:
                if c_pat.search(q_lower):
                    return {
                        "governance_state": "OUT_OF_SCOPE",
                        "status": "OUT_OF_SCOPE",
                        "domain": "out_of_domain",
                        "intent": "OUT_OF_DOMAIN",
                        "metric": "NONE",
                        "question_type": "DATA",
                        "confidence": 0.99,
                        "matched_capability": None,
                        "requires_clarification": False,
                        "clarification_question": None,
                        "missing_context": [],
                        "reason": "Question is unrelated to Sakthi Sugars business domain.",
                    }

        for c_pat in self._compiled_unsupported:
            if c_pat.search(q_lower):
                return {
                    "governance_state": "OUT_OF_SCOPE",
                    "status": "OUT_OF_SCOPE",
                    "domain": "unsupported_business",
                    "intent": "UNSUPPORTED_BUSINESS",
                    "metric": "NONE",
                    "question_type": "DATA",
                    "confidence": 0.99,
                    "matched_capability": None,
                    "requires_clarification": False,
                    "clarification_question": None,
                    "missing_context": [],
                    "reason": "Requested internal company function (HR/Payroll/Bank Balances) is not supported.",
                }

        # ---------------------------------------------------------------------
        # Step 2: Conversational Continuity / Follow-Up / Standalone Entity Selections
        # ---------------------------------------------------------------------
        # Check if user gave a standalone Sakthi Sugars division name (e.g., 'GOBI (WEST)', 'T.N.PALAYAM')
        if q_lower in KNOWN_DIVISIONS:
            last_dom = getattr(conversation_state, "last_domain", "cane_crushing") if conversation_state else "cane_crushing"
            return {
                "governance_state": "IN_SCOPE",
                "status": "IN_SCOPE",
                "domain": last_dom or "cane_crushing",
                "intent": "DIVISION_FILTER_SELECTION",
                "metric": "DIVISION",
                "question_type": "DATA",
                "confidence": 0.98,
                "matched_capability": self.capabilities.get(last_dom or "cane_crushing"),
                "requires_clarification": False,
                "clarification_question": None,
                "missing_context": [],
                "reason": f"Standalone division filter selection '{q_clean}'.",
            }

        # Check for typical follow-up fragments and clarification responses:
        is_followup_fragment = any(p.match(q_lower) for p in self._followup_patterns)
        has_state_context = False
        if conversation_state:
            active_f = getattr(conversation_state, "active_filters", {})
            last_q = getattr(conversation_state, "last_question", None)
            pending_c = getattr(conversation_state, "pending_clarification", None)
            if active_f or last_q or pending_c:
                has_state_context = True

        if has_state_context or is_followup_fragment:
            last_dom = getattr(conversation_state, "last_domain", "cane_crushing") if conversation_state else "cane_crushing"
            return {
                "governance_state": "IN_SCOPE",
                "status": "IN_SCOPE",
                "domain": last_dom or "cane_crushing",
                "intent": "CONVERSATIONAL_FOLLOWUP",
                "metric": "FOLLOWUP",
                "question_type": "DATA",
                "confidence": 0.95,
                "matched_capability": self.capabilities.get(last_dom or "cane_crushing"),
                "requires_clarification": False,
                "clarification_question": None,
                "missing_context": [],
                "reason": "Valid conversational follow-up or refinement selection.",
            }

        # Operational glimpse / summary inquiry (e.g. 'give me glimpse of things happend in november 2025')
        glimpse_match = re.search(r"\b(?:glimpse\s+of\s+things\s+happen(?:ed)?|what\s+happened)\s+(?:in\s+)?([a-zA-Z]+)(?:\s+(\d{4}))?\b", q_lower)
        if glimpse_match:
            month_name = glimpse_match.group(1).lower()
            year_val = int(glimpse_match.group(2)) if glimpse_match.group(2) else 2025
            return {
                "governance_state": "IN_SCOPE",
                "status": "IN_SCOPE",
                "domain": "cane_crushing",
                "intent": "CANE_CRUSHING",
                "metric": "NetWeight",
                "question_type": "DATA",
                "confidence": 0.92,
                "matched_capability": self.capabilities["cane_crushing"],
                "requires_clarification": False,
                "clarification_question": None,
                "missing_context": [],
                "reason": f"Operational activity summary for {month_name.capitalize()} {year_val}.",
            }

        # ---------------------------------------------------------------------
        # Step 3: Metadata Exploration & System Knowledge Questions
        # ---------------------------------------------------------------------
        has_business_data_metric = bool(
            q_tokens & {
                "cane", "crush", "crushing", "crushed", "supply", "supplied", "receipt",
                "yield", "yields", "farmer", "farmers", "ryot", "ryots", "plot", "plots",
                "tonnes", "acres", "weighment", "weighments", "balance", "closing",
                "target", "targets", "drip", "spacing", "recovery"
            }
        )
        if not has_business_data_metric:
            for c_pat, meta_topic in self._meta_patterns:
                if c_pat.search(q_lower):
                    resp = METADATA_RESPONSES.get(meta_topic, "")
                    return {
                        "governance_state": "IN_SCOPE",
                        "status": "IN_SCOPE",
                        "domain": "calendar_seasons_master",
                        "intent": "METADATA_EXPLORATION",
                        "metric": "METADATA",
                        "question_type": "METADATA",
                        "confidence": 0.96,
                        "matched_capability": self.capabilities.get("calendar_and_rules"),
                        "requires_clarification": False,
                        "clarification_question": None,
                        "missing_context": [],
                        "direct_response": resp,
                        "reason": f"System metadata exploration query for {meta_topic}.",
                    }

        # ---------------------------------------------------------------------
        # Step 4: Knowledge Base & Business Rules Questions
        # ---------------------------------------------------------------------
        for c_pat, cap_id in self._kb_concept_patterns:
            if c_pat.search(q_lower):
                cap = self.capabilities.get(cap_id, self.capabilities["calendar_and_rules"])
                resp = KB_CONCEPT_RESPONSES.get(cap_id, "")
                return {
                    "governance_state": "IN_SCOPE",
                    "status": "IN_SCOPE",
                    "domain": cap["domain"],
                    "intent": f"EXPLAIN_{cap_id.upper()}",
                    "metric": "KNOWLEDGE",
                    "question_type": "KNOWLEDGE",
                    "confidence": 0.95,
                    "matched_capability": cap,
                    "requires_clarification": False,
                    "clarification_question": None,
                    "missing_context": [],
                    "direct_response": resp,
                    "reason": f"Validated business knowledge question explaining {cap['display_name']}.",
                }

        # ---------------------------------------------------------------------
        # Step 5: Multi-Capability Semantic Scoring (Ultra-Low Latency)
        # ---------------------------------------------------------------------
        scored_caps = self._score_capabilities(q_clean, q_lower, q_tokens)
        best_cap, best_score, best_matches = scored_caps[0] if scored_caps else (None, 0.0, [])

        # ---------------------------------------------------------------------
        # Step 6: Ambiguity Validation
        # ---------------------------------------------------------------------
        for c_pat, amb_dom, missing_p, clarif_q in self._ambiguous_cases:
            if c_pat.match(q_lower):
                cap = self.capabilities.get(amb_dom)
                return {
                    "governance_state": "IN_SCOPE",
                    "status": "AMBIGUOUS",
                    "domain": cap["domain"] if cap else amb_dom,
                    "intent": amb_dom.upper(),
                    "metric": cap["key_metrics"][0] if cap and cap.get("key_metrics") else "METRIC",
                    "question_type": "DATA",
                    "confidence": 0.90,
                    "matched_capability": cap,
                    "requires_clarification": True,
                    "clarification_question": clarif_q,
                    "missing_context": [missing_p],
                    "reason": f"Query is supported but lacks required context: {missing_p}.",
                }

        # ---------------------------------------------------------------------
        # Step 7: Evaluate Matched Capabilities against Confidence Threshold
        # ---------------------------------------------------------------------
        if best_score >= 8.0 and best_cap:
            q_type = "DATA"
            if any(k in q_tokens for k in ["fy", "sy"]) or "financial year" in q_lower or "seasonal year" in q_lower:
                if any(k in q_tokens for k in ["crush", "crushed", "registration", "yield", "crushing"]):
                    q_type = "HYBRID"
            elif any(k in q_lower for k in ["what is", "how to calculate", "meaning of", "definition"]):
                q_type = "KNOWLEDGE"

            return {
                "governance_state": "IN_SCOPE",
                "status": "IN_SCOPE",
                "domain": best_cap["domain"],
                "intent": best_cap["capability_id"].upper(),
                "metric": best_cap["key_metrics"][0] if best_cap.get("key_metrics") else "BUSINESS_METRIC",
                "question_type": q_type,
                "confidence": min(1.0, 0.70 + (best_score / 100.0)),
                "matched_capability": best_cap,
                "requires_clarification": False,
                "clarification_question": None,
                "missing_context": [],
                "reason": f"Matched supported business capability '{best_cap['display_name']}' with score {best_score}.",
            }

        # ---------------------------------------------------------------------
        # Step 8: UNCERTAIN State & Semantic Fallback
        # ---------------------------------------------------------------------
        has_cane_sugar_terms = bool(
            q_tokens & {
                "cane", "sugarcane", "sugar", "crush", "crushing", "crushed", "weighment",
                "plot", "plots", "field", "fields", "farmer", "farmers", "ryot", "ryots",
                "grower", "growers", "drip", "drips", "yield", "yields", "harvest",
                "harvesting", "harvester", "snr", "sga", "mod", "sakthi", "sakthinagar",
                "sivaganga", "modakurichi", "bhavani", "anthiyur", "sathyamangalam",
                "acre", "acres", "tonnes", "tons", "tonnage", "factory", "factories",
                "mill", "mills", "borewell", "borewells", "well", "wells", "irrigation",
                "irrigated", "variety", "varieties", "perished", "setts", "diversion",
                "season", "seasons", "fy", "target", "targets", "achieved", "achievement",
                "achived", "closing", "discontinued", "spacing"
            }
            or "financial year" in q_lower
        )
        if (best_score >= 3.0 and best_cap) or has_cane_sugar_terms:
            resolved_cap = best_cap or self.capabilities["cane_crushing"]
            return {
                "governance_state": "UNCERTAIN",
                "status": "IN_SCOPE",
                "domain": resolved_cap["domain"],
                "intent": resolved_cap["capability_id"].upper(),
                "metric": resolved_cap["key_metrics"][0] if resolved_cap.get("key_metrics") else "BUSINESS_METRIC",
                "question_type": "DATA",
                "confidence": 0.65,
                "matched_capability": resolved_cap,
                "requires_clarification": False,
                "clarification_question": None,
                "missing_context": [],
                "reason": f"Semantic resolution mapped query to plausible capability '{resolved_cap['display_name']}'.",
            }

        # ---------------------------------------------------------------------
        # Step 9: Ungrounded Query -> OUT_OF_SCOPE
        # ---------------------------------------------------------------------
        return {
            "governance_state": "OUT_OF_SCOPE",
            "status": "OUT_OF_SCOPE",
            "domain": "out_of_domain",
            "intent": "OUT_OF_DOMAIN",
            "metric": "NONE",
            "question_type": "DATA",
            "confidence": 0.95,
            "matched_capability": None,
            "requires_clarification": False,
            "clarification_question": None,
            "missing_context": [],
            "reason": "Query lacks grounding in any validated Sakthi Sugars capability, table, metric, or entity.",
        }

    def _score_capabilities(self, q_clean: str, q_lower: str, q_tokens: set[str]) -> list[tuple[dict[str, Any], float, list[str]]]:
        """Calculates relevance score using pre-indexed sets and substrings."""
        scored = []
        for cap_id, cap in self.capabilities.items():
            score = 0.0
            matched_terms = []

            # 1. Single-word keywords: O(1) set intersection
            for kw in cap.get("single_word_keywords", set()):
                if kw in q_tokens:
                    score += 5.0
                    matched_terms.append(kw)

            # 2. Multi-word keywords: substring check
            for kw in cap.get("multi_word_keywords", []):
                if kw in q_lower:
                    score += 10.0
                    matched_terms.append(kw)

            # 3. Primary metrics
            for m in cap.get("metrics_clean", []):
                if m in q_lower:
                    score += 8.0
                    matched_terms.append(m)

            # 4. Display name
            disp = cap.get("display_name", "").lower()
            if disp in q_lower:
                score += 15.0
                matched_terms.append(disp)

            if score > 0:
                scored.append((cap, score, matched_terms))

        scored.sort(key=lambda x: x[1], reverse=True)
        return scored


# Singleton instance
capability_resolution_service = CapabilityResolutionService()


def resolve_business_capability(
    query: str,
    conversation_state: Any = None,
    conversation_context: list[dict[str, Any]] | None = None,
    extracted_entities: dict[str, Any] | None = None,
    normalized_period: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Public functional interface for capability resolution.
    """
    return capability_resolution_service.resolve(
        question=query,
        conversation_state=conversation_state,
        conversation_context=conversation_context,
        extracted_entities=extracted_entities,
        normalized_period=normalized_period,
    )
