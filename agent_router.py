from langchain_ollama import ChatOllama
from langgraph.prebuilt import create_react_agent
from langgraph.checkpoint.memory import MemorySaver

# Import the 4 tools you built in Week 1
from agent_tools import get_project_status, create_new_task, check_employee_workload, generate_project_summary

# 1. Define the LLM (Using your FREE local Llama 3.1 model!)
llm = ChatOllama(model="llama3.1", temperature=0)

# 2. List the tools the AI is allowed to use
tools = [
    get_project_status,
    create_new_task,
    check_employee_workload,
    generate_project_summary
]

# 3. Setup Memory (so it remembers the conversation history)
memory = MemorySaver()

# 4. Create the Agent Workflow
agent_executor = create_react_agent(
    llm, 
    tools, 
    checkpointer=memory
)

# 5. The Chat Loop
def chat_with_agent():
    print("==================================================")
    print("Welcome to the CloudNova PMO Agent (Powered by Llama 3)!")
    print("Type 'exit' to quit.")
    print("==================================================")
    
    # This thread_id allows the agent to remember your specific chat session
    config = {"configurable": {"thread_id": "session_1"}}
    
    while True:
        user_input = input("\nYou: ")
        if user_input.lower() in ['exit', 'quit']:
            print("Shutting down...")
            break
            
        # Send the message to the AI
        try:
            response = agent_executor.invoke({"messages": [("user", user_input)]}, config)
            
            # Print the AI's final answer
            ai_message = response["messages"][-1].content
            print(f"\nAgent: {ai_message}")
            
        except Exception as e:
            print(f"\n[System Error]: Is Ollama running? Details: {e}")

if __name__ == "__main__":
    chat_with_agent()