#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Repack vendor_boot: removes the 'product' line from the first-stage fstab, then rebuilds the image.

This device's U-Boot compresses the ramdisk as an lz4 'legacy' frame (magic 02 21 4C 18,
8 MB chunks). magiskboot/mkbootimg do not handle this variant cleanly, so the header,
the cpio (newc) archive and the lz4 blocks are parsed and rebuilt directly.

Usage:
    pip install lz4
    python repack_vendor_boot.py <input vendor_boot (already patched)> <output img>

NOTE: the offsets and partition size are for the Miracle Tab V10 (Allwinner A523, sun55iw3p1)
      firmware. On another build, change the fstab file name (fstab.sun55iw3p1) and the
      partition size (32 MB) to match.

---------------------------------------------------------------------------
[한국어]
vendor_boot 재패킹 — first_stage fstab에서 'product' 줄을 제거한 뒤 다시 묶습니다.

이 기기의 U-Boot는 lz4 'legacy' 프레임(magic 02 21 4C 18, 8MB 청크)으로 램디스크를
압축합니다. magiskboot/mkbootimg 가 이 변형을 깔끔하게 다루지 못해서, 헤더·cpio(newc)·
lz4 블록을 직접 파싱/재구성합니다.

사용법:
    pip install lz4
    python repack_vendor_boot.py <입력 vendor_boot(이미 패치됨)> <출력 img>

주의: 오프셋/파티션 크기는 미라클탭 V10(Allwinner A523, sun55iw3p1) 펌웨어 기준입니다.
      다른 빌드에서는 fstab 파일명(fstab.sun55iw3p1)·파티션 크기(32MB)를 맞게 바꿔 주세요.
"""
import struct, sys
try:
    import lz4.block
except ImportError:
    sys.exit("The lz4 module is required / lz4 모듈이 필요합니다:  pip install lz4")

if len(sys.argv) != 3:
    sys.exit(__doc__)
SRC, DST = sys.argv[1], sys.argv[2]
FSTAB = b'first_stage_ramdisk/fstab.sun55iw3p1'   # change for another device / 다른 기기라면 바꿔 주세요
PART_SIZE = 33554432                                # vendor_boot partition = 32 MB / 파티션 크기

d = open(SRC, 'rb').read()
p        = struct.unpack('<I', d[12:16])[0]
vrs      = struct.unpack('<I', d[24:28])[0]
hs       = struct.unpack('<I', d[2096:2100])[0]
dtbs     = struct.unpack('<I', d[2100:2104])[0]
vrt_size = struct.unpack('<I', d[2112:2116])[0]
bc_size  = struct.unpack('<I', d[2124:2128])[0]

def rup(x): return (x + p - 1) // p * p
o_ram = rup(hs); o_dtb = o_ram + rup(vrs); o_vrt = o_dtb + rup(dtbs); o_bc = o_vrt + rup(vrt_size)
dtb     = d[o_dtb:o_dtb + dtbs]
vrt     = d[o_vrt:o_vrt + vrt_size]
bootcfg = d[o_bc:o_bc + bc_size]

# --- decompress the ramdisk (lz4 legacy) / 램디스크 압축해제 ---
ram = d[o_ram:o_ram + vrs]
assert ram[:4] == b'\x02\x21\x4c\x18', "Not an lz4 legacy magic; the ramdisk may use another compression / lz4 legacy magic이 아닙니다 — 다른 압축 형식일 수 있습니다"
cpio = bytearray(); pos = 4
while pos + 4 <= len(ram):
    bs = struct.unpack('<I', ram[pos:pos + 4])[0]; pos += 4
    if bs == 0 or pos + bs > len(ram): break
    cpio += lz4.block.decompress(ram[pos:pos + bs], uncompressed_size=8 * 1024 * 1024); pos += bs
cpio = bytes(cpio)

# --- parse the cpio (newc) and rebuild it without the product line in the fstab / cpio 파싱·재구성 ---
out = bytearray(); i = 0; changed = False
while i + 110 <= len(cpio):
    if cpio[i:i + 6] != b'070701': break
    hdr = cpio[i:i + 110]
    nsize = int(cpio[i + 94:i + 102], 16)
    fsize = int(cpio[i + 54:i + 62], 16)
    hdrlen = (110 + nsize + 3) // 4 * 4
    name = cpio[i + 110:i + 110 + nsize - 1]
    data = cpio[i + hdrlen:i + hdrlen + fsize]
    nextoff = i + hdrlen + (fsize + 3) // 4 * 4
    if name == FSTAB:
        kept = []
        for L in data.decode('latin1').split('\n'):
            parts = L.split()
            if len(parts) >= 2 and parts[0] == 'product' and parts[1] == '/product':
                changed = True; continue
            kept.append(L)
        data = ('\n'.join(kept)).encode('latin1')
        fsize = len(data)
        hdr = hdr[:54] + (b'%08x' % fsize) + hdr[62:]   # update c_filesize / 갱신
    out += hdr
    out += cpio[i + 110:i + 110 + nsize]                 # file name incl. NUL / 파일명(널 포함)
    out += b'\x00' * (hdrlen - (110 + nsize))
    out += data
    out += b'\x00' * (((fsize + 3) // 4 * 4) - fsize)
    if name == b'TRAILER!!!': break
    i = nextoff
newcpio = bytes(out)
assert changed, "No product line found in the fstab; check the FSTAB path/file name / fstab에서 product 줄을 찾지 못했습니다 — FSTAB 경로/파일명을 확인해 주세요"
print('cpio: %d -> %d bytes (product line removed / product 줄 제거)' % (len(cpio), len(newcpio)))

# --- recompress as lz4 legacy (8 MB chunks) / 재압축 ---
CHUNK = 8 * 1024 * 1024
comp = bytearray(b'\x02\x21\x4c\x18')
for off in range(0, len(newcpio), CHUNK):
    cb = lz4.block.compress(newcpio[off:off + CHUNK], store_size=False, mode='high_compression', compression=9)
    comp += struct.pack('<I', len(cb)) + cb
newram = bytes(comp)
print('ramdisk recompressed / 램디스크 재압축: %d -> %d bytes' % (vrs, len(newram)))

# --- rebuild vendor_boot (update the ramdisk size in 2 header fields) / 재조립 ---
new_vrs = len(newram)
hdr = bytearray(d[:rup(hs)])
hdr[24:28] = struct.pack('<I', new_vrs)              # vendor_ramdisk_size
newvrt = bytearray(vrt); newvrt[0:4] = struct.pack('<I', new_vrs)   # vrt[0].ramdisk_size
img = bytearray()
img += hdr
img += newram;        img += b'\x00' * (rup(new_vrs) - new_vrs)
img += dtb;           img += b'\x00' * (rup(dtbs) - dtbs)
img += bytes(newvrt); img += b'\x00' * (rup(vrt_size) - vrt_size)
img += bootcfg;       img += b'\x00' * (rup(bc_size) - bc_size)
open(DST, 'wb').write(img)
ok = len(img) <= PART_SIZE
print('new vendor_boot / 새 vendor_boot: %d bytes (fits in the %d-byte partition / 파티션 안에 맞음 = %s)' % (len(img), PART_SIZE, ok))
if not ok:
    sys.exit("WARNING: the result is larger than the partition. Do NOT flash it. / 경고: 결과가 파티션보다 큽니다 — 플래시하지 마세요")
print('Done / 완료:', DST)
