from dotenv import load_dotenv 
from langsmith import traceable 
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import StateGraph, START, END 
from langchain_google_genai import ChatGoogleGenerativeAI
import psycopg


load_dotenv()

base_llm = ChatGoogleGenerativeAI(
    model="gemini-3.5-flash-lite",
    timeout=60,
    max_retries=3,
    temperature=0
    )


agent_llm = base_llm.bind_tools(TOOLS)
triage_llm = base_llm.with_structured_output()


def greeting_node(state: State) -> dict:
    pass
    