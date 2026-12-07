#!/usr/bin/env python3
"""Experimental exact-image KGSL binary patch. Requires Python 3 and xz.
Does not flash or modify input. Skips the full-queue sleep tracepoint.
"""
import argparse, hashlib, lzma, struct, subprocess
from pathlib import Path

ORIGINAL_SHA = 'cd8f849739126e7ff235f2462725c4194219fccd3bf3ee0db7af7f5f3251c986'
RAW_SHA = '1719b4327ba55664b5fce6f4d99fad7ce290d07a83fc238884417ecb0e57d4df'
PATCHED_RAW_SHA = '9e31a3732d2a5b5ab32064a2dcb848df647efff76b85309579b1390070e80e7e'
PATCHED_IMAGE_SHA = 'f69f6e7f3cace397bc549179bf4cab9c6c282610b12b86e2c2124c48d48a20d2'
XZ_START, XZ_END = 14120, 6432956
BASE, VA = 0xc0008000, 0xc050c488
OFF = VA - BASE
BEFORE = (0xe59f3730, 0xe7971003, 0xe5913004, 0xe3530000)
AFTER = (0xe5943018, 0xe3130002, 0x1a000083, 0xea00001e)

def require(ok, msg):
    if not ok:
        raise ValueError(msg)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def components(image):
    require(image[:8] == b'ANDROID!', 'Invalid boot magic')
    ks, ka, rs, ra, ss, sa, ta, pg, ds, unused = struct.unpack_from('<10I', image, 8)
    require(pg == 2048, 'Unexpected page size')
    pos = pg
    parts = []
    for n in (ks, rs, ss, ds):
        parts.append(image[pos:pos+n])
        pos += (n+pg-1)//pg*pg
    require(pos <= len(image), 'Truncated image')
    return parts, pos

def boot_id(parts):
    h = hashlib.sha1()
    for part in parts:
        h.update(part)
        h.update(struct.pack('<I', len(part)))
    return h.digest()

def compress(raw):
    return subprocess.run(['xz','-T1','--check=crc32','--arm','--lzma2=dict=32MiB','-c'], input=raw, stdout=subprocess.PIPE, check=True).stdout

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('original', type=Path)
    p.add_argument('output', type=Path)
    a = p.parse_args()
    require(a.original.resolve() != a.output.resolve() and not a.output.exists(), 'Refusing overwrite')
    original = a.original.read_bytes()
    require(sha(original) == ORIGINAL_SHA, 'Unrecognized backup')
    parts, end = components(original)
    kernel, ramdisk, second, dt = parts
    require(boot_id(parts) == original[576:596], 'Original boot ID mismatch')
    require(original[end:end+16] == b'SEANDROIDENFORCE', 'Samsung marker missing')
    require(len(kernel) == 6433024 and len(original) == 13631488, 'Unexpected sizes')
    require(struct.unpack_from('<III', kernel, 0x24) == (0x016f2818,0,len(kernel)), 'Unexpected zImage header')
    stream = kernel[XZ_START:XZ_END]
    raw = lzma.decompress(stream)
    require(sha(raw) == RAW_SHA, 'Original raw hash mismatch')
    require(struct.unpack_from('<I', kernel, XZ_END)[0] == len(raw), 'Inflated-size footer mismatch')
    require(compress(raw) == stream, 'Original XZ round trip differs')
    for va, word in [(0xc050c484,0x3a000086),(0xc050c514,0xe1a0000b),(0xc050c688,0xe3550000),(0xc050c68c,0xcaffff78),(0xc050c6a4,0xe5943018),(0xc050c6a8,0xe3130002),(0xc050c6b4,0xe3e05022),(0xc0509d20,0xe3130002)]:
        require(struct.unpack_from('<I',raw,va-BASE)[0] == word, f'Control-flow mismatch: {va:#x}')
    require(struct.unpack_from('<4I',raw,OFF) == BEFORE, 'Patch preimage mismatch')
    edited = bytearray(raw)
    struct.pack_into('<4I',edited,OFF,*AFTER)
    require(sha(edited) == PATCHED_RAW_SHA, 'Patched raw hash mismatch')
    require(edited[:OFF] == raw[:OFF] and edited[OFF+16:] == raw[OFF+16:], 'Unexpected code changes')
    new = compress(edited)
    padding = len(stream)-len(new)
    require(padding >= 0 and padding%4 == 0, 'XZ does not fit existing layout')
    padded = new + bytes(padding)
    subprocess.run(['xz','-t'],input=padded,check=True)
    dec = lzma.LZMADecompressor(format=lzma.FORMAT_XZ)
    require(dec.decompress(padded) == edited and dec.eof and dec.unused_data == bytes(padding), 'XZ verification failed')
    new_kernel = kernel[:XZ_START]+padded+kernel[XZ_END:]
    require(len(new_kernel) == len(kernel), 'Kernel size changed')
    require(new_kernel[:XZ_START] == kernel[:XZ_START] and new_kernel[XZ_END:] == kernel[XZ_END:], 'Loader or footer changed')
    output = bytearray(original)
    output[2048:2048+len(kernel)] = new_kernel
    output[576:596] = boot_id([new_kernel,ramdisk,second,dt])
    checked, end2 = components(output)
    require(checked[1:] == parts[1:] and end == end2, 'Boot components changed')
    require(output[:576] == original[:576] and output[596:2048] == original[596:2048], 'Unexpected header change')
    require(output[2048+len(kernel):] == original[2048+len(kernel):], 'Ramdisk/DT/padding changed')
    require(boot_id(checked) == output[576:596] and len(output) == len(original), 'Boot ID/size mismatch')
    require(sha(output) == PATCHED_IMAGE_SHA, 'Output differs from reference experimental image')
    with a.output.open('xb') as f:
        f.write(output)
    print('Experimental output SHA256:', sha(output))
    print('XZ original/new/padding:', len(stream),len(new),padding)
    print('Static verification only; physical boot NOT tested.')

if __name__ == '__main__':
    main()
