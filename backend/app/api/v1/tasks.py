"""Projects, sprints, tasks, subtasks, and manager quality reviews."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.database import get_db, now_iso
from ...models.entities import Employee, Notification, Project, Sprint, Subtask, Task, TaskReview
from ...security.audit import record_audit
from ...security.rbac import assert_employee_in_scope, get_current_user, require_roles, visible_employee_ids

router = APIRouter(tags=["Tasks & Sprints"])

TASK_STATUSES = {"TODO", "IN_PROGRESS", "IN_REVIEW", "COMPLETED", "REWORK_REQUIRED", "CANCELLED"}


class ProjectIn(BaseModel):
    code: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=2, max_length=150)
    department_id: int | None = None
    description: str = ""


class SprintIn(BaseModel):
    project_id: int
    name: str = Field(min_length=2, max_length=120)
    goal: str = ""
    start_date: str
    end_date: str


class TaskIn(BaseModel):
    employee_id: int
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    project_id: int | None = None
    sprint_id: int | None = None
    priority: str = "Medium"
    due_date: str | None = None
    deadline: str | None = None
    estimated_hours: float = Field(default=2.0, gt=0, le=1000)
    subtasks: list[str] = []


class TaskUpdateIn(BaseModel):
    status: str | None = None
    progress: int | None = Field(default=None, ge=0, le=100)
    actual_hours: float | None = Field(default=None, ge=0, le=1000)
    deliverable: str | None = None
    completed_subtask_ids: list[int] | None = None
    completed_subtasks: list[str] | None = None


class TaskReviewIn(BaseModel):
    approved: bool
    quality_rating: int = Field(default=80, ge=0, le=100)
    remarks: str = Field(min_length=1, max_length=500)


def _serialize_task(db: Session, t: Task) -> dict:
    subs = list(db.scalars(select(Subtask).where(Subtask.task_id == t.id).order_by(Subtask.id)))
    reviews = list(db.scalars(select(TaskReview).where(TaskReview.task_id == t.id).order_by(TaskReview.id.desc())))
    proj = db.get(Project, t.project_id) if t.project_id else None
    spr = db.get(Sprint, t.sprint_id) if t.sprint_id else None
    return {
        "id": t.id,
        "employee_id": t.employee_id,
        "assigned_by": t.assigned_by,
        "project_id": t.project_id,
        "project_name": proj.name if proj else "General",
        "sprint_id": t.sprint_id,
        "sprint_name": spr.name if spr else "Backlog",
        "title": t.title,
        "description": t.description,
        "priority": t.priority,
        "status": t.status,
        "due_date": t.due_date,
        "estimated_hours": t.estimated_hours,
        "actual_hours": t.actual_hours,
        "progress": t.progress,
        "deliverable": t.deliverable,
        "quality_rating": t.quality_rating,
        "rework_count": t.rework_count,
        "started_at": t.started_at,
        "completed_at": t.completed_at,
        "subtasks": [{"id": s.id, "title": s.title, "is_completed": s.is_completed} for s in subs],
        "reviews": [
            {"id": r.id, "reviewer_id": r.reviewer_id, "decision": r.decision, "quality_rating": r.quality_rating, "remarks": r.remarks, "created_at": r.created_at}
            for r in reviews
        ],
    }


@router.get("/projects")
def list_projects(user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    return [
        {"id": p.id, "code": p.code, "name": p.name, "department_id": p.department_id, "status": p.status}
        for p in db.scalars(select(Project).order_by(Project.id))
    ]


@router.post("/projects", status_code=201)
def create_project(payload: ProjectIn, user: Employee = Depends(require_roles("MANAGER", "ADMIN")), db: Session = Depends(get_db)):
    if db.scalar(select(Project).where(Project.code == payload.code)):
        raise HTTPException(status_code=409, detail="Project code already exists")
    p = Project(**payload.model_dump(), status="ACTIVE", created_at=now_iso())
    db.add(p)
    db.commit()
    return {"id": p.id, "code": p.code, "name": p.name}


@router.get("/sprints")
def list_sprints(user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    return [
        {"id": s.id, "project_id": s.project_id, "name": s.name, "goal": s.goal, "start_date": s.start_date, "end_date": s.end_date, "status": s.status}
        for s in db.scalars(select(Sprint).order_by(Sprint.id.desc()))
    ]


@router.post("/sprints", status_code=201)
def create_sprint(payload: SprintIn, user: Employee = Depends(require_roles("MANAGER", "ADMIN")), db: Session = Depends(get_db)):
    s = Sprint(**payload.model_dump(), status="ACTIVE", created_at=now_iso())
    db.add(s)
    db.commit()
    return {"id": s.id, "name": s.name, "project_id": s.project_id}


@router.get("/tasks")
def list_tasks(
    employee_id: int | None = None,
    status: str | None = None,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ids = visible_employee_ids(db, user)
    q = select(Task).where(Task.employee_id.in_(ids))
    if employee_id is not None:
        assert_employee_in_scope(db, user, employee_id)
        q = q.where(Task.employee_id == employee_id)
    if status:
        q = q.where(Task.status == status)
    return [_serialize_task(db, t) for t in db.scalars(q.order_by(Task.id.desc()).limit(200))]


@router.post("/tasks", status_code=201)
def create_task(
    payload: TaskIn,
    user: Employee = Depends(require_roles("MANAGER", "ADMIN")),
    db: Session = Depends(get_db),
):
    assert_employee_in_scope(db, user, payload.employee_id)
    due = payload.due_date or payload.deadline
    if not due:
        raise HTTPException(status_code=422, detail="due_date is required")
    ts = now_iso()
    t = Task(
        employee_id=payload.employee_id,
        assigned_by=user.id,
        project_id=payload.project_id,
        sprint_id=payload.sprint_id,
        title=payload.title,
        description=payload.description,
        priority=payload.priority,
        status="TODO",
        due_date=due,
        estimated_hours=payload.estimated_hours,
        created_at=ts,
        updated_at=ts,
    )
    db.add(t)
    db.flush()
    for st_title in payload.subtasks:
        if st_title.strip():
            db.add(Subtask(task_id=t.id, title=st_title.strip(), is_completed=False, created_at=ts))
    db.add(
        Notification(
            employee_id=payload.employee_id,
            title="New Task Assigned",
            message=f"{user.name} assigned '{t.title}' (Due {t.due_date}).",
            category="task",
            link_path="/tasks",
            created_at=ts,
        )
    )
    record_audit(db, actor_id=user.id, action="task_assigned", entity_type="task", entity_id=str(t.id), details={"assignee": payload.employee_id})
    db.commit()
    return _serialize_task(db, t)


@router.patch("/tasks/{task_id}")
def update_task(
    task_id: int,
    payload: TaskUpdateIn,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    t = db.get(Task, task_id)
    if not t:
        raise HTTPException(status_code=404, detail="Task not found")
    if t.employee_id != user.id and user.role not in ("MANAGER", "ADMIN"):
        raise HTTPException(status_code=403, detail="Not permitted to update this task")
    if user.role == "MANAGER":
        assert_employee_in_scope(db, user, t.employee_id)

    ts = now_iso()
    if payload.status:
        if payload.status not in TASK_STATUSES:
            raise HTTPException(status_code=422, detail="Invalid task status")
        if payload.status == "COMPLETED" and user.role == "EMPLOYEE":
            # Employees submit for review; manager/admin approves to COMPLETED
            t.status = "IN_REVIEW"
        else:
            t.status = payload.status
        if t.status == "IN_PROGRESS" and not t.started_at:
            t.started_at = ts
    if payload.progress is not None:
        t.progress = payload.progress
        if payload.progress > 0 and t.status == "TODO":
            t.status = "IN_PROGRESS"
            t.started_at = t.started_at or ts
        if payload.progress == 100 and t.status in ("TODO", "IN_PROGRESS", "REWORK_REQUIRED"):
            t.status = "IN_REVIEW"
    if payload.actual_hours is not None:
        t.actual_hours = payload.actual_hours
    if payload.deliverable is not None:
        t.deliverable = payload.deliverable
    if payload.completed_subtask_ids is not None:
        done_set = set(payload.completed_subtask_ids)
        for st in db.scalars(select(Subtask).where(Subtask.task_id == t.id)):
            st.is_completed = st.id in done_set
            st.completed_at = ts if st.is_completed else None
    elif payload.completed_subtasks is not None:
        done_titles = set(payload.completed_subtasks)
        for st in db.scalars(select(Subtask).where(Subtask.task_id == t.id)):
            st.is_completed = st.title in done_titles
            st.completed_at = ts if st.is_completed else None
    t.updated_at = ts
    db.commit()
    return _serialize_task(db, t)


@router.post("/tasks/{task_id}/review")
def review_task(
    task_id: int,
    payload: TaskReviewIn,
    user: Employee = Depends(require_roles("MANAGER", "ADMIN")),
    db: Session = Depends(get_db),
):
    t = db.get(Task, task_id)
    if not t:
        raise HTTPException(status_code=404, detail="Task not found")
    assert_employee_in_scope(db, user, t.employee_id)
    if t.employee_id == user.id:
        raise HTTPException(status_code=403, detail="No self-approval permitted")

    ts = now_iso()
    decision = "APPROVED" if payload.approved else "REWORK_REQUIRED"
    db.add(
        TaskReview(
            task_id=t.id,
            reviewer_id=user.id,
            decision=decision,
            quality_rating=payload.quality_rating,
            remarks=payload.remarks,
            created_at=ts,
        )
    )
    t.quality_rating = payload.quality_rating
    if payload.approved:
        t.status = "COMPLETED"
        t.progress = 100
        t.completed_at = ts
    else:
        t.status = "REWORK_REQUIRED"
        t.rework_count += 1
    t.updated_at = ts

    db.add(
        Notification(
            employee_id=t.employee_id,
            title=f"Task {decision.replace('_', ' ').title()}",
            message=f"{user.name} reviewed '{t.title}': {payload.remarks}",
            category="task",
            link_path="/tasks",
            created_at=ts,
        )
    )
    record_audit(db, actor_id=user.id, action="task_reviewed", entity_type="task", entity_id=str(t.id), details={"decision": decision, "quality": payload.quality_rating})
    db.commit()
    return _serialize_task(db, t)
