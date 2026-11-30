from langgraph.prebuilt import create_react_agent as build_agent

agent = build_agent(
    model=model,
    tools=tools,
)
