"""Read the local Forever zhTW creature cache."""
import hashlib
import os
import struct


def _text(data, pos, size):
    end = pos + size
    if not size:
        return "", pos
    if end > len(data) or data[end - 1] != 0 or b"\0" in data[pos:end - 1]:
        raise ValueError("invalid creature text length or terminator")
    value = data[pos:end - 1].decode("utf-8")
    if any(c in value for c in "\r\n\t"):
        raise ValueError("control character in creature text")
    return value, end


def _creature(record):
    # The 117 useful bits occupy 15 bytes, most significant bit first.
    if len(record) < 15:
        raise ValueError("truncated creature header")
    packed = int.from_bytes(record[:15], "big")
    lengths = []
    remaining = 120
    for width in (11, 11, 6, 1) + (11,) * 8:
        remaining -= width
        lengths.append((packed >> remaining) & ((1 << width) - 1))
    pos = 15
    names = []
    for size in lengths[4:]:  # four pairs of Name / NameAlt
        value, pos = _text(record, pos, size)
        names.append(value)
    # Flags, type, family, rank and proxies precede the model list.
    displays, = struct.unpack_from("<I", record, pos + 26)
    # Count + total probability, 12 bytes per display, then two multipliers.
    counts_pos = pos + 26 + 8 + 12 * displays + 8
    items, currencies = struct.unpack_from("<II", record, counts_pos)
    pos = counts_pos + 8 + 32  # eight remaining fixed 32-bit fields
    title, pos = _text(record, pos, lengths[0])
    for size in lengths[1:3]:  # alternate title and cursor, never display titles
        _, pos = _text(record, pos, size)
    if pos + 4 * (items + currencies) != len(record) or not names[0]:
        raise ValueError("invalid creature record size or primary name")
    return names[0], title


def parse(data):
    """Decode the tested Forever build, accepting only complete zhTW cache files."""
    if (len(data) < 32 or data[:4] != b"BOMW" or data[8:12] != b"WThz"
            or struct.unpack_from("<I", data, 4)[0] != 0x115e3):
        raise ValueError("unsupported creature cache header")
    entries = {}
    pos = 24
    while pos + 8 <= len(data):
        npc_id, size = struct.unpack_from("<II", data, pos)
        pos += 8
        if not npc_id and not size and pos == len(data):
            return entries
        if not npc_id or npc_id in entries or not size or pos + size > len(data):
            raise ValueError("invalid creature entry ID or length")
        try:
            entries[npc_id] = _creature(data[pos:pos + size])
        except (struct.error, ValueError) as exc:
            raise ValueError("invalid creature %d: %s" % (npc_id, exc)) from exc
        pos += size
    raise ValueError("missing creature cache terminator")


def game_root(toc):
    addons = os.path.dirname(os.path.dirname(os.path.abspath(toc)))
    interface = os.path.dirname(addons)
    if os.path.basename(addons).lower() == "addons" and os.path.basename(interface).lower() == "interface":
        return os.path.dirname(interface)
    return None


def load(toc):
    # Resolve relative to this TOC so isolated builds never consult a different install.
    game = game_root(toc)
    if game is None:
        return {}, "unavailable", ""
    path = os.path.join(game, "Cache", "WDB", "zhTW", "creaturecache.wdb")
    try:
        with open(path, "rb") as source:
            data = source.read()
        return parse(data), hashlib.sha256(data).hexdigest(), ""
    except (OSError, ValueError) as exc:
        return {}, "unavailable", str(exc)
