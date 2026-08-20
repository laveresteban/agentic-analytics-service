from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from src.agents.example_agent import ExampleAgent

app = FastAPI(title="Agentic Analytics Service")

class RunRequest(BaseModel):
    agent_name: str
    payload: dict = {}

@app.get("/health")
async def health():
    return {"status": "ok"}

@app.post("/agents/run")
async def run_agent(req: RunRequest):
    # Very small example: pick agent by name and run it synchronously
    if req.agent_name == "example":
        agent = ExampleAgent()
        result = agent.run(req.payload)
        return {"agent": "example", "result": result}
    raise HTTPException(status_code=404, detail="Agent not found")
