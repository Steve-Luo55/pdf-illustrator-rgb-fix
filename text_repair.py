"""Restore exact font outlines from one-page, PDF-compatible Illustrator artwork."""
import argparse
from collections import defaultdict
from dataclasses import dataclass
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import uuid

from pypdf import PdfReader

LETTERS = "".join(map(chr, range(32, 127))) + "µ−≥≤×±°αβγΔδεθλπσΩ⁻²³·–—≈∞÷"
BRIDGE = """on run argv
    set runner to POSIX file (item 1 of argv)
    with timeout of 600 seconds
        tell application id "com.adobe.illustrator" to do javascript file runner
    end timeout
end run
"""


def require(condition, message):
    if not condition:
        raise ValueError(message)


def parse(data):
    """Normalize duplicate closing vertices introduced by PDF import."""
    paths = []
    if not data:
        return ()
    for row in data.split(";"):
        values = [float(v) for v in row.split(",")]
        require(len(values) % 6 == 0, "轮廓数据不完整")
        points = [tuple(values[i:i+6]) for i in range(0, len(values), 6)]
        if len(points) > 2 and max(abs(points[0][i]-points[-1][i]) for i in (0, 1)) < .0008:
            points[0] = points[0][:2] + points[-1][2:4] + points[0][4:]
            points.pop()
        paths.append(tuple(points))
    return tuple(paths)


def extents(paths):
    pts = [p for path in paths for p in path]
    x = [p[0] for p in pts]
    y = [p[1] for p in pts]
    return min(x), min(y), max(x), max(y)


def signature(paths):
    return tuple(map(len, paths))


def same_shape(actual, model, scale=1, dx=0, dy=0, tol=.006):
    """Check winding, every vertex and both handles, allowing a cyclic start."""
    if signature(actual) != signature(model):
        return False
    shifts = (dx, dy) * 3
    for a, b in zip(actual, model):
        def matches(i, j):
            return all(abs(x - scale*y - d) <= tol for x, y, d in zip(a[i], b[j], shifts))
        if not any(matches(0, k) and all(matches(i, (k+i) % len(b)) for i in range(1, len(a)))
                   for k in range(len(b))):
            return False
    return True


def align(actual, model, resize):
    x, y, x1, y1 = extents(actual)
    u, v, u1, v1 = extents(model)
    span = max(u1-u, v1-v)
    if span < .01:
        return None
    scale = max(x1-x, y1-y) / span if resize else 1
    dx, dy = x-u*scale, y-v*scale
    if same_shape(actual, model, scale, dx, dy):
        return scale, dx, dy
    return None


@dataclass
class Glyph:
    char: str
    width: float
    paths: tuple


def recognize(paths, glyphs):
    """Read Illustrator's right-to-left contour order, infer spaces from advances."""
    if " " not in glyphs or glyphs[" "].width <= 0:
        return []
    space = glyphs[" "].width
    index = defaultdict(list)
    for glyph in glyphs.values():
        if glyph.paths:
            index[len(glyph.paths[0])].append(glyph)
    # Keep alternative readings until the entire line has matched. Never guess
    # when shape aliases or combinatorial ambiguity remain.
    stack = [(0, "", None, None, None)]
    solutions = []
    steps = 0
    while stack:
        steps += 1
        if steps > 4000:
            return []
        pos, suffix, size, base, right = stack.pop()
        if pos == len(paths):
            if len(suffix.strip()) < 2 or not any(c.isalnum() for c in suffix):
                continue
            pen, model = 0, []
            for c in reversed(suffix):
                glyph = glyphs[c]
                pen -= glyph.width
                for path in glyph.paths:
                    model.append([tuple(v + (pen if j % 2 == 0 else 0)
                                        for j, v in enumerate(point)) for point in path])
            fit = align(paths, model, True)
            if fit:
                solutions.append((suffix, round(64*fit[0], 5)))
            continue
        for glyph in index[len(paths[pos])]:
            end = pos + len(glyph.paths)
            fragment = paths[pos:end]
            if signature(fragment) != signature(glyph.paths):
                continue
            fit = align(fragment, glyph.paths, True)
            if not fit:
                continue
            scale, x, y = fit
            pt = scale * 64
            if not 1 <= pt <= 512:
                continue
            origin, baseline = x + 100*scale, y + 200*scale
            spaces = 0
            if size is not None:
                if abs(size-pt) > .015 or abs(base-baseline) > .015:
                    continue
                gap = (right-origin)/scale - glyph.width
                spaces = round(gap/space)
                if not 0 <= spaces <= 6 or abs(gap-spaces*space)*scale > .018:
                    continue
            stack.append((end, glyph.char + " "*spaces + suffix, pt, baseline, origin))
    return solutions


def prepare(target, reference=None, fonts=()):
    require(target.suffix.lower() in (".pdf", ".ai"), "请选择 PDF 或兼容 PDF 的 AI 文件")
    reader = PdfReader(target)
    require(not reader.is_encrypted and len(reader.pages) == 1, "仅处理未加密的单页文件")
    require(not set(reader.root_object).intersection(("/Perms", "/AcroForm")), "含签名或表单，未处理")
    page = reader.pages[0]
    # Check nested image resources before Illustrator gets a chance to
    # misread a palette. Existing Illustrator files use native private art.
    if "/PieceInfo" not in page or "/Illustrator" not in page["/PieceInfo"]:
        from repair import images, is_target
        require(not any(is_target(obj) for obj in images(reader.pages)),
                "该文件含低位索引色图像。先用「图片变色」转换，再选择 _AI_RGB.pdf。")
    names, refs = [], []

    def name(font):
        return re.sub(r"^[A-Z]{6}\+", "", str(font.get("/BaseFont", "")).lstrip("/"))

    def include(n):
        if n and n not in names:
            names.append(n)
    for n in fonts:
        include(n)
    if reference:
        src = PdfReader(reference)
        require(not src.is_encrypted and len(src.pages) == 1, "参照 PDF 需未加密且仅含一页")
        def visit(t, cm, tm, f, size):
            s = t.strip()
            if not f or not 1 <= len(s) <= 256 or not s.isprintable() or "\ufffd" in s:
                return
            pt = abs(size) * ((tm[0]*cm[0]+tm[1]*cm[2])**2 + (tm[0]*cm[1]+tm[1]*cm[3])**2)**.5
            n = name(f)
            if n and 1 <= pt <= 512:
                include(n)
                refs.append(dict(text=s, size=pt, font=n))
        src.pages[0].extract_text(visitor_text=visit)
        require(refs, "参照文件没有可用的文本，请改用无参照模式")
    res = page["/Resources"]
    if "/Font" in res:
        for f in res["/Font"].values():
            include(name(f.get_object()))
    for n in ("ArialMT", "Arial-BoldMT"):
        include(n)
    return dict(input="target"+target.suffix.lower(), fonts=names[:10], letters=LETTERS,
                refs=refs[:800], truncated=len(names)>10 or len(refs)>800)


def plan(lines, cfg, *, decisions=None):
    glyphs, refs, items, jobs, notes = defaultdict(dict), defaultdict(list), {}, [], []
    if cfg.get("truncated"):
        notes.append("仅尝试前 10 种字体及前 800 个参照片段。")
    for row in lines:
        kind = row[0]
        if kind == "O":
            items[row[1]] = (row[2], row[3], parse(row[4]))
        if kind == "L":
            char = cfg["letters"][int(row[2])]
            glyphs[cfg["fonts"][int(row[1])]][char] = Glyph(char, float(row[3]), parse(row[4]))
        if kind == "R":
            model = parse(row[4])
            refs[signature(model)].append((cfg["refs"][int(row[2])], model))
        if kind == "Missing":
            notes.append("本机缺少字体 "+row[1])
    for key, (x, y, actual) in items.items():
        at = f"{key}  左 {float(x):.1f} pt，上 {float(y):.1f} pt"
        candidates = {(ref['text'], ref['size'], ref['font']) for ref, model in refs[signature(actual)]
                      if align(actual, model, False)}
        from_reference = bool(candidates)
        source = "参照原文"
        if not candidates:
            source = "字形匹配"
            candidates = {(text, size, font) for font, bank in glyphs.items()
                          for text, size in recognize(actual, bank)}
        if len(candidates) != 1:
            if decisions is not None:
                decisions[key] = "ambiguous" if candidates else "unmatched"
            notes.append(f"保留轮廓  {at}  " + ("存在多种读法" if candidates else "未完整匹配"))
            continue
        text, size, font = candidates.pop()
        if decisions is not None:
            decisions[key] = "reference" if from_reference else "glyph"
        jobs.append(dict(key=key, text=text, size=size, font=font))
        notes.append(f"{source}  {at}  {font} {size:.3f} pt  {text}")
        if not from_reference and "µ" in text:
            notes.append("    请核对单位。µ 和 μ 可能同形，此处采用微符号 µ。")
    return jobs, notes, items


def illustrator(folder, cfg):
    script = folder / "run.jsx"
    data = json.dumps(cfg, ensure_ascii=True, allow_nan=False)
    bridge = Path(__file__).with_name("illustrator.jsx").read_text(encoding="utf-8")
    script.write_text("(function(){var settings="+data+";\n"+bridge+"\n})();", encoding="utf-8")
    log = folder / "result.txt"
    log.unlink(missing_ok=True)
    run = subprocess.run(["/usr/bin/osascript", "-e", BRIDGE, str(script)],
                         capture_output=True, text=True, timeout=630)
    require(not run.returncode, run.stderr.strip()[:350] or "Illustrator 调用失败")
    rows = log.read_text(encoding="utf-8-sig").splitlines()
    require(rows and rows[-1] == "OK", rows[-1] if rows else "未收到 Illustrator 的结果")
    return [r.split("\t") for r in rows[:-1]]


def verify(rows, scan, jobs, items):
    counts = [int(v) for v in scan[0][1:]]
    after = [counts[0]+len(jobs), *counts[1:]]
    require([[int(v) for v in r[1:]] for r in rows if r[0]=="Info"] == [counts, after, after],
            "文字或图像数量校验失败")
    for job in jobs:
        key = job["key"]
        for tag in ("Before", "AI", "PDF"):
            runs = [r for r in rows if r[:2] == [tag, key]]
            require(len(runs) == 1 and same_shape(items[key][2], parse(runs[0][2])),
                    f"轮廓复核失败 {tag} {key}，未交付未经验证的结果")


def write_results(target, folder, jobs, notes):
    summary = f"已恢复 {len(jobs)} 处文字。" if jobs else "没有可完整匹配的轮廓，已保留原件。"
    report = [summary, "坐标从画板左上角起算。仅列出通过初筛的候选对象。",
              "请核对负号、单位、上下标、字间距和字体。", "", *notes]
    (folder/"review.txt").write_text("\n".join(report)+"\n", encoding="utf-8")
    for n in range(1, 10001):
        dest = target.with_name(target.stem+"_editable"+(f"_{n}" if n>1 else ""))
        try:
            dest.mkdir()
            break
        except FileExistsError:
            continue
    else:
        raise ValueError("同名结果目录过多")
    files = ["review.txt"] + (["editable.ai", "editable.pdf"] if jobs else [])
    for f in files:
        with (dest/f).open("xb") as out, (folder/f).open("rb") as src:
            shutil.copyfileobj(src, out)
    return summary, dest


def save_results(target, folder, jobs, notes):
    summary, dest = write_results(target, folder, jobs, notes)
    return summary+"\n"+str(dest)


def restore_details(target, reference=None, fonts=(), *, preview=False, output_dir=None):
    """Use the same inspection and verification for GUI and automated clients."""
    require(sys.platform=="darwin", "文字恢复需在装有 Illustrator 的 macOS 上运行")
    target = target.absolute()
    cfg = prepare(target, reference, fonts)
    with tempfile.TemporaryDirectory(prefix="ai-glyph-", dir="/private/tmp") as tmp:
        folder = Path(tmp)
        shutil.copyfile(target, folder/cfg["input"])
        scan = illustrator(folder, cfg)
        decisions = {}
        jobs, notes, items = plan(scan, cfg, decisions=decisions)
        details = dict(
            candidates=len(items), matched=len(jobs), restored=0,
            matches={kind: list(decisions.values()).count(kind)
                     for kind in ("reference", "glyph", "ambiguous", "unmatched")},
            missing_fonts=[r[1] for r in scan if r[0] == "Missing"],
            truncated=cfg["truncated"],
            check_micro_sign=any(decisions[j["key"]] == "glyph" and "µ" in j["text"] for j in jobs),
        )
        if preview:
            return details, None, None
        if jobs:
            rows = illustrator(folder, dict(input=cfg["input"], jobs=jobs, marker="Text-"+uuid.uuid4().hex[:8]+"-"))
            verify(rows, scan, jobs, items)
            details["restored"] = len(jobs)
        if output_dir is not None:
            output_dir.mkdir(parents=True, exist_ok=True)
            target = output_dir / target.name
        summary, dest = write_results(target, folder, jobs, notes)
        return details, summary, dest


def restore(target, reference=None, fonts=()):
    _, summary, dest = restore_details(target, reference, fonts)
    return summary+"\n"+str(dest)


def main():
    ap = argparse.ArgumentParser(description="还原 Illustrator 文字轮廓，原件保持不变")
    ap.add_argument("target", type=Path)
    ap.add_argument("--reference", type=Path, help="可选，含可编辑文字的早期单页 PDF")
    ap.add_argument("--font", action="append", default=[], help="优先尝试的本机字体 PostScript 名称，可重复指定")
    args = ap.parse_args()
    try:
        print(restore(args.target, args.reference, args.font))
    except Exception as exc:
        ap.exit(1, "无法完成文字修复。"+str(exc)[:450]+"\n")


if __name__ == "__main__":
    # In isolated mode the bundled sibling module is not on sys.path.
    if sys.flags.isolated:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
    main()
