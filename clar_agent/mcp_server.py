"""Read-only tools for local MCP clients. No external requests."""

from mcp.server.fastmcp import FastMCP

from . import planner, workspace

mcp = FastMCP("Clar Agent")


@mcp.tool()
def open_tasks() -> list[dict]:
    """Omarchy Focus açık görevleri."""
    return planner.state()["tasks"]


@mcp.tool()
def projects() -> list[dict]:
    """Kayıtlı proje anahtarları ve adları."""
    return workspace.projects()


@mcp.tool()
def recall(project: str, query: str = "") -> dict:
    """Seçili projenin son çalışma notları, Git özeti ve ilgili kaynak parçaları."""
    return workspace.context(project, query[:320])


@mcp.tool()
def recommend(request: str = "45 dakikam var") -> dict:
    """Verilen zaman aralığı için yalnızca öneri üret. Hiçbir görev değişmez."""
    data = planner.plan(request[:320])
    return {k: data[k] for k in ("choice", "project", "first", "block")}


if __name__ == "__main__":
    mcp.run()
