"""Action Plan / Architect Mode prompt directive builder."""

from __future__ import annotations

from typing import Callable

from hecos.core.logging import logger


def build_action_plan_rules(
    config: dict | None,
    session_id,
    send_tools: bool,
    is_tag_allowed: Callable[[str], bool],
) -> str:
    """Return Architect / Action Plan instructions for the active turn state, or ''."""
    try:
        from hecos.core.action_plans import get_action_plan_manager, get_action_plans_config

        ap_cfg = get_action_plans_config(raw_config=config)
        ap_mode = str(ap_cfg.get("plan_mode") or "manual").lower()
        is_execute_turn = bool(isinstance(config, dict) and config.get("_turn_execute_plan"))
        is_fast_code_turn = bool(isinstance(config, dict) and config.get("_turn_fast_code"))
        revise_plan_id = str(config.get("_turn_revise_plan_id") or "").strip() if isinstance(config, dict) else ""
        is_plan_only_turn = (
            bool(revise_plan_id)
            or bool(isinstance(config, dict) and config.get("_turn_plan_only"))
            or (not is_execute_turn and not is_fast_code_turn and ap_mode == "plan_only")
        )

        active_plan = None
        try:
            ap_mgr = get_action_plan_manager()
            exec_plan_id = str(config.get("_turn_execute_plan") or "").strip() if isinstance(config, dict) else ""
            target_pid = revise_plan_id or exec_plan_id
            if target_pid:
                active_plan = ap_mgr.resolve_plan(plan_id=target_pid)
            else:
                active_plan = ap_mgr.resolve_plan(source_id=str(session_id or ""))
        except Exception:
            active_plan = None

        ctx_raw = (
            (config.get("ai") or {}).get("num_ctx")
            or (config.get("llm") or {}).get("num_ctx")
            or (config.get("ollama") or {}).get("num_ctx")
            or 16384
        ) if isinstance(config, dict) else 16384
        try:
            ctx_val = int(ctx_raw)
        except Exception:
            ctx_val = 16384
        blueprint_budget = 3200 if ctx_val <= 8192 else (6000 if ctx_val <= 16384 else 9000)

        if revise_plan_id and active_plan and active_plan.get("status") not in ("completed", "cancelled"):
            current_doc = get_action_plan_manager().format_plan_blueprint_for_coder(
                active_plan, max_chars=blueprint_budget
            )
            return (
                "\n### ✏️ ARCHITECT MODE — ACTION PLAN REVISION (PLANNING ONLY, NO EXECUTION YET) ###\n"
                f"You are revising the active Action Plan (`{active_plan.get('plan_id')}`, current revision v{active_plan.get('revision', 1)}).\n\n"
                f"CURRENT PLAN:\n{current_doc}\n\n"
                "REVISION RULES:\n"
                "1. You may inspect context using read-only tools available in your active preset (e.g. reading files or searching info) if needed.\n"
                "2. Incorporate the user's requested changes carefully while preserving all unaffected sections, specs, shots/phases, file paths, or criteria.\n"
                "3. Call `ACTION_PLANS__revise_plan(plan_id='"
                f"{active_plan.get('plan_id')}"
                "', revision_note='<what changed>', title='<updated title>', goal='<concise goal>', "
                "plan_markdown='<full updated Plan Blueprint Markdown>', "
                "steps=[{\"title\": \"...\", \"files\": [\"optional paths or assets\"], \"details\": \"...\"}, ...], "
                "verification_plan='<concrete completion/verification criteria>')`.\n"
                "4. Write the Plan in the SAME language as the user's message and STOP immediately after calling `revise_plan`. "
                "Do NOT execute mutating actions, generate final assets, or edit workspace files in this turn.\n"
            )

        if is_plan_only_turn:
            existing_note = ""
            if active_plan and active_plan.get("status") in ("awaiting_approval", "draft"):
                existing_note = (
                    f"\nNOTE: An awaiting plan already exists (`{active_plan.get('plan_id')}` — '{active_plan.get('title')}', v{active_plan.get('revision', 1)}). "
                    "If the user is asking to modify/refine that plan, call `ACTION_PLANS__revise_plan(...)` instead of creating a separate plan. "
                    "If the user is requesting a brand-new unrelated project/task, call `ACTION_PLANS__create_plan(...)`.\n"
                )
            return (
                "\n### 📋 ARCHITECT MODE — ACTION PLAN FIRST (NO EXECUTION YET) ###\n"
                "The user requested a detailed, structured **Action Plan / Blueprint** FIRST — NOT a bare to-do list and NOT execution yet.\n"
                "Adapt the blueprint naturally to the user's domain AND your active Global Preset instructions (software/coding, storyboard/photo shoot, travel/event itinerary, research, or general multi-step workflow).\n"
                "1. You may optionally use read-only inspection/research tools available in your active preset if helpful before planning.\n"
                "2. Call `ACTION_PLANS__create_plan(...)` (NEVER pass `require_approval=False`) populating ALL key fields:\n"
                "   - `title`: Concise plan/project title.\n"
                "   - `goal`: 1-3 sentence objective & scope.\n"
                "   - `plan_markdown`: A rich, concrete Blueprint in Markdown (written in the SAME language as the user) using clear structured sections:\n"
                "     * `## Goal & Context` — Objective, scope, audience/constraints, and key guidelines.\n"
                "     * `## Architecture & Decisions` (or domain-appropriate design/style/logistics section: e.g. stack & data model for software; visual style, subject & lighting continuity for storyboards/photo shoots; dates, transport & budget for travel/events).\n"
                "     * `## Proposed Changes` (or detailed step/shot/phase breakdown): concrete specs for each component, file (`[NEW]`/`[MODIFY]`/`[DELETE]` when coding), shot prompt & framing (for storyboards), or stage/action (for itineraries & workflows).\n"
                "     * `## Verification Plan` — Concrete acceptance criteria, tests/checks (for software), visual continuity checks (for storyboards), or checklist milestones.\n"
                "     * `## Open Questions` — Optional, only if an ambiguity genuinely requires user input before executing.\n"
                "   - `steps`: Ordered JSON array of actionable steps aligned 1:1 with the Blueprint, using rich objects:\n"
                "     `[{\"title\": \"Concise step title\", \"details\": \"Concrete execution details, prompt, or deliverable\", \"files\": [\"optional [NEW] path/file or target asset\"]}, ...]`\n"
                "   - `verification_plan`: Concrete completion/verification criteria.\n"
                f"{existing_note}"
                "3. STOP immediately after calling `ACTION_PLANS__create_plan` (or `revise_plan`). Do NOT execute the plan steps, edit workspace files, or generate final images in this planning turn.\n"
            )

        if active_plan and (is_execute_turn or (ap_mode not in ("manual", "off") and active_plan.get("status") == "running")):
            plan_blueprint = get_action_plan_manager().format_plan_blueprint_for_coder(
                active_plan, max_chars=blueprint_budget
            )
            single_step_idx = 0
            if isinstance(config, dict) and config.get("_turn_single_step_index"):
                try:
                    single_step_idx = int(config.get("_turn_single_step_index") or 0)
                except Exception:
                    single_step_idx = 0
            if single_step_idx > 0:
                step_scope_rules = (
                    f"- **SINGLE-STEP MODE ACTIVE:** Execute **ONLY Step {single_step_idx}** of this plan.\n"
                    "- Use the tools and instructions provided by your active preset (e.g., `EXECUTOR__*` for code, `IMAGE_GEN__generate_image` for storyboard shots, `NETSEARCH__*` for research, or rich structured output).\n"
                    f"- As soon as Step {single_step_idx} is completed, call `ACTION_PLANS__update_step(step_index={single_step_idx}, status='done', notes='<brief result note>')` and STOP immediately so the user can review before proceeding to the next step.\n"
                    "- Do NOT execute later steps and do NOT call `ACTION_PLANS__complete_plan` unless this was the final remaining step.\n"
                )
            else:
                step_scope_rules = (
                    "- Follow the Plan Blueprint specifications above and the instructions/tools of your active Global Preset.\n"
                    "- Execute EVERY pending/running step sequentially using your real tools (e.g., `EXECUTOR__*` for software projects, `IMAGE_GEN__generate_image` for storyboard/photo sequences, `NETSEARCH__*` for research/travel, or detailed deliverables).\n"
                    "- After finishing EACH step, immediately call `ACTION_PLANS__update_step(step_index=<N>, status='done', notes='<brief result / generated [[IMG:...]] or file path>')` BEFORE moving to the next step.\n"
                    "- NEVER invent or summarize ungenerated files/images, and NEVER call `ACTION_PLANS__complete_plan` until ALL steps in the checklist are genuinely executed and marked `done`.\n"
                    "- Once every step is completed and verified, call `ACTION_PLANS__complete_plan(summary='<final summary>')` and present a clear summary (referencing only real created files/images).\n"
                )
            return (
                "\n### ▶️ ACTIVE ACTION PLAN TO EXECUTE ###\n"
                f"{plan_blueprint}\n\n"
                f"EXECUTION RULES FOR ACTIVE PLAN (`{active_plan.get('plan_id')}`):\n"
                "- Do NOT call `ACTION_PLANS__create_plan` again — the plan above is already active.\n"
                f"{step_scope_rules}"
            )

        if (
            not is_fast_code_turn
            and active_plan
            and str(active_plan.get("status") or "").lower() in ("awaiting_approval", "draft")
            and str(active_plan.get("plan_mode") or "").lower() == "plan_only"
            and (ap_mode not in ("manual", "off") or (isinstance(config, dict) and config.get("_turn_allow_action_plan")))
        ):
            pending_summary = get_action_plan_manager().format_plan_summary(active_plan)
            return (
                "\n### 📋 PENDING ACTION PLAN AWAITING USER APPROVAL ###\n"
                f"{pending_summary}\n"
                "- If the user is requesting modifications, additions, or feedback on this pending plan, "
                "do NOT execute it yet: call `ACTION_PLANS__revise_plan(...)` with the updated `plan_markdown`, `steps`, and `revision_note` and stop.\n"
                "- If the user wants to start executing the approved plan, tell them they can select a Global Preset and click **Execute Plan** or **Next Step** (or send `/code`), unless they explicitly asked a separate unrelated question.\n"
            )

        if (
            not is_fast_code_turn
            and send_tools
            and ap_cfg.get("enabled", True)
            and ap_mode in ("auto", "confirm")
            and (is_tag_allowed("ACTION_PLANS") or ap_cfg.get("expose_tools_in_custom_presets", True))
        ):
            min_hint = int(ap_cfg.get("auto_plan_min_steps_hint", 3) or 3)
            user_directive = str(ap_cfg.get("planning_directive") or "").strip()
            if user_directive:
                resolved_directive = user_directive.replace("{min_steps}", str(min_hint))
                return (
                    "\n### ACTION PLANS (USER-CONFIGURED DIRECTIVE) ###\n"
                    f"{resolved_directive}\n"
                )
    except Exception as e:
        logger.debug(f"PromptBuilder: Action Plan directive skipped: {e}")

    return ""
