"""Route inference, validated tool calls and review using LangGraph."""

import telemetry as obs


import json, time, logging
from typing import TypedDict
import httpx
from langgraph.graph import StateGraph, START, END
from jsonschema import Draft202012Validator, ValidationError
from providers import complete, provider_failure, fallback_profiles, transient


class State(TypedDict, total=False):
    messages: list
    cards: list
    usage: int
    steps: int
    calls: list
    answer: str
    status: str
    error_code: str


def finish(state):
    result = dict(answer=state["answer"], cards=state["cards"], usage=state["usage"])
    if state.get("error_code"):
        result.update(unavailable=True, error_code=state["error_code"])
    return result


def run_graph(
    messages,
    functions,
    settings,
    profile,
    client,
    dispatch,
    deadline,
    request_timeout,
    metrics,
):
    selected, model, key, *_ = profile
    if selected == "groq":
        import os

        settings = {**settings}
        for field, var in (
            ("max_turn_tokens", "GROQ_TURN_TOKENS"),
            ("output_tokens", "GROQ_OUTPUT_TOKENS"),
        ):
            settings[field] = min(
                settings[field], max(1, int(os.getenv(var, settings[field])))
            )
    validators = {
        f["function"]["name"]: Draft202012Validator(f["function"]["parameters"])
        for f in functions
    }
    cache = {}
    alternatives = fallback_profiles(profile, settings)

    def stop(reason, answer):
        return dict(status="failed", error_code=reason, answer=answer)

    def limit():
        return stop(
            "turn_limit",
            "The agent reached its limit. Narrow the request and try again.",
        )

    @obs.traced("graph.infer")
    def model_step(state):
        nonlocal profile
        if not model or (not key and selected != "ollama"):
            return stop(
                "model_unconfigured",
                "Configure the model provider to use chat. Workspace tools remain available.",
            )
        if state["steps"] >= settings["max_steps"] or time.monotonic() >= deadline:
            return limit()
        history = state["messages"]
        estimated = (
            len(json.dumps(history).encode()) + len(json.dumps(functions).encode()) + 2
        ) // 3
        available = settings["max_turn_tokens"] - state["usage"] - estimated
        if available <= 0:
            return limit()
        budget = min(settings["output_tokens"], available)
        # Switch only the failed inference. Never replay completed business tools.
        while True:
            try:
                result = complete(
                    client, profile, history, functions, budget, deadline,
                    request_timeout, metrics,
                )
                break
            except httpx.HTTPError as exc:
                if transient(exc) and time.monotonic() < deadline:
                    alternate = next(alternatives, None)
                    if alternate:
                        profile = alternate
                        metrics["provider"] = profile[0]
                        metrics["retries"] += 1
                        continue
                failure = provider_failure(exc, state["cards"], provider=profile[0])
                return stop(failure["error_code"], failure["answer"])
        choice = result["choices"][0]
        msg = choice["message"]
        calls = msg.get("tool_calls") or []
        used = int(
            (result.get("usage") or {}).get("total_tokens") or estimated + budget
        )
        update = dict(usage=state["usage"] + max(1, used), steps=state["steps"] + 1)
        if not calls:
            text = msg.get("content")
            if (
                isinstance(text, str)
                and text.strip()
                and not state["cards"]
                and state["steps"] == 0
                and len(functions) == 1
            ):
                # A small model may acknowledge an explicit UI request without calling its tool.
                name = functions[0]["function"]["name"]
                if name in {"open_employee_table", "reopen_panel"}:
                    output = dispatch(name, {})
                    if output.get("ui"):
                        return dict(
                            **update,
                            status="completed",
                            answer=text[:6000],
                            cards=[output["ui"]]
                        )
                    return stop(
                        "panel_unavailable", output.get("error", "Panel unavailable.")
                    )
            if isinstance(text, str) and text.strip():
                return dict(**update, status="completed", answer=text[:6000])
            if choice.get("finish_reason") == "length":
                return {
                    **update,
                    **stop(
                        "model_output_limit",
                        "The model used its response budget before producing an answer.",
                    ),
                }
            return {
                **update,
                **stop("model_empty_response", "The model returned an empty answer."),
            }
        if (
            not isinstance(calls, list)
            or len(calls) > settings["max_steps"]
            or any(
                not isinstance(c, dict) or not isinstance(c.get("id"), str)
                for c in calls
            )
        ):
            return stop("invalid_calls", "The model returned invalid tool calls.")
        return dict(
            **update,
            status="tools",
            calls=calls,
            messages=history
            + [dict(role="assistant", content=msg.get("content"), tool_calls=calls)]
        )

    @obs.traced("graph.execute")
    def tools_step(state):
        cards = list(state["cards"])
        history = list(state["messages"])
        for call in state["calls"]:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or metrics["tools"] >= settings["max_steps"]:
                return dict(**limit(), cards=cards)
            metrics["tools"] += 1
            try:
                name = call["function"]["name"]
                args = json.loads(call["function"]["arguments"])
                if name not in validators:
                    raise ValueError()
                validators[name].validate(args)
                signature = (name, json.dumps(args, sort_keys=True))
                if signature in cache:
                    metrics["cache_hits"] += 1
                    output = cache[signature]
                else:
                    try:
                        output = dispatch(name, args)
                    except (KeyError, ValueError, TypeError):
                        logging.exception("Tool execution failed")
                        output = {
                            "error": "Tool execution failed. Check the request trace."
                        }
                    if (
                        name in {"read_file", "discover", "get_current_user"}
                        and "error" not in output
                    ):
                        cache[signature] = output
            except (KeyError, ValueError, TypeError, ValidationError):
                output = {
                    "error": "Unknown tool or invalid arguments. Check the tool schema."
                }
            except httpx.HTTPError:
                return dict(
                    **stop(
                        "platform_error",
                        "Tool request interrupted. Review pending changes before retrying.",
                    ),
                    cards=cards
                )
            card = output.get("ui") if isinstance(output, dict) else None
            if (
                card
                and card not in cards
                and (card.get("kind") != "table" or card.get("rows"))
            ):
                cards.append(card)
            if isinstance(output, dict) and output.get("proposal"):
                return dict(status="review", cards=cards)
            # Keep the display copy out of model context when structured data is present.
            if card and len(output) > 1:
                output = {k: v for k, v in output.items() if k != "ui"}
            text = json.dumps(output, separators=(",", ":"))
            if len(text) > settings["tool_chars"]:
                text = '{"error":"Narrow the query or open a view."}'
            history.append(dict(role="tool", tool_call_id=call["id"], content=text))
        return dict(status="model", cards=cards, messages=history)

    graph = StateGraph(State)
    graph.add_node("infer", model_step)
    graph.add_node("execute", tools_step)
    # The platform owns the persistent proposal, expiry and authenticated resume.
    graph.add_node(
        "review",
        obs.traced("graph.review")(
            lambda state: dict(answer="Review the proposed change below.")
        ),
    )
    graph.add_edge(START, "infer")
    graph.add_conditional_edges(
        "infer", lambda s: "execute" if s["status"] == "tools" else END
    )
    graph.add_conditional_edges(
        "execute",
        lambda s: {"model": "infer", "review": "review"}.get(s["status"], END),
    )
    graph.add_edge("review", END)
    state = graph.compile().invoke(
        dict(messages=messages, cards=[], usage=0, steps=0),
        config={"recursion_limit": settings["max_steps"] * 2 + 5},
    )
    metrics.update(status=state["status"], tokens=state["usage"], steps=state["steps"])
    return finish(state)
