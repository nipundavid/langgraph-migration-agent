from langgraph.prebuilt import create_react_agent

SYSTEM_INSTRUCTIONS = "You are a research assistant."

agent = create_react_agent(
    model=model,
    tools=tools,
    prompt=SYSTEM_INSTRUCTIONS,
)
