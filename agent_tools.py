import sqlite3
import logging
import json
import os
from datetime import datetime

# ---------------------------------------------------------
# OBSERVABILITY: trace logging
# Every tool call, result, and error is written to agent_trace.log
# ---------------------------------------------------------
logging.basicConfig(
    filename="agent_trace.log",
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)


def log_event(event_type: str, detail: str) -> None:
    """Write a structured trace line and also print it to the container logs."""
    line = f"{event_type} | {detail}"
    logging.info(line)
    print(f"[TRACE] {datetime.now().strftime('%H:%M:%S')} | {line}", flush=True)


DB_NAME = "cloudnova.db"
VALID_PRIORITIES = ["Low", "Medium", "High", "Critical"]

# ---------------------------------------------------------
# LONG-TERM MEMORY (bonus): a small JSON profile that persists
# returning-user information (name, preferences) across sessions.
# ---------------------------------------------------------
PROFILE_FILE = "user_memory.json"


def load_profile() -> dict:
    """Load the persistent user profile from disk (empty dict if none)."""
    try:
        with open(PROFILE_FILE, "r") as f:
            return json.load(f)
    except Exception:
        return {}


def save_profile(updates: dict) -> dict:
    """Merge updates into the persistent profile and write it back to disk."""
    profile = load_profile()
    profile.update(updates)
    try:
        with open(PROFILE_FILE, "w") as f:
            json.dump(profile, f)
        log_event("LTM_SAVE", f"profile updated: {updates}")
    except Exception as e:
        log_event("ERROR", f"profile save failed: {e}")
    return profile


# ---------------------------------------------------------
# TOOL 1: INFORMATION TOOL (Retrieve Facts)
# ---------------------------------------------------------
def get_project_status() -> str:
    """
    Retrieves the current status of all tasks in the project.
    Use this tool when the user asks for an update or wants to know what people are working on.
    """
    log_event("TOOL_CALL", "get_project_status()")
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('''
        SELECT Tasks.description, Tasks.status, Employees.name
        FROM Tasks
        LEFT JOIN Employees ON Tasks.assignee_id = Employees.id
    ''')
    tasks = cursor.fetchall()
    conn.close()

    report = "Current Project Status:\n"
    for task in tasks:
        report += f"- Task: {task[0]} | Status: {task[1]} | Assigned to: {task[2]}\n"

    log_event("TOOL_RESULT", f"get_project_status returned {len(tasks)} tasks")
    return report


# ---------------------------------------------------------
# TOOL 2: ACTION TOOL (Create) -- validation + confirmation
# ---------------------------------------------------------
def create_new_task(description: str, priority: str, confirmed: bool = False) -> str:
    """
    Creates a new pending task in the database. STATE-CHANGING: requires confirmation.
    """
    log_event("TOOL_CALL", f"create_new_task(description='{description}', priority='{priority}', confirmed={confirmed})")

    if not description or not description.strip():
        log_event("VALIDATION_FAIL", "empty description")
        return "Error: A task description is required."

    priority = priority.strip().capitalize()
    if priority not in VALID_PRIORITIES:
        log_event("VALIDATION_FAIL", f"invalid priority '{priority}'")
        return f"Error: Priority must be one of {VALID_PRIORITIES}."

    if not confirmed:
        log_event("CONFIRMATION_REQUIRED", f"create '{description}' [{priority}]")
        return (f"CONFIRMATION REQUIRED: About to create a {priority} priority task "
                f"'{description}'. Not saved yet. Please confirm to proceed.")

    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO Tasks (description, status, priority)
        VALUES (?, 'Pending', ?)
    ''', (description, priority))
    conn.commit()
    conn.close()

    log_event("ACTION_EXECUTED", f"created task '{description}' [{priority}]")
    return f"Success: Created new {priority} priority task: '{description}'."


# ---------------------------------------------------------
# TOOL 3: ANALYSIS TOOL (Check Constraints)
# ---------------------------------------------------------
def check_employee_workload(employee_name: str) -> str:
    """
    Checks how many active tasks an employee currently has and flags over-utilisation.
    """
    log_event("TOOL_CALL", f"check_employee_workload(employee_name='{employee_name}')")
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM Employees WHERE name = ?", (employee_name,))
    result = cursor.fetchone()

    if not result:
        conn.close()
        log_event("TOOL_RESULT", f"employee '{employee_name}' not found")
        return f"Error: Employee '{employee_name}' not found in the database."

    emp_id = result[0]
    cursor.execute('''
        SELECT COUNT(*) FROM Tasks
        WHERE assignee_id = ? AND status != 'Done'
    ''', (emp_id,))
    active_tasks = cursor.fetchone()[0]
    conn.close()

    if active_tasks >= 2:
        log_event("TOOL_RESULT", f"{employee_name} over-utilised ({active_tasks})")
        return f"Warning: {employee_name} is over-utilized with {active_tasks} active tasks. Do not assign more."
    log_event("TOOL_RESULT", f"{employee_name} has capacity ({active_tasks})")
    return f"Safe: {employee_name} has capacity. They only have {active_tasks} active tasks."


# ---------------------------------------------------------
# TOOL 4: REPORTING TOOL (Structured Summary)
# ---------------------------------------------------------
def generate_project_summary() -> str:
    """
    Generates a structured executive summary: completion percentage and critical risks.
    """
    log_event("TOOL_CALL", "generate_project_summary()")
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) FROM Tasks")
    total_tasks = cursor.fetchone()[0]
    if total_tasks == 0:
        conn.close()
        log_event("TOOL_RESULT", "no tasks")
        return "The project currently has no tasks."

    cursor.execute("SELECT COUNT(*) FROM Tasks WHERE status = 'Done'")
    completed_tasks = cursor.fetchone()[0]
    cursor.execute("SELECT description, priority FROM Tasks WHERE priority = 'Critical' AND status != 'Done'")
    critical_tasks = cursor.fetchall()
    conn.close()

    percent_complete = round((completed_tasks / total_tasks) * 100, 1)
    report = "### Executive Project Summary\n"
    report += f"- **Overall Progress:** {percent_complete}% ({completed_tasks}/{total_tasks} tasks done)\n"
    report += "- **Active Critical Risks:**\n"
    if critical_tasks:
        for task in critical_tasks:
            report += f"  - [CRITICAL] {task[0]}\n"
    else:
        report += "  - None! System is stable.\n"

    log_event("TOOL_RESULT", f"summary generated ({percent_complete}% complete)")
    return report


# ---------------------------------------------------------
# TOOL 5 (BONUS): ACTION TOOL (Complete) -- validation + confirmation
# ---------------------------------------------------------
def mark_task_complete(description: str, confirmed: bool = False) -> str:
    """
    Marks an existing task as Done by matching its description.
    STATE-CHANGING: validates existence and requires confirmation.
    """
    log_event("TOOL_CALL", f"mark_task_complete(description='{description}', confirmed={confirmed})")

    if not description or not description.strip():
        log_event("VALIDATION_FAIL", "empty description for completion")
        return "Error: Please tell me which task to mark as complete."

    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    like = f"%{description.strip()}%"

    # Find an active (not-Done) task matching the description
    cursor.execute("SELECT id, description FROM Tasks WHERE description LIKE ? AND status != 'Done'", (like,))
    rows = cursor.fetchall()

    if not rows:
        # Distinguish "already done" from "does not exist"
        cursor.execute("SELECT id FROM Tasks WHERE description LIKE ?", (like,))
        exists = cursor.fetchone()
        conn.close()
        if exists:
            log_event("TOOL_RESULT", f"'{description}' already complete")
            return f"That task matching '{description}' is already marked as Done."
        log_event("TOOL_RESULT", f"'{description}' not found")
        return f"Error: No task matching '{description}' was found."

    if not confirmed:
        conn.close()
        log_event("CONFIRMATION_REQUIRED", f"complete '{rows[0][1]}'")
        return (f"CONFIRMATION REQUIRED: About to mark '{rows[0][1]}' as Done. "
                "Not saved yet. Please confirm to proceed.")

    task_id, task_desc = rows[0]
    cursor.execute("UPDATE Tasks SET status = 'Done' WHERE id = ?", (task_id,))
    conn.commit()
    conn.close()

    log_event("ACTION_EXECUTED", f"completed task '{task_desc}'")
    return f"Success: Task '{task_desc}' has been marked as Done."


# ---------------------------------------------------------
# TESTING BLOCK
# ---------------------------------------------------------
if __name__ == "__main__":
    print("--- Testing Workload Analysis ---")
    print(check_employee_workload("Salil"))
    print("\n--- Testing Project Summary ---")
    print(generate_project_summary())