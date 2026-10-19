"""FK-safe deletes for a Matter, a Library collection, a Review Table and a Workflow (DELETE-FIX).

Root causes fixed here:
- Matter: the router deleted only the `matters` row while ~18 tables still
  referenced it (files, chunks, conversations, messages, citations, review
  tables, runs, outputs, tasks, journals, promote proposals, Memory, shares),
  so Postgres raised a foreign-key violation -> HTTP 500.
- Library: items and the collection were deleted in one flush with no ORM
  relationship between them, so SQLAlchemy could emit the collection DELETE
  before the item DELETEs -> foreign-key violation -> HTTP 500.

Children are removed leaf-first with explicit bulk deletes. Object bytes are
returned to the caller so it can remove them after the DB commit succeeds.
"""

from __future__ import annotations

import logging

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from donna_api.models import (
    AgentRun,
    AgentTask,
    Chunk,
    Citation,
    Conversation,
    File,
    JournalRun,
    JournalStep,
    LibraryCollection,
    LibraryItem,
    Matter,
    MatterGroupShare,
    MatterUserShare,
    Message,
    Output,
    PromoteProposal,
    ReviewRow,
    ReviewTable,
    TaskEvent,
    Workflow,
    WorkflowRun,
)
from donna_api.memory_model import MemoryItem

log = logging.getLogger(__name__)

# Every table holding a FK to matters.id. test_delete_fix guards that new
# tables get added here.
MATTER_CHILD_TABLES = frozenset(
    {
        "files",
        "chunks",
        "conversations",
        "review_tables",
        "agent_runs",
        "outputs",
        "agent_tasks",
        "workflow_runs",
        "journal_runs",
        "promote_proposals",
        "memory_items",
        "matter_user_shares",
        "matter_group_shares",
    }
)


def purge_matter(db: Session, matter: Matter) -> list[str]:
    """Delete a Matter and everything on it. Returns object keys to remove after commit."""
    mid = matter.id
    keys = [k for (k,) in db.execute(select(File.object_key).where(File.matter_id == mid)) if k]
    keys += [k for (k,) in db.execute(select(Output.object_key).where(Output.matter_id == mid)) if k]

    conv_ids = select(Conversation.id).where(Conversation.matter_id == mid)
    msg_ids = select(Message.id).where(Message.conversation_id.in_(conv_ids))
    file_ids = select(File.id).where(File.matter_id == mid)

    stmts = [
        delete(Citation).where(Citation.message_id.in_(msg_ids)),
        # Citations elsewhere that point at this Matter's files lose the file link only.
        update(Citation).where(Citation.file_id.in_(file_ids)).values(file_id=None),
        delete(JournalStep).where(
            JournalStep.run_id.in_(select(JournalRun.id).where(JournalRun.matter_id == mid))
        ),
        delete(JournalRun).where(JournalRun.matter_id == mid),
        delete(TaskEvent).where(
            TaskEvent.task_id.in_(select(AgentTask.id).where(AgentTask.matter_id == mid))
        ),
        delete(AgentTask).where(AgentTask.matter_id == mid),
        delete(WorkflowRun).where(WorkflowRun.matter_id == mid),
        delete(ReviewRow).where(
            ReviewRow.table_id.in_(select(ReviewTable.id).where(ReviewTable.matter_id == mid))
        ),
        delete(ReviewRow).where(ReviewRow.file_id.in_(file_ids)),
        delete(ReviewTable).where(ReviewTable.matter_id == mid),
        delete(Output).where(Output.matter_id == mid),
        delete(AgentRun).where(AgentRun.matter_id == mid),
        delete(Message).where(Message.conversation_id.in_(conv_ids)),
        delete(PromoteProposal).where(PromoteProposal.matter_id == mid),
        delete(MemoryItem).where(MemoryItem.matter_id == mid),
        delete(MatterUserShare).where(MatterUserShare.matter_id == mid),
        delete(MatterGroupShare).where(MatterGroupShare.matter_id == mid),
        delete(Chunk).where(Chunk.matter_id == mid),
        delete(Chunk).where(Chunk.file_id.in_(file_ids)),
        delete(Conversation).where(Conversation.matter_id == mid),
        delete(File).where(File.matter_id == mid),
    ]
    for stmt in stmts:
        db.execute(stmt.execution_options(synchronize_session=False))
    db.delete(matter)
    db.flush()
    return keys


def purge_review_table(db: Session, table: ReviewTable) -> int:
    """Delete one Review Table: its rows/cells first, then the table. Returns rows removed.

    Review rows are the only children of ``review_tables`` (each stored cell is a row).
    Matter Files, Library items and Matter Outputs (exports) are never touched.
    """
    removed = db.execute(
        delete(ReviewRow)
        .where(ReviewRow.table_id == table.id)
        .execution_options(synchronize_session=False)
    ).rowcount
    db.flush()
    db.delete(table)
    db.flush()
    return int(removed or 0)


# Every table holding a FK to workflows.id. test_workflows_uplift guards that
# new tables get added here.
WORKFLOW_CHILD_TABLES = frozenset({"workflow_runs"})


def purge_workflow(db: Session, workflow: Workflow) -> int:
    """Delete one Workflow: its run records first, then the workflow. Returns runs removed.

    Review Tables a run created belong to the Matter and stay; Matter Files,
    Outputs and Libraries are never touched.
    """
    removed = db.execute(
        delete(WorkflowRun)
        .where(WorkflowRun.workflow_id == workflow.id)
        .execution_options(synchronize_session=False)
    ).rowcount
    db.flush()
    db.delete(workflow)
    db.flush()
    return int(removed or 0)


def purge_collection(db: Session, collection: LibraryCollection) -> tuple[int, list[str]]:
    """Delete a Library and its items (items first). Returns (item count, object keys)."""
    rows = db.execute(
        select(LibraryItem.id, LibraryItem.object_key).where(LibraryItem.collection_id == collection.id)
    ).all()
    keys = [k for (_, k) in rows if k]
    db.execute(
        delete(LibraryItem)
        .where(LibraryItem.collection_id == collection.id)
        .execution_options(synchronize_session=False)
    )
    db.flush()
    db.delete(collection)
    db.flush()
    return len(rows), keys


def _remove(target_fn, db: Session, org_id: str, keys: list[str], what: str) -> None:
    if not keys:
        return
    try:
        from donna_api.library_store import _active_matter_store
        from donna_api.runtime import cfg
        from donna_api.s3store import delete_objects

        config = cfg()
        target = target_fn(_active_matter_store(db, org_id), config)
        delete_objects(target, config, keys)
    except Exception as exc:  # stored bytes are orphaned, never reachable; never fail the delete
        log.warning("%s delete: %d stored object(s) not removed (%s)", what, len(keys), type(exc).__name__)


def remove_matter_objects(db: Session, org_id: str, keys: list[str]) -> None:
    from donna_api.s3store import target_from_row

    _remove(lambda row, config: target_from_row(row, config), db, org_id, keys, "matter")


def remove_library_objects(db: Session, org_id: str, keys: list[str]) -> None:
    from donna_api.s3store import library_target_from_config

    _remove(lambda row, config: library_target_from_config(config, row), db, org_id, keys, "library")
