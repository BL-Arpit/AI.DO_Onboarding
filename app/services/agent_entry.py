"""HTTP-independent entry to the only supported chat planner."""

from app.agent.loop import run
from app.engine.storage import encode


def turn(thread, state, body, actor):
    return run(thread, state, body.text, actor)


def studio_turn(draft, actor):
    text, data = run({"_id": "studio", "messages": []}, {}, encode(draft), actor)
    return {"text": text, "data": data}
