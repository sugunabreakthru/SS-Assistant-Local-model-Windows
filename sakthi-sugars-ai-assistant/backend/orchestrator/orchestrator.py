import logging
import re
import time
from typing import Any

from business.knowledge import (
    get_business_context_for_question,
    get_recovery_rate_data,
    is_recovery_rate_question,
)
from history.chat_history import ChatHistoryService
from history.conversation_state import ConversationStateManager, conversation_state_manager
from llm.qwen_service import QwenService
from llm.s1_service import S1Service, s1_service
from orchestrator.question_understanding import QuestionUnderstandingService
from schema.schema_service import SchemaService
from semantic_cache import (
    SemanticCacheService,
    is_context_dependent_followup,
    is_simple_greeting,
    log_cache_request_metrics,
)
from sql.answer_generator import AnswerGenerator
from sql.executor import SQLExecutor
from sql.generator import SQLGenerator
from validation.sql_validator import SQLValidator
from visualization.chart_selector import ChartSelector, sanitize_data_for_json, select_visualization
from services.data_availability import DataAvailabilityService, data_availability_service
from services.pre_llm_governance import (
    PreLLMGovernanceService,
    pre_llm_governance_service as default_pre_llm_governance_service,
)
from services.query_normalizer import QueryNormalizer, query_normalizer
from services.question_analysis import question_analysis_service, QuestionAnalysis
from services.result_grounding import (
    ResultGroundingService,
    result_grounding_service as default_result_grounding_service,
)
from sql.answer_generator import is_comparison_question

logger = logging.getLogger(__name__)

RECOVERY_RATE_SYSTEM_PROMPT = """
You are the Sakthi Sugars AI Assistant, a senior sugar industry business analyst and AI engineer.
Your task is to answer user questions about Historical Sugar Recovery Rate using SOLELY the official Knowledge Base entry from the Sakthi Sugars Annual Report (Sugar_Data.xlsx).

HISTORICAL SUGAR RECOVERY RATE KNOWLEDGE BASE (2021 TO 2025):
- Business Definition: Sugar Recovery Rate (%) is the reported percentage of sugar recovered from sugarcane processed, according to Sakthi Sugars' applicable reporting methodology.
- Source: Sakthi Sugars Annual Report, RECOVERY (%) column.
- Officially Reported Values (Preserve exact two decimal places, do NOT recalculate or derive):
  * 2021: 8.96%
  * 2022: 9.34%
  * 2023: 9.41% (Highest recorded recovery rate during 2021-2025)
  * 2024: 8.96%
  * 2025: 8.18% (Lowest recorded recovery rate during 2021-2025)
- Additional Verified Year (if user explicitly asks about other years):
  * 2026: 7.91% (Source: Sakthi Sugars Annual Report, RECOVERY (%) column)

CRITICAL BUSINESS RULES:
1. When asked for the recovery rate for a particular year between 2021 and 2025, return the corresponding reported value.
2. When asked to compare recovery rates, provide a year-wise comparison in chronological order (2021: 8.96%, 2022: 9.34%, 2023: 9.41%, 2024: 8.96%, 2025: 8.18%).
3. When asked for the highest recovery rate during this period, return 2023 — 9.41%.
4. When asked for the lowest recovery rate during this period, return 2025 — 8.18%.
5. When comparing two or more years, NEVER include a "Total" row. Instead, show the exact difference from the previous year, distinguishing percentage-point differences from percentage changes:
   - Difference between 2023 (9.41%) and 2025 (8.18%):
     * Percentage-point difference: 8.18% - 9.41% = -1.23 percentage points (decline of 1.23 pp).
     * Percentage change: ((8.18 - 9.41) / 9.41) * 100 = -13.07% decline.
   - Difference between 2024 (8.96%) and 2025 (8.18%):
     * Percentage-point difference: 8.18% - 8.96% = -0.78 percentage points (decline of 0.78 pp).
     * Percentage change: ((8.18 - 8.96) / 8.96) * 100 = -8.71% decline.
6. Do NOT confuse sugar recovery rate with sugar production or sugarcane crushing quantity. Recovery rate is a percentage metric (%), whereas sugar produced and cane crushed are volume/weight quantities in tonnes.
7. Do NOT invent values for years that are not included in this Knowledge Base entry.
8. If the user asks about another year, retrieve its recovery rate from a verified source (2026 is verified at 7.91% in the annual report). For unverified years, state that verified Knowledge Base records cover 2021 to 2025.
9. If the published annual report and a database result differ, identify the source of each value (Annual Report vs Operational Weighbridge DB) rather than silently replacing one with the other.
10. STRICT SCOPE: Only the RECOVERY (%) column from the original annual report is in scope. All remaining annual-report columns (sugarcane crushed, sugar produced, turnover, profit, depreciation, equity dividend, gross block) are reference material and must remain excluded from this Knowledge Base entry and must NOT be used to calculate or derive recovery rates.

Present the answer clearly, authoritatively, and concisely in markdown format.
"""


class AIOrchestrator:
    """
    Coordinates the complete Sakthi Sugars AI Assistant pipeline:
    User Question (or Spoken Voice -> Whisper -> S1-mini Normalization) →
    Context Resolution → Question Understanding → Schema Retrieval →
    Business Knowledge → Qwen3 SQL Generation → Read-Only SQL Validation →
    SQL Server Execution → Qwen3 Answer Generation → PostgreSQL History Save.
    """

    def __init__(
        self,
        schema_service: SchemaService,
        qwen_service: QwenService,
        sql_generator: SQLGenerator,
        sql_validator: SQLValidator,
        sql_executor: SQLExecutor,
        chat_history_service: ChatHistoryService | None = None,
        question_understanding_service: QuestionUnderstandingService | None = None,
        answer_generator: AnswerGenerator | None = None,
        s1_service: S1Service | None = None,
        state_manager: ConversationStateManager | None = None,
        semantic_cache_service: SemanticCacheService | None = None,
        pre_llm_governance_service: PreLLMGovernanceService | None = None,
        result_grounding_service: ResultGroundingService | None = None,
    ):
        self.schema_service = schema_service
        self.qwen_service = qwen_service
        self.sql_generator = sql_generator
        self.sql_validator = sql_validator
        self.sql_executor = sql_executor
        self.chat_history = chat_history_service
        self.question_understanding = (
            question_understanding_service
            or QuestionUnderstandingService(qwen_service)
        )
        self.answer_generator = (
            answer_generator or AnswerGenerator(qwen_service)
        )
        self.s1_service = s1_service
        self.state_manager = state_manager or conversation_state_manager
        self.semantic_cache = semantic_cache_service
        self.pre_llm_governance = (
            pre_llm_governance_service or default_pre_llm_governance_service
        )
        self.result_grounding = (
            result_grounding_service or default_result_grounding_service
        )

    def process_voice_transcript(
        self,
        raw_transcript: str,
        conversation_id: str | None = None,
    ) -> dict[str, Any]:
        """
        Processes a voice transcript from Whisper:
        Whisper Raw Transcript → S1-mini Normalization → Clean Question →
        Existing AI Question Processing Pipeline.
        """
        norm_service = self.s1_service or s1_service
        try:
            normalized_question = norm_service.normalize_transcript(raw_transcript)
        except Exception as exc:
            logger.warning(f"S1-mini voice normalization fallback: {exc}")
            normalized_question = raw_transcript

        final_question = normalized_question or raw_transcript

        # Run through existing question understanding, SQL generation & execution
        result = self.process_question(
            question=final_question,
            conversation_id=conversation_id,
        )

        # Attach voice transcript metadata
        result["raw_transcript"] = raw_transcript
        result["normalized_question"] = final_question
        result["normalization_model"] = "superwhisper/s1-mini"
        return result

    def _build_cache_hit_response(
        self,
        *,
        user_question: str,
        resolved_question: str,
        conv_id: str,
        cache_res: dict[str, Any],
        start_time: float,
        asked_at: str,
        stage_timings: dict[str, int],
    ) -> dict[str, Any]:
        """
        Construct a complete assistant response directly from a validated PostgreSQL
        semantic_cache entry WITHOUT invoking Qwen3.5-9B or SQL Server, while still
        updating cache hit metrics, conversation state, and PostgreSQL chat history.
        """
        entry = cache_res["entry"]
        entry_id = entry.get("id")
        if self.semantic_cache and entry_id:
            self.semantic_cache.update_cache_hit_count(entry_id)

        cached_answer = (entry.get("final_answer") or "").strip()
        cached_sql = entry.get("generated_sql")
        cached_intent = entry.get("intent") or "Business Query"
        cached_entities = entry.get("entities") or {}
        cached_scope = entry.get("data_scope") or {}
        intent_label = cached_scope.get("intent_hint") or cached_intent

        # Reconstruct structured query results & visualization if stored
        raw_qres = entry.get("query_result")
        rows: list[dict[str, Any]] = []
        columns: list[str] = []
        visualization = None
        row_count = 0

        if isinstance(raw_qres, dict):
            rows = raw_qres.get("rows") or []
            columns = raw_qres.get("columns") or []
            visualization = raw_qres.get("visualization")
            row_count = int(raw_qres.get("row_count", len(rows)))
        elif isinstance(raw_qres, list):
            rows = raw_qres
            row_count = len(rows)
            if rows and isinstance(rows[0], dict):
                columns = list(rows[0].keys())

        # Preserve conversation state so subsequent follow-ups have accurate context
        state_filters: dict[str, Any] = {}
        if cached_entities.get("units"):
            u_list = cached_entities["units"]
            state_filters["unit"] = u_list[0] if len(u_list) == 1 else u_list
        if cached_entities.get("divisions"):
            d_list = cached_entities["divisions"]
            state_filters["division"] = d_list[0] if len(d_list) == 1 else d_list
        if cached_entities.get("financial_years"):
            fy_list = cached_entities["financial_years"]
            state_filters["financial_year"] = fy_list[0] if len(fy_list) == 1 else fy_list
        if cached_entities.get("seasons"):
            s_list = cached_entities["seasons"]
            state_filters["season"] = s_list[0] if len(s_list) == 1 else s_list

        # Analyze question intent & structure
        qa = question_analysis_service.analyze(
            question=user_question,
            conversation_state=self.state_manager.get_state(conv_id),
        )
        qa_dict = qa.to_dict()

        self.state_manager.update_state(
            conversation_id=conv_id,
            question=resolved_question or user_question,
            domain=cached_intent,
            primary_measure=intent_label,
            filters=qa.filters or state_filters or None,
            dimensions=qa.group_by or cached_entities.get("group_by") or None,
            sql=cached_sql,
            analysis=qa_dict,
            is_followup=qa.is_followup,
        )

        # Save the new user interaction in existing PostgreSQL chat history
        t_hist_start = time.time()
        elapsed_pre_hist = int((time.time() - start_time) * 1000)
        if self.chat_history:
            self.chat_history.save_interaction(
                conversation_id=conv_id,
                user_message=user_question,
                assistant_response=cached_answer,
                intent=intent_label,
                generated_sql=cached_sql,
                validation_status="valid" if cached_sql else "skipped",
                execution_status="success" if cached_sql else "skipped",
                query_result=rows,
                row_count=row_count,
                response_time_ms=elapsed_pre_hist,
            )
        stage_timings["history_save_ms"] = int((time.time() - t_hist_start) * 1000)
        elapsed_ms = int((time.time() - start_time) * 1000)
        stage_timings["total_ms"] = elapsed_ms

        # Structured privacy-safe cache HIT logging (internal backend log only)
        log_cache_request_metrics(
            cache_status="HIT",
            similarity_score=cache_res.get("similarity_score"),
            matched_cached_question=cache_res.get("matched_question"),
            cache_lookup_ms=stage_timings.get("cache_lookup_ms", 0),
            sql_generation_ms=0,
            sql_execution_ms=0,
            answer_generation_ms=0,
            total_response_ms=elapsed_ms,
            intent=cached_intent,
            match_type=cache_res.get("match_type"),
        )

        suggestions = self._generate_suggestions(
            user_question, resolved_question or user_question, intent_label, cached_intent
        )

        # Do NOT expose internal similarity scores or matched cached questions to end users
        diagnostics = {
            "original_question": user_question,
            "contextualized_question": resolved_question or user_question,
            "intent": intent_label,
            "business_domain": cached_intent,
            "stage": "semantic_cache_hit",
            "cache_status": "HIT",
            "validation_status": "valid" if cached_sql else "skipped",
            "execution_status": "cached",
            "row_count": row_count,
            "columns": columns,
            "timings_ms": stage_timings,
            "asked_at": asked_at,
            "question_analysis": qa_dict,
        }

        return {
            "status": "success",
            "conversation_id": conv_id,
            "question": user_question,
            "contextualized_question": resolved_question or user_question,
            "intent": intent_label,
            "sql": cached_sql,
            "answer": cached_answer,
            "data": rows,
            "columns": columns,
            "visualization": visualization,
            "row_count": row_count,
            "response_time_ms": elapsed_ms,
            "timings": stage_timings,
            "asked_at": asked_at,
            "diagnostics": diagnostics,
            "question_analysis": qa_dict,
            "cache_status": "HIT",
            "success": True,
            "suggestions": suggestions,
        }

    def process_question(
        self,
        question: str,
        conversation_id: str | None = None,
        active_request_filters: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Execute the end-to-end question processing pipeline.
        Checks the PostgreSQL semantic cache BEFORE schema retrieval,
        LLM invocation, SQL generation, and SQL Server execution.
        """
        start_time = time.time()
        asked_at = time.strftime("%Y-%m-%d %H:%M:%S")
        conv_id = conversation_id or "default_session"
        state = self.state_manager.get_state(conv_id)
        stage_timings: dict[str, int] = {}
        cache_status = "BYPASS"
        cache_lookup_meta: dict[str, Any] = {}
        pre_cache_checked = False

        # ------------------------------------------------------
        # 1. Validate input
        # ------------------------------------------------------
        if not question or not question.strip():
            return {
                "status": "error",
                "conversation_id": conv_id,
                "question": question,
                "answer": "Question cannot be empty. Please ask a question about Sakthi Sugars business data.",
                "sql": None,
                "data": [],
                "columns": [],
                "visualization": None,
                "cache_status": "BYPASS",
                "success": False,
            }

        user_question = question.strip()

        # 1B. Auto-correct domain and spelling mistakes
        try:
            from services.spelling_service import correct_query_spelling
            user_question, _corrections = correct_query_spelling(user_question)
            if _corrections:
                logger.info(f"Auto-corrected question to '{user_question}' ({_corrections})")
        except Exception as _spell_err:
            logger.debug(f"Spelling service note: {_spell_err}")

        # ------------------------------------------------------
        # 1C. Retrieve Conversation Context from PostgreSQL
        # ------------------------------------------------------
        recent_context = []
        if self.chat_history:
            recent_context = self.chat_history.get_recent_context(
                conv_id, limit=4
            )

        # ------------------------------------------------------
        # 1D. Pre-LLM Query Governance Gate (DETERMINISTIC SCOPE & DATA CHECK)
        # Enforces zero LLM calls for OUT_OF_DOMAIN, UNSUPPORTED_BUSINESS,
        # NO_DATA, and AMBIGUOUS questions.
        # ------------------------------------------------------
        t_gov_start = time.time()
        canonical_query = self.pre_llm_governance.evaluate(
            question=user_question,
            conversation_state=state,
            conversation_context=recent_context,
        )
        gov_ms = int((time.time() - t_gov_start) * 1000)
        stage_timings["governance_ms"] = gov_ms

        scope_decision = canonical_query.get("scope", "SUPPORTED")
        llm_call_count = 0
        llm_total_latency_ms = 0

        # Handle Non-Supported Scopes Immediately (0 LLM Calls)
        if scope_decision in ["OUT_OF_DOMAIN", "UNSUPPORTED_BUSINESS", "NO_DATA", "INVALID"]:
            elapsed_ms = int((time.time() - start_time) * 1000)
            stage_timings["total_ms"] = elapsed_ms
            direct_ans = canonical_query.get("direct_response") or ""

            if self.chat_history:
                self.chat_history.save_interaction(
                    conversation_id=conv_id,
                    user_message=user_question,
                    assistant_response=direct_ans,
                    intent=canonical_query.get("intent", scope_decision),
                    validation_status="skipped",
                    execution_status="skipped",
                    response_time_ms=elapsed_ms,
                )

            perf_metrics = {
                "request_id": canonical_query.get("request_id"),
                "original_question": user_question,
                "normalized_question": canonical_query.get("normalized_question") or user_question,
                "scope_decision": scope_decision,
                "intent": canonical_query.get("intent", "OUT_OF_SCOPE"),
                "llm_required": False,
                "data_availability": canonical_query.get("data_availability", {}).get("status", "N/A"),
                "llm_call_count": 0,
                "llm_latency_ms": 0,
                "sql_execution_ms": 0,
                "total_latency_ms": elapsed_ms,
                "final_response_type": scope_decision.lower(),
            }
            logger.info(
                f"PRE-LLM GOVERNANCE PERF | Request: {perf_metrics['request_id']} | "
                f"Scope: {scope_decision} | LLM Required: False | LLM Calls: 0 | "
                f"Total Latency: {elapsed_ms}ms"
            )

            return {
                "status": scope_decision.lower(),
                "conversation_id": conv_id,
                "question": user_question,
                "normalized_question": canonical_query.get("normalized_question") or user_question,
                "intent": canonical_query.get("intent", scope_decision),
                "answer": direct_ans,
                "sql": None,
                "data": [],
                "columns": [],
                "visualization": None,
                "row_count": 0,
                "response_time_ms": elapsed_ms,
                "timings": stage_timings,
                "asked_at": asked_at,
                "success": True,
                "canonical_query": canonical_query,
                "performance_metrics": perf_metrics,
                "diagnostics": {
                    "stage": f"pre_llm_gate_{scope_decision.lower()}",
                    "scope": scope_decision,
                    "llm_required": False,
                    "llm_call_count": 0,
                    "timings_ms": stage_timings,
                },
            }

        # Handle Greetings, Knowledge, or Metadata queries directly if resolved by governance
        if (
            canonical_query.get("direct_response")
            and (
                canonical_query.get("action") in ["GREETING", "EXPLAIN", "METADATA"]
                or canonical_query.get("question_type") in ["KNOWLEDGE", "METADATA"]
                or canonical_query.get("llm_required") is False
            )
            and scope_decision == "SUPPORTED"
        ):
            elapsed_ms = int((time.time() - start_time) * 1000)
            stage_timings["total_ms"] = elapsed_ms
            direct_ans = canonical_query["direct_response"]
            resp_intent = canonical_query.get("intent", "Direct Response")
            if self.chat_history:
                self.chat_history.save_interaction(
                    conversation_id=conv_id,
                    user_message=user_question,
                    assistant_response=direct_ans,
                    intent=resp_intent,
                    validation_status="skipped",
                    execution_status="skipped",
                    response_time_ms=elapsed_ms,
                )
            perf_metrics = {
                "request_id": canonical_query.get("request_id"),
                "original_question": user_question,
                "normalized_question": user_question,
                "scope_decision": "SUPPORTED",
                "intent": resp_intent,
                "llm_required": False,
                "data_availability": "N/A",
                "llm_call_count": 0,
                "llm_latency_ms": 0,
                "sql_execution_ms": 0,
                "total_latency_ms": elapsed_ms,
                "final_response_type": "greeting" if canonical_query.get("action") == "GREETING" else "knowledge_base_answer",
            }
            return {
                "status": "success",
                "conversation_id": conv_id,
                "question": user_question,
                "normalized_question": user_question,
                "intent": resp_intent,
                "answer": direct_ans,
                "sql": None,
                "data": [],
                "columns": [],
                "visualization": None,
                "row_count": 0,
                "response_time_ms": elapsed_ms,
                "timings": stage_timings,
                "asked_at": asked_at,
                "success": True,
                "canonical_query": canonical_query,
                "performance_metrics": perf_metrics,
                "diagnostics": {
                    "stage": f"pre_llm_gate_{canonical_query.get('action', 'direct').lower()}",
                    "scope": "SUPPORTED",
                    "llm_required": False,
                    "llm_call_count": 0,
                    "timings_ms": stage_timings,
                },
            }

        if scope_decision == "AMBIGUOUS":
            clarif_obj = canonical_query.get("clarification") or {}
            clarif_text = canonical_query.get("direct_response") or "Please provide more details."
            missing_param = clarif_obj.get("missing_parameter", "context")

            # Store pending clarification state in current conversation
            self.state_manager.set_pending_clarification(
                conversation_id=conv_id,
                original_question=user_question,
                missing_parameter=missing_param,
                clarification_question=clarif_text,
                options=clarif_obj.get("options", []),
                clarification_metadata=clarif_obj,
            )

            elapsed_ms = int((time.time() - start_time) * 1000)
            stage_timings["total_ms"] = elapsed_ms

            if self.chat_history:
                self.chat_history.save_interaction(
                    conversation_id=conv_id,
                    user_message=user_question,
                    assistant_response=clarif_text,
                    intent="Clarification Needed",
                    validation_status="skipped",
                    execution_status="skipped",
                    response_time_ms=elapsed_ms,
                )

            perf_metrics = {
                "request_id": canonical_query.get("request_id"),
                "original_question": user_question,
                "normalized_question": canonical_query.get("normalized_question") or user_question,
                "scope_decision": "AMBIGUOUS",
                "intent": canonical_query.get("intent", "AMBIGUOUS"),
                "llm_required": False,
                "data_availability": "N/A",
                "llm_call_count": 0,
                "llm_latency_ms": 0,
                "sql_execution_ms": 0,
                "total_latency_ms": elapsed_ms,
                "final_response_type": "clarification_needed",
            }

            return {
                "status": "clarification_needed",
                "conversation_id": conv_id,
                "question": user_question,
                "answer": clarif_text,
                "missing_parameter": missing_param,
                "clarification": clarif_obj,
                "sql": None,
                "data": [],
                "columns": [],
                "visualization": None,
                "row_count": 0,
                "response_time_ms": elapsed_ms,
                "timings": stage_timings,
                "success": True,
                "canonical_query": canonical_query,
                "performance_metrics": perf_metrics,
                "diagnostics": {
                    "stage": "clarification",
                    "missing_parameter": missing_param,
                    "timings_ms": stage_timings,
                },
            }

        # ------------------------------------------------------
        # 1E. PostgreSQL Semantic Cache Lookup (BEFORE Schema, LLM, SQL)
        # Skip pre-lookup only for greetings, pending clarification answers,
        # UI selected_filters overrides, or context-dependent follow-up fragments.
        # ------------------------------------------------------
        if (
            self.semantic_cache is not None
            and not is_simple_greeting(user_question)
            and not state.pending_clarification
            and not active_request_filters
            and not is_context_dependent_followup(
                user_question, has_prior_context=bool(state.last_question)
            )
        ):
            pre_cache_checked = True
            cache_res = self.semantic_cache.search_semantic_cache(question=user_question)
            stage_timings["cache_lookup_ms"] = int(cache_res.get("cache_lookup_ms", 0))
            cache_status = cache_res.get("cache_status", "MISS")
            cache_lookup_meta = cache_res

            if cache_res.get("hit") and cache_res.get("entry"):
                return self._build_cache_hit_response(
                    user_question=user_question,
                    resolved_question=user_question,
                    conv_id=conv_id,
                    cache_res=cache_res,
                    start_time=start_time,
                    asked_at=asked_at,
                    stage_timings=stage_timings,
                )

        # ------------------------------------------------------
        # 3. Question Understanding & Question Analysis Layer
        # ------------------------------------------------------
        t_stage_start = time.time()
        question_analysis = question_analysis_service.analyze(
            question=user_question,
            conversation_state=state,
            recent_context=recent_context,
        )
        logger.info(
            f"Question Analysis: metric={question_analysis.metric}, agg={question_analysis.aggregation}, "
            f"group_by={question_analysis.group_by}, filters={question_analysis.filters}, "
            f"is_followup={question_analysis.is_followup} ({question_analysis.followup_type})"
        )

        understanding = self.question_understanding.understand(
            question=user_question,
            conversation_context=recent_context,
            conversation_state=state,
            canonical_query=canonical_query,
        )
        stage_timings["understanding_ms"] = int((time.time() - t_stage_start) * 1000)

        # If QuestionAnalysis detected and resolved a conversational follow-up or has a verified template,
        # ensure understanding does not inappropriately trigger clarification
        if question_analysis.is_followup or (question_analysis.sql_template and question_analysis.metric):
            understanding["requires_clarification"] = False

        # ------------------------------------------------------
        # REQUIREMENT 1: Automatic Clarification for Ambiguous Questions
        # ------------------------------------------------------
        if understanding.get("requires_clarification", False):
            clarification_text = understanding.get(
                "clarification_question",
                "Could you please specify the season or period for this request?",
            )
            missing_param = understanding.get("missing_parameter", "period")
            
            # Construct structured clarification metadata
            clarification_obj = {
                "missing_parameter": missing_param,
                "filter_type": understanding.get("filter_type") or missing_param,
                "dimension": understanding.get("dimension") or missing_param,
                "title": understanding.get("clarification_title") or f"Select {missing_param.replace('_', ' ').title()}",
                "question": clarification_text,
                "is_multi_select": understanding.get("is_multi_select", False),
                "allow_all": understanding.get("allow_all", True),
                "allow_custom": understanding.get("allow_custom", False),
                "options": understanding.get("options", []),
            }

            # Store pending clarification state in current conversation
            self.state_manager.set_pending_clarification(
                conversation_id=conv_id,
                original_question=user_question,
                missing_parameter=missing_param,
                clarification_question=clarification_text,
                options=understanding.get("options", []),
                clarification_metadata=clarification_obj,
            )

            elapsed_ms = int((time.time() - start_time) * 1000)
            stage_timings["total_ms"] = elapsed_ms

            if self.chat_history:
                self.chat_history.save_interaction(
                    conversation_id=conv_id,
                    user_message=user_question,
                    assistant_response=clarification_text,
                    intent=understanding.get("intent", "Clarification Needed"),
                    validation_status="skipped",
                    execution_status="skipped",
                    response_time_ms=elapsed_ms,
                )

            return {
                "status": "clarification_needed",
                "conversation_id": conv_id,
                "question": user_question,
                "answer": clarification_text,
                "missing_parameter": missing_param,
                "clarification": clarification_obj,
                "suggestions": self._generate_suggestions(user_question, "", "", "", clarification_obj),
                "sql": None,
                "data": [],
                "columns": [],
                "visualization": None,
                "row_count": 0,
                "response_time_ms": elapsed_ms,
                "timings": stage_timings,
                "success": True,
                "diagnostics": {
                    "stage": "clarification",
                    "missing_parameter": missing_param,
                    "timings_ms": stage_timings,
                },
            }

        # If user was answering a pending clarification and it was resolved, clear it
        if state.pending_clarification:
            self.state_manager.clear_pending_clarification(conv_id)

        # Update active filters from question analysis and understanding
        extracted_filters = dict(understanding.get("extracted_filters", {}))
        if question_analysis.filters:
            extracted_filters.update(question_analysis.filters)

        if question_analysis.is_followup:
            state.active_filters.update(extracted_filters)
        else:
            state.active_filters = dict(extracted_filters)

        is_db_query = understanding.get("is_database_query", True)
        if question_analysis.metric:
            intent = question_analysis.metric.replace("_", " ").title()
        elif canonical_query and canonical_query.get("intent"):
            intent = canonical_query.get("intent")
        else:
            intent = understanding.get("intent", "Business Query")

        contextualized_q = (
            question_analysis.contextualized_question
            if question_analysis.is_followup and question_analysis.contextualized_question
            else understanding.get("contextualized_question", user_question)
        )
        general_response = understanding.get("general_response")

        # Check for Historical Sugar Recovery Rate Knowledge Base queries
        business_domain = understanding.get("business_domain", "")
        is_recovery_q = (
            business_domain == "historical_sugar_recovery_rate"
            or is_recovery_rate_question(contextualized_q)
            or is_recovery_rate_question(user_question)
        )

        # ------------------------------------------------------
        # 3B. Post-Resolution Semantic Cache Lookup
        # For follow-up questions or resolved clarifications that skipped 1C,
        # check the cache on the resolved standalone question BEFORE schema
        # retrieval, SQL generation, SQL Server execution, or KB LLM synthesis.
        # ------------------------------------------------------
        if (
            self.semantic_cache is not None
            and not pre_cache_checked
            and (is_db_query or is_recovery_q)
            and contextualized_q
            and not is_simple_greeting(contextualized_q)
        ):
            cache_res = self.semantic_cache.search_semantic_cache(
                question=contextualized_q,
                active_filters=extracted_filters or active_request_filters,
            )
            stage_timings["cache_lookup_ms"] = int(cache_res.get("cache_lookup_ms", 0))
            cache_status = cache_res.get("cache_status", "MISS")
            cache_lookup_meta = cache_res

            if cache_res.get("hit") and cache_res.get("entry"):
                return self._build_cache_hit_response(
                    user_question=user_question,
                    resolved_question=contextualized_q,
                    conv_id=conv_id,
                    cache_res=cache_res,
                    start_time=start_time,
                    asked_at=asked_at,
                    stage_timings=stage_timings,
                )

        if is_recovery_q:
            return self._handle_recovery_rate_question(
                user_question=user_question,
                contextualized_q=contextualized_q,
                intent=intent,
                conv_id=conv_id,
                start_time=start_time,
                cache_status=cache_status,
                cache_lookup_ms=stage_timings.get("cache_lookup_ms", 0),
                cache_lookup_meta=cache_lookup_meta,
                canonical_query=canonical_query,
            )

        # If it's a general question or greeting (no database query needed)
        if not is_db_query and general_response:
            elapsed_ms = int((time.time() - start_time) * 1000)
            stage_timings["total_ms"] = elapsed_ms
            if self.chat_history:
                self.chat_history.save_interaction(
                    conversation_id=conv_id,
                    user_message=user_question,
                    assistant_response=general_response,
                    intent=intent,
                    validation_status="skipped",
                    execution_status="skipped",
                    response_time_ms=elapsed_ms,
                )

            return {
                "status": "success",
                "conversation_id": conv_id,
                "question": user_question,
                "contextualized_question": contextualized_q,
                "intent": intent,
                "answer": general_response,
                "sql": None,
                "data": [],
                "columns": [],
                "visualization": None,
                "row_count": 0,
                "response_time_ms": elapsed_ms,
                "timings": stage_timings,
                "success": True,
                "diagnostics": {
                    "stage": "general_response",
                    "timings_ms": stage_timings,
                },
            }

        # ------------------------------------------------------
        # 4. Schema Retrieval & Business Knowledge
        # ------------------------------------------------------
        try:
            t_schema_start = time.time()
            # Get allowed tables from full schema for validator
            full_schema = self.schema_service.get_schema()
            allowed_tables = self._get_allowed_tables(full_schema)

            # Retrieve relevant schema context for LLM (top 2 matching tables to conserve tokens)
            schema_context = self.schema_service.build_relevant_schema_context(
                question=contextualized_q,
                top_k=2,
            )

            # Retrieve domain business context
            business_context = get_business_context_for_question(
                contextualized_q
            )
            stage_timings["schema_retrieval_ms"] = int((time.time() - t_schema_start) * 1000)

        except Exception as exc:
            logger.error(f"Schema / Business context retrieval error: {exc}")
            exc_str = str(exc)
            if any(k in exc_str.lower() for k in ["08001", "login timeout", "wait operation timed out", "server is not found or not accessible"]):
                err_answer = (
                    "**Database Connection Notice**: Unable to reach the SQL Server database at `172.16.10.30:1435`.\n\n"
                    "The database server IP is on the internal private office network. Please ensure:\n"
                    "1. Your computer is connected to the Sakthi Sugars office network (via LAN cable or office Wi-Fi).\n"
                    "2. Or your corporate VPN is connected if working remotely."
                )
            else:
                err_answer = f"Failed to retrieve database schema: {exc}"
            elapsed_ms = int((time.time() - start_time) * 1000)
            if self.chat_history:
                self.chat_history.save_interaction(
                    conversation_id=conv_id,
                    user_message=user_question,
                    assistant_response=err_answer,
                    intent=intent,
                    error_message=str(exc),
                    response_time_ms=elapsed_ms,
                )
            return {
                "status": "error",
                "conversation_id": conv_id,
                "question": user_question,
                "answer": err_answer,
                "sql": None,
                "data": [],
                "columns": [],
                "visualization": None,
                "response_time_ms": elapsed_ms,
                "timings": stage_timings,
                "success": False,
                "diagnostics": {
                    "stage": "schema_retrieval_failed",
                    "error": str(exc),
                    "timings_ms": stage_timings,
                },
            }

        # ------------------------------------------------------
        # 5. Qwen3 SQL Generation
        # ------------------------------------------------------
        # Scope entity filters: do not inject stale unit or division filters
        # into new questions that do not ask for them
        q_text = (user_question + " " + contextualized_q).lower()
        effective_filters = {}
        for k, v in state.active_filters.items():
            if v is None:
                continue
            if k == "unit":
                all_units_kws = [
                    "3 units", "all 3 units", "across 3 units", "for 3 units", "three units", "the three units", "the 3 units",
                    "all units", "all factories", "across all units", "across all factories", "across factories",
                    "overall", "combined units", "company-wide", "company wide", "total for the entire company",
                    "entire company", "unit-wise comparison across all units", "every unit", "across units"
                ]
                if any(kw in q_text for kw in all_units_kws):
                    continue
                # If active filter has multiple units (e.g. ['SNR', 'SGA']), preserve it
                if isinstance(v, list) and len(v) > 1:
                    effective_filters[k] = v
                # Only include unit filter if user question explicitly mentions a specific unit or branch
                elif any(kw in q_text for kw in ["unit 1", "unit1", "u1", "unit 2", "unit2", "u2", "unit 3", "unit3", "u3", "unit 4", "unit4", "u4", "snr", "sga", "mod", "sakthinagar", "sivaganga", "modakurichi"]) and not any(kw in q_text for kw in all_units_kws):
                    effective_filters[k] = v
            elif k == "division":
                if "division" in q_text or (isinstance(v, str) and v.lower() in q_text):
                    effective_filters[k] = v
            elif k == "season":
                # If question explicitly queries an exact calendar date, do NOT inject season filter
                has_exact_date = bool(re.search(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{4}\b", q_text) or re.search(r"\b\d{4}-\d{2}-\d{2}\b", q_text) or "selected date" in q_text)
                if has_exact_date and "season" not in q_text:
                    continue
                effective_filters[k] = v
            else:
                effective_filters[k] = v

        active_filters_str = ", ".join(f"{k}: {v}" for k, v in effective_filters.items() if v is not None)
        intent_context = f"DETECTED INTENT: {intent}\nRESOLVED QUESTION: {contextualized_q}"
        if active_filters_str:
            intent_context += f"\nACTIVE BUSINESS FILTERS: {active_filters_str}"
        t_gen_start = time.time()
        use_template = False
        if question_analysis.sql_template:
            # Validate template domain compatibility with governance if available
            gov_domain = canonical_query.get("domain") if canonical_query else None
            tmpl_lower = question_analysis.sql_template.lower()
            if gov_domain:
                if "weighment" in tmpl_lower and gov_domain not in ["cane_crushing", "cane_supply"]:
                    logger.warning(f"Discarding mismatched weighment template for domain: {gov_domain}")
                    use_template = False
                elif "farmer_count_data" in tmpl_lower and gov_domain not in [
                    "farmer_count", "cane_registration", "closing_area",
                    "closing_area_and_farmer_stats", "farmer_count_and_closing_area"
                ]:
                    logger.warning(f"Discarding mismatched farmer_count template for domain: {gov_domain}")
                    use_template = False
                else:
                    use_template = True
            else:
                use_template = True

        if use_template:
            logger.info("Using verified deterministic SQL template from Question Analysis Layer.")
            generated_sql = question_analysis.sql_template
            gen_ms = int((time.time() - t_gen_start) * 1000)
            stage_timings["sql_generation_ms"] = gen_ms
        else:
            try:
                generated_sql = self.sql_generator.generate_sql(
                    question=contextualized_q,
                    schema_context=schema_context,
                    business_context=business_context,
                    intent_context=intent_context,
                    canonical_query=canonical_query,
                )
                gen_ms = int((time.time() - t_gen_start) * 1000)
                stage_timings["sql_generation_ms"] = gen_ms
                llm_call_count += 1
                llm_total_latency_ms += gen_ms
            except Exception as exc:
                logger.error(f"SQL generation error: {exc}")
                err_str = str(exc)
                if "groq api daily quota limit reached" in err_str.lower():
                    # Extract clean message from RuntimeError
                    clean_msg = err_str.split("Last error: ")[-1] if "Last error: " in err_str else err_str
                    err_answer = clean_msg
                    err_stage = "llm_rate_limit"
                elif any(
                    k in err_str.lower()
                    for k in [
                        "429",
                        "413",
                        "request too large",
                        "rate limit",
                        "rate_limit_exceeded",
                        "tokens per minute",
                        "token limit",
                        "tokens per day",
                        "tpd",
                        "quota",
                    ]
                ):
                    wait_match = re.search(r"try again in (?:(\d+)m)?(\d+(?:\.\d+)?)s", err_str, re.IGNORECASE)
                    if wait_match:
                        mins = int(wait_match.group(1)) if wait_match.group(1) else 0
                        secs = float(wait_match.group(2))
                        wait_str = f"{mins}m {int(secs)}s" if mins > 0 else f"{int(secs)}s"
                        err_answer = (
                            f"The AI service has reached its token quota (200,000 tokens/day). Quota will reset in **~{wait_str}**.\n\n"
                            "To continue immediately without waiting, you can switch to an API key from a different Groq account."
                        )
                    else:
                        err_answer = "The AI service has temporarily reached its model token limit. Please try again shortly or contact your system administrator to increase the API quota."
                    err_stage = "llm_rate_limit"
                else:
                    err_answer = f"Failed to generate SQL query: {exc}"
                    err_stage = "sql_generation_failed"
                elapsed_ms = int((time.time() - start_time) * 1000)
                stage_timings["total_ms"] = elapsed_ms
                if self.chat_history:
                    self.chat_history.save_interaction(
                        conversation_id=conv_id,
                        user_message=user_question,
                        assistant_response=err_answer,
                        intent=intent,
                        error_message=str(exc),
                        response_time_ms=elapsed_ms,
                    )
                return {
                    "status": "error",
                    "conversation_id": conv_id,
                    "question": user_question,
                    "answer": err_answer,
                    "sql": None,
                    "data": [],
                    "columns": [],
                    "visualization": None,
                    "response_time_ms": elapsed_ms,
                    "timings": stage_timings,
                    "success": False,
                    "diagnostics": {
                        "stage": err_stage,
                        "error": str(exc),
                        "timings_ms": stage_timings,
                    },
                }

        if not generated_sql or not generated_sql.strip():
            err_answer = "Could not generate a valid SQL query for this question."
            elapsed_ms = int((time.time() - start_time) * 1000)
            stage_timings["total_ms"] = elapsed_ms
            if self.chat_history:
                self.chat_history.save_interaction(
                    conversation_id=conv_id,
                    user_message=user_question,
                    assistant_response=err_answer,
                    intent=intent,
                    response_time_ms=elapsed_ms,
                )
            return {
                "status": "error",
                "conversation_id": conv_id,
                "question": user_question,
                "answer": err_answer,
                "sql": None,
                "data": [],
                "columns": [],
                "visualization": None,
                "response_time_ms": elapsed_ms,
                "timings": stage_timings,
                "asked_at": asked_at,
                "success": False,
            }

        # If the LLM returned a conversational explanation or clarification rather than SQL
        trimmed_sql = generated_sql.strip()
        is_sql = trimmed_sql.upper().startswith(("SELECT", "WITH"))

        if not is_sql:
            logger.info("SQL Generator returned natural language response rather than SQL.")
            elapsed_ms = int((time.time() - start_time) * 1000)
            stage_timings["total_ms"] = elapsed_ms
            if self.chat_history:
                self.chat_history.save_interaction(
                    conversation_id=conv_id,
                    user_message=user_question,
                    assistant_response=trimmed_sql,
                    intent=intent,
                    validation_status="skipped",
                    execution_status="skipped",
                    response_time_ms=elapsed_ms,
                )
            return {
                "status": "success",
                "conversation_id": conv_id,
                "question": user_question,
                "answer": trimmed_sql,
                "sql": None,
                "data": [],
                "columns": [],
                "visualization": None,
                "row_count": 0,
                "response_time_ms": elapsed_ms,
                "timings": stage_timings,
                "asked_at": asked_at,
                "success": True,
            }

        # ------------------------------------------------------
        # 6. SQL Validation (Strict READ-ONLY) & Syntax Self-Correction
        # ------------------------------------------------------
        t_val_start = time.time()
        validation_result = self.sql_validator.validate(
            sql=trimmed_sql,
            allowed_tables=allowed_tables,
        )

        # Attempt automatic correction if initial validation failed on syntax
        if not validation_result.get("valid", False) and validation_result.get("is_syntax_error", False):
            val_msg = validation_result.get("message", "Syntax error")
            logger.warning(f"Validation syntax issue: {val_msg}. Attempting self-correction.")
            if hasattr(self.sql_generator, "correct_sql"):
                try:
                    corr_sql = self.sql_generator.correct_sql(
                        question=contextualized_q,
                        failed_sql=trimmed_sql,
                        error_message=val_msg,
                        schema_context=schema_context,
                        business_context=business_context,
                    )
                    if corr_sql:
                        val_retry = self.sql_validator.validate(
                            sql=corr_sql,
                            allowed_tables=allowed_tables,
                        )
                        if val_retry.get("valid", False):
                            logger.info("Validation syntax self-correction succeeded!")
                            validation_result = val_retry
                            trimmed_sql = corr_sql
                except Exception as corr_e:
                    logger.error(f"Validation self-correction error: {corr_e}")

        # Semantic validation against Question Analysis specification
        sem_val = self.sql_validator.validate_semantic(trimmed_sql, question_analysis)
        if not sem_val.get("valid", True):
            sem_msg = sem_val.get("message")
            logger.warning(f"Semantic validation failed: {sem_msg}")
            if question_analysis.sql_template:
                logger.info("Substituting verified SQL template from Question Analysis Layer to satisfy semantic specification.")
                trimmed_sql = question_analysis.sql_template
                validation_result = self.sql_validator.validate(trimmed_sql, allowed_tables=allowed_tables)

        stage_timings["sql_validation_ms"] = int((time.time() - t_val_start) * 1000)

        if not validation_result.get("valid", False):
            val_msg = validation_result.get(
                "message", "SQL query rejected by security validator."
            )
            is_syntax = validation_result.get("is_syntax_error", False)
            logger.warning(f"SQL Validation Failed (Syntax={is_syntax}): {val_msg} for SQL: {generated_sql}")
            if is_syntax:
                err_answer = f"I encountered a syntax issue while constructing the database query: {val_msg}. Please try rephrasing your question."
            else:
                err_answer = f"Security Policy Notice: The generated query was rejected because only read-only SELECT operations are allowed ({val_msg})."
            if generated_sql:
                err_answer += f"\n\n**Generated SQL Query for Reference:**\n```sql\n{generated_sql}\n```"
            
            elapsed_ms = int((time.time() - start_time) * 1000)
            stage_timings["total_ms"] = elapsed_ms
            if self.chat_history:
                self.chat_history.save_interaction(
                    conversation_id=conv_id,
                    user_message=user_question,
                    assistant_response=err_answer,
                    intent=intent,
                    generated_sql=generated_sql,
                    validation_status="rejected",
                    execution_status="rejected",
                    error_message=val_msg,
                    response_time_ms=elapsed_ms,
                )
            return {
                "status": "validation_failed",
                "conversation_id": conv_id,
                "question": user_question,
                "sql": generated_sql,
                "answer": err_answer,
                "data": [],
                "columns": [],
                "visualization": None,
                "validation_message": val_msg,
                "response_time_ms": elapsed_ms,
                "timings": stage_timings,
                "success": False,
                "diagnostics": {
                    "stage": "sql_validation_failed",
                    "error": val_msg,
                    "timings_ms": stage_timings,
                },
            }

        validated_sql = validation_result["sql"]

        # Current season (2026) weighment mapping:
        # User requirement: Current season is 2026 (not 2025), with records recorded till 10/9/2026.
        # In dbo.mis_cms_weighment, these records are stored under latest batch season (MAX(wgt_season) = 2025).
        if "wgt_season" in validated_sql.lower() and ("2026" in validated_sql or "2026" in contextualized_q or "current" in contextualized_q.lower()):
            validated_sql = re.sub(
                r"\bwgt_season\s*IN\s*\(\s*2025\s*,\s*2026\s*\)",
                "wgt_season = (SELECT MAX(wgt_season) FROM dbo.mis_cms_weighment)",
                validated_sql,
                flags=re.IGNORECASE,
            )
            validated_sql = re.sub(
                r"\bwgt_season\s*=\s*['\"]?2026['\"]?",
                "wgt_season = (SELECT MAX(wgt_season) FROM dbo.mis_cms_weighment)",
                validated_sql,
                flags=re.IGNORECASE,
            )

        # ------------------------------------------------------
        # Intelligent Placeholder Variable & Date Resolution Guard
        # Prevents SQL Server Error 137 (Must declare scalar variable @Variety / @SelectedDate)
        # ------------------------------------------------------
        q_combined = (user_question + " " + contextualized_q).lower()
        d_match = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b", q_combined)
        extracted_iso_date = None
        if d_match:
            _d, _m, _y = d_match.groups()
            extracted_iso_date = f"{_y}-{int(_m):02d}-{int(_d):02d}"
        elif re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", q_combined):
            extracted_iso_date = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", q_combined).group(0)

        # 1. Resolve @SelectedDate / @Date
        if "@selecteddate" in validated_sql.lower() or "@date" in validated_sql.lower():
            date_expr = f"'{extracted_iso_date}'" if extracted_iso_date else "(SELECT MAX(CAST(WeighmentDate AS DATE)) FROM dbo.mis_cms_weighment)"
            validated_sql = re.sub(r"@selecteddate\b", date_expr, validated_sql, flags=re.IGNORECASE)
            validated_sql = re.sub(r"@date\b", date_expr, validated_sql, flags=re.IGNORECASE)

        # 2. Resolve @Variety / @SelectedVariety
        if "@variety" in validated_sql.lower() or "@selectedvariety" in validated_sql.lower():
            # Check if user mentioned an exact variety code/name
            v_match = re.search(r"\b(co\s*86032|86032|coc\s*13339|cov\s*09356|pi\s*001110|11015|212|00683)\b", q_combined)
            if v_match:
                found_v = v_match.group(0).upper()
                validated_sql = re.sub(r"@selectedvariety\b", f"'{found_v}'", validated_sql, flags=re.IGNORECASE)
                validated_sql = re.sub(r"@variety\b", f"'{found_v}'", validated_sql, flags=re.IGNORECASE)
            else:
                # 'a selected variety' without specific variety name: remove filter so all varieties on date are displayed
                validated_sql = re.sub(r"\s+AND\s+([A-Za-z0-9_]+\.)?variety\s*=\s*@\w+", "", validated_sql, flags=re.IGNORECASE)
                validated_sql = re.sub(r"([A-Za-z0-9_]+\.)?variety\s*=\s*@\w+\s+AND\s+", "", validated_sql, flags=re.IGNORECASE)
                validated_sql = re.sub(r"\bWHERE\s+([A-Za-z0-9_]+\.)?variety\s*=\s*@\w+", "WHERE 1=1", validated_sql, flags=re.IGNORECASE)
                validated_sql = re.sub(r"@\w+\s+AS\s+Variety", "W.variety AS Variety", validated_sql, flags=re.IGNORECASE)

        # 3. Strip conflicting wgt_season when query filters on an explicit calendar date
        if extracted_iso_date and "season" not in q_combined:
            validated_sql = re.sub(r"\s+AND\s+([A-Za-z0-9_]+\.)?wgt_season\s*=\s*\d+", "", validated_sql, flags=re.IGNORECASE)
            validated_sql = re.sub(r"([A-Za-z0-9_]+\.)?wgt_season\s*=\s*\d+\s+AND\s+", "", validated_sql, flags=re.IGNORECASE)

        # 4. Guarantee season filter in RyotHolding CTE on MIS_CMS_Registration
        if "ryotholding" in validated_sql.lower() and "season" not in validated_sql.lower():
            validated_sql = re.sub(
                r"(FROM\s+dbo\.MIS_CMS_Registration\s+(?:AS\s+)?([A-Za-z0-9_]+))(?![\w\s]*\bWHERE\b)",
                r"\1 WHERE \2.season = (SELECT MAX(season) FROM dbo.MIS_CMS_Registration)",
                validated_sql,
                flags=re.IGNORECASE
            )

        # 5. Guarantee Unit filter when a specific factory unit is requested
        all_units_kws = [
            "3 units", "all 3 units", "across 3 units", "for 3 units", "three units", "the three units", "the 3 units",
            "all units", "all factories", "across all units", "across all factories", "across factories",
            "overall", "combined units", "company-wide", "company wide", "total for the entire company",
            "entire company", "unit-wise comparison across all units", "every unit", "across units"
        ]
        is_all_units_query = any(kw in q_combined for kw in all_units_kws)
        req_unit = effective_filters.get("unit") or extracted_filters.get("unit")
        if not is_all_units_query and req_unit:
            if isinstance(req_unit, str) and req_unit in ["SNR", "SGA", "MOD"]:
                if "location_cd" not in validated_sql.lower():
                    alias_match = re.search(r"FROM\s+dbo\.(?:MIS_CMS_Registration|mis_cms_weighment|MIS_CMS_Plotwise_Supply|MIS_Rainfall_data|MIS_CMS_Target_data)\s+(?:AS\s+)?([A-Za-z0-9_]+)", validated_sql, re.IGNORECASE)
                    tbl_alias = alias_match.group(1) if alias_match else "R"
                    col_name = "Location_CD" if "target_data" in validated_sql.lower() else "location_cd"
                    if "where" in validated_sql.lower():
                        validated_sql = re.sub(r"\bWHERE\b", f"WHERE {tbl_alias}.{col_name} = '{req_unit}' AND ", validated_sql, count=1, flags=re.IGNORECASE)
                    elif "group by" in validated_sql.lower():
                        validated_sql = re.sub(r"\bGROUP\s+BY\b", f"WHERE {tbl_alias}.{col_name} = '{req_unit}' GROUP BY", validated_sql, count=1, flags=re.IGNORECASE)
                    elif "order by" in validated_sql.lower():
                        validated_sql = re.sub(r"\bORDER\s+BY\b", f"WHERE {tbl_alias}.{col_name} = '{req_unit}' ORDER BY", validated_sql, count=1, flags=re.IGNORECASE)
                    else:
                        validated_sql += f" WHERE {tbl_alias}.{col_name} = '{req_unit}'"
            elif isinstance(req_unit, list) and len(req_unit) > 1 and len(req_unit) < 3:
                # Explicit multiple units (e.g. SNR and SGA)
                units_in = ", ".join(f"'{u}'" for u in req_unit)
                if "location_cd" not in validated_sql.lower():
                    alias_match = re.search(r"FROM\s+dbo\.(?:MIS_CMS_Registration|mis_cms_weighment|MIS_CMS_Plotwise_Supply|MIS_Rainfall_data|MIS_CMS_Target_data)\s+(?:AS\s+)?([A-Za-z0-9_]+)", validated_sql, re.IGNORECASE)
                    tbl_alias = alias_match.group(1) if alias_match else "R"
                    col_name = "Location_CD" if "target_data" in validated_sql.lower() else "location_cd"
                    if "where" in validated_sql.lower():
                        validated_sql = re.sub(r"\bWHERE\b", f"WHERE {tbl_alias}.{col_name} IN ({units_in}) AND ", validated_sql, count=1, flags=re.IGNORECASE)
                    elif "group by" in validated_sql.lower():
                        validated_sql = re.sub(r"\bGROUP\s+BY\b", f"WHERE {tbl_alias}.{col_name} IN ({units_in}) GROUP BY", validated_sql, count=1, flags=re.IGNORECASE)
                    elif "order by" in validated_sql.lower():
                        validated_sql = re.sub(r"\bORDER\s+BY\b", f"WHERE {tbl_alias}.{col_name} IN ({units_in}) ORDER BY", validated_sql, count=1, flags=re.IGNORECASE)
                    else:
                        validated_sql += f" WHERE {tbl_alias}.{col_name} IN ({units_in})"

        # ------------------------------------------------------
        # 7. SQL Execution (SQL Server MIS_AI) & Error Correction
        # ------------------------------------------------------
        t_exec_start = time.time()
        execution_result = self.sql_executor.execute(validated_sql)
        is_exec_success = execution_result.get("success", False)

        # One controlled SQL correction retry if execution failed
        if not is_exec_success and hasattr(self.sql_generator, "correct_sql"):
            exec_msg = execution_result.get("message", "SQL execution failed")
            logger.warning(f"Initial SQL failed ({exec_msg}). Attempting controlled SQL correction.")
            try:
                corrected_sql = self.sql_generator.correct_sql(
                    question=contextualized_q,
                    failed_sql=validated_sql,
                    error_message=exec_msg,
                    schema_context=schema_context,
                    business_context=business_context,
                )
                if corrected_sql:
                    val_res_retry = self.sql_validator.validate(
                        sql=corrected_sql,
                        allowed_tables=allowed_tables,
                    )
                    if val_res_retry.get("valid", False):
                        retry_exec = self.sql_executor.execute(val_res_retry["sql"])
                        if retry_exec.get("success", False):
                            logger.info("Controlled SQL correction succeeded!")
                            validated_sql = val_res_retry["sql"]
                            execution_result = retry_exec
                            is_exec_success = True
            except Exception as corr_exc:
                logger.error(f"SQL correction attempt failed: {corr_exc}")

        stage_timings["sql_execution_ms"] = int((time.time() - t_exec_start) * 1000)

        rows = execution_result.get("rows", [])
        columns = execution_result.get("columns", [])
        if not columns and rows and isinstance(rows[0], dict):
            columns = list(rows[0].keys())
        row_count = execution_result.get("row_count", len(rows))

        # Ensure returned rows reflect Season: 2026 when querying current season (data recorded till 10/9/2026)
        if any(term in (user_question + " " + contextualized_q).lower() for term in ["2026", "current"]):
            for r in rows:
                if isinstance(r, dict):
                    if r.get("Season") in [2025, "2025"]:
                        r["Season"] = 2026
                    if r.get("wgt_season") in [2025, "2025"]:
                        r["wgt_season"] = 2026

        if not is_exec_success:
            exec_msg = execution_result.get("message", "SQL execution failed")
            logger.error(f"SQL Execution Failed: {exec_msg}")
            if any(k in exec_msg.lower() for k in ["08001", "login timeout", "wait operation timed out", "server is not found or not accessible"]):
                err_answer = (
                    "**Database Connection Notice**: Unable to connect to the Sakthi Sugars SQL Server (`172.16.10.30:1435`).\n\n"
                    "The database server IP is on the internal private office network. Please ensure:\n"
                    "1. Your computer is connected to the Sakthi Sugars office network (via LAN cable or office Wi-Fi).\n"
                    "2. Or your corporate VPN is connected if working remotely.\n\n"
                    f"**Generated SQL Query for Reference:**\n```sql\n{validated_sql}\n```"
                )
            else:
                err_answer = (
                    f"I encountered an error retrieving data from the SQL Server database: {exec_msg}\n\n"
                    f"**Generated SQL Query for Reference:**\n```sql\n{validated_sql}\n```"
                )
            elapsed_ms = int((time.time() - start_time) * 1000)
            stage_timings["total_ms"] = elapsed_ms
            if self.chat_history:
                self.chat_history.save_interaction(
                    conversation_id=conv_id,
                    user_message=user_question,
                    assistant_response=err_answer,
                    intent=intent,
                    generated_sql=validated_sql,
                    validation_status="valid",
                    execution_status="failed",
                    error_message=exec_msg,
                    response_time_ms=elapsed_ms,
                )
            return {
                "status": "execution_failed",
                "conversation_id": conv_id,
                "question": user_question,
                "sql": validated_sql,
                "answer": err_answer,
                "data": [],
                "columns": [],
                "visualization": None,
                "error": exec_msg,
                "response_time_ms": elapsed_ms,
                "timings": stage_timings,
                "success": False,
                "diagnostics": {
                    "stage": "sql_execution_failed",
                    "error": exec_msg,
                    "timings_ms": stage_timings,
                },
            }

        # ------------------------------------------------------
        # 8. Grounded Answer Generation (Grounded in Real DB Data)
        # ------------------------------------------------------
        t_ans_start = time.time()
        final_response_type = "complex_answer_llm"
        if not rows or len(rows) == 0:
            final_answer = "No matching data was found for the requested criteria."
            final_response_type = "empty_grounded"
        elif self.result_grounding.is_simple_factual_retrieval(
            rows=rows,
            columns=columns,
            question=user_question,
            is_comparison=is_comparison_question(user_question, contextualized_q, intent),
        ):
            final_answer = self.result_grounding.format_deterministic_answer(
                question=user_question,
                sql=validated_sql,
                rows=rows,
                columns=columns,
                intent=intent,
                canonical_query=canonical_query,
            )
            final_response_type = "deterministic_template"
        else:
            t_llm_ans_start = time.time()
            final_answer = self.answer_generator.generate_answer(
                question=user_question,
                contextualized_question=contextualized_q,
                sql=validated_sql,
                execution_result=execution_result,
                intent=intent,
            )
            ans_ms = int((time.time() - t_llm_ans_start) * 1000)
            llm_call_count += 1
            llm_total_latency_ms += ans_ms
            final_answer = self.result_grounding.sanitize_unsupported_explanations(
                final_answer, columns
            )
            final_response_type = "complex_answer_llm"
        stage_timings["answer_generation_ms"] = int((time.time() - t_ans_start) * 1000)

        elapsed_ms = int((time.time() - start_time) * 1000)
        stage_timings["total_ms"] = elapsed_ms

        # Update conversation state with resolved parameters
        self.state_manager.update_state(
            conversation_id=conv_id,
            question=contextualized_q,
            domain=business_domain or question_analysis.metric,
            primary_measure=intent,
            filters=question_analysis.filters,
            dimensions=question_analysis.group_by,
            sql=validated_sql,
            analysis=question_analysis.to_dict(),
            is_followup=question_analysis.is_followup,
        )

        # ------------------------------------------------------
        # 9. Visualization Selection (Always generate optimal chart matching question intent)
        # ------------------------------------------------------
        sanitized_rows = sanitize_data_for_json(rows)
        if not columns:
            columns = execution_result.get("columns", [])
            if not columns and sanitized_rows and isinstance(sanitized_rows[0], dict):
                columns = list(sanitized_rows[0].keys())
        
        # Combine user_question and contextualized_q so chart selection understands full query context
        chart_query_text = contextualized_q or user_question
        if user_question and contextualized_q and user_question.lower() not in contextualized_q.lower():
            chart_query_text = f"{contextualized_q} ({user_question})"

        t_vis_start = time.time()
        visualization = select_visualization(
            question=chart_query_text,
            sql=validated_sql,
            rows=sanitized_rows,
            columns=columns,
            intent=intent,
            force=True,
        )
        stage_timings["visualization_ms"] = int((time.time() - t_vis_start) * 1000)

        # ------------------------------------------------------
        # 10. PostgreSQL Chat History Save & Semantic Cache Save
        # ------------------------------------------------------
        t_hist_start = time.time()
        if self.chat_history:
            self.chat_history.save_interaction(
                conversation_id=conv_id,
                user_message=user_question,
                assistant_response=final_answer,
                intent=intent,
                generated_sql=validated_sql,
                validation_status="valid",
                execution_status="success",
                query_result=sanitized_rows,
                row_count=row_count,
                response_time_ms=elapsed_ms,
            )
        stage_timings["history_save_ms"] = int((time.time() - t_hist_start) * 1000)

        # Save newly validated SQL, query result, and final answer in PostgreSQL semantic cache
        if self.semantic_cache is not None and is_exec_success and final_answer and final_answer.strip():
            try:
                question_to_cache = contextualized_q if (not pre_cache_checked and contextualized_q) else user_question
                self.semantic_cache.save_semantic_cache(
                    question=question_to_cache,
                    final_answer=final_answer,
                    generated_sql=validated_sql,
                    query_result={
                        "columns": columns,
                        "rows": sanitized_rows,
                        "row_count": row_count,
                        "visualization": visualization,
                    },
                    intent_hint=intent,
                    active_filters=effective_filters,
                    source=conv_id,
                )
            except Exception as _cache_save_err:
                logger.warning(f"Semantic cache save skipped: {_cache_save_err}")

        elapsed_ms = int((time.time() - start_time) * 1000)
        stage_timings["total_ms"] = elapsed_ms

        # Structured privacy-safe MISS metrics logging
        effective_cache_status = cache_status if cache_status in {"MISS", "UNAVAILABLE", "BYPASS"} else "MISS"
        log_cache_request_metrics(
            cache_status=effective_cache_status,
            similarity_score=cache_lookup_meta.get("similarity_score"),
            matched_cached_question=None,
            cache_lookup_ms=stage_timings.get("cache_lookup_ms", 0),
            sql_generation_ms=stage_timings.get("sql_generation_ms", 0),
            sql_execution_ms=stage_timings.get("sql_execution_ms", 0),
            answer_generation_ms=stage_timings.get("answer_generation_ms", 0),
            total_response_ms=elapsed_ms,
            intent=(cache_lookup_meta.get("metadata") or {}).get("intent") or business_domain or intent,
            match_type=None,
            rejection_reason=cache_lookup_meta.get("rejection_reason"),
        )

        # Successful query execution
        response_status = "success"

        # Safe diagnostics tracking
        diagnostics = {
            "original_question": user_question,
            "contextualized_question": contextualized_q,
            "intent": intent,
            "business_domain": business_domain,
            "stage": "completed",
            "cache_status": effective_cache_status,
            "validation_status": "valid",
            "execution_status": "success" if row_count > 0 else "empty",
            "row_count": row_count,
            "columns": columns,
            "timings_ms": stage_timings,
            "asked_at": asked_at,
            "question_analysis": question_analysis.to_dict(),
        }

        # ------------------------------------------------------
        # 11. Return Response
        # ------------------------------------------------------
        suggestions = self._generate_suggestions(
            user_question, contextualized_q, intent, business_domain
        )

        perf_metrics = {
            "request_id": canonical_query.get("request_id"),
            "original_question": user_question,
            "normalized_question": canonical_query.get("normalized_question") or user_question,
            "scope_decision": "SUPPORTED",
            "intent": intent,
            "llm_required": True,
            "data_availability": "AVAILABLE",
            "llm_call_count": llm_call_count,
            "llm_latency_ms": llm_total_latency_ms,
            "sql_execution_ms": stage_timings.get("sql_execution_ms", 0),
            "total_latency_ms": elapsed_ms,
            "final_response_type": final_response_type,
        }
        last_llm = getattr(self.qwen_service, "last_metrics", {})
        load_time_ms = last_llm.get("model_load_ms", 0)
        kb_retrieval_ms = stage_timings.get("knowledge_retrieval_ms", 0)
        schema_retrieval_ms = stage_timings.get("schema_retrieval_ms", 0)
        prompt_prep_ms = stage_timings.get("prompt_preparation_ms", 0) or stage_timings.get("governance_ms", 0)
        ttft_ms = last_llm.get("prompt_eval_ms", 0)
        gen_time_ms = last_llm.get("eval_ms", 0) or stage_timings.get("sql_generation_ms", 0)
        tokens_gen = last_llm.get("eval_count", 0)
        tps = last_llm.get("tokens_per_sec", 0.0)
        sql_exec_ms = stage_timings.get("sql_execution_ms", 0)
        final_resp_ms = stage_timings.get("answer_generation_ms", 0)
        total_req_ms = elapsed_ms

        logger.info(
            "\n" + "=" * 60 + "\n"
            "LOCAL LLM PERFORMANCE REPORT\n"
            + "=" * 60 + "\n"
            f"Model Loading Time:       {load_time_ms} ms\n"
            f"Knowledge Retrieval Time: {kb_retrieval_ms} ms\n"
            f"Schema Retrieval Time:    {schema_retrieval_ms} ms\n"
            f"Prompt Preparation Time:  {prompt_prep_ms} ms\n"
            f"LLM Time to First Token:  {ttft_ms} ms\n"
            f"LLM Generation Time:      {gen_time_ms} ms\n"
            f"Tokens Generated:         {tokens_gen}\n"
            f"Tokens Per Second:        {tps:.2f}\n"
            f"SQL Execution Time:       {sql_exec_ms} ms\n"
            f"Final Response Time:      {final_resp_ms} ms\n"
            f"Total Request Time:       {total_req_ms} ms\n"
            + "=" * 60
        )

        stage_timings["llm_tokens_generated"] = tokens_gen
        stage_timings["llm_tokens_per_sec"] = tps
        stage_timings["model_loading_ms"] = load_time_ms

        return {
            "status": response_status,
            "conversation_id": conv_id,
            "question": user_question,
            "contextualized_question": contextualized_q,
            "intent": intent,
            "sql": validated_sql,
            "answer": final_answer,
            "data": sanitized_rows,
            "columns": columns,
            "visualization": visualization,
            "row_count": row_count,
            "response_time_ms": elapsed_ms,
            "timings": stage_timings,
            "asked_at": asked_at,
            "diagnostics": diagnostics,
            "question_analysis": question_analysis.to_dict(),
            "cache_status": effective_cache_status,
            "success": True,
            "suggestions": suggestions,
            "canonical_query": canonical_query,
            "performance_metrics": perf_metrics,
        }

    @staticmethod
    def _generate_suggestions(
        question: str,
        contextualized_q: str,
        intent: str,
        domain: str,
        clarification_obj: dict[str, Any] | None = None,
    ) -> list[str]:
        if clarification_obj and clarification_obj.get("options"):
            opts = clarification_obj["options"]
            has_units = any(o.get("is_unit") for o in opts)
            if has_units:
                return [
                    "All units",
                    "Unit 1 — Sakthinagar",
                    "Unit 2 — Sivaganga",
                    "Unit 4 — Modakurichi",
                    "All divisions",
                ]
            dim = str(clarification_obj.get("dimension") or clarification_obj.get("filter_type") or "").lower()
            if "financial" in dim or "fy" in dim:
                res = []
                for o in opts:
                    if o.get("is_custom"):
                        continue
                    if o.get("is_all"):
                        res.append("All Financial Years")
                    else:
                        lbl = o.get("label", "")
                        if "(" in lbl:
                            res.append(lbl.split("(")[0].strip())
                        elif lbl:
                            res.append(lbl)
                if res:
                    return res[:5]
            if "season" in dim:
                res = []
                for o in opts:
                    if o.get("is_compare"):
                        continue
                    if o.get("is_all"):
                        res.append("All Seasons")
                    else:
                        lbl = o.get("label", "")
                        res.append(lbl)
                if res:
                    return res[:5]
            return [
                o.get("label") or str(o.get("value"))
                for o in opts[:5]
                if o.get("label") or o.get("value")
            ]

        # 2. Dynamic Answered Query Suggestions (At least 4 contextual queries based on user question)
        text = f"{question} {contextualized_q} {intent} {domain}".lower()
        candidates: list[str] = []

        # Entity flags
        has_snr = any(w in text for w in ["sakthinagar", "snr", "unit 1", "unit1"])
        has_sga = any(w in text for w in ["sivaganga", "sga", "unit 2", "unit2"])
        has_mod = any(w in text for w in ["modakurichi", "mod", "unit 4", "unit4", "unit 3", "unit3"])
        
        # Season flags
        has_season_2026 = any(w in text for w in ["2026", "2025-2026", "2025-26"])
        has_season_2025 = any(w in text for w in ["2024-2025", "2024-25", "2025"]) and not has_season_2026
        has_general_season = any(w in text for w in ["season", "seasonal"])
        
        # Financial year flags
        has_fy = bool(re.search(r"\b(financial[-\s]?years?|fy)\b", text))
        has_fy_2025 = any(w in text for w in ["2025-26", "2025–26", "fy 2025", "fy2025", "2025"])
        has_fy_2024 = any(w in text for w in ["2024-25", "2024–25", "fy 2024", "fy2024"]) and not has_fy_2025

        # Division flag
        has_division = any(w in text for w in ["division", "branch", "anthiyur", "ammapet", "bhavani", "athani", "alangudi", "gobi"])

        # Metric & Domain flags
        is_recovery = any(w in text for w in ["recovery", "sugar %", "recovery rate", "sugar production", "bags"])
        is_farmer = any(w in text for w in ["farmer", "grower", "ryot", "growers", "farmers"])
        is_registration = any(w in text for w in ["registration", "registered", "balance area", "planting", "ratoon", "acre", "acreage"])
        is_ethanol = any(w in text for w in ["ethanol", "distillery", "alcohol", "rectified spirit", "ena", "molasses"]) or bool(re.search(r"\brs\b", text))
        is_power = any(w in text for w in ["power", "cogen", "co-gen", "export", "kwh", "megawatt", "tangedco", "grid"]) or bool(re.search(r"\b(kw|mw)\b", text))

        if is_recovery:
            candidates.extend([
                "Which year had the highest sugar recovery rate?",
                "Compare sugar recovery between 2023 and 2025",
                "Unit-wise sugar recovery rate comparison",
                "Monthly recovery trend during peak crushing season",
                "Sugar recovery rate vs cane crushing volume",
            ])
        elif is_farmer:
            if has_sga:
                candidates.extend([
                    "Top 10 cane supplying farmers in Sivaganga",
                    "Pending harvest balance for Sivaganga farmers",
                    "Division-wise farmer count in Sivaganga",
                    "Compare Sivaganga farmer supplies with Sakthinagar",
                    "Farmers with highest cane yield per acre",
                ])
            else:
                candidates.extend([
                    "Top 10 cane supplying farmers in Sakthinagar",
                    "Top supplying farmers in Sivaganga",
                    "Pending cane harvest balance by farmer",
                    "Division-wise farmer count and registered acreage",
                    "Farmers with highest cane yield per acre",
                ])
        elif is_registration:
            candidates.extend([
                "Total registered cane area for 2025-2026 season",
                "Plant cane vs Ratoon cane registered area breakdown",
                "Division-wise balance area pending harvest",
                "Compare registered cane acreage with previous season",
                "Unit-wise registered cane acreage across all 3 units",
            ])
        elif is_ethanol:
            candidates.extend([
                "Daily ethanol production by factory unit",
                "Rectified spirit vs absolute alcohol yield comparison",
                "Monthly molasses consumption for ethanol production",
                "Compare ethanol production across seasons",
                "Distillery capacity utilization across units",
            ])
        elif is_power:
            candidates.extend([
                "Co-gen power exported to TANGEDCO grid",
                "Internal captive power consumption vs export",
                "Monthly co-gen power generation trend",
                "Bagasse consumption per MW power generated",
                "Year-wise co-gen power export comparison",
            ])
        elif has_fy:
            if has_fy_2025:
                candidates.extend([
                    "Compare FY 2025–26 with FY 2024–25",
                    "Unit-wise crushing breakdown for FY 2025–26",
                    "Monthly crushing trend for FY 2025–26",
                    "Division-wise cane supply in FY 2025–26",
                    "Historical financial year crushing comparison",
                ])
            elif has_fy_2024:
                candidates.extend([
                    "Compare FY 2024–25 with FY 2023–24",
                    "Unit-wise crushing breakdown for FY 2024–25",
                    "Monthly crushing trend for FY 2024–25",
                    "Division-wise cane supply in FY 2024–25",
                    "Historical financial year crushing comparison",
                ])
            else:
                candidates.extend([
                    "Compare FY 2025–26 with FY 2024–25",
                    "Unit-wise crushing for FY 2025–26",
                    "Monthly crushing trend across financial years",
                    "Financial year cane crushing for all 3 units",
                    "Division-wise breakdown by financial year",
                ])
        elif has_season_2026 or (has_general_season and ("2026" in text or "current" in text or "latest" in text)):
            candidates.extend([
                "Compare crushing with previous season (2024-2025)",
                "Unit-wise crushing breakdown for 2025-2026 season",
                "Division-wise cane supply for 2025-2026 season",
                "Monthly crushing trend for 2025-2026 season",
                "Top supplying divisions in 2025-2026 season",
            ])
        elif has_season_2025:
            candidates.extend([
                "Compare 2024-2025 with 2025-2026 season",
                "Unit-wise crushing for 2024-2025 season",
                "Division-wise breakdown for 2024-2025 season",
                "Monthly crushing trend for 2024-2025 season",
                "Sugar recovery rate for 2024-2025 season",
            ])
        elif has_snr and not has_sga and not has_mod:
            candidates.extend([
                "Division-wise crushing in Sakthinagar",
                "Compare Sakthinagar with Sivaganga and Modakurichi",
                "Monthly crushing trend for Sakthinagar",
                "Top supplying farmers in Sakthinagar",
                "Compare Sakthinagar crushing with previous season",
            ])
        elif has_sga and not has_snr and not has_mod:
            candidates.extend([
                "Division-wise cane supply in Sivaganga",
                "Compare Sivaganga with Sakthinagar and Modakurichi",
                "Monthly crushing trend for Sivaganga",
                "Top supplying farmers in Sivaganga",
                "Compare Sivaganga crushing with previous season",
            ])
        elif has_mod and not has_snr and not has_sga:
            candidates.extend([
                "Division-wise crushing in Modakurichi",
                "Compare Modakurichi with Sakthinagar and Sivaganga",
                "Monthly crushing trend for Modakurichi",
                "Top supplying farmers in Modakurichi",
                "Compare Modakurichi crushing with previous season",
            ])
        elif has_division:
            candidates.extend([
                "Top 5 cane supplying divisions overall",
                "Division-wise crushing in Sakthinagar",
                "Division-wise crushing in Sivaganga",
                "Monthly cane supply by division",
                "Compare division supplies with previous season",
            ])
        elif has_general_season:
            candidates.extend([
                "Compare cane crushing between 2024-2025 and 2025-2026",
                "Unit-wise crushing for 2025-2026 season",
                "Division-wise cane supply for latest season",
                "Monthly crushing trend for 2025-2026 season",
                "Total cane crushed across all 3 units",
            ])
        else:
            candidates.extend([
                "Compare cane crushing with previous season",
                "Unit-wise crushing breakdown for all 3 units",
                "Division-wise cane supply for latest season",
                "Monthly cane crushing trend",
                "Top 5 cane supplying divisions",
            ])

        # Filter out candidate queries too similar to the question just asked
        q_norm = question.strip().lower()
        filtered: list[str] = []
        for c in candidates:
            c_norm = c.strip().lower()
            if c_norm == q_norm or (len(q_norm) > 12 and c_norm in q_norm):
                continue
            if c not in filtered:
                filtered.append(c)

        # Fallback pool ensuring at least 4 suggestions are always returned
        fallback_pool = [
            "Compare cane crushing with previous season",
            "Unit-wise crushing breakdown for all 3 units",
            "Division-wise cane supply for latest season",
            "Monthly cane crushing trend",
            "Top 5 cane supplying divisions",
            "Sugar recovery rate comparison across units",
        ]
        for f in fallback_pool:
            if len(filtered) >= 5:
                break
            if f not in filtered and f.lower() != q_norm:
                filtered.append(f)

        return filtered[:5]

    @staticmethod
    def _get_allowed_tables(schema_result: dict[str, Any]) -> set[str]:
        """
        Build table allowlist from real database schema.
        """
        allowed = set()
        for table in schema_result.get("tables", []):
            s_name = table.get("schema")
            t_name = table.get("table")
            if t_name:
                allowed.add(t_name)
                if s_name:
                    allowed.add(f"{s_name}.{t_name}")
        for view in schema_result.get("views", []):
            s_name = view.get("schema")
            v_name = view.get("view")
            if v_name:
                allowed.add(v_name)
                if s_name:
                    allowed.add(f"{s_name}.{v_name}")
        return allowed

    def _handle_recovery_rate_question(
        self,
        user_question: str,
        contextualized_q: str,
        intent: str,
        conv_id: str,
        start_time: float,
        cache_status: str = "MISS",
        cache_lookup_ms: int = 0,
        cache_lookup_meta: dict[str, Any] | None = None,
        canonical_query: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Processes historical sugar recovery rate queries directly from the
        authoritative Annual Report Knowledge Base (Sugar_Data.xlsx) without querying SQL Server.
        """
        prompt = f"""USER QUESTION:
"{user_question}"

CONTEXT / RESOLVED QUESTION:
"{contextualized_q}" (Intent: {intent})

Answer the user's question accurately, completely, and professionally using solely the Sakthi Sugars Historical Sugar Recovery Rate Knowledge Base:
"""
        t_ans_start = time.time()
        try:
            answer = self.qwen_service.chat(
                prompt=prompt,
                system_prompt=RECOVERY_RATE_SYSTEM_PROMPT,
                max_tokens=160,
            )
        except Exception as exc:
            logger.error(f"Error generating recovery rate answer with Qwen: {exc}")
            answer = (
                "**Historical Sugar Recovery Rate (2021 to 2025):**\n\n"
                "According to the Sakthi Sugars Annual Report (`RECOVERY (%)` column):\n"
                "- **2021**: 8.96%\n"
                "- **2022**: 9.34%\n"
                "- **2023**: 9.41% *(Highest recorded)*\n"
                "- **2024**: 8.96%\n"
                "- **2025**: 8.18% *(Lowest recorded)*\n\n"
                "**Summary:** The highest recovery rate recorded was in **2023 (9.41%)**, and the lowest recorded was in **2025 (8.18%)**."
            )
        ans_gen_ms = int((time.time() - t_ans_start) * 1000)

        data = get_recovery_rate_data()
        columns = ["Year", "RecoveryRate"]

        # Always generate visualization so chart is available in answer tabs
        q_lower = user_question.lower()
        is_comp = any(k in q_lower for k in ["compare", "comparison", "vs", "versus", "between", "difference"])
        chart_type = "bar" if (is_comp or ("bar" in q_lower and "line" not in q_lower)) else "line"
        visualization = {
            "type": chart_type,
            "title": "Historical Sugar Recovery Rate Comparison (2021 - 2025)" if is_comp else "Historical Sugar Recovery Rate (2021 - 2025)",
            "xKey": "Year",
            "yKey": "RecoveryRate",
            "unit": "%",
            "xAxisLabel": "Year",
            "yAxisLabel": "Recovery Rate (%)",
            "isComparison": is_comp,
            "isExplicitComparison": is_comp,
            "suggestedTypes": ["bar", "line", "table"] if is_comp else ["line", "bar", "table"],
            "highlightMaxMin": True,
            "data": data,
        }

        elapsed_ms = int((time.time() - start_time) * 1000)
        if self.chat_history:
            self.chat_history.save_interaction(
                conversation_id=conv_id,
                user_message=user_question,
                assistant_response=answer.strip(),
                intent=intent or "Sugar Recovery Rate Analysis",
                validation_status="skipped",
                execution_status="skipped",
                response_time_ms=elapsed_ms,
            )

        if self.semantic_cache is not None and answer and answer.strip():
            try:
                self.semantic_cache.save_semantic_cache(
                    question=user_question,
                    final_answer=answer.strip(),
                    generated_sql=None,
                    query_result={
                        "columns": columns,
                        "rows": data,
                        "row_count": len(data),
                        "visualization": visualization,
                    },
                    intent_hint=intent or "Sugar Recovery Rate Analysis",
                    source=conv_id,
                )
            except Exception as _rec_cache_err:
                logger.warning(f"Semantic cache save for recovery rate skipped: {_rec_cache_err}")

        suggestions = self._generate_suggestions(
            user_question, contextualized_q, intent or "Sugar Recovery Rate Analysis", "sugar_recovery"
        )

        effective_cache_status = cache_status if cache_status in {"MISS", "UNAVAILABLE", "BYPASS"} else "MISS"
        log_cache_request_metrics(
            cache_status=effective_cache_status,
            similarity_score=(cache_lookup_meta or {}).get("similarity_score"),
            matched_cached_question=None,
            cache_lookup_ms=cache_lookup_ms,
            sql_generation_ms=0,
            sql_execution_ms=0,
            answer_generation_ms=ans_gen_ms,
            total_response_ms=elapsed_ms,
            intent="sugar_recovery_rate",
            rejection_reason=(cache_lookup_meta or {}).get("rejection_reason"),
        )

        rec_timings = {
            "cache_lookup_ms": cache_lookup_ms,
            "knowledge_base_retrieval_ms": elapsed_ms,
            "answer_generation_ms": ans_gen_ms,
            "total_ms": elapsed_ms,
        }

        perf_metrics = {
            "request_id": (canonical_query or {}).get("request_id", "kb_req"),
            "original_question": user_question,
            "normalized_question": (canonical_query or {}).get("normalized_question") or user_question,
            "scope_decision": "SUPPORTED",
            "intent": intent or "Sugar Recovery Rate Analysis",
            "llm_required": True,
            "data_availability": "AVAILABLE",
            "llm_call_count": 1,
            "llm_latency_ms": ans_gen_ms,
            "sql_execution_ms": 0,
            "total_latency_ms": elapsed_ms,
            "final_response_type": "knowledge_base_answer",
        }

        return {
            "status": "success",
            "conversation_id": conv_id,
            "question": user_question,
            "contextualized_question": contextualized_q,
            "intent": intent or "Sugar Recovery Rate Analysis",
            "answer": answer.strip(),
            "sql": None,
            "data": data,
            "columns": columns,
            "visualization": visualization,
            "row_count": len(data),
            "response_time_ms": elapsed_ms,
            "timings": rec_timings,
            "diagnostics": {
                "stage": "historical_sugar_recovery_rate",
                "cache_status": effective_cache_status,
                "timings_ms": rec_timings,
            },
            "cache_status": effective_cache_status,
            "success": True,
            "suggestions": suggestions,
            "canonical_query": canonical_query,
            "performance_metrics": perf_metrics,
        }