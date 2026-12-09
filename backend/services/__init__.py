"""
Service layer package for FlowOps AI.
"""

from backend.services.case_service import create_case, get_case, list_cases, update_case
from backend.services.task_service import create_task, get_task, list_tasks, update_task
from backend.services.source_service import add_source, list_sources
from backend.services.event_service import log_event, list_case_events
from backend.services.case_detail_service import get_case_detail
from backend.services.evidence_service import create_evidence, get_evidence, list_case_evidence, record_field_update
from backend.services.resolution_service import create_verified_resolution, get_case_resolution, verify_and_resolve_case
from backend.services.operational_memory_service import find_similar_cases

from backend.services.workflow_service import change_case_status, change_task_status, InvalidStateTransition
from backend.services.approval_service import apply_approved_case, apply_approved_tasks

__all__ = [
    # Case
    "create_case",
    "get_case",
    "list_cases",
    "update_case",
    # Task
    "create_task",
    "get_task",
    "list_tasks",
    "update_task",
    # Workflow
    "change_case_status",
    "change_task_status",
    "InvalidStateTransition",
    # Approval
    "apply_approved_case",
    "apply_approved_tasks",
    # Source
    "add_source",
    "list_sources",
    # Event
    "log_event",
    "list_case_events",
    # Evidence
    "create_evidence",
    "get_evidence",
    "list_case_evidence",
    "record_field_update",
    # Case Detail
    "get_case_detail",
    # Resolution
    "create_verified_resolution",
    "get_case_resolution",
    "verify_and_resolve_case",
    # Operational Memory
    "find_similar_cases",
]