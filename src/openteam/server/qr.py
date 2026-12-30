"""A QR code for the pairing link: byte mode, versions 1 to 10, error correction level M. Returns rows of booleans."""
from __future__ import annotations

# version: (error correction bytes per block, blocks, data bytes per block, blocks that hold one byte more)
BLOCKS = {1: (10, 1, 16, 0), 2: (16, 1, 28, 0), 3: (26, 1, 44, 0), 4: (18, 2, 32, 0), 5: (24, 2, 43, 0), 6: (16, 4, 27, 0),
          7: (18, 4, 31, 0), 8: (22, 2, 38, 2), 9: (22, 3, 36, 2), 10: (26, 4, 43, 1)}
CENTRES = {1: (), 2: (6, 18), 3: (6, 22), 4: (6, 26), 5: (6, 30), 6: (6, 34), 7: (6, 22, 38), 8: (6, 24, 42), 9: (6, 26, 46),
           10: (6, 28, 50)}
MASKS = (lambda x, y: (x + y) % 2, lambda x, y: y % 2, lambda x, y: x % 3, lambda x, y: (x + y) % 3,
         lambda x, y: (y // 2 + x // 3) % 2, lambda x, y: x * y % 2 + x * y % 3, lambda x, y: (x * y % 2 + x * y % 3) % 2,
         lambda x, y: ((x + y) % 2 + x * y % 3) % 2)


def _times(a: int, b: int) -> int:
    """Product in GF(256) with the polynomial of the standard."""
    out = 0
    for bit in range(7, -1, -1):
        out = (out << 1) ^ ((out >> 7) * 0x11D)
        out ^= (b >> bit & 1) * a
    return out


def _check_bytes(data: list[int], count: int) -> list[int]:
    """Reed-Solomon: the remainder of the data divided by the generator polynomial."""
    divisor, root = [0] * (count - 1) + [1], 1
    for _ in range(count):
        for i in range(count):
            divisor[i] = _times(divisor[i], root) ^ (divisor[i + 1] if i + 1 < count else 0)
        root = _times(root, 2)
    rest = [0] * count
    for byte in data:
        factor = byte ^ rest.pop(0)
        rest.append(0)
        rest = [r ^ _times(d, factor) for r, d in zip(rest, divisor)]
    return rest


def _codewords(data: bytes, version: int) -> list[int]:
    extra, short, size, long = BLOCKS[version]
    room = short * size + long * (size + 1)
    bits = "0100" + format(len(data), f"0{16 if version > 9 else 8}b") + "".join(format(b, "08b") for b in data)
    bits += "0" * min(4, room * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    words = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    words += [(0xEC, 0x11)[i % 2] for i in range(room - len(words))]
    blocks, at = [], 0
    for number in range(short + long):
        length = size + (number >= short)
        blocks.append(words[at:at + length])
        at += length
    checks = [_check_bytes(block, extra) for block in blocks]
    return [b[i] for i in range(size + 1) for b in blocks if i < len(b)] + [c[i] for i in range(extra) for c in checks]


def _bch(value: int, generator: int, bits: int) -> int:
    rest = value
    for _ in range(bits):
        rest = (rest << 1) ^ ((rest >> (bits - 1)) * generator)
    return value << bits | rest


def encode(text: str) -> list[list[bool]]:
    data = text.encode()
    for version, (_, short, size, long) in BLOCKS.items():
        if 4 + (16 if version > 9 else 8) + 8 * len(data) <= 8 * (short * size + long * (size + 1)):
            break
    else:
        raise ValueError("too long for this QR code")
    side = 17 + 4 * version
    grid = [[False] * side for _ in range(side)]
    fixed = [[False] * side for _ in range(side)]     # patterns that carry no data and are not masked

    def put(x, y, dark):
        grid[y][x], fixed[y][x] = bool(dark), True

    for i in range(side):                               # timing
        put(6, i, i % 2 == 0)
        put(i, 6, i % 2 == 0)
    for cx, cy in ((3, 3), (side - 4, 3), (3, side - 4)):   # finders with their white border
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                if 0 <= cx + dx < side and 0 <= cy + dy < side:
                    put(cx + dx, cy + dy, max(abs(dx), abs(dy)) not in (2, 4))
    last = len(CENTRES[version]) - 1
    for i, cy in enumerate(CENTRES[version]):
        for j, cx in enumerate(CENTRES[version]):
            if (i, j) not in ((0, 0), (0, last), (last, 0)):
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        put(cx + dx, cy + dy, max(abs(dx), abs(dy)) != 1)
    if version >= 7:
        bits = _bch(version, 0x1F25, 12)
        for i in range(18):
            put(side - 11 + i % 3, i // 3, bits >> i & 1)
            put(i // 3, side - 11 + i % 3, bits >> i & 1)

    def formats(mask):
        bits = _bch(mask, 0x537, 10) ^ 0x5412             # level M is 00, so the mask is all the data
        first = [(8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8), (7, 8), *((14 - i, 8) for i in range(9, 15))]
        second = [*((side - 1 - i, 8) for i in range(8)), *((8, side - 15 + i) for i in range(8, 15))]
        for i in range(15):
            put(*first[i], bits >> i & 1)
            put(*second[i], bits >> i & 1)
        put(8, side - 8, True)

    formats(0)                                            # keeps the places free
    stream = [word >> (7 - i) & 1 for word in _codewords(data, version) for i in range(8)]
    at, upward = 0, True
    for right in range(side - 1, 0, -2):                  # two columns at a time, up and down, skipping the timing column
        right -= right <= 6
        for y in (range(side - 1, -1, -1) if upward else range(side)):
            for x in (right, right - 1):
                if not fixed[y][x]:
                    grid[y][x] = bool(at < len(stream) and stream[at])
                    at += 1
        upward = not upward

    def masked(mask):
        formats(mask)
        return [[cell ^ (not fixed[y][x] and MASKS[mask](x, y) == 0) for x, cell in enumerate(row)] for y, row in enumerate(grid)]

    return min((masked(m) for m in range(8)), key=_penalty)


def _penalty(rows: list[list[bool]]) -> int:
    """The four rules of the standard: a mask with fewer patterns that confuse a camera scores lower."""
    side, total = len(rows), 0
    lines = ["".join("1" if c else "0" for c in line) for line in [*rows, *zip(*rows)]]
    for line in lines:
        run = 1
        for a, b in zip(line, line[1:] + " "):
            if a == b:
                run += 1
                continue
            total += run - 2 if run >= 5 else 0
            run = 1
        padded = f"0000{line}0000"
        total += 40 * sum(padded.startswith(p, i) for i in range(len(padded)) for p in ("10111010000", "00001011101"))
    total += 3 * sum(rows[y][x] == rows[y][x + 1] == rows[y + 1][x] == rows[y + 1][x + 1] for y in range(side - 1) for x in range(side - 1))
    dark = sum(map(sum, rows)) * 100 / side ** 2
    return total + 10 * int(abs(dark - 50) // 5)
