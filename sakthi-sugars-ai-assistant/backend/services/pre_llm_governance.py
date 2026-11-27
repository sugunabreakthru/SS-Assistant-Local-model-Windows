"""
Pre-LLM Query Governance Layer for Sakthi Sugars AI Assistant.
=============================================================
Three-Tier Governance Gatekeeper executed BEFORE any LLM call or schema retrieval.
Classifies user questions into distinct governance and scope states:

Three Governance States:
1. IN_SCOPE           - Clearly supported business capabilities or grounded queries
2. OUT_OF_SCOPE       - Clearly unsupported, unrelated, or sensitive queries (0 LLM calls)
3. UNCERTAIN          - Borderline queries resolved via Capability Resolution Layer & Semantic Fallback

Supported Scope Decisions (Canonical Query Object):
- SUPPORTED           (IN_SCOPE: Data / Knowledge / Hybrid queries passed to pipeline)
- OUT_OF_DOMAIN       (OUT_OF_SCOPE: General knowledge, politics, coding, jokes, non-Sakthi weather)
- UNSUPPORTED_BUSINESS (OUT_OF_SCOPE: Salaries, HR payroll/attendance, bank balances, PII)
- NO_DATA             (IN_SCOPE capability, but requested period is outside database bounds)
- AMBIGUOUS           (IN_SCOPE capability, but missing mandatory context like season/farmer)
- INVALID             (Empty or corrupt user input)

Produces the structured Canonical Query Object for downstream processing.
"""

from __future__ import annotations

import logging
import os
import re
import time
import uuid
from typing import Any, Optional
import yaml

from services.business_capability_registry import (
    resolve_business_capability,
    BUSINESS_CAPABILITIES,
)
from services.data_availability import DataAvailabilityService, data_availability_service
from services.query_normalizer import QueryNormalizer, query_normalizer

logger = logging.getLogger(__name__)

CONFIG_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "config"))


def _load_yaml(filename: str) -> dict[str, Any]:
    path = os.path.join(CONFIG_DIR, filename)
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
        except Exception as e:
            logger.warning(f"Failed to load yaml config {filename}: {e}")
    return {}


OUT_OF_SCOPE_RESPONSE = (
    "This assistant is designed to answer questions related to "
    "Sakthi Sugars business and cane-management data. The requested  data scope is not supported"
)


class PreLLMGovernanceService:
    """
    Three-Tier Pre-LLM Query Governance Gatekeeper.
    Evaluates business capabilities, checks data availability, validates ambiguity,
    and produces the Canonical Query Object.
    """

    def __init__(
        self,
        normalizer: QueryNormalizer | None = None,
        data_svc: DataAvailabilityService | None = None,
    ):
        self.normalizer = normalizer or query_normalizer
        self.data_availability = data_svc or data_availability_service
        self.scope_cfg = _load_yaml("scope_rules.yaml")
        self.patterns_cfg = _load_yaml("intent_patterns.yaml")

    def evaluate(
        self,
        question: str,
        conversation_state: Any = None,
        conversation_context: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """
        Evaluate user question before LLM invocation.

        Returns Canonical Query Object:
        {
            "request_id": str,
            "original_question": str,
            "normalized_question": str,
            "scope": "SUPPORTED" | "OUT_OF_DOMAIN" | "UNSUPPORTED_BUSINESS" | "NO_DATA" | "AMBIGUOUS" | "INVALID",
            "governance_state": "IN_SCOPE" | "OUT_OF_SCOPE" | "UNCERTAIN",
            "question_type": "DATA" | "KNOWLEDGE" | "HYBRID" | "METADATA",
            "confidence": float,
            "domain": str,
            "action": str,
            "intent": str,
            "metric": str,
            "dimensions": list[str],
            "filters": dict[str, Any],
            "period_type": str | None,
            "raw_period": str | int | None,
            "llm_required": bool,
            "direct_response": str | None,
            "data_availability": dict[str, Any],
            "clarification": dict[str, Any] | None,
            "evaluation_time_ms": float,
        }
        """
        t_start = time.time()
        req_id = f"req_{uuid.uuid4().hex[:8]}"

        if not question or not question.strip():
            eval_ms = round((time.time() - t_start) * 1000, 2)
            return {
                "request_id": req_id,
                "original_question": question,
                "normalized_question": "",
                "scope": "INVALID",
                "governance_state": "OUT_OF_SCOPE",
                "question_type": "DATA",
                "confidence": 1.0,
                "domain": "general",
                "action": "NONE",
                "intent": "EMPTY_INPUT",
                "metric": "NONE",
                "dimensions": [],
                "filters": {},
                "period_type": None,
                "raw_period": None,
                "llm_required": False,
                "direct_response": "Question cannot be empty. Please ask a question related to Sakthi Sugars business data.",
                "data_availability": {"status": "INVALID"},
                "clarification": None,
                "evaluation_time_ms": eval_ms,
            }

        q_clean = question.strip()
        try:
            from services.spelling_service import correct_query_spelling
            q_clean, _ = correct_query_spelling(q_clean)
        except Exception:
            pass
        q_lower = q_clean.lower().rstrip("?!.")

        # Contextualize if user is answering a pending clarification
        pending_c = getattr(conversation_state, "pending_clarification", None) if conversation_state else None
        if pending_c:
            orig_q = pending_c.get("original_question", "")
            try:
                from business.filter_service import filter_resolution_service
                f_eval = filter_resolution_service.evaluate_question(
                    question=q_clean,
                    active_filters=getattr(conversation_state, "active_filters", {}),
                    dimensions=getattr(conversation_state, "dimensions", []),
                    pending_clarification=pending_c,
                    last_question=getattr(conversation_state, "last_question", None),
                    last_domain=getattr(conversation_state, "last_domain", None),
                )
                if f_eval.get("contextualized_question"):
                    q_clean = f_eval["contextualized_question"]
                    q_lower = q_clean.lower().rstrip("?!.")
                elif orig_q:
                    q_clean = f"{orig_q} {q_clean}"
                    q_lower = q_clean.lower().rstrip("?!.")
            except Exception:
                if orig_q:
                    q_clean = f"{orig_q} {q_clean}"
                    q_lower = q_clean.lower().rstrip("?!.")

        # ---------------------------------------------------------------------
        # 0. Greetings & Capability Inquiries (0 LLM Calls)
        # ---------------------------------------------------------------------
        greetings = {
            "hi", "hello", "hey", "good morning", "good afternoon", "good evening",
            "who are you", "what can you do", "help", "hello, how are you", "hello how are you", "how are you"
        }
        if q_lower in greetings:
            eval_ms = round((time.time() - t_start) * 1000, 2)
            greeting_resp = (
                "Hello! I am the Sakthi Sugars AI Assistant. "
                "I can help you analyze Sakthi Sugars business data including "
                "cane crushing, weighment records, plotwise cane supply, farmer history, "
                "standing crop balance area, active farmer counts, and seasonal reports. "
                "How can I assist you today?"
            )
            return {
                "request_id": req_id,
                "original_question": q_clean,
                "normalized_question": q_clean,
                "scope": "SUPPORTED",
                "governance_state": "IN_SCOPE",
                "question_type": "KNOWLEDGE",
                "confidence": 1.0,
                "domain": "general",
                "action": "GREETING",
                "intent": "GREETING",
                "metric": "NONE",
                "dimensions": [],
                "filters": {},
                "period_type": None,
                "raw_period": None,
                "llm_required": False,
                "direct_response": greeting_resp,
                "data_availability": {"status": "GREETING"},
                "clarification": None,
                "evaluation_time_ms": eval_ms,
            }

        # ---------------------------------------------------------------------
        # 1. Query Normalization (Extract Entities, Periods & Dimensions)
        # ---------------------------------------------------------------------
        norm_result = self.normalizer.normalize(q_clean)
        intent = norm_result["intent"]
        metric = norm_result["metric"]
        action = norm_result["action"]
        dimensions = norm_result["dimensions"]
        filters = norm_result["filters"]
        period_type = norm_result["period_type"]
        raw_period = norm_result["raw_period"]
        normalized_q = norm_result["normalized_question"]

        # ---------------------------------------------------------------------
        # 2. Capability Resolution Layer (3-Tier Governance & Semantic Fallback)
        # ---------------------------------------------------------------------
        resolution = resolve_business_capability(
            query=q_clean,
            conversation_state=conversation_state,
            conversation_context=conversation_context,
            extracted_entities=filters,
            normalized_period=period_type,
        )
        gov_state = resolution.get("governance_state", "IN_SCOPE")
        res_status = resolution.get("status", "IN_SCOPE")
        resolved_domain = resolution.get("domain", "cane_crushing")
        question_type = resolution.get("question_type", "DATA")
        confidence = resolution.get("confidence", 0.90)

        # Harmonize Intent & Metric with Capability Resolution
        if intent == "GENERAL_BUSINESS" and resolution.get("intent") != "GENERAL_BUSINESS":
            intent = resolution.get("intent", intent)
            if resolution.get("metric") and resolution.get("metric") != "NONE":
                metric = resolution.get("metric", metric)
        elif intent in ["YIELD", "PLOTWISE_SUPPLY"]:
            resolved_domain = "plotwise_supply"
        elif intent in ["RYOTS_DRIP", "REGISTRATION", "REGISTERED_EXTENT"]:
            resolved_domain = "cane_registration"
        elif intent == "BALANCE_AREA":
            resolved_domain = "cane_balance_area"
        elif intent == "FARMER_COUNT":
            resolved_domain = "closing_area_and_farmer_stats"
        elif intent == "FARMER_HISTORY":
            resolved_domain = "farmer_history"
        elif intent == "RAINFALL":
            resolved_domain = "rainfall_weather"
        elif intent == "SUGAR_RECOVERY_RATE":
            resolved_domain = "historical_sugar_recovery_rate"
        elif intent == "TARGET_ACHIEVEMENT":
            resolved_domain = "target_vs_achievement"

        # ---------------------------------------------------------------------
        # 3. State 1: OUT_OF_SCOPE (Clearly Unsupported / Unrelated Queries)
        # ---------------------------------------------------------------------
        if gov_state == "OUT_OF_SCOPE" or res_status == "OUT_OF_SCOPE":
            eval_ms = round((time.time() - t_start) * 1000, 2)
            scope_label = (
                "UNSUPPORTED_BUSINESS"
                if resolution.get("domain") == "unsupported_business"
                else "OUT_OF_DOMAIN"
            )
            resp = self.scope_cfg.get(scope_label.lower(), {}).get(
                "controlled_response", OUT_OF_SCOPE_RESPONSE
            )
            logger.info(
                f"Governance [{req_id}]: {scope_label} detected for '{q_clean}'. "
                f"Reason: {resolution.get('reason')} (0 LLM calls, {eval_ms}ms)"
            )
            return {
                "request_id": req_id,
                "original_question": q_clean,
                "normalized_question": q_clean,
                "scope": scope_label,
                "governance_state": "OUT_OF_SCOPE",
                "question_type": question_type,
                "confidence": confidence,
                "domain": resolved_domain,
                "action": "REJECT",
                "intent": scope_label,
                "metric": "NONE",
                "dimensions": [],
                "filters": {},
                "period_type": None,
                "raw_period": None,
                "llm_required": False,
                "direct_response": resp,
                "data_availability": {"status": scope_label},
                "clarification": None,
                "evaluation_time_ms": eval_ms,
            }

        # ---------------------------------------------------------------------
        # 4. State 2: AMBIGUOUS (Supported Capability lacking Essential Parameters)
        # ---------------------------------------------------------------------
        amb_match, amb_reason, amb_clarif = self._check_ambiguity(
            q_clean, q_lower, metric, intent, filters, conversation_state
        )
        if resolution.get("requires_clarification") or amb_match:
            eval_ms = round((time.time() - t_start) * 1000, 2)
            clarif_text = resolution.get("clarification_question") or amb_clarif or "Please provide more details."
            missing_ctx = (resolution.get("missing_context") and resolution.get("missing_context")[0]) or amb_reason or "period"
            logger.info(
                f"Governance [{req_id}]: AMBIGUOUS query detected for '{q_clean}'. Missing: {missing_ctx}"
            )
            return {
                "request_id": req_id,
                "original_question": q_clean,
                "normalized_question": normalized_q,
                "scope": "AMBIGUOUS",
                "governance_state": "IN_SCOPE",
                "question_type": question_type,
                "confidence": confidence,
                "domain": resolved_domain,
                "action": action,
                "intent": intent,
                "metric": metric,
                "dimensions": dimensions,
                "filters": filters,
                "period_type": period_type,
                "raw_period": raw_period,
                "llm_required": False,
                "direct_response": clarif_text,
                "data_availability": {"status": "AMBIGUOUS"},
                "clarification": {
                    "question": clarif_text,
                    "missing_parameter": missing_ctx,
                },
                "evaluation_time_ms": eval_ms,
            }

        # ---------------------------------------------------------------------
        # 5. State 3: IN_SCOPE Knowledge / Metadata Exploration Queries
        # (Pass through directly without SQL date availability bounds)
        # ---------------------------------------------------------------------
        if question_type in ["KNOWLEDGE", "METADATA"]:
            eval_ms = round((time.time() - t_start) * 1000, 2)
            direct_ans = resolution.get("direct_response")
            logger.info(
                f"Governance [{req_id}]: SUPPORTED {question_type} query '{q_clean}' -> "
                f"[Domain={resolved_domain}, Type={question_type}, LLM_Required={direct_ans is None}] ({eval_ms}ms)"
            )
            return {
                "request_id": req_id,
                "original_question": q_clean,
                "normalized_question": normalized_q,
                "scope": "SUPPORTED",
                "governance_state": "IN_SCOPE",
                "question_type": question_type,
                "confidence": confidence,
                "domain": resolved_domain,
                "action": "EXPLAIN" if question_type == "KNOWLEDGE" else "METADATA",
                "intent": intent,
                "metric": metric,
                "dimensions": dimensions,
                "filters": filters,
                "period_type": period_type,
                "raw_period": raw_period,
                "llm_required": direct_ans is None,
                "direct_response": direct_ans,
                "data_availability": {"status": "AVAILABLE", "is_knowledge": True},
                "clarification": None,
                "evaluation_time_ms": eval_ms,
            }

        # ---------------------------------------------------------------------
        # 6. Data Availability Validation (NO_DATA Check for Data / Hybrid Queries)
        # ---------------------------------------------------------------------
        year_filter = filters.get("year")
        season_filter = filters.get("season")
        fy_filter = filters.get("financial_year")
        date_filter = filters.get("date")

        is_future = bool(
            norm_result.get("period_type") == "future"
            or (year_filter and year_filter > 2026)
            or re.search(r"\b(future|futuristic|forecast|forecasting|predict|prediction|predictive|next year|upcoming|next season)\b", q_lower)
        )

        # Validate availability against live DB bounds for the resolved domain
        is_avail, avail_msg, cov_meta = self.data_availability.validate_data_availability(
            domain=resolved_domain,
            year=year_filter,
            season=season_filter,
            financial_year=fy_filter,
            date_str=date_filter,
            is_future=is_future,
        )

        if not is_avail:
            eval_ms = round((time.time() - t_start) * 1000, 2)
            logger.info(
                f"Governance [{req_id}]: NO_DATA detected for '{q_clean}' ({avail_msg}). LLM calls: 0 ({eval_ms}ms)"
            )
            return {
                "request_id": req_id,
                "original_question": q_clean,
                "normalized_question": normalized_q,
                "scope": "NO_DATA",
                "governance_state": "IN_SCOPE",
                "question_type": question_type,
                "confidence": confidence,
                "domain": resolved_domain,
                "action": action,
                "intent": intent,
                "metric": metric,
                "dimensions": dimensions,
                "filters": filters,
                "period_type": period_type,
                "raw_period": raw_period,
                "llm_required": False,
                "direct_response": avail_msg,
                "data_availability": {
                    "status": "NO_DATA",
                    "explanation": avail_msg,
                    "coverage": cov_meta,
                },
                "clarification": None,
                "evaluation_time_ms": eval_ms,
            }

        # ---------------------------------------------------------------------
        # 7. IN_SCOPE SUPPORTED Query (Pass to existing pipeline)
        # ---------------------------------------------------------------------
        eval_ms = round((time.time() - t_start) * 1000, 2)
        logger.info(
            f"Governance [{req_id}]: SUPPORTED query '{q_clean}' -> Normalized: '{normalized_q}' "
            f"[Intent={intent}, Metric={metric}, Domain={resolved_domain}, LLM_Required=True] ({eval_ms}ms)"
        )
        return {
            "request_id": req_id,
            "original_question": q_clean,
            "normalized_question": normalized_q,
            "scope": "SUPPORTED",
            "governance_state": gov_state,
            "question_type": question_type,
            "confidence": confidence,
            "domain": resolved_domain,
            "action": action,
            "intent": intent,
            "metric": metric,
            "dimensions": dimensions,
            "filters": filters,
            "period_type": period_type,
            "raw_period": raw_period,
            "llm_required": True,
            "direct_response": None,
            "data_availability": {
                "status": "AVAILABLE",
                "coverage": cov_meta,
            },
            "clarification": None,
            "evaluation_time_ms": eval_ms,
        }

    def _check_ambiguity(
        self,
        q_orig: str,
        q_lower: str,
        metric: str,
        intent: str,
        filters: dict[str, Any],
        conversation_state: Any = None,
    ) -> tuple[bool, str, str]:
        """
        Validates if question is ambiguous or lacks mandatory context.
        """
        has_state_context = False
        if conversation_state:
            active_f = getattr(conversation_state, "active_filters", {})
            last_q = getattr(conversation_state, "last_question", None)
            if active_f or last_q:
                has_state_context = True

        amb_rules = self.patterns_cfg.get("ambiguity_rules", [])
        for rule in amb_rules:
            if rule.get("metric") == metric or rule.get("intent") == intent:
                strict_pats = rule.get("strict_patterns", [])
                for sp in strict_pats:
                    if re.match(sp, q_lower) and not has_state_context:
                        return True, rule.get("reason", "period"), rule.get("clarification_question", "Please provide additional details.")

            if rule.get("requires_entity") == "farmer_no":
                if any(re.search(p, q_lower) for p in rule.get("patterns", [])):
                    if not filters.get("farmer_no") and not re.search(r"\b\d{4,6}\b"
                    , q_orig):
                        return True, rule.get("reason", "farmer_identifier"), rule.get("clarification_question", "Please provide the farmer number (Ryot No).")

        return False, "", ""


# Default singleton instance
pre_llm_governance_service = PreLLMGovernanceService()
