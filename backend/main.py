from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Dict, List, Optional, Any
from contextlib import asynccontextmanager
import time
import random
import json
import os
import threading
import asyncio
import requests

from dotenv import load_dotenv
from openai import OpenAI
import uvicorn

# ---------- ENV + LLM CLIENT ----------
load_dotenv()

client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.getenv("OPENROUTER_API_KEY"),
)

# ---------- BOTH URLs ----------
SIMULATOR_URL = "https://smart-home-simulator-7f9m.onrender.com/api"  # GET data
AGENT_URL = "https://smart-home-agent-42ua.onrender.com"              # POST /api/command

# ---------- GLOBAL STATE ----------
devices: Dict[str, dict] = {}
sensors: Dict[str, Any] = {}
history: List[dict] = []
global_mode: str = "normal"
energy_schedule: Dict[str, Any] = {}

# ---------- MODELS ----------
class UserCommand(BaseModel):
    text: str

class DeviceState(BaseModel):
    on: Optional[bool] = None
    brightness: Optional[int] = None
    temp: Optional[float] = None

class ParsedCommand(BaseModel):
    status: str
    parsed_intent: Optional[dict] = None
    message: str

# ---------- PROMPT ----------
COMMAND_SYSTEM_PROMPT = """
You are a smart home command interpreter.

Task: Convert user command to JSON object. Output ONLY JSON.

{
  "intent": "string",
  "mode": "string|null",
  "start_time": "string|null",
  "end_time": "string|null",
  "max_power_kw": number|null,
  "device_id": "string|null",
  "state": {
    "on": boolean|null,
    "brightness": number|null,
    "temp_setpoint_c": number|null
  }
}

intent MUST be: "enable_energy_saving_mode", "disable_energy_saving_mode", or "set_device_state"

Examples:
"Turn on living room light" → {"intent": "set_device_state", "device_id": "light_living", "state": {"on": true, "brightness": null, "temp_setpoint_c": null}}
"""

# ---------- INTENT NORMALIZATION ----------
def build_full_intent(raw_intent: dict) -> dict:
    full = {
        "intent": raw_intent.get("intent"),
        "mode": raw_intent.get("mode", None),
        "start_time": raw_intent.get("start_time", None),
        "end_time": raw_intent.get("end_time", None),
        "max_power_kw": raw_intent.get("max_power_kw", None),
        "device_id": raw_intent.get("device_id", None),
        "state": raw_intent.get("state", None),
    }
    
    if full["intent"] == "enable_energy_saving_mode":
        if full["mode"] is None: full["mode"] = "energy_saving"
        if full["start_time"] is None: full["start_time"] = "19:00"
        if full["end_time"] is None: full["end_time"] = "23:00"
        if full["max_power_kw"] is None: full["max_power_kw"] = 1.5
        full["device_id"] = None
        full["state"] = None
    
    if full["intent"] == "disable_energy_saving_mode":
        full["mode"] = "normal"
        full["start_time"] = None
        full["end_time"] = None
        full["max_power_kw"] = None
        full["device_id"] = None
        full["state"] = None
    
    if full["intent"] in ("set_device_state", "set_device"):
        full["intent"] = "set_device_state"
        full["mode"] = None
        full["start_time"] = None
        full["end_time"] = None
        full["max_power_kw"] = None
        st = full["state"] or {}
        full["state"] = {
            "on": st.get("on", None),
            "brightness": st.get("brightness", None),
            "temp_setpoint_c": st.get("temp_setpoint_c", None),
        }
    
    return full

# ---------- SIMULATION ----------
def init_devices_and_sensors() -> None:
    global devices, sensors
    devices = {
        "light_living": {"id": "light_living", "type": "light", "room": "living", "state": {"on": False, "brightness": 0}, "power_kw": 0.10, "critical": False},
        "light_bedroom": {"id": "light_bedroom", "type": "light", "room": "bedroom", "state": {"on": False, "brightness": 0}, "power_kw": 0.08, "critical": False},
        "ac_bedroom": {"id": "ac_bedroom", "type": "ac", "room": "bedroom", "state": {"on": True, "temp": 24.0}, "power_kw": 1.20, "critical": False},
        "fridge": {"id": "fridge", "type": "appliance", "room": "kitchen", "state": {"on": True}, "power_kw": 0.15, "critical": True},
    }
    sensors = {"power_total_kw": 0.0, "temp_outdoor_c": 28.0, "mode": "normal"}

def simulation_loop() -> None:
    global sensors, history, global_mode
    while True:
        total_power = sum(dev["power_kw"] for dev in devices.values() if dev["state"].get("on"))
        sensors["power_total_kw"] = total_power
        sensors["temp_outdoor_c"] += random.uniform(-0.3, 0.3)
        sensors["mode"] = global_mode
        history.append({
            "timestamp": time.time(),
            "power_total_kw": total_power,
            "avg_temp_c": sensors["temp_outdoor_c"],
            "mode": global_mode,
        })
        if len(history) > 300: history.pop(0)
        time.sleep(3)

async def agent_loop() -> None:
    global global_mode
    while True:
        recent = history[-10:] if len(history) > 10 else history[:]
        forecast = 0.5 if not recent else recent[-1]["power_total_kw"] + random.uniform(-0.2, 0.2)
        if global_mode == "energy_saving" and forecast > 1.5:
            for dev in devices.values():
                if dev["type"] == "light" and dev["state"].get("on"):
                    dev["state"]["on"] = False
                    dev["state"]["brightness"] = 0
        await asyncio.sleep(5)

# ---------- APP ----------
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_devices_and_sensors()
    threading.Thread(target=simulation_loop, daemon=True).start()
    asyncio.create_task(agent_loop())
    yield

app = FastAPI(title="Smart Home LLM Backend", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

# ---------- ROUTES ----------
@app.get("/")
def api_root(): return {"message": "Smart Home LLM Backend", "version": "1.0"}

@app.get("/devices")
def api_get_devices(): return list(devices.values())

@app.get("/sensors")
def api_get_sensors(): return sensors

@app.get("/history")
def api_get_history(limit: int = 50): return history[-limit:]

@app.post("/devices/{device_id}/state")
def api_update_device_state(device_id: str, state: DeviceState) -> dict:
    if device_id not in devices: return {"error": "device_not_found"}
    update = state.dict(exclude_none=True)
    devices[device_id]["state"].update(update)
    return {"ok": True}

# ---------- CORE ENDPOINTS ----------
@app.post("/api/llm/parse")
async def api_llm_parse(cmd: UserCommand) -> dict:
    """Text → JSON Intent"""
    try:
        completion = client.chat.completions.create(
            model="openai/gpt-3.5-turbo",
            messages=[
                {"role": "system", "content": COMMAND_SYSTEM_PROMPT},
                {"role": "user", "content": cmd.text},
            ],
            temperature=0.1,
            response_format={"type": "json_object"},
        )
        
        raw = completion.choices[0].message.content.strip()
        print(f"🔍 LLM RAW: {raw}")  # Debug
        
        if not raw:
            return {"success": False, "error": "Empty LLM response"}
        
        intent = json.loads(raw)
        normalized = build_full_intent(intent)
        
        return {
            "success": True,
            "intent": normalized,
            "message": f"Parsed: {normalized.get('intent', 'unknown')}"
        }
    except json.JSONDecodeError as e:
        return {"success": False, "error": f"JSON error: {str(e)}", "raw": raw if 'raw' in locals() else None}
    except Exception as e:
        return {"success": False, "error": str(e)}

@app.post("/api/command", response_model=ParsedCommand)
async def api_forward_to_agent(intent_data: dict) -> ParsedCommand:
    """JSON Intent → AGENT"""
    intent = intent_data.get("intent", {})
    
    try:
        agent_response = requests.post(
            f"{AGENT_URL}/api/command",
            json=intent,
            headers={'Content-Type': 'application/json'},
            timeout=10
        )
        agent_result = agent_response.json()
        
        return ParsedCommand(
            status="ok" if agent_response.status_code == 200 else "error",
            parsed_intent=intent,
            message=f"✅ {agent_result.get('message', 'Done')}"
        )
    except Exception as e:
        return ParsedCommand(
            status="error",
            parsed_intent=intent,
            message=f"Agent failed: {str(e)}"
        )

# ---------- MAIN ----------
if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8001)
