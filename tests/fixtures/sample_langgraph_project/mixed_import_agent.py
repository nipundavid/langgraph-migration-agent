from langgraph.prebuilt import create_react_agent, ToolNode

tool_node = ToolNode(tools)

agent = create_react_agent(
    model=model,
    tools=tool_node,
)
