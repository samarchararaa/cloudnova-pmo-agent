import os
import re
import streamlit as st
from langchain_ollama import ChatOllama
from langgraph.prebuilt import create_react_agent
from langgraph.checkpoint.memory import MemorySaver

from agent_tools import (
    get_project_status,
    create_new_task,
    check_employee_workload,
    generate_project_summary,
    mark_task_complete,
    log_event,
    load_profile,
    save_profile,
    VALID_PRIORITIES,
)


# ==============================================================
# 1. AGENT SETUP (cached so it doesn't reload on every rerun)
# ==============================================================
@st.cache_resource
def setup_agent():
    llm = ChatOllama(
        model="llama3.1",
        temperature=0,
        base_url="http://host.docker.internal:11434",
    )
    # Only read/analysis tools go to the LLM. State-changing tools
    # (create, complete) are handled by the deterministic confirmation flow.
    tools = [
        get_project_status,
        check_employee_workload,
        generate_project_summary,
    ]
    memory = MemorySaver()
    return create_react_agent(llm, tools, checkpointer=memory)


agent_executor = setup_agent()
config = {"configurable": {"thread_id": "streamlit_session"}, "recursion_limit": 8}


# ==============================================================
# 2. WORKING MEMORY (explicit task state)
# ==============================================================
def init_working_memory():
    return {
        "user_name": None,
        "current_intent": None,
        "collected_info": {},
        "missing_fields": [],
        "pending_confirmation": None,   # {"action": "create"/"complete", ...}
        "latest_tool_result": None,
        "workflow_state": "idle",
    }


if "messages" not in st.session_state:
    st.session_state.messages = []
if "wm" not in st.session_state:
    st.session_state.wm = init_working_memory()

wm = st.session_state.wm

# ---- Long-term memory: recall a returning user's name across sessions ----
if wm["user_name"] is None:
    profile = load_profile()
    if profile.get("name"):
        wm["user_name"] = profile["name"]

# Greet a returning user once per session
if wm["user_name"] and not st.session_state.get("greeted"):
    st.session_state.greeted = True
    st.session_state.messages.append({
        "role": "assistant",
        "content": f"Welcome back, {wm['user_name']}! How can I help with the project today?",
    })


# ==============================================================
# 3. DETERMINISTIC INTENT ROUTER
# ==============================================================
def parse_name(text: str):
    m = re.search(r"(?:my name is|i am|i'm|im|call me)\s+([A-Za-z][A-Za-z\-']+)", text, re.I)
    return m.group(1).capitalize() if m else None


def classify_intent(text: str) -> str:
    t = text.lower()
    if ("what" in t and "my name" in t) or "who am i" in t:
        return "get_name"
    if parse_name(text):
        return "set_name"
    if ("create" in t or "add" in t) and "task" in t:
        return "create_task"
    if ("mark" in t and ("done" in t or "complete" in t)) or \
       (("complete" in t or "finish" in t) and "task" in t):
        return "complete_task"
    if "status" in t or "update" in t or "working on" in t:
        return "get_status"
    if "summary" in t or "report" in t or "overview" in t:
        return "get_summary"
    if "workload" in t or "busy" in t or "capacity" in t or "over-utilized" in t:
        return "check_workload"
    return "general"


def parse_create_task(text: str):
    priority = "Medium"
    for p in VALID_PRIORITIES:
        if p.lower() in text.lower():
            priority = p
            break
    desc = text
    desc = re.sub(r"(?i)\b(please|can you|could you)\b", "", desc)
    desc = re.sub(r"(?i)\b(create|add)\b", "", desc)
    desc = re.sub(r"(?i)\b(a|an|new)\b", "", desc)
    desc = re.sub(r"(?i)\b(low|medium|high|critical)\b", "", desc)
    desc = re.sub(r"(?i)\bpriority\b", "", desc)
    desc = re.sub(r"(?i)\btask\b", "", desc)
    desc = re.sub(r"(?i)^\s*(to|for|:)\s*", "", desc.strip())
    return desc.strip(" .:-"), priority


def parse_complete_task(text: str):
    desc = text
    desc = re.sub(r"(?i)\b(please|can you|could you)\b", "", desc)
    desc = re.sub(r"(?i)\b(mark|set|finish|finished|complete|completed|done)\b", "", desc)
    desc = re.sub(r"(?i)\b(the|a|an|as|task)\b", "", desc)
    desc = re.sub(r"(?i)^\s*(to|for|:)\s*", "", desc.strip())
    return desc.strip(" .:-")


def deterministic_fallback():
    wm["workflow_state"] = "fallback"
    log_event("FALLBACK", "unsupported or failed request -> human handoff offered")
    return (
        "I'm not able to handle that request with my current tools. "
        "I can check project status, generate a summary, check an employee's workload, "
        "create a new task, or mark a task complete.\n\n"
        "If you need something else, I can escalate this to a human project manager "
        "(simulated handoff): a ticket would be routed to the PMO team."
    )


# ==============================================================
# 4. PAGE LAYOUT
# ==============================================================
st.set_page_config(page_title="CloudNova PMO", page_icon="\U0001F4CB", layout="wide")

with st.sidebar:
    st.header("\U0001F9E0 Agent State")
    st.caption("Working memory (explicit task state)")
    st.write({
        "user_name": wm["user_name"],
        "current_intent": wm["current_intent"],
        "workflow_state": wm["workflow_state"],
        "pending_confirmation": wm["pending_confirmation"],
        "missing_fields": wm["missing_fields"],
        "latest_tool_result": (wm["latest_tool_result"] or "")[:80],
    })
    st.divider()
    st.caption("Recent trace (agent_trace.log)")
    if os.path.exists("agent_trace.log"):
        with open("agent_trace.log", "r") as f:
            lines = f.readlines()[-12:]
        st.code("".join(lines) or "(empty)", language="text")
    else:
        st.code("(no trace yet)", language="text")

st.title("\U0001F4CB CloudNova PMO Agent")
st.markdown(
    "Ask me to **check project status**, **generate a summary**, "
    "**check an employee's workload**, **create a new task**, or "
    "**mark a task complete** (task changes ask for your confirmation)."
)
st.divider()

for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])


# ==============================================================
# 5. CONFIRMATION CARD (create OR complete)
# ==============================================================
if wm["pending_confirmation"]:
    task = wm["pending_confirmation"]
    if task["action"] == "create":
        st.warning(f"Please confirm: create a **{task['priority']}** priority task "
                   f"\u2014 *{task['description']}* ?")
    else:
        st.warning(f"Please confirm: mark the task *{task['description']}* as **Done** ?")

    col1, col2 = st.columns(2)
    with col1:
        if st.button("\u2705 Confirm"):
            if task["action"] == "create":
                result = create_new_task(task["description"], task["priority"], confirmed=True)
            else:
                result = mark_task_complete(task["description"], confirmed=True)
            wm["latest_tool_result"] = result
            wm["pending_confirmation"] = None
            wm["workflow_state"] = "completed"
            wm["current_intent"] = None
            st.session_state.messages.append({"role": "assistant", "content": result})
            st.rerun()
    with col2:
        if st.button("\u274C Cancel"):
            log_event("ACTION_CANCELLED", f"user cancelled {task['action']} '{task['description']}'")
            wm["pending_confirmation"] = None
            wm["workflow_state"] = "idle"
            wm["current_intent"] = None
            st.session_state.messages.append(
                {"role": "assistant", "content": "Okay, cancelled. No changes were made."}
            )
            st.rerun()


# ==============================================================
# 6. CHAT INPUT + ROUTING
# ==============================================================
if prompt := st.chat_input("Type your message here..."):
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    intent = classify_intent(prompt)
    wm["current_intent"] = intent
    wm["workflow_state"] = "routing"
    log_event("INTENT", f"{intent} :: {prompt}")

    with st.chat_message("assistant"):

        # ---- Set / remember the user's name (short-term + long-term memory) ----
        if intent == "set_name":
            name = parse_name(prompt)
            wm["user_name"] = name
            save_profile({"name": name})
            wm["workflow_state"] = "completed"
            reply = (f"Nice to meet you, {name}! I'll remember you for next time. "
                     "How can I help with the project?")
            st.markdown(reply)
            st.session_state.messages.append({"role": "assistant", "content": reply})

        elif intent == "get_name":
            if wm["user_name"]:
                reply = f"Your name is {wm['user_name']}."
            else:
                reply = "I don't know your name yet. Tell me, for example, 'my name is Samar'."
            st.markdown(reply)
            st.session_state.messages.append({"role": "assistant", "content": reply})

        # ---- State-changing: create a task (confirmation gate) ----
        elif intent == "create_task":
            description, priority = parse_create_task(prompt)
            if not description:
                wm["missing_fields"] = ["description"]
                wm["workflow_state"] = "awaiting_info"
                reply = "I can create that task, but I need the task description. What is the task?"
                st.markdown(reply)
                st.session_state.messages.append({"role": "assistant", "content": reply})
            else:
                wm["pending_confirmation"] = {"action": "create", "description": description, "priority": priority}
                wm["collected_info"] = {"description": description, "priority": priority}
                wm["missing_fields"] = []
                wm["workflow_state"] = "awaiting_confirmation"
                reply = f"You'd like to create a **{priority}** task: *{description}*. Please confirm below."
                st.markdown(reply)
                st.session_state.messages.append({"role": "assistant", "content": reply})
                st.rerun()

        # ---- State-changing: complete a task (confirmation gate) ----
        elif intent == "complete_task":
            description = parse_complete_task(prompt)
            if not description:
                wm["missing_fields"] = ["description"]
                wm["workflow_state"] = "awaiting_info"
                reply = "Which task should I mark as complete? Please give me its name."
                st.markdown(reply)
                st.session_state.messages.append({"role": "assistant", "content": reply})
            else:
                # Pre-check existence so we can confirm against a real task
                probe = mark_task_complete(description, confirmed=False)
                if probe.startswith("Error") or "already marked" in probe:
                    wm["workflow_state"] = "completed"
                    st.markdown(probe)
                    st.session_state.messages.append({"role": "assistant", "content": probe})
                else:
                    wm["pending_confirmation"] = {"action": "complete", "description": description}
                    wm["missing_fields"] = []
                    wm["workflow_state"] = "awaiting_confirmation"
                    reply = f"You'd like to mark *{description}* as Done. Please confirm below."
                    st.markdown(reply)
                    st.session_state.messages.append({"role": "assistant", "content": reply})
                    st.rerun()

        # ---- Known read/analysis intents: hand to the LLM agent ----
        elif intent in ("get_status", "get_summary", "check_workload"):
            with st.spinner("Analyzing database..."):
                try:
                    response = agent_executor.invoke({"messages": [("user", prompt)]}, config)
                    ai_msg = response["messages"][-1].content
                    if not ai_msg or not ai_msg.strip():
                        ai_msg = deterministic_fallback()
                    else:
                        wm["workflow_state"] = "completed"
                    wm["latest_tool_result"] = ai_msg
                    st.markdown(ai_msg)
                    st.session_state.messages.append({"role": "assistant", "content": ai_msg})
                except Exception as e:
                    log_event("ERROR", str(e))
                    fb = deterministic_fallback()
                    st.error("The agent hit an error. Is Ollama running?")
                    st.markdown(fb)
                    st.session_state.messages.append({"role": "assistant", "content": fb})

        # ---- Unsupported: deterministic fallback, no hallucination ----
        else:
            fb = deterministic_fallback()
            wm["latest_tool_result"] = fb
            st.markdown(fb)
            st.session_state.messages.append({"role": "assistant", "content": fb})