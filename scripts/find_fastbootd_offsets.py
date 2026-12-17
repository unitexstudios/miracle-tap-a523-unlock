#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Helper that locates the code in fastbootd (ELF) that reads the lock state.

Extract system/bin/fastbootd from the vendor_boot ramdisk (from the decompressed cpio)
and pass it to this script. It prints the instructions (xrefs) that reference strings
such as 'ro.boot.verifiedbootstate'. Disassemble around them by hand to find where
GetDeviceLocked returns true/false, then patch those 8 bytes to
`mov w0,#0; ret` (bytes: 00 00 80 52  C0 03 5F D6).

NOTE: the exact offset differs for every firmware build. The 0xa4d1c in this repo's
      README is from one build on my device. Always confirm it on your own binary.

Usage:
    pip install pyelftools capstone
    python find_fastbootd_offsets.py <fastbootd ELF file>

---------------------------------------------------------------------------
[한국어]
fastbootd(ELF) 안에서 잠금 상태를 읽는 코드 근처를 찾아 주는 보조 도구입니다.

vendor_boot 램디스크의 system/bin/fastbootd 를 뽑아(압축해제한 cpio에서 추출)
이 스크립트에 넘기면, 'ro.boot.verifiedbootstate' 같은 문자열을 참조하는
명령 위치(xref)를 출력합니다. 그 주변에서 GetDeviceLocked 가 true/false 를
돌려주는 지점을 사람이 디스어셈블로 확인한 뒤, 해당 8바이트를
`mov w0,#0; ret`(바이트: 00 00 80 52  C0 03 5F D6)로 패치합니다.

※ 구체적인 오프셋은 펌웨어 빌드마다 다릅니다. 이 저장소 README에 적힌 0xa4d1c 는
   제 기기의 특정 빌드 값이므로, 반드시 본인 바이너리에서 직접 확인해 주세요.

사용법:
    pip install pyelftools capstone
    python find_fastbootd_offsets.py <fastbootd ELF 파일>
"""
import sys
try:
    from elftools.elf.elffile import ELFFile
    from capstone import Cs, CS_ARCH_ARM64, CS_MODE_LITTLE_ENDIAN
    from capstone.arm64 import (ARM64_INS_ADRP, ARM64_INS_ADD, ARM64_INS_LDR,
                                ARM64_OP_REG, ARM64_OP_IMM, ARM64_OP_MEM)
except ImportError:
    sys.exit("Missing modules / 필요한 모듈이 없습니다:  pip install pyelftools capstone")

if len(sys.argv) != 2:
    sys.exit(__doc__)
path = sys.argv[1]
f = open(path, 'rb'); elf = ELFFile(f)
sections = {s.name: s for s in elf.iter_sections()}

def vaddr_of_str(needle):
    out = []; nb = needle.encode() + b'\x00'
    for s in elf.iter_sections():
        if s['sh_type'] != 'SHT_PROGBITS': continue
        data = s.data(); base = s['sh_addr']
        if base == 0: continue
        i = data.find(nb)
        while i != -1:
            if i == 0 or data[i - 1] == 0: out.append((s.name, base + i))
            i = data.find(nb, i + 1)
    return out

targets = {}
for needle in ['ro.boot.verifiedbootstate', 'orange', 'ro.boot.flash.locked', 'ro.boot.vbmeta.device_state']:
    hits = vaddr_of_str(needle); targets[needle] = hits
    print('STRING %r: %s' % (needle, [hex(a) for _, a in hits]))

text = sections['.text']; tdata = text.data(); tbase = text['sh_addr']
md = Cs(CS_ARCH_ARM64, CS_MODE_LITTLE_ENDIAN); md.detail = True
want = {a: n for n, hits in targets.items() for _, a in hits}
adrp_val = {}
print('\n=== Instructions referencing the target strings / 대상 문자열을 참조하는 명령 ===')
for ins in md.disasm(tdata, tbase):
    if ins.id == ARM64_INS_ADRP:
        adrp_val[ins.operands[0].reg] = ins.operands[1].imm
    elif ins.id == ARM64_INS_ADD and len(ins.operands) == 3:
        src, imm = ins.operands[1], ins.operands[2]
        if src.type == ARM64_OP_REG and imm.type == ARM64_OP_IMM and src.reg in adrp_val:
            addr = adrp_val[src.reg] + imm.imm
            if addr in want:
                print('  %s: ADD -> %s (%r)  [%s %s]' % (hex(ins.address), hex(addr), want[addr], ins.mnemonic, ins.op_str))
    elif ins.id == ARM64_INS_LDR and len(ins.operands) == 2:
        mem = ins.operands[1]
        if mem.type == ARM64_OP_MEM and mem.mem.base in adrp_val and mem.mem.index == 0:
            addr = adrp_val[mem.mem.base] + mem.mem.disp
            if addr in want:
                print('  %s: LDR -> %s (%r)  [%s %s]' % (hex(ins.address), hex(addr), want[addr], ins.mnemonic, ins.op_str))
print('text base', hex(tbase), 'size', hex(len(tdata)))
