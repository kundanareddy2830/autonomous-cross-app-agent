"""Capability-matched selector experiment against the existing development runtime."""

from collections.abc import Callable

from backend.agent.dependencies import DependencyGraph
from backend.ppae.recovery import RecoveryController
from backend.ppae.validity import ValidityAnalyzer
from backend.state.schemas import RecoveryStrategy
from benchmarks.runner import AgentContext


class InstrumentedController(RecoveryController):
    def __init__(self, context: AgentContext, selector: str, trace: list[dict]) -> None:
        super().__init__(context.store, ValidityAnalyzer(context.store, context.verifier, registry=context.registry),
                         context.executor, adaptive_selection=False)
        self.context = context
        self.selector = selector
        self.trace = trace

    def candidates(self, report):
        candidates = super().candidates(report)
        workflow = self.context.store.load_workflow(report.workflow_id)
        graph = DependencyGraph.from_workflow(workflow)
        order = graph.topological_order()
        parents = {key: set(graph.parents(key)) for key in order}
        successors = {key: {child for child, inputs in parents.items() if key in inputs} for key in order}
        reusable = set(report.retained_completed_task_ids)
        calls = workflow.budget.max_tool_calls - len(self.context.store.attempt_history(workflow.id))
        decisions = tuple(row.decision for row in self.context.store.decision_history(workflow.id)
                          if row.decision.task_ids and row.decision.strategy is not RecoveryStrategy.HUMAN_INTERVENTION)
        remaining = workflow.budget.max_recoveries_per_workflow - len(decisions)

        def estimate(candidate):
            # Preview only declared downstream tasks. This never authorizes
            # their dispatch or predicts that the current action succeeds.
            if not candidate.task_ids:
                return (), 0, 0
            reachable = set(candidate.task_ids)
            for task_id in order:
                if parents[task_id] & reachable:
                    reachable.add(task_id)
            affected = reachable - reusable
            targets = {task_id for task_id in affected if not successors[task_id]}
            downstream = affected - set(candidate.task_ids)
            # One action and one verification are a conservative lower bound
            # on projected downstream execution, excluding uncertain probes.
            cost = 2 * len(downstream)
            projected = len(targets) if cost + candidate.cost.tool_calls <= calls and len(affected) <= remaining else 0
            return tuple(sorted(affected)), cost, projected

        preview = {id(item): estimate(item) for item in candidates}
        if self.selector == "fixed":
            ranked = candidates
        elif self.selector == "greedy":
            ranked = tuple(sorted(candidates, key=lambda item: (item.cost, item.strategy.value, item.task_ids)))
        else:
            ranked = tuple(sorted(candidates, key=lambda item: (-preview[id(item)][2], item.cost,
                                                                  item.strategy.value, item.task_ids)))
        selected = next((item for item in ranked if item.feasible), None)
        self.trace.append({
            "workflow": workflow.id, "selector": self.selector, "remaining_calls": calls,
            "remaining_decisions": remaining, "remaining_by_task": {
                key: workflow.budget.max_recoveries_per_task - sum(key in d.task_ids for d in decisions)
                for key in order
            },
            "selected": [selected.strategy.value, selected.task_ids] if selected else None,
            "rationale": self.selector if selected else "no_feasible_candidate",
            "verified_reusable_tasks": sorted(reusable),
            "coverage_assumption": "affected descendants may become usable; no result is verified by this estimate",
            "candidates": [{
                "action": item.strategy.value, "targets": item.task_ids, "feasible": item.feasible,
                "reason": item.reason, "immediate_calls": item.cost.tool_calls,
                "structurally_affected_tasks_including_targets": preview[id(item)][0],
                "downstream_minimum_calls": preview[id(item)][1], "conditional_terminal_coverage": preview[id(item)][2],
                "guard": "existing_capability_effect_dependency_and_budget_checks",
            } for item in ranked],
        })
        return ranked


def driver(selector: str, trace: list[dict]) -> Callable[[AgentContext], object]:
    def run(context: AgentContext):
        return InstrumentedController(context, selector, trace).run(context.workflow_id)

    return run
