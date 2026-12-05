#!/usr/bin/env python3
"""Offline ARM zImage decompression probe. Not an MSM8916 boot emulator."""
import hashlib
import json
import lzma
import os
from pathlib import Path
import resource
import socket
import struct
import subprocess
import sys
import tempfile
import time

OUT = Path("lab-results").resolve()
OUT.mkdir(exist_ok=True)
DEST = 0x80008000
PAGE = 4096
WINDOW = 1024 * 1024
MAGIC = b"\xfd7zXZ\x00"
MAX_IMAGE = 64 * 1024 * 1024

def sha(data):
    return hashlib.sha256(data).hexdigest()

def extract(blob):
    if len(blob) < 48 or len(blob) > 32 * 1024 * 1024:
        raise ValueError("unexpected zImage size")
    magic, start, end = struct.unpack_from("<III", blob, 36)
    if magic != 0x016f2818 or end - start != len(blob):
        raise ValueError("invalid ARM zImage header/length")
    images = []
    pos = 0
    while True:
        pos = blob.find(MAGIC, pos)
        if pos < 0:
            break
        try:
            dec = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=128 << 20)
            raw = dec.decompress(blob[pos:], max_length=MAX_IMAGE)
            if dec.eof and 1 << 20 <= len(raw) < MAX_IMAGE:
                images.append((pos, raw))
        except lzma.LZMAError:
            pass
        pos += len(MAGIC)
    if len(images) != 1:
        raise ValueError("expected exactly one large complete XZ stream")
    return images[0]

def selftest():
    raw = b"ARM-probe" * 150000
    packed = lzma.compress(raw)
    blob = bytearray(48) + packed
    struct.pack_into("<III", blob, 36, 0x016f2818, 0, len(blob))
    assert extract(bytes(blob))[1] == raw
    for bad in (b"", bytes(blob[:-1]), bytes(48) + packed):
        try:
            extract(bad)
        except ValueError:
            pass
        else:
            raise AssertionError("accepted invalid fixture")

class QMP:
    def __init__(self, path, proc):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(10)
        deadline = time.monotonic() + 15
        while True:
            if proc.poll() is not None:
                raise RuntimeError("QEMU exited before QMP")
            try:
                self.sock.connect(str(path))
                break
            except (FileNotFoundError, ConnectionRefusedError):
                if time.monotonic() >= deadline:
                    raise RuntimeError("QMP socket not ready")
                time.sleep(0.1)
        self.stream = self.sock.makefile("rwb")
        greeting = json.loads(self.stream.readline())
        if "QMP" not in greeting:
            raise RuntimeError("invalid QMP greeting")
        self.call("qmp_capabilities")

    def call(self, command, **args):
        self.stream.write((json.dumps({"execute": command, "arguments": args}) + "\n").encode())
        self.stream.flush()
        while True:
            line = self.stream.readline()
            if not line:
                raise RuntimeError("QMP disconnected")
            reply = json.loads(line)
            if "event" in reply:
                continue
            if "error" in reply:
                raise RuntimeError(f"{command}: {reply['error']}")
            return reply["return"]

    def close(self):
        self.stream.close()
        self.sock.close()

def limit_files():
    resource.setrlimit(resource.RLIMIT_FSIZE, (64 << 20, 64 << 20))

def probe(name, stub, kernel=None, seconds=1):
    """No guest disks, no guest network, no host mounts, no Android images."""
    with tempfile.TemporaryDirectory(prefix="j5q-") as tmp:
        tmp = Path(tmp)
        args = ["qemu-system-arm", "-M", "vexpress-a15,secure=off",
                "-cpu", "cortex-a15", "-accel", "tcg", "-smp", "1", "-m", "512M",
                "-display", "none", "-monitor", "none", "-nic", "none",
                "-serial", f"file:{OUT / (name + '.serial.log')}",
                "-no-reboot", "-no-shutdown", "-S", "-qmp", f"unix:{tmp / 'qmp'},server=on,wait=off",
                "-device", f"loader,file={stub.resolve()},addr=0x88000000,force-raw=on,cpu-num=0"]
        if kernel is not None:
            args += ["-device", f"loader,file={kernel.resolve()},addr=0x84000000,force-raw=on"]
        (OUT / f"{name}.command.json").write_text(json.dumps(args, indent=2) + "\n")
        with (OUT / f"{name}.qemu.log").open("wb") as log:
            proc = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT,
                                    env={**os.environ, "QEMU_AUDIO_DRV": "none"},
                                    preexec_fn=limit_files)
            q = None
            try:
                q = QMP(tmp / "qmp", proc)
                before = tmp / "before.bin"
                after = tmp / "after.bin"
                q.call("pmemsave", val=DEST, size=WINDOW, filename=str(before))
                q.call("cont")
                time.sleep(seconds)
                q.call("stop")
                q.call("pmemsave", val=DEST, size=WINDOW, filename=str(after))
                regs = q.call("human-monitor-command", **{"command-line": "info registers"})
                (OUT / f"{name}.registers.txt").write_text(regs)
                return before.read_bytes(), after.read_bytes()
            finally:
                if q is not None:
                    q.close()
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()


class GDB:
    """Minimal local RSP client; only hardware breakpoint, continue and interrupt."""
    def __init__(self, path, proc):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(10)
        deadline = time.monotonic() + 15
        while True:
            if proc.poll() is not None:
                raise RuntimeError("QEMU exited before GDB")
            try:
                self.sock.connect(str(path))
                break
            except (FileNotFoundError, ConnectionRefusedError):
                if time.monotonic() >= deadline:
                    raise RuntimeError("GDB socket not ready")
                time.sleep(0.1)
        self.sock.settimeout(10)

    def byte(self):
        b = self.sock.recv(1)
        if not b:
            raise RuntimeError("GDB disconnected")
        return b

    def send(self, payload):
        data = payload.encode("ascii")
        self.sock.sendall(b"$" + data + b"#" + ("%02x" % (sum(data) & 255)).encode())
        if self.byte() != b"+":
            raise RuntimeError("GDB did not acknowledge packet")

    def receive(self):
        while self.byte() != b"$":
            pass
        data = bytearray()
        while True:
            b = self.byte()
            if b == b"#":
                break
            data.extend(b)
            if len(data) > 4096:
                raise RuntimeError("oversized GDB packet")
        checksum = self.byte() + self.byte()
        if int(checksum, 16) != sum(data) & 255:
            raise RuntimeError("GDB checksum mismatch")
        self.sock.sendall(b"+")
        return data.decode("ascii")

    def command(self, payload):
        self.send(payload)
        return self.receive()

    def until_break(self, address, seconds):
        if self.command("Z1,%x,4" % address) != "OK":
            raise RuntimeError("hardware breakpoint not supported")
        self.send("c")
        self.sock.settimeout(seconds)
        try:
            reply = self.receive()
            return {"timed_out": False, "stop_reply": reply}
        except socket.timeout:
            self.sock.sendall(b"\x03")
            self.sock.settimeout(10)
            return {"timed_out": True, "stop_reply": self.receive()}

    def close(self):
        self.sock.close()

def snapshot(q, tmp, name, size):
    file = tmp / (name + ".bin")
    q.call("pmemsave", val=DEST, size=size, filename=str(file))
    return file.read_bytes()

def page_evidence(data, expected):
    total = 0
    matches = []
    for offset in range(0, len(expected) - PAGE + 1, PAGE):
        page = expected[offset:offset+PAGE]
        if len(set(page)) <= 1:
            continue
        total += 1
        if data[offset:offset+PAGE] == page:
            matches.append(offset // PAGE)
    return {"nonuniform_pages": total, "matching_pages": len(matches),
            "matched_first_32": [n for n in matches if n < 32],
            "last_matching_page": matches[-1] if matches else None,
            "exact_image": data[:len(expected)] == expected}

def checkpoint(name, stub, kernel=None, expected=None):
    """Break before first instruction at the kernel entry, not after boot."""
    with tempfile.TemporaryDirectory(prefix="j5-entry-") as tmp:
        tmp = Path(tmp)
        args = ["qemu-system-arm", "-M", "vexpress-a15,secure=off",
                "-cpu", "cortex-a15", "-accel", "tcg", "-smp", "1", "-m", "512M",
                "-display", "none", "-monitor", "none", "-nic", "none",
                "-serial", f"file:{OUT / (name + '.entry.serial.log')}",
                "-no-reboot", "-no-shutdown", "-S", "-qmp", f"unix:{tmp / 'qmp'},server=on,wait=off",
                "-chardev", f"socket,path={tmp / 'gdb'},server=on,wait=off,id=gdb0",
                "-gdb", "chardev:gdb0",
                "-device", f"loader,file={stub.resolve()},addr=0x88000000,force-raw=on,cpu-num=0"]
        if kernel is not None:
            args += ["-device", f"loader,file={kernel.resolve()},addr=0x84000000,force-raw=on"]
        address = DEST if kernel is not None else 0x8800000c
        size = len(expected) if expected is not None else PAGE
        (OUT / f"{name}.entry.command.json").write_text(json.dumps(args, indent=2) + "\n")
        with (OUT / f"{name}.entry.qemu.log").open("wb") as log:
            proc = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT,
                                    env={**os.environ, "QEMU_AUDIO_DRV": "none"},
                                    preexec_fn=limit_files)
            q = g = None
            try:
                q = QMP(tmp / "qmp", proc)
                g = GDB(tmp / "gdb", proc)
                before = snapshot(q, tmp, "before", size)
                result = g.until_break(address, 40)
                regs = q.call("human-monitor-command", **{"command-line": "info registers"})
                (OUT / f"{name}.entry.registers.txt").write_text(regs)
                import re
                pc = re.search(r"\bR15=([0-9a-fA-F]+)", regs)
                result["pc"] = hex(int(pc.group(1),16)) if pc else None
                result["breakpoint"] = hex(address)
                result["hit"] = not result["timed_out"] and result["pc"] == hex(address) and result["stop_reply"].startswith(("T05","S05"))
                after = snapshot(q, tmp, "after", size)
                if expected is None:
                    result["control_marker"] = before[:4] == bytes(4) and after[:4] == struct.pack("<I",0x4a354c42)
                else:
                    result["before"] = page_evidence(before, expected)
                    result["after"] = page_evidence(after, expected)
                    result["entry_confirmed"] = result["hit"] and not result["before"]["exact_image"] and result["after"]["exact_image"]
                print("CHECKPOINT " + name + " " + json.dumps(result), flush=True)
                print(regs, flush=True)
                return result
            finally:
                # Terminate while stopped; closing GDB must not be used to resume.
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                if g is not None:
                    g.close()
                if q is not None:
                    q.close()


def matches(data, expected):
    return sum(data[i:i+PAGE] == expected[i:i+PAGE] and len(set(expected[i:i+PAGE])) > 1
               for i in range(0, WINDOW, PAGE))

def main():
    selftest()
    before, after = probe("control", Path("lab/control.bin"))
    if before[:4] != bytes(4) or after[:4] != struct.pack("<I", 0x4a354c42):
        raise RuntimeError("ARM execution/RAM positive control failed")
    print("PASS: ARM CPU execution and physical RAM observation", flush=True)
    entry_control = checkpoint("control", Path("lab/control.bin"))
    if not entry_control["hit"] or not entry_control["control_marker"]:
        raise RuntimeError("hardware breakpoint positive control failed")
    results = []
    for name in ("v01", "v02"):
        kernel = Path(name) / "zImage"
        blob = kernel.read_bytes()
        offset, raw = extract(blob)
        print(f"PASS: {name} ARM zImage header and XZ stream ({len(raw)} bytes)", flush=True)
        result = {"version": name, "zimage_bytes": len(blob), "zimage_sha256": sha(blob),
                  "xz_offset": offset, "image_bytes": len(raw), "image_sha256": sha(raw),
                  "expected_decompression_address": hex(DEST),
                  "static_validation": "pass", "qemu_decompression": "not_observed"}
        before, after = probe(name, Path("lab/boot.bin"), kernel, 30)
        expected = raw[:WINDOW]
        initial, final = matches(before, expected), matches(after, expected)
        result.update({"matching_nonuniform_pages_before": initial,
                       "matching_nonuniform_pages_after": final,
                       "sampled_pages": WINDOW // PAGE})
        if initial == 0 and final >= 64:
            result["qemu_decompression"] = "observed"
        result["entry_checkpoint"] = checkpoint(name, Path("lab/boot.bin"), kernel, raw)
        print(json.dumps(result, ensure_ascii=True), flush=True)
        results.append(result)
    report = {"control": "pass", "entry_control": entry_control, "machine": "vexpress-a15 / Cortex-A15 / TCG",
              "limitations": ["No Qualcomm peripherals, DTB, Android ramdisk, bootloader or GPU",
                              "Kernel loaded at a synthetic address; r2 is zero",
                              "Memory evidence tests decompression only, not start_kernel or Android boot",
                              "No observation is inconclusive, not proof of a bad kernel",
                              "v01 is our experimental v0.1, not the original ByeBye"],
              "results": results}
    (OUT / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
        summary.write("## ARM decompression laboratory (not J5 boot validation)\n\n")
        summary.write("Positive control: **PASS** (ARM execution and RAM observation)\n\n")
        summary.write("| Build | Static XZ | Decompression evidence | Matched pages |\n|---|---|---|---|\n")
        for r in results:
            summary.write(f"| {r['version']} | pass | {r['qemu_decompression']} | {r['matching_nonuniform_pages_after']}/{r['sampled_pages']} |\n")
        summary.write("\nA successful workflow means the harness ran, not that Android boots. No observation is inconclusive.\n")

if __name__ == "__main__":
    main()
