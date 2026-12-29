from langgraph.prebuilt import create_react_agent


def shorten_input(state):
    return {"llm_input_messages": state["messages"][-5:]}


agent = create_react_agent(
    model=model,
    tools=tools,
    pre_model_hook=shorten_input,
)
