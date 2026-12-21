"""Send real MCP requests over stdio using the optional SDK."""
import importlib.util
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from test_repair import fixture

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(importlib.util.find_spec("mcp"), "Install requirements-mcp.txt for SDK tests")
class StdioTests(unittest.IsolatedAsyncioTestCase):
    async def test_workspace_and_repair(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        with TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            workspace = folder/"allowed"
            workspace.mkdir()
            original = workspace/"sample 图.pdf"
            fixture(original)
            fixture(folder/"outside.pdf")
            if os.name == "posix":
                (workspace/"alias.pdf").symlink_to(folder/"outside.pdf")
                (workspace/"subdir").symlink_to(folder)
            before = original.read_bytes()
            params = StdioServerParameters(
                command=sys.executable,
                args=["-B", str(ROOT/"mcp_server.py"), "--root", str(workspace)],
            )
            async with stdio_client(params) as (rx, tx), ClientSession(rx, tx) as client:
                await client.initialize()
                tools = {t.name: t for t in (await client.list_tools()).tools}
                self.assertEqual(set(tools), {"inspect_figure", "repair_figure", "figure_doctor"})
                self.assertTrue(tools["inspect_figure"].annotations.readOnlyHint)
                self.assertFalse(tools["repair_figure"].annotations.readOnlyHint)

                async def call(tool, **kwargs):
                    response = await client.call_tool(tool, kwargs)
                    self.assertFalse(response.isError, response.content)
                    return response.structuredContent

                self.assertTrue((await call("figure_doctor"))["ok"])
                scan = await call("inspect_figure", path=original.name)
                self.assertEqual(scan["results"][0]["steps"], ["rgb"])
                self.assertFalse(scan["results"][0]["outputs"])
                denied = [dict(path="../outside.pdf"), dict(path=str(folder/"outside.pdf")),
                          dict(path=original.name, output_dir=".."), dict(path=original.name, reference="../outside.pdf")]
                if os.name == "posix":
                    denied += [dict(path="alias.pdf"), dict(path=original.name, output_dir="subdir")]
                for req in denied:
                    failure = await call("repair_figure", **req)
                    self.assertFalse(failure["ok"])
                    self.assertEqual(failure["error"]["code"], "outside_workspace")
                fixed = await call("repair_figure", path=original.name, output_dir="new")
                self.assertTrue(fixed["ok"], fixed)
                result = fixed["results"][0]
                self.assertEqual(result["converted_images"], 1)
                self.assertTrue(Path(result["outputs"]["rgb_pdf"]).is_file())
                self.assertEqual(original.read_bytes(), before)
                self.assertFalse((folder/"outside_AI_RGB.pdf").exists())
