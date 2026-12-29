from langgraph.prebuilt import create_react_agent


def mark_checked(state):
    return {"checked": True}


agent = create_react_agent(
    model=model,
    tools=tools,
    post_model_hook=mark_checked,
)
