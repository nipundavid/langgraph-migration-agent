from langgraph.prebuilt import create_react_agent
from langgraph.types import Command


def route_reply(state):
    return Command(goto="review")


agent = create_react_agent(
    model=model,
    tools=tools,
    post_model_hook=route_reply,
)
