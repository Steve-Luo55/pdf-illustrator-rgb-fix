"""Optional local stdio tools for clients that cannot use a shell or a skill."""
import argparse
from pathlib import Path
from typing import Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from agent import VERSION, Problem, batch, doctor, error_data

Mode = Literal["auto", "rgb", "text", "both"]
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)


def server_for(directory: Path):
    root = directory.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Select a workspace directory with --root.")
    server = FastMCP("Illustrator PDF Repair", instructions=(
        "Local PDF repair in a configured workspace. Use workspace-relative paths. "
        "Inspect first. Check ok, status, warnings and outputs before reporting success."
    ), log_level="WARNING")

    def local(value):
        if not value or "\0" in value:
            raise Problem("invalid_path", "Provide a workspace file or directory.")
        resolved = (root / value).resolve()
        if not resolved.is_relative_to(root):
            raise Problem("outside_workspace", "Path outside the configured workspace.")
        return resolved

    def call(path, mode, reference, fonts, preview, scan=False, output_dir=None):
        try:
            return batch([local(path)], mode=mode, preview=preview, scan_text=scan,
                         reference=local(reference) if reference is not None else None,
                         fonts=fonts or (),
                         output_dir=local(output_dir) if output_dir is not None else None)
        except (OSError, RuntimeError, ValueError, Problem) as exc:
            return {"schema_version": VERSION, "ok": False, "error": error_data(exc)}

    @server.tool(annotations=READ)
    def figure_doctor() -> dict[str, Any]:
        """Check Python and Illustrator availability without launching desktop software."""
        return doctor()

    @server.tool(annotations=READ)
    def inspect_figure(path: str, mode: Mode = "auto", reference: str | None = None,
                       fonts: list[str] | None = None, scan_text: bool = False) -> dict[str, Any]:
        """Inspect a PDF or PDF-compatible AI and suggest steps. No output files.
        scan_text=True uses macOS Illustrator on a temporary copy to verify matches.
        Default outline_hints is a heuristic. Reference is an optional earlier PDF.
        """
        return call(path, mode, reference, fonts, True, scan_text)

    @server.tool(annotations=WRITE)
    def repair_figure(path: str, mode: Mode = "auto", reference: str | None = None,
                      fonts: list[str] | None = None, output_dir: str | None = None) -> dict[str, Any]:
        """Write new copies only. rgb fixes indexed images. text restores outlines via
        desktop Illustrator. both converts RGB first if needed, then attempts text.
        auto uses hints. Prefer the requested mode for one specific issue.
        Pass preferred PostScript font names in fonts. Review the returned paths.
        """
        return call(path, mode, reference, fonts, False, output_dir=output_dir)

    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="Allowed local workspace")
    server_for(parser.parse_args().root).run(transport="stdio")
