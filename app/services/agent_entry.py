"""HTTP-independent entry point; routes do not decide tools or business policy."""


def turn(thread, state, body, actor):
    from app.agent.loop import run

    if body.action:
        from fastapi import HTTPException

        raise HTTPException(422, "Use the current Agent V2 proposal card for structured changes.")
    return run(thread, state, body.text, actor)


def studio_turn(draft, actor):
    from app.agent.loop import run
    from app.engine.storage import encode

    text, data = run({"_id": "studio", "messages": []}, {}, encode(draft), actor)
    return {"text": text, "data": data}
