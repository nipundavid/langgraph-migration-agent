from langgraph.prebuilt import *

agent = create_react_agent(
    model=model,
    tools=tools,
)
