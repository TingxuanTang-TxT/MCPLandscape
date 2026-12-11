# A source-only fixture: extraction does not import or execute it.
from mcp.server.fastmcp import FastMCP
mcp = FastMCP("example")
@mcp.tool()
def search_notes(query: str) -> str:
    """Search local notes by keyword."""
    return query
@mcp.tool()
def add_note(title: str, text: str) -> str:
    """Create a note with the given title and text."""
    return title
