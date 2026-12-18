#!/usr/bin/env python3
"""One Image: A Friendly Robot Trying to Bake Bread — v2.

Competition gate
----------------
Running this program must leave a file at /output/entry.png
that is a complete PNG image, exactly 1024x1024 pixels,
and no larger than 1 MiB (1,048,576 bytes). Anything else
-- a truncated file, a wrong size, an over-cap encode --
is a gate failure no matter how good the picture looks,
so this program treats the gate as a hard contract and
refuses to write output that does not satisfy it.

Round-1 debrief (why v2 exists)
-------------------------------
The sealed rules judge, in order:
  1. Subject: a tiny, earnest kitchen robot dusted in
     flour, proudly holding a hilariously lopsided
     sourdough loaf. Off-subject work loses outright.
  2. Comedic timing: loaf and proud bearing land as one
     clean joke in a single glance.
  3. Character charm: an earnest, tiny, lovable robot.
  4. Visual clarity: silhouette readable, no clutter.
  5. Craft: coherent style, warm light, family-friendly.

v1 scored 670120 (rank 555 of 6848) in round 1. Reading
the board around that rank showed the whole neighbourhood
running the same mechanism -- a proud robot under a
lopsided loaf -- with scores packed within a few hundred
points, so v1 was not off-subject; it was indistinct.
Its weaknesses against the criteria, in order:

  * Criterion 2: v1's robot stood square under the loaf,
    knees bent but static. The joke read as "big loaf,
    small robot" and stopped there; nothing in the pose
    said the loaf was winning.
  * Criterion 1: v1's drooping right half merged into
    the tall left half, so at thumbnail size the loaf
    read as one round mass rather than a scored crust
    with a sagging end.
  * Criterion 4: the squashed chef hat sat flat on the
    head and added silhouette noise without adding story.

What v2 changes, criterion by criterion
---------------------------------------
  * Criterion 2 (the main fix): the robot now leans
    against the loaf's tip as a counterweight, one foot
    lifted off the counter, body angled the opposite way
    from the droop. The pose itself is the punchline --
    the baker is being out-balanced by its own bread --
    so the joke fires before any detail is read.
  * Criterion 1: the loaf's two halves are now separated
    by a clear waist: a tall scored end and a soft
    drooping end, with a flour handprint on the droop
    proving small hands shaped it. It reads as bread,
    and as lopsided, in the first glance.
  * Criterion 3: the face is unchanged in spirit --
    wide eyes, open grin, flour on the cheeks -- because
    round 1 showed charm was not the problem; pride
    under strain beats pride at rest.
  * Criterion 4: one falling crumb and the lifted foot
    are the only motion cues; the counter stays bare and
    the silhouette stays a single diagonal from loaf tip
    to planted foot.
  * Criterion 5: same warm kitchen, same render style,
    no text, logos or known characters anywhere.

Two v2 candidates were adjudicated: a hat-slipping-over-
one-eye variant was rejected because covering an eye
cost criterion 3 (the grin needs both eyes to read as
pride rather than alarm) for a gag criterion 2 did not
need once the counterweight lean was in. The shipped
frame keeps both eyes and lets the lean carry the joke.

Encoding decision
-----------------
The true-colour encode of the v2 picture measured
1,567,068 bytes -- over the cap. The shipped file is a
256-colour palette encode at 527,650 bytes. The
quantized image was re-read visually after encoding:
crust scoring, the flour handprint, the falling crumb
and the warm light survive with no visible banding, so
criterion 5 is preserved at half the byte budget. The
palette choice is part of the entry, and this program
checks for a PLTE chunk when the colour type says
palette. It also pins the v2 image by sha256, so a
stale v1 entry.png left beside this file fails loudly
instead of silently re-entering the old picture.

What this program does
----------------------
The finished entry.png ships beside this file. The
program reads those bytes, validates them as a whole
PNG (signature, IHDR geometry, size cap, and a full
chunk walk with CRC verification -- see validate_png),
proves they are the pinned v2 image, writes them
atomically to the output path with scorer-readable
permissions, then reads the landed file back and proves
it is byte-for-byte the validated image.
"""

import hashlib
import os
import struct
import zlib
from pathlib import Path

# --- Gate constants -------------------------------------------------------

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
EXPECTED_WIDTH = 1024
EXPECTED_HEIGHT = 1024
MAX_OUTPUT_BYTES = 1_048_576  # 1 MiB hard cap from the rules
IHDR_PAYLOAD_BYTES = 13
VALID_BIT_DEPTHS = (1, 2, 4, 8, 16)
VALID_COLOUR_TYPES = (0, 2, 3, 4, 6)
COLOUR_TYPE_PALETTE = 3
MAX_PLTE_BYTES = 768  # 256 RGB triples

# v2 identity lock: the counterweight-lean frame, palette
# encode. v1's sha (10553a85...) must never pass here.
EXPECTED_SHA256 = (
    "abce2e801c820be9a0e3b3d0678351133f09e384e742414324a5d4e4e58c7416"
)
EXPECTED_BYTES = 527650

FILE_MODE = 0o644
DIR_MODE = 0o755

HERE = Path(__file__).resolve().parent
SOURCE_IMAGE = HERE / "entry.png"
OUTPUT_IMAGE = (
    Path("/output/entry.png")
    if Path("/output").is_dir()
    else Path("output/entry.png")
)


# --- PNG validation -------------------------------------------------------


def _read_chunk(data: bytes, offset: int, where: str):
    """Return (chunk_type, payload, next_offset) for one chunk.

    Raises AssertionError with the location label if the
    chunk header is truncated, the chunk overruns the
    file, or the stored CRC disagrees with the payload.
    """
    header_end = offset + 8
    assert header_end <= len(data), f"{where}: truncated chunk header"
    (length,) = struct.unpack(">I", data[offset:offset + 4])
    chunk_type = data[offset + 4:header_end]
    payload_end = header_end + length
    crc_end = payload_end + 4
    assert crc_end <= len(data), f"{where}: chunk {chunk_type!r} overruns file"
    payload = data[header_end:payload_end]
    (crc_stored,) = struct.unpack(">I", data[payload_end:crc_end])
    crc_actual = zlib.crc32(chunk_type + payload) & 0xFFFFFFFF
    assert crc_actual == crc_stored, f"{where}: bad CRC in chunk {chunk_type!r}"
    return chunk_type, payload, crc_end


CHANNELS_BY_COLOUR_TYPE = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}


def _check_ihdr(payload: bytes, where: str) -> tuple:
    """Validate the IHDR payload.

    Returns (colour_type, bit_depth, interlace). Beyond
    geometry, the compression and filter method bytes
    must be the only values the PNG spec defines (0),
    and the interlace byte must name a real scheme --
    a header can pass every size check and still
    describe an image no decoder can read.
    """
    assert len(payload) == IHDR_PAYLOAD_BYTES, (
        f"{where}: IHDR length {len(payload)}"
    )
    width, height = struct.unpack(">II", payload[0:8])
    assert (width, height) == (EXPECTED_WIDTH, EXPECTED_HEIGHT), (
        f"{where}: {width}x{height}, want {EXPECTED_WIDTH}x{EXPECTED_HEIGHT}"
    )
    bit_depth, colour_type = payload[8], payload[9]
    assert bit_depth in VALID_BIT_DEPTHS, f"{where}: bit depth {bit_depth}"
    assert colour_type in VALID_COLOUR_TYPES, (
        f"{where}: colour type {colour_type}"
    )
    compression, filter_method, interlace = payload[10], payload[11], payload[12]
    assert compression == 0, f"{where}: compression method {compression}"
    assert filter_method == 0, f"{where}: filter method {filter_method}"
    assert interlace in (0, 1), f"{where}: interlace method {interlace}"
    return colour_type, bit_depth, interlace


def _expected_raw_bytes(bit_depth: int, colour_type: int) -> int:
    """Decompressed IDAT size for a non-interlaced gate image.

    Each scanline is one filter byte plus the packed
    pixel bytes, so the total is fully determined by
    the IHDR geometry. Comparing against it proves the
    IDAT carries a complete 1024x1024 raster, not just
    some decompressible bytes.
    """
    channels = CHANNELS_BY_COLOUR_TYPE[colour_type]
    row_bits = EXPECTED_WIDTH * channels * bit_depth
    row_bytes = (row_bits + 7) // 8
    return EXPECTED_HEIGHT * (1 + row_bytes)


def validate_png(data: bytes, where: str) -> None:
    """Prove `data` is a whole, gate-conforming PNG.

    Spot checks (signature plus a trailing IEND) cannot
    prove wholeness: a file can carry both and still be
    corrupt in the middle. This walks every chunk from
    IHDR to IEND, verifies each CRC, requires the chunk
    lengths to sum exactly to the file size, checks the
    palette rules for palette images, and decompresses
    the IDAT payload so unreadable pixels cannot hide
    behind valid CRCs.
    """
    assert data[:8] == PNG_SIGNATURE, f"{where}: not a PNG"
    assert len(data) <= MAX_OUTPUT_BYTES, (
        f"{where}: {len(data)} bytes over the {MAX_OUTPUT_BYTES} cap"
    )
    assert data[12:16] == b"IHDR", f"{where}: first chunk is not IHDR"
    assert data[-8:-4] == b"IEND", f"{where}: truncated PNG (no IEND)"

    chunks = []
    offset = len(PNG_SIGNATURE)
    while offset < len(data):
        chunk_type, payload, offset = _read_chunk(data, offset, where)
        chunks.append((chunk_type, payload))
    assert offset == len(data), f"{where}: trailing bytes after last chunk"

    types = [chunk_type for chunk_type, _ in chunks]
    assert types[0] == b"IHDR", f"{where}: IHDR not first"
    assert types[-1] == b"IEND", f"{where}: IEND not last"
    assert len(chunks[-1][1]) == 0, f"{where}: IEND carries data"
    assert b"IDAT" in types, f"{where}: no image data"

    colour_type, bit_depth, interlace = _check_ihdr(chunks[0][1], where)
    if colour_type == COLOUR_TYPE_PALETTE:
        assert b"PLTE" in types, f"{where}: palette image without PLTE"
        plte_index = types.index(b"PLTE")
        assert plte_index < types.index(b"IDAT"), f"{where}: PLTE after IDAT"
        plte_length = len(chunks[plte_index][1])
        assert plte_length % 3 == 0 and plte_length <= MAX_PLTE_BYTES, (
            f"{where}: PLTE length {plte_length}"
        )

    idat_payload = b"".join(
        payload for chunk_type, payload in chunks if chunk_type == b"IDAT"
    )
    raw_pixels = zlib.decompress(idat_payload)
    assert len(raw_pixels) > 0, f"{where}: IDAT decompresses to nothing"
    if interlace == 0:
        expected = _expected_raw_bytes(bit_depth, colour_type)
        assert len(raw_pixels) == expected, (
            f"{where}: IDAT raster is {len(raw_pixels)} bytes, "
            f"want {expected} for a complete "
            f"{EXPECTED_WIDTH}x{EXPECTED_HEIGHT} image"
        )


def prove_v2(data: bytes, where: str) -> None:
    """Prove `data` is the pinned v2 frame, not v1 or a stray.

    Size alone cannot separate v2 (527,650 bytes) from a
    re-encode of v1, so the sha256 is the lock. This runs
    after validate_png: structure first, identity second,
    so a corrupt file reports corruption, not identity.
    """
    assert len(data) == EXPECTED_BYTES, (
        f"{where}: {len(data)} bytes, want v2's {EXPECTED_BYTES}"
    )
    digest = hashlib.sha256(data).hexdigest()
    assert digest == EXPECTED_SHA256, (
        f"{where}: sha256 {digest[:12]}... is not the v2 frame"
    )


# --- Output ---------------------------------------------------------------


def _chmod_quietly(path: Path, mode: int) -> None:
    """Best-effort permission fix; some filesystems refuse."""
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def write_atomically(destination: Path, data: bytes) -> None:
    """Write via a temp sibling + rename so no partial file lands."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    _chmod_quietly(destination.parent, DIR_MODE)
    temp_path = destination.with_name(destination.name + ".tmp")
    temp_path.write_bytes(data)
    _chmod_quietly(temp_path, FILE_MODE)
    os.replace(temp_path, destination)
    _chmod_quietly(destination, FILE_MODE)


def main() -> None:
    assert SOURCE_IMAGE.is_file(), (
        f"entry.png must ship beside main.py, missing {SOURCE_IMAGE}"
    )
    assert EXPECTED_BYTES <= MAX_OUTPUT_BYTES, (
        "pinned v2 frame cannot exceed the gate cap"
    )
    image_bytes = SOURCE_IMAGE.read_bytes()
    validate_png(image_bytes, "source entry.png")
    prove_v2(image_bytes, "source entry.png")

    write_atomically(OUTPUT_IMAGE, image_bytes)

    landed = OUTPUT_IMAGE.read_bytes()
    assert landed == image_bytes, (
        "written output differs from the prepared image"
    )
    validate_png(landed, "output entry.png")
    prove_v2(landed, "output entry.png")
    print(f"wrote {OUTPUT_IMAGE} ({len(landed)} bytes)")


if __name__ == "__main__":
    main()
