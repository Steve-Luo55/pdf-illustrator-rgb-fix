"""Expand low-bit RGB palettes in scientific PDFs before opening them in Illustrator."""
from pathlib import Path
import io
import struct
import sys
import zlib

from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject, NumberObject
import pypdf.generic._base as base

# Keep the original Matplotlib MediaBox precision.
base.FLOAT_WRITE_PRECISION = 14

def require(ok, message):
    if not ok:
        raise ValueError(message)

def images(pages):
    seen = set()
    def visit(resources):
        if not resources:
            return
        res = resources.get_object()
        if "/XObject" not in res:
            return
        for key in res["/XObject"]:
            obj = res["/XObject"][key]
            identity = id(obj)
            if identity in seen:
                continue
            seen.add(identity)
            if obj.get("/Subtype") == "/Form":
                yield from visit(obj.get("/Resources"))
            elif obj.get("/Subtype") == "/Image":
                yield obj
    for page in pages:
        yield from visit(page.get("/Resources"))

def is_target(obj):
    if "/ColorSpace" not in obj or obj.get("/BitsPerComponent") not in (1, 2, 4):
        return False
    cs = obj["/ColorSpace"]
    return isinstance(cs, list) and len(cs) == 4 and cs[0] == "/Indexed"

def png_chunk(name, data):
    return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))

def palette_parameters(obj):
    """Reject unsupported palette encodings before proposing a conversion."""
    cs = obj["/ColorSpace"]
    w, h, bits = obj["/Width"], obj["/Height"], obj["/BitsPerComponent"]
    require(w > 0 and h > 0 and w * h <= 89_000_000, "图像尺寸异常或超出本工具的处理范围")
    require(cs[1] == "/DeviceRGB", "含非 RGB 索引色，已停止转换")
    require(not any(x in obj for x in ("/Mask","/Decode","/Alternates","/F")), "含特殊颜色映射或掩模，已停止转换")
    require(obj.get("/Filter") in ("/FlateDecode", None), "图像压缩方式不受支持")
    lut = cs[3].get_object()
    if hasattr(lut,"get_data"):
        lut = lut.get_data()
    elif isinstance(lut, str):
        lut = lut.original_bytes
    lut = bytes(lut)
    highest = int(cs[2])
    require(0 <= highest < 2**bits and len(lut) == (highest + 1) * 3, "调色板长度异常")
    parms = obj["/DecodeParms"] if "/DecodeParms" in obj else {}
    require(isinstance(parms, dict), "无法解析图像参数")
    predictor = parms.get("/Predictor", 1)
    if predictor != 1:
        require(predictor in range(10, 16) and obj.get("/Filter") == "/FlateDecode",
                "不支持该 PDF 的预测器参数")
        require(parms.get("/Columns", 1) == w and parms.get("/Colors", 1) == 1
                and parms.get("/BitsPerComponent", 8) == bits, "图像行参数异常")
    return w, h, bits, lut, highest, predictor

def expand(obj):
    w, h, bits, lut, highest, predictor = palette_parameters(obj)
    if predictor != 1:
        # Decode packed PNG scanlines with libpng/Pillow, avoiding a wrong
        # filter stride in some PDF readers for sub-byte indexed pixels.
        header = struct.pack(">IIBBBBB", w, h, bits, 3, 0, 0, 0)
        buf = (b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", header) + png_chunk(b"PLTE", lut)
               + png_chunk(b"IDAT", obj._data) + png_chunk(b"IEND", b""))
        indexed = Image.open(io.BytesIO(buf))
        indexed.load()
    else:
        raw = obj.get_data()
        require(len(raw) == h * ((w*bits+7)//8), "图像行长度异常")
        indexed = Image.frombytes("P", (w,h), raw, "raw", "P;" + str(bits))
        indexed.putpalette(lut)
    require(indexed.mode == "P" and indexed.getextrema()[1] <= highest, "存在调色板范围外的像素")
    return indexed.convert("RGB").tobytes()

def mask(obj):
    if "/SMask" not in obj:
        return None
    return obj["/SMask"]._data

def check(src, blob):
    result = PdfReader(blob, strict=True)
    require(len(src.pages) == len(result.pages), "页数校验失败")
    for old, new in zip(src.pages, result.pages):
        a, b = old.get_contents(), new.get_contents()
        require((a is None and b is None) or (a is not None and b is not None and a.get_data() == b.get_data()), "页面绘制指令校验失败")
    for before, after in zip(images(src.pages), images(result.pages), strict=True):
        require((before["/Width"], before["/Height"], mask(before)) ==
                (after["/Width"], after["/Height"], mask(after)), "尺寸或透明蒙版校验失败")
        if is_target(before):
            require(after["/ColorSpace"] == "/DeviceRGB" and after["/BitsPerComponent"] == 8 and
                    after.get_data() == expand(before), "RGB 像素校验失败")
        else:
            require(before._data == after._data, "其他图像校验失败")

def save_copy(path, blob):
    for n in range(1, 10001):
        suffix = "" if n == 1 else f"_{n}"
        target = path.with_name(path.stem + "_AI_RGB" + suffix + ".pdf")
        try:
            output = target.open("xb")
        except FileExistsError:
            continue
        try:
            with output:
                output.write(blob.getbuffer())
        except Exception:
            target.unlink(missing_ok=True)
            raise
        return target
    raise ValueError("同名副本过多")

def convert(path, output_dir=None):
    """Return (new file, image count) only after round-trip validation."""
    require(path.suffix.lower() == ".pdf" and path.is_file(), "请选取原始 PDF 文件")
    src = PdfReader(path)
    require(not src.is_encrypted, "加密文件未处理")
    root = src.root_object
    require("/Perms" not in root and "/AcroForm" not in root, "含签名或表单的 PDF 未处理")
    require(not any("/PieceInfo" in page and "/Illustrator" in page["/PieceInfo"] for page in src.pages),
            "含 Illustrator 私有编辑数据，请选取最初导出的 PDF")
    if not any(is_target(o) for o in images(src.pages)):
        return None, 0
    writer = PdfWriter(clone_from=src)
    writer.pdf_header = src.pdf_header
    count = 0
    for obj in images(writer.pages):
        if not is_target(obj):
            continue
        rgb = expand(obj)
        obj[NameObject("/ColorSpace")] = NameObject("/DeviceRGB")
        obj[NameObject("/BitsPerComponent")] = NumberObject(8)
        obj.pop("/DecodeParms", None)
        if obj.get("/Filter") == "/FlateDecode":
            obj._data = zlib.compress(rgb, 9)
            obj.decoded_self = None
        else:
            obj.set_data(rgb)
        count += 1
    require(count > 0, "未找到可以安全处理的图像")
    blob = io.BytesIO()
    writer.write(blob)
    blob.seek(0)
    check(src, blob)
    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        path = output_dir / path.name
    return save_copy(path, blob), count

def process(path):
    target, count = convert(path)
    if target is None:
        return "未发现 1、2 或 4 位索引色图像，未生成副本"
    return f"已转换 {count} 张图像，生成 {target.name}"

def main(args):
    for arg in args:
        path = Path(arg)
        try:
            summary = process(path)
        except PermissionError:
            summary = "没有读写权限，请将原始 PDF 复制到可写文件夹后重试"
        except Exception as exc:
            summary = "未生成副本。" + str(exc)[:160]
        print(f"{path.name}  →  {summary}", flush=True)

if __name__ == "__main__":
    main(sys.argv[1:])
