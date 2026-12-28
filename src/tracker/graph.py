from dotenv import load_dotenv 
from langsmith import traceable 
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import StateGraph, START, END 
from langchain_google_genai import ChatGoogleGenerativeAI
from tracker.schemas import Triage


load_dotenv()

base_llm = ChatGoogleGenerativeAI(
    model="gemini-3.5-flash-lite",
    timeout=60,
    max_retries=3,
    temperature=0
    )


triage_llm = base_llm.with_structured_output(Triage)


    