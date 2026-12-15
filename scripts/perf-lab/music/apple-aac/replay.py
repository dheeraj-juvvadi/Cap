#!/usr/bin/env python3
"""Replay a single 48 kHz stereo PCM input in macOS AudioToolbox. No Cap build required."""
import argparse
import ctypes as c
import ctypes.util
import hashlib
import json
import platform
import re
import struct
import subprocess
import sys
from pathlib import Path

U32, I32, Ptr = c.c_uint32, c.c_int32, c.c_void_p
ref, pointer = c.byref, c.POINTER
BLOCK, STRIDE = 1024, 4  # sample frames per AAC packet, bytes per stereo s16 frame
HEADER = struct.Struct("<qQQQ")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(packets):
    return sha(b"".join(bytes.fromhex(h) for h in packets))


def read_trace(blob):
    pos, pcm = 0, bytearray()
    while pos < len(blob):
        if len(blob) - pos < HEADER.size:
            raise ValueError("Truncated trace header")
        pts, samples, planes, size = HEADER.unpack_from(blob, pos)
        pos += HEADER.size
        if not (pts == len(pcm) // STRIDE and pts % BLOCK == 0 and 0 < samples <= BLOCK
                and planes == 1 and size == samples * STRIDE and pos + size <= len(blob)):
            raise ValueError("Expected contiguous stereo s16 frames, with only the last possibly short")
        pcm.extend(blob[pos:pos + size])
        pos += size
    if not pcm:
        raise ValueError("Empty trace")
    return bytes(pcm)


def demo():
    # Two deterministic sweeps plus low-level noise. Integer arithmetic throughout.
    out = bytearray()
    seed = 53
    for i in range(48000 * 3 + 137):
        seed = (1664525 * seed + 1013904223) & 0xffffffff
        left = (i * (199 + i // 11000)) % 16384 - 8192
        right = (i * (223 + i // 17000)) % 16384 - 8192
        out.extend(struct.pack("<hh", left + (seed >> 24) - 128, right + (seed & 255) - 128))
    return bytes(out)


def packet_hashes(path):
    if path.suffix.lower() == ".mp4":
        text = subprocess.check_output([
            "ffprobe", "-v", "error", "-select_streams", "a:0", "-show_packets",
            "-show_entries", "packet=data_hash", "-show_data_hash", "sha256",
            "-of", "csv=p=0", "-i", str(path),
        ], text=True)
    else:
        text = path.read_text()
    hashes = re.findall(r"(?i)(?:SHA256:|^)([a-f0-9]{64})(?=[,\s]|$)", text, re.M)
    if not hashes:
        raise ValueError("Missing AAC packet hashes")
    return [h.lower() for h in hashes]


def tag(value):
    return int.from_bytes(value.encode("ascii"), "big")


class Format(c.Structure):
    _fields_ = [("rate", c.c_double)] + [
        (name, U32) for name in
        "format flags packet_bytes packet_frames frame_bytes channels bits reserved".split()
    ]


class Buffer(c.Structure):
    _fields_ = [("channels", U32), ("size", U32), ("address", Ptr)]


class Buffers(c.Structure):
    _fields_ = [("count", U32), ("buffer", Buffer)]


class Description(c.Structure):
    _fields_ = [("offset", c.c_int64), ("frames", U32), ("size", U32)]


Input = c.CFUNCTYPE(I32, Ptr, pointer(U32), pointer(Buffers), Ptr, Ptr)


def toolbox():
    name = ctypes.util.find_library("AudioToolbox")
    if not name:
        raise RuntimeError("AudioToolbox unavailable")
    lib = c.CDLL(name)
    lib.AudioConverterNew.argtypes = [pointer(Format), pointer(Format), pointer(Ptr)]
    lib.AudioConverterDispose.argtypes = [Ptr]
    lib.AudioConverterSetProperty.argtypes = [Ptr, U32, U32, Ptr]
    lib.AudioConverterGetProperty.argtypes = [Ptr, U32, pointer(U32), Ptr]
    lib.AudioConverterFillComplexBuffer.argtypes = [
        Ptr, Input, Ptr, pointer(U32), pointer(Buffers), pointer(Description)
    ]
    return lib


def check(status):
    if status:
        raise RuntimeError(f"AudioConverter returned OSStatus {status}")


def replay(lib, pcm, regular, flush):
    # Linear PCM is interleaved, signed and packed. The AAC destination uses LC.
    source = Format(48000, tag("lpcm"), 4 | 8, 4, 1, 4, 2, 16, 0)
    dest = Format(48000, tag("aac "), 0, 0, 0, 0, 2, 0, 0)
    cv = Ptr()
    check(lib.AudioConverterNew(ref(source), ref(dest), ref(cv)))
    try:
        for key, value in [("acbf", 1), ("brat", 320000), ("cdqu", 96)]:
            check(lib.AudioConverterSetProperty(cv, tag(key), 4, ref(U32(value))))
        prime = (U32 * 2)()
        check(lib.AudioConverterGetProperty(cv, tag("prim"), ref(U32(c.sizeof(prime))), ref(prime)))
        leading = prime[0]

        # Hand off one 1,024-sample block at a time. Only the last is zero padded.
        complete, remainder = divmod(len(pcm), BLOCK * STRIDE)
        blocks = complete + bool(remainder)
        data = c.create_string_buffer(pcm, blocks * BLOCK * STRIDE)
        offset = 0

        @Input
        def supply(_cv, requested, buffers, _description, _ctx):
            nonlocal offset
            count = min(requested[0], BLOCK, (available - offset) // STRIDE)
            requested[0] = count
            if not count:
                return 0 if eof else 1  # temporary lack of input until the next block
            buffers[0] = Buffers(1, Buffer(2, count * STRIDE, c.addressof(data) + offset))
            offset += count * STRIDE
            return 0

        # Change only the native callback that invokes the converter. Every call
        # to Apple's function has the same six arguments and the documented ABI.
        def fill(*unused):
            return lib.AudioConverterFillComplexBuffer(
                cv, supply, None, ref(count), ref(out), ref(description)
            )

        wrappers = {
            n: (c.CFUNCTYPE(I32, *([c.c_uint64] * n))(fill), (0,) * n)
            for n in (regular, flush)
        }
        encoded = c.create_string_buffer(8192)
        hashes = []
        for index in range(blocks + 16):
            available = min(index + 1, blocks) * BLOCK * STRIDE
            eof = index >= blocks
            count = U32(1)
            out = Buffers(1, Buffer(2, len(encoded), c.addressof(encoded)))
            description = Description()
            callback, args = wrappers[regular if index < complete else flush]
            status = callback(*args)
            if status != 1 or eof:
                check(status)
            if count.value:
                if count.value != 1 or not 0 < out.buffer.size <= len(encoded):
                    raise ValueError("Unexpected AAC packet")
                hashes.append(sha(encoded[:out.buffer.size]))
            elif eof:
                break
        else:
            raise ValueError("Converter did not finish")
        keep = (len(pcm) // STRIDE + leading + BLOCK - 1) // BLOCK
        if offset != len(data) or len(hashes) != blocks + (leading + BLOCK - 1) // BLOCK:
            raise ValueError("Unexpected PCM consumption or AAC packet count")
        return hashes[:keep], leading, len(hashes) - keep
    finally:
        check(lib.AudioConverterDispose(cv))


def inputs(args):
    refs = {}
    expected = {}
    if bool(args.before) != bool(args.after) or (args.case and args.before):
        raise ValueError("Use either --case or a pair of --before/--after files")
    if args.before:
        if args.trace is None and args.before.suffix.lower() == ".mp4":
            args.trace = Path(str(args.before) + ".codec")
            args.other_trace = args.other_trace or Path(str(args.after) + ".codec")
        refs = {"before": packet_hashes(args.before), "after": packet_hashes(args.after)}
        expected = {key: fingerprint(values) for key, values in refs.items()}
    if args.trace is None:
        if args.case or args.other_trace or refs:
            raise ValueError("Specify --trace")
        return demo(), None, {}, {}
    blob = args.trace.read_bytes()
    if args.other_trace and args.other_trace.read_bytes() != blob:
        raise ValueError("Trace bytes differ. A single replay cannot establish equivalence")
    if args.case:
        saved = json.loads(Path(__file__).with_name("proof.json").read_text())[args.case]
        if sha(blob) != saved["trace_sha256"]:
            raise ValueError("The supplied trace differs from this recorded case")
        expected = saved["expected"]
    return read_trace(blob), sha(blob), refs, expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace", type=Path, help="Cap codec-input trace")
    parser.add_argument("--other-trace", type=Path, help="Require a byte-identical second trace")
    parser.add_argument("--case", choices=["trim", "official", "control"], help="Use saved references")
    for key in ("before", "after"):
        parser.add_argument("--" + key, type=Path, help="MP4, ffprobe CSV, or one SHA-256 per line")
    args = parser.parse_args()
    if sys.platform != "darwin" or sys.byteorder != "little":
        parser.error("Requires macOS with AudioToolbox")
    pcm, trace, refs, expected = inputs(args)
    lib = toolbox()
    outputs = {}
    for n in range(8):
        for end in (n, (n + 1) % 8):
            packets, leading, dropped = replay(lib, pcm, n, end)
            digest = fingerprint(packets)
            if digest not in outputs:
                info = {"calls": []}
                if refs:
                    if any(len(v) != len(packets) for v in refs.values()):
                        raise ValueError("Expected and retained AAC packet counts differ")
                    info["matching_packets"] = {
                        k: sum(a == b for a, b in zip(packets, v)) for k, v in refs.items()
                    }
                outputs[digest] = info
            outputs[digest]["calls"].append([n, end])
    report = dict(
        macos=platform.mac_ver()[0], architecture=platform.machine(), python=platform.python_version(),
        trace_sha256=trace, second_trace_verified=bool(args.other_trace), pcm_sha256=sha(pcm),
        samples_per_channel=len(pcm) // STRIDE, input_blocks=(len(pcm) // STRIDE + BLOCK - 1) // BLOCK,
        leading_samples=leading, retained_packets=len(packets), trailing_packets_dropped=dropped,
        expected=expected, outputs=outputs, distinct_outputs=len(outputs),
        matched={k: v in outputs for k, v in expected.items()},
    )
    if refs:
        report["different_reference_packets"] = sum(
            x != y for x, y in zip(refs["before"], refs["after"])
        )
    print(json.dumps(report, indent=2))
    if expected:
        return 0 if all(report["matched"].values()) else 1
    return 0 if len(outputs) > 1 else 1


if __name__ == "__main__":
    sys.exit(main())
