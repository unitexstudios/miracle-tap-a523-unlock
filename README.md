# 미라클탭 V10 (Allwinner A523) 부트로더 언락 · GSI · 루트

미라클탭 V10 (모델 `miracle_tap_10`, Allwinner **A523**, `sun55iw3p1`) 에
**순정 안드로이드 GSI** 를 올리고 **Magisk 루트**까지 넣는 과정을 정리했다.
전 과정 **Windows PC + FEL** 만으로 했고, 커스텀 리커버리나 공식 언락 툴은 쓰지 않았다.

이 기기는 `fastboot oem unlock` 류 명령이 전부 **no-op**(OKAY만 뱉고 실제로는 안 풀림)
이라서, 표준 언락이 막혀 있다. 그래서 **secure storage 직접 언락 + vendor_boot
바이너리 패치**로 우회했다. 아래가 실제로 부팅까지 성공한 레시피다.

---

## ⚠️ 먼저 읽을 경고

- **되돌릴 수 없다.** 순정 롬을 덮어쓰는 단계가 있고, 이 기기의 **공장 펌웨어는
  온라인에 없다.** 순정 system 을 날리면 **복구 불가**다. 진행 전 `super`/`system`
  파티션까지 전부 백업해 두지 않으면 순정으로 못 돌아간다.
- **네 기기 값으로 직접 해라.** 여기 적힌 오프셋(`0xa4d1c` 등)·섹터 번호·파티션
  크기는 **내 기기의 특정 펌웨어 빌드 값**이다. 빌드가 다르면 달라진다.
  스크립트로 **본인 바이너리에서 다시 찾아** 써라.
- **AVB(vbmeta)는 끄지 마라.** 잠긴 기기에서 `vbmeta flags=0x3`(verity/verification
  disable)로 끄면 **RED "device corrupt" 화면 → 부팅 거부**다. vbmeta 는 **순정 그대로** 둬야 한다.
- **벽돌은 아니다.** A523 은 **FEL(BROM)** 으로 항상 되살아난다. USB로 FEL 진입만
  되면 어떤 상태든 다시 쓸 수 있다. 다만 "순정으로"가 아니라 "다시 내 이미지로"다.
- 전부 **본인 책임**이다. 이 문서는 내 기기에서 된 기록이지, 네 기기에서 된다는 보장이 아니다.

---

## 준비물

| 항목 | 비고 |
|---|---|
| Windows PC | 전 과정 윈도우에서 진행 |
| 좋은 USB 케이블 | **불량 케이블이 FEL/fastboot를 뚝뚝 끊는다.** PC 뒷면 포트 직결 권장 |
| [xfel](https://github.com/xboot/xfel) v1.4.0+ | FEL로 eMMC 읽기/쓰기 |
| [Zadig](https://zadig.akeo.ie/) | FEL/fastboot 장치에 WinUSB 드라이버 설치 |
| [platform-tools](https://developer.android.com/tools/releases/platform-tools) | `adb` / `fastboot` |
| [chrislennon/A523-root](https://github.com/chrislennon/A523-root) | `tools/emmc-tool.sh`, `unlock-bootloader.py` (secure storage 언락) |
| Python 3.10+ | `pip install lz4 pyelftools capstone` |
| arm-none-eabi-gcc | `fel-emmc.bin` 빌드용 (A523-root에 포함) |
| GSI 이미지 | **TrebleDroid vanilla** (아래 설명) |

### USB 모드(VID:PID)와 드라이버

| 모드 | ID | 진입 | 드라이버 |
|---|---|---|---|
| BROM **FEL** | `1F3A:EFE8` | 완전종료 → **볼륨(−)** 누른 채 USB 연결 (화면 꺼진 채) | Zadig → WinUSB |
| U-Boot **fastboot** | `1F3A:1010` | FEL에서 넘어감 / BCB | WinUSB + 레지스트리 GUID* |

\* fastboot 장치가 안 잡히면: 그 장치 레지스트리에 `DeviceInterfaceGUIDs =
`{F72FE0D4-CBCB-407D-8814-9ED673D0DD6B}` 추가 후 `pnputil /restart-device`.

---

## 핵심 원리 (왜 이렇게 하나)

1. **vbmeta 는 순정(flags 0) 그대로.** AVB를 끄는 순간 잠긴 부트로더가 변조로 보고 RED.
2. **secure storage 를 언락**(섹터 12288: `device_unlock=unlock`,
   `fastboot_status_flag=unlocked`)하면, U-Boot 가 변조된 vendor_boot 를
   **"경고하고 계속"(green 유지한 채 부팅)** 한다.
3. **vendor_boot 를 3군데 패치**해서 미서명 GSI가 1차 마운트를 통과하게 만든다.
4. GSI 는 **TrebleDroid** 만 된다. 구글 순정 GSI는 1차 마운트에서 멈춘다.

---

## 단계별 과정

### 1. FEL 진입 + 드라이버
완전종료 → 볼륨(−) 누른 채 USB 연결. Zadig에서 `1F3A:EFE8` 에 WinUSB 설치.
확인: `xfel version`.

### 2. 백업 (⚠️ 생략 금지)
순정으로 돌아갈 유일한 보험이다. 최소한 아래는 FEL로 읽어 둬라.
```
secure_storage · vbmeta_a · vbmeta_system_a · vbmeta_vendor_a
init_boot_a · vendor_boot_a · dtbo_a · misc · (가능하면) super 전체
```
파티션 레이아웃은 `emmc-tool.sh gpt` 로 확인. (내 기기 기준: `init_boot_a`=섹터
599040, `vendor_boot_a`=467968, `super`=631808, `vbmeta_a`=8004608, `misc`=7971840,
슬롯 `_a`. **네 기기에서 다시 확인해라.**)

### 3. secure storage 언락
[A523-root](https://github.com/chrislennon/A523-root) 의 `unlock-bootloader.py` 로
secure storage(섹터 12288)에 `device_unlock=unlock` / `fastboot_status_flag=unlocked`
를 쓴다. `dump`/`verify` 로 읽어 확인 → `write`.
이제 U-Boot 가 변조 vendor_boot 를 green 유지한 채 받아 준다.

### 4. vendor_boot 패치 (3가지)
순정 `vendor_boot_a` 를 뽑아 램디스크를 풀고 아래를 고친다.

1. **fastbootd 의 `GetDeviceLocked`** → 항상 unlocked 반환.
   `system/bin/fastbootd`(ELF) 안에서 잠금 체크 함수의 8바이트를
   `mov w0,#0; ret` (`00 00 80 52  C0 03 5F D6`) 로 패치.
   위치 찾기: [`scripts/find_fastbootd_offsets.py`](scripts/find_fastbootd_offsets.py)
   로 xref를 뽑아 그 주변을 디스어셈블. (내 빌드에선 파일오프셋 **0xa4d1c**.)
2. **1차 마운트 fstab 의 AVB 제거.**
   `first_stage_ramdisk/fstab.sun55iw3p1` 에서 `system` 두 줄의
   `,avb=vbmeta,avb_keys=/avb` 를 지운다.
3. **product 줄 제거.** `product_a` 를 안 쓸 거면(대개 GSI는 안 씀) fstab 의
   `product /product ...` 줄을 지운다. 안 지우면 1차 마운트가 멈춰 로고에서 정지.

패치한 램디스크를 다시 묶는 건
[`scripts/repack_vendor_boot.py`](scripts/repack_vendor_boot.py) 가 한다
(이 U-Boot는 lz4 'legacy' 8MB 청크 압축이라 일반 mkbootimg로는 안 된다).
결과를 fastbootd 로 `flash vendor_boot`.

### 5. GSI 플래시
- **TrebleDroid vanilla** 를 받는다:
  [TrebleDroid/treble_experimentations](https://github.com/TrebleDroid/treble_experimentations)
  의 `system-td-arm64-ab-vanilla.img.xz` (구형 커널 기기용 수정 포함).
  **구글 순정 `aosp_arm64` GSI는 1차 마운트에서 멈춘다 — 쓰지 마라.**
  저사양이라 **Android 13** 이 14보다 쾌적하다.
- `system_a` 를 GSI 크기에 맞게 리사이즈 → `system_a` 플래시 →
  `userdata`/`metadata` erase. (fastbootd에서.)
- init_boot 는 순정으로 두면 되고(루트는 다음 단계), vbmeta 3종은 **순정 그대로**.

부팅되면 `sys.boot_completed=1`, `ro.boot.verifiedbootstate=green` 확인.

### 6. Magisk 루트 (선택)
`init_boot_a` 를 `magiskboot` 로 패치해서 다시 플래시한다.
[Magisk](https://github.com/topjohnwu/Magisk) APK 설치 → `boot_patch.sh` 로 init_boot
패치 → fastbootd `flash init_boot` → `/data/adb/magisk/` 에 바이너리 수동 배치.
userdebug GSI라 `adb root` 도 된다.

### 7. 성능 튜닝 (선택)
저사양이라 체감 큰 것들: CPU governor `performance` + `scaling_min=max` 고정,
GPU devfreq `performance`, 전역 애니메이션 off(`settings put global *_animation_scale 0`),
`vm.swappiness=20`. 부팅 자동적용은 Magisk `post-fs-data.d`/`service.d` 스크립트로.
(이 GSI는 init이 가끔 Magisk 데몬을 SIGKILL 해서 ~25% 부팅에선 스크립트가 안 돈다.
그래도 커널 기본이 performance라 여전히 빠르다.)

---

## 되돌리기 / 응급

- **FEL로 복구:** 어떤 상태든 볼륨(−)+USB로 FEL 진입 → 백업 이미지 다시 쓰기.
  (순정 백업이 있어야 "순정"으로 돌아간다. system은 온라인에 없다.)
- **FEL → fastbootd:** `misc`(BCB)에 `command="boot-recovery"` +
  `recovery="recovery\n--fastboot"` 쓰고 `xfel reset`.
- **BCB 초기화:** 백업해 둔 순정 `misc.img` 플래시.
- **USB가 계속 끊기면** → 케이블부터 교체. 십중팔구 케이블이다.

---

## 이 저장소

```
scripts/
  repack_vendor_boot.py        vendor_boot 램디스크 재패킹(lz4 legacy) + product 줄 제거
  find_fastbootd_offsets.py    fastbootd에서 잠금체크 코드 위치(xref) 찾기
```

**포함하지 않은 것:** 기기 고유 바이너리(secure storage·vbmeta·env 백업 등)는
기기별 키/식별자를 담을 수 있어 올리지 않는다. **각자 본인 기기에서 백업해라.**
타사 도구(`emmc-tool.sh`, `unlock-bootloader.py`)는 재배포 대신
[chrislennon/A523-root](https://github.com/chrislennon/A523-root) 를 링크한다.

## 크레딧

- [chrislennon/A523-root](https://github.com/chrislennon/A523-root) — FEL eMMC 툴 / secure storage 언락
- [xboot/xfel](https://github.com/xboot/xfel) — Allwinner FEL 툴
- [TrebleDroid](https://github.com/TrebleDroid/treble_experimentations) — GSI
- [topjohnwu/Magisk](https://github.com/topjohnwu/Magisk) — 루트

## 라이선스

[MIT](LICENSE). 스크립트 한정. 따라 하다 생긴 일은 책임지지 않는다.
