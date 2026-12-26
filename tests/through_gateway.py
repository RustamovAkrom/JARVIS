"""For tests that need a handler to run the way it does in the program."""

from core import tool_gateway
from core.tool_gateway import Caller, Tool, ToolGateway
from core.tool_policy import ALLOW, Decision


def run_tool(name, run, args=None, source="plugin", external=False):
    gateway = ToolGateway(
        lambda wanted: Tool(wanted, run, source=source, external=external),
        lambda _tool, _args: Decision(ALLOW),
    )
    return gateway.call(name, args or {}, Caller("conversation"))


def screen_lease():
    """What the screen agent holds while it works."""
    return run_tool("screen_agent", lambda _args: tool_gateway.lease())
