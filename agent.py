"""Non-interactive JSON interface shared by the CLI and local MCP tools."""
import argparse
from collections import Counter
from importlib import metadata
import json
from pathlib import Path
import subprocess
import sys
import tempfile

if __name__ == "__main__" and sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

VERSION = 1
MODES = ("auto", "rgb", "text", "both")


class Problem(Exception):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def doctor():
    packages = {}
    for pkg in ("pypdf", "Pillow", "mcp"):
        try:
            packages[pkg] = metadata.version(pkg)
        except metadata.PackageNotFoundError:
            packages[pkg] = None
    ready = bool(packages["pypdf"] and packages["Pillow"]) and sys.version_info >= (3, 10)
    mac = sys.platform == "darwin" and Path("/usr/bin/osascript").is_file()
    return {
        "schema_version": VERSION, "command": "doctor", "ok": ready,
        "python": sys.version.split()[0], "platform": sys.platform, "packages": packages,
        "rgb_ready": ready, "text": {
            "platform_supported": mac,
            "illustrator_detected": mac and any(
                any(root.glob("Adobe Illustrator*/*.app")) or (root/"Adobe Illustrator.app").is_dir()
                for root in (Path("/Applications"), Path.home()/"Applications")),
            "automation_access": "not_tested",
        },
    }


def drawing_counts(page):
    """Page-level hints only. A complex filled path can also be an illustration."""
    stream = page.get_contents()
    text = groups = moves = curves = 0
    if stream is not None:
        for _, op in stream.operations:
            if op in (b"Tj", b"TJ", b"'", b'"'):
                text += 1
            if op in (b"m", b"re"):
                moves += 1
            if op in (b"c", b"v", b"y"):
                curves += 1
            if op in (b"f", b"f*", b"F") and moves >= 2 and curves:
                groups += 1
            if op in (b"f", b"f*", b"F", b"n", b"S", b"s", b"B", b"B*", b"b", b"b*"):
                moves = curves = 0
    return text, groups


def inspect_file(path):
    from pypdf import PdfReader
    from repair import images, is_target, palette_parameters

    if path.suffix.lower() not in (".pdf", ".ai"):
        raise Problem("unsupported_type", "Expected a PDF or PDF-compatible AI file.")
    if not path.is_file():
        raise Problem("not_found", "Input is not a regular file.")
    with path.open("rb") as f:
        if b"%PDF-" not in f.read(1024):
            raise Problem("invalid_pdf", "A PDF stream is required. Save AI with PDF compatibility.")
    reader = PdfReader(path)
    if reader.is_encrypted:
        raise Problem("encrypted", "Encrypted files are not supported.")
    if not reader.pages:
        raise Problem("invalid_pdf", "No pages found.")
    protected = bool(set(reader.root_object).intersection(("/Perms", "/AcroForm")))
    native = any("/PieceInfo" in p and "/Illustrator" in p["/PieceInfo"] for p in reader.pages)
    indexed = Counter()
    candidates = 0
    blocked = []
    for im in images(reader.pages):
        cs = im["/ColorSpace"] if "/ColorSpace" in im else None
        if isinstance(cs, list) and cs and cs[0] == "/Indexed":
            indexed[str(im.get("/BitsPerComponent", "unknown"))] += 1
        if not is_target(im) or native:
            continue
        try:
            palette_parameters(im)
            candidates += 1
        except ValueError as exc:
            fields = [k for k in ("/Mask", "/Decode", "/Alternates", "/F") if k in im]
            if cs[1] != "/DeviceRGB":
                fields.append("/ColorSpace")
            if im.get("/Filter") not in (None, "/FlateDecode"):
                fields.append("/Filter")
            blocked.append({"fields": fields, "reason": str(exc)})
    labels, groups = zip(*(drawing_counts(page) for page in reader.pages))
    return dict(pages=len(reader.pages), illustrator_data=native, protected=protected,
                indexed_images=sum(indexed.values()), indexed_by_bits=dict(indexed),
                rgb_candidates=candidates, unsupported_images=len(blocked),
                palette_issues=blocked[:10], text_operators=sum(labels), outline_hints=sum(groups))


def error_data(exc):
    if isinstance(exc, Problem):
        return {"code": exc.code, "message": str(exc)}
    if isinstance(exc, ImportError):
        return {"code": "missing_dependency", "message": "Install requirements.txt in this Python environment."}
    if isinstance(exc, PermissionError):
        return {"code": "permission_denied", "message": "Check file and folder access."}
    if isinstance(exc, FileNotFoundError):
        return {"code": "not_found", "message": "A required file is missing."}
    if isinstance(exc, subprocess.TimeoutExpired):
        return {"code": "illustrator_timeout", "message": "Check Illustrator before retrying."}
    if isinstance(exc, OSError):
        return {"code": "io_error", "message": exc.strerror or "I/O error."}
    if isinstance(exc, ValueError):
        return {"code": "validation_failed", "message": str(exc)[:300]}
    return {"code": "processing_failed", "message": type(exc).__name__}


def process_one(path, *, mode="auto", preview=False, scan_text=False, reference=None,
                fonts=(), output_dir=None):
    """No caller needs to parse display strings or guess paths from a directory listing."""
    path = Path(path).absolute()
    result = dict(input=str(path), status="error", steps=[], outputs={}, warnings=[], checks=[])
    outputs, warnings = result["outputs"], result["warnings"]
    try:
        info = result["inspection"] = inspect_file(path)
        native = info["illustrator_data"]
        indexed = info["rgb_candidates"] > 0
        if info["protected"]:
            raise Problem("protected", "Signed or form-bearing document. Use an unsigned artwork copy.")
        if mode not in MODES or (scan_text and (not preview or mode == "rgb")):
            raise Problem("invalid_arguments", "Invalid mode or scan option.")
        if mode == "rgb" and (reference or fonts):
            raise Problem("invalid_arguments", "Text options cannot be used in RGB mode.")
        if reference and not Path(reference).is_file():
            raise Problem("reference_missing", "Reference PDF not found.")
        if info["unsupported_images"]:
            raise Problem("unsupported_palette", info["palette_issues"][0]["reason"])
        if info["indexed_by_bits"].get("8"):
            warnings.append("eight_bit_indexed_preserved")
        if native and info["indexed_images"]:
            warnings.append("native_palette_not_rewritten")
        if mode == "rgb" and (native or path.suffix.lower() == ".ai"):
            raise Problem("native_artwork", "For RGB conversion use the original non-Illustrator PDF.")
        wants_text = mode in ("text", "both") or scan_text or (
            mode == "auto" and bool(info["outline_hints"] or reference or fonts))
        if wants_text and info["pages"] != 1:
            if mode != "auto" or scan_text or reference or fonts:
                raise Problem("text_requires_single_page", "Text recovery requires one page.")
            warnings.append("multipage_text_not_checked")
            wants_text = False
        if indexed and not native:
            if mode == "text" or path.suffix.lower() != ".pdf":
                raise Problem("rgb_first", "Use both on an original PDF to convert RGB before opening Illustrator.")
            result["steps"].append("rgb")
        if wants_text:
            result["steps"].append("text")
            if sys.platform != "darwin":
                warnings.append("text_requires_macos")
        if preview and not scan_text:
            result["status"] = "inspected"
            return result
        if not result["steps"]:
            result["status"] = "unchanged"
            return result
        directory = Path(output_dir).absolute() if output_dir else path.parent
        if not preview and directory.exists() and not directory.is_dir():
            raise Problem("invalid_output_dir", "Output path must be a directory.")
        with tempfile.TemporaryDirectory(prefix="figure-inspect-") as temp:
            source = path
            if "rgb" in result["steps"]:
                from repair import convert
                source, count = convert(path, Path(temp) if preview else directory)
                if source is None or count != info["rgb_candidates"]:
                    raise Problem("input_changed", "Input changed since inspection.")
                if not preview:
                    result["converted_images"] = count
                    outputs["rgb_pdf"] = str(source)
                    result["checks"].append("rgb_roundtrip")
            if wants_text:
                if sys.platform != "darwin":
                    raise Problem("text_unavailable", "Use macOS with desktop Illustrator for text recovery.")
                from text_repair import restore_details
                details, _, dest = restore_details(
                    source, Path(reference) if reference else None, fonts,
                    preview=preview, output_dir=directory)
                result["text"] = details
                if details["check_micro_sign"]:
                    warnings.append("check_micro_sign")
                if details["truncated"]:
                    warnings.append("scan_limits_reached")
                if details["missing_fonts"]:
                    warnings.append("fonts_missing")
                if details["matched"] < details["candidates"]:
                    warnings.append("unresolved_candidates")
                if not preview:
                    outputs["review"] = str(dest/"review.txt")
                    if details["restored"]:
                        outputs.update(ai=str(dest/"editable.ai"), pdf=str(dest/"editable.pdf"))
                        result["checks"].append("ai_pdf_reopened_and_outlines_verified")
        changed = any(key in outputs for key in ("rgb_pdf", "ai"))
        result["status"] = "inspected" if preview else ("repaired" if changed else "unchanged")
    except Exception as exc:
        result["error"] = error_data(exc)
        if outputs:
            result["status"] = "partial"
    return result


def batch(files, **options):
    results = [process_one(path, **options) for path in files]
    return {"schema_version": VERSION, "command": "inspect" if options.get("preview") else "repair",
            "ok": all("error" not in r for r in results),
            "summary": dict(Counter(r["status"] for r in results)), "results": results}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Problem("invalid_arguments", message)


def main(argv=None):
    parser = Parser(description="Local Illustrator PDF repair. Prints one JSON document.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor", help="Check runtime and dependencies without starting Illustrator")
    for name in ("inspect", "repair"):
        cmd = commands.add_parser(name, help="Inspect inputs" if name == "inspect" else "Write verified copies")
        cmd.add_argument("files", nargs="+", type=Path)
        cmd.add_argument("--mode", choices=MODES, default="auto")
        cmd.add_argument("--reference", type=Path, help="Earlier single-page PDF for one input")
        cmd.add_argument("--font", action="append", default=[], help="Preferred PostScript font name")
        if name == "inspect":
            cmd.add_argument("--scan-text", action="store_true", help="Use Illustrator on temporary copies")
        else:
            cmd.add_argument("--output-dir", type=Path, help="Default: next to each input")
            cmd.add_argument("--dry-run", action="store_true", help="Plan only. No Illustrator or output")
    try:
        args = parser.parse_args(argv)
        if args.command == "doctor":
            data = doctor()
        else:
            if args.reference and len(args.files) != 1:
                parser.error("--reference is scoped to a single input")
            data = batch(args.files, mode=args.mode, preview=args.command == "inspect" or args.dry_run,
                         scan_text=getattr(args, "scan_text", False), reference=args.reference,
                         fonts=args.font, output_dir=getattr(args, "output_dir", None))
        code = 0 if data["ok"] else 1
    except Problem as exc:
        data = {"schema_version": VERSION, "ok": False, "error": error_data(exc)}
        code = 2
    print(json.dumps(data, ensure_ascii=False, allow_nan=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
