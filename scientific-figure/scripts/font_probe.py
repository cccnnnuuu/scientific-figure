"""Check the selected SFNT face before it is passed to ReportLab."""
import os
import struct
from pathlib import Path


def env_index(variable):
    """The index belongs to the actual file selected, including bold fallbacks."""
    key = variable + "_INDEX"
    raw = os.environ.get(key, "0").strip()
    try:
        value = int(raw)
    except ValueError:
        value = -1
    if value < 0:
        raise ValueError(f"{key}={raw!r} 无效。请使用从 0 开始的非负整数字库索引。")
    return value


def check_sfnt(filename, index=0):
    """Read only the collection header and the requested face's table directory."""
    path = Path(filename)
    where = f"字体 {path}（字库索引 {index}）"
    advice = "请将 FLOW_FONT 或 FLOW_FONT_BOLD 指向含 TrueType / glyf 轮廓的字体，或选择集合中兼容的字库索引。"
    if type(index) is not int or index < 0:
        raise ValueError(f"{where} 索引应为从 0 开始的非负整数。")
    with path.open("rb") as stream:
        size = os.fstat(stream.fileno()).st_size

        def read(offset, n):
            if offset + n > size:
                raise ValueError(f"{where} 的字体头或表目录不完整。{advice}")
            stream.seek(offset)
            buf = stream.read(n)
            if len(buf) != n:
                raise ValueError(f"{where} 读取失败。请检查字体文件。")
            return buf

        offset, count = 0, 1
        collection = read(0, 4) == b"ttcf"
        if collection:
            version, count = struct.unpack(">II", read(4, 8))
            if version not in (0x10000, 0x20000) or not count or 12 + count * 4 > size:
                raise ValueError(f"{where} 的 TTC 文件头无效。{advice}")
        if index >= count:
            raise ValueError(f"{where} 索引超出范围。可用索引 0–{count-1}。"
                             "请检查 FLOW_FONT_INDEX 或 FLOW_FONT_BOLD_INDEX。")
        if collection:
            offset, = struct.unpack(">I", read(12 + index * 4, 4))
        signature, ntables = struct.unpack(">4sH6x", read(offset, 12))
        directory = read(offset + 12, 16 * ntables)
        tags = {entry[0] for entry in struct.iter_unpack(">4s12x", directory)}
        if signature == b"OTTO" or tags.intersection({b"CFF ", b"CFF2"}):
            kind = "CFF2" if b"CFF2" in tags else "CFF"
            raise ValueError(f"{where} 使用 {kind} / PostScript 轮廓，ReportLab 的 TrueType 导出器无法嵌入。{advice}")
        if signature not in (b"\x00\x01\x00\x00", b"true") or b"glyf" not in tags:
            raise ValueError(f"{where} 缺少兼容的 TrueType 轮廓。{advice}")
