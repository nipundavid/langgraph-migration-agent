from langgraph.prebuilt import create_react_agent
from langgraph.types import RemoveMessage
from langgraph.graph import REMOVE_ALL_MESSAGES


def trim_messages(state):
    return {
        "messages": [
            RemoveMessage(id=REMOVE_ALL_MESSAGES),
            *state["messages"][-5:],
        ]
    }


agent = create_react_agent(
    model=model,
    tools=tools,
    middleware=[log_calls],
    pre_model_hook=trim_messages,
)
