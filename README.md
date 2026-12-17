# 미라클탭 V10 (Allwinner A523) 부트로더 언락 · GSI · 루트

> **English summary** — How to boot an unsigned GSI and root a Miracle Tab V10
> (`miracle_tap_10`, Allwinner **A523**, `sun55iw3p1`) from a Windows PC using only **FEL**.
> On this device every `fastboot oem unlock` variant returns OKAY but does nothing, so the guide
> unlocks via **secure storage** (sector 12288) and patches **vendor_boot** in three places
> (fastbootd lock check, AVB flags in the first-stage fstab, the `product` line) while keeping the
> **stock vbmeta** — disabling AVB on this locked bootloader gives a RED "device corrupt" screen.
> Tested with the TrebleDroid Android 13 vanilla GSI and Magisk. Offsets and sector numbers are from
> one firmware build; re-derive them on your own device with the scripts in [`scripts/`](scripts/).
> The rest of this document is in Korean.

미라클탭 V10 (모델 `miracle_tap_10`, Allwinner **A523**, `sun55iw3p1`) 에
**순정 안드로이드 GSI** 를 올리고 **Magisk 루트**까지 적용하는 과정을 정리한 문서입니다.
전 과정을 **Windows PC + FEL** 만으로 진행했으며, 커스텀 리커버리나 공식 언락 툴은 사용하지 않았습니다.

이 기기는 `fastboot oem unlock` 계열 명령이 모두 **동작하지 않습니다**(OKAY만 반환하고 실제로는 언락되지 않음).
그래서 표준 언락 경로가 막혀 있어, **secure storage 직접 언락 + vendor_boot 바이너리 패치**로 우회했습니다.
아래는 실제로 부팅에 성공한 절차입니다.

---

## ⚠️ 시작하기 전에

- **되돌릴 수 없는 작업이 포함됩니다.** 순정 롬을 덮어쓰는 단계가 있고, 이 기기의 **공장 펌웨어는
  온라인에 공개되어 있지 않습니다.** 순정 system 을 지우면 **복구가 불가능**합니다.
  진행 전에 `super`/`system` 파티션까지 모두 백업해 두지 않으면 순정으로 되돌릴 수 없습니다.
- **반드시 본인 기기의 값으로 직접 확인하세요.** 여기 적힌 오프셋(`0xa4d1c` 등)·섹터 번호·파티션
  크기는 **제 기기의 특정 펌웨어 빌드 기준값**입니다. 빌드가 다르면 값도 달라지므로,
  제공한 스크립트로 **본인 바이너리에서 다시 찾아** 사용하시기 바랍니다.
- **AVB(vbmeta)는 끄지 마세요.** 잠긴 기기에서 `vbmeta flags=0x3`(verity/verification disable)로 끄면
  **RED "device corrupt" 화면이 뜨며 부팅이 거부됩니다.** vbmeta 는 **순정 그대로** 두어야 합니다.
- **벽돌이 되지는 않습니다.** A523 은 **FEL(BROM)** 으로 항상 복구할 수 있습니다. USB로 FEL 진입만
  되면 어떤 상태에서도 다시 쓸 수 있습니다. 단, "순정 복원"이 아니라 "내 이미지 재기록"입니다.
- 모든 작업은 **본인 책임** 하에 진행해 주세요. 이 문서는 제 기기에서 성공한 기록이며,
  다른 기기에서의 동작을 보장하지 않습니다.

---

## 준비물

| 항목 | 비고 |
|---|---|
| Windows PC | 전 과정을 Windows에서 진행 |
| 상태 좋은 USB 케이블 | 불량 케이블은 FEL/fastboot 연결을 자주 끊습니다. PC 뒷면 포트 직결을 권장합니다 |
| [xfel](https://github.com/xboot/xfel) v1.4.0+ | FEL로 eMMC 읽기/쓰기 |
| [Zadig](https://zadig.akeo.ie/) | FEL/fastboot 장치에 WinUSB 드라이버 설치 |
| [platform-tools](https://developer.android.com/tools/releases/platform-tools) | `adb` / `fastboot` |
| [chrislennon/A523-root](https://github.com/chrislennon/A523-root) | `tools/emmc-tool.sh`, `unlock-bootloader.py` (secure storage 언락) |
| Python 3.10+ | `pip install lz4 pyelftools capstone` |
| arm-none-eabi-gcc | `fel-emmc.bin` 빌드용 (A523-root에 포함) |
| GSI 이미지 | **TrebleDroid vanilla** (아래 설명) |

### USB 모드(VID:PID)와 드라이버

| 모드 | ID | 진입 방법 | 드라이버 |
|---|---|---|---|
| BROM **FEL** | `1F3A:EFE8` | 완전 종료 후 **볼륨(−)** 을 누른 채 USB 연결 (화면이 꺼진 상태) | Zadig → WinUSB |
| U-Boot **fastboot** | `1F3A:1010` | FEL에서 전환 / BCB | WinUSB + 레지스트리 GUID* |

\* fastboot 장치가 인식되지 않으면, 해당 장치의 레지스트리에
`DeviceInterfaceGUIDs = {F72FE0D4-CBCB-407D-8814-9ED673D0DD6B}` 를 추가한 뒤 `pnputil /restart-device` 를 실행하세요.

---

## 핵심 원리

1. **vbmeta 는 순정(flags 0) 그대로 둡니다.** AVB를 끄는 순간 잠긴 부트로더가 변조로 판단해 RED 화면을 띄웁니다.
2. **secure storage 를 언락**(섹터 12288: `device_unlock=unlock`,
   `fastboot_status_flag=unlocked`)하면, U-Boot 가 변조된 vendor_boot 를
   **경고만 하고 계속 진행**(green 상태를 유지한 채 부팅)합니다.
3. **vendor_boot 를 세 군데 패치**해서 미서명 GSI가 1차 마운트를 통과하도록 만듭니다.
4. GSI 는 **TrebleDroid** 를 사용합니다. 구글 순정 GSI는 1차 마운트 단계에서 멈춥니다.

---

## 단계별 진행

### 1. FEL 진입 + 드라이버
완전 종료 후 볼륨(−)을 누른 채 USB를 연결합니다. Zadig에서 `1F3A:EFE8` 장치에 WinUSB를 설치한 뒤,
`xfel version` 으로 연결을 확인합니다.

### 2. 백업 (⚠️ 반드시 진행)
순정으로 돌아갈 수 있는 유일한 수단입니다. 최소한 아래 파티션은 FEL로 읽어 두세요.
```
secure_storage · vbmeta_a · vbmeta_system_a · vbmeta_vendor_a
init_boot_a · vendor_boot_a · dtbo_a · misc · (가능하면) super 전체
```
파티션 레이아웃은 `emmc-tool.sh gpt` 로 확인합니다. (제 기기 기준: `init_boot_a`=섹터 599040,
`vendor_boot_a`=467968, `super`=631808, `vbmeta_a`=8004608, `misc`=7971840, 슬롯 `_a`.
**본인 기기에서 다시 확인하시기 바랍니다.**)

### 3. secure storage 언락
[A523-root](https://github.com/chrislennon/A523-root) 의 `unlock-bootloader.py` 로
secure storage(섹터 12288)에 `device_unlock=unlock` / `fastboot_status_flag=unlocked` 를 기록합니다.
`dump`/`verify` 로 먼저 읽어 확인한 뒤 `write` 를 실행하세요.
이렇게 하면 U-Boot 가 변조된 vendor_boot 를 green 상태를 유지한 채 받아들입니다.

### 4. vendor_boot 패치 (3가지)
순정 `vendor_boot_a` 를 추출해 램디스크를 풀고 아래 세 곳을 수정합니다.

1. **fastbootd 의 `GetDeviceLocked`** → 항상 unlocked 를 반환하도록 패치.
   `system/bin/fastbootd`(ELF) 에서 잠금 체크 함수의 8바이트를
   `mov w0,#0; ret` (`00 00 80 52  C0 03 5F D6`) 로 바꿉니다.
   위치는 [`scripts/find_fastbootd_offsets.py`](scripts/find_fastbootd_offsets.py) 로 xref를 추출한 뒤
   주변을 디스어셈블해 확인합니다. (제 빌드에서는 파일 오프셋 **0xa4d1c**.)
2. **1차 마운트 fstab 의 AVB 제거.**
   `first_stage_ramdisk/fstab.sun55iw3p1` 에서 `system` 두 줄의
   `,avb=vbmeta,avb_keys=/avb` 를 삭제합니다.
3. **product 줄 제거.** `product_a` 를 사용하지 않는다면(대부분의 GSI가 그렇습니다)
   fstab 의 `product /product ...` 줄을 삭제합니다. 남겨 두면 1차 마운트가 멈춰 로고에서 정지합니다.

패치한 램디스크를 다시 묶는 작업은
[`scripts/repack_vendor_boot.py`](scripts/repack_vendor_boot.py) 가 처리합니다
(이 U-Boot는 lz4 'legacy' 8MB 청크 압축을 사용해 일반 mkbootimg로는 처리되지 않습니다).
완성된 이미지를 fastbootd 에서 `flash vendor_boot` 로 기록합니다.

### 5. GSI 플래시
- **TrebleDroid vanilla** 이미지를 받습니다:
  [TrebleDroid/treble_experimentations](https://github.com/TrebleDroid/treble_experimentations)
  의 `system-td-arm64-ab-vanilla.img.xz` (구형 커널 기기용 수정 포함).
  **구글 순정 `aosp_arm64` GSI는 1차 마운트에서 멈추므로 사용하지 마세요.**
  저사양 기기라 **Android 13** 이 14보다 쾌적합니다.
- `system_a` 를 GSI 크기에 맞게 리사이즈한 뒤 `system_a` 를 플래시하고,
  `userdata`/`metadata` 를 erase 합니다. (fastbootd에서 진행)
- init_boot 는 순정 그대로 두어도 되고(루트는 다음 단계), vbmeta 3종은 **순정 그대로** 유지합니다.

부팅되면 `sys.boot_completed=1`, `ro.boot.verifiedbootstate=green` 을 확인합니다.

### 6. Magisk 루트 (선택)
`init_boot_a` 를 `magiskboot` 로 패치해 다시 플래시합니다.
[Magisk](https://github.com/topjohnwu/Magisk) APK를 설치한 뒤 `boot_patch.sh` 로 init_boot 를 패치하고,
fastbootd 에서 `flash init_boot` 로 기록한 다음 `/data/adb/magisk/` 에 바이너리를 배치합니다.
userdebug GSI라 `adb root` 도 사용할 수 있습니다.

### 7. 성능 튜닝 (선택)
저사양 기기라 체감이 큰 항목들입니다. CPU governor `performance` + `scaling_min=max` 고정,
GPU devfreq `performance`, 전역 애니메이션 off(`settings put global *_animation_scale 0`),
`vm.swappiness=20`. 부팅 시 자동 적용은 Magisk `post-fs-data.d`/`service.d` 스크립트로 구성합니다.
(이 GSI는 init이 가끔 Magisk 데몬을 종료시켜 약 25%의 부팅에서는 스크립트가 실행되지 않지만,
커널 기본값이 performance라 그 경우에도 속도는 유지됩니다.)

---

## 복구 / 응급 상황

- **FEL로 복구:** 어떤 상태에서도 볼륨(−)+USB로 FEL에 진입해 백업 이미지를 다시 기록할 수 있습니다.
  (순정 백업이 있어야 "순정"으로 복원됩니다. system 이미지는 온라인에 없습니다.)
- **FEL → fastbootd:** `misc`(BCB)에 `command="boot-recovery"` +
  `recovery="recovery\n--fastboot"` 를 기록하고 `xfel reset` 을 실행합니다.
- **BCB 초기화:** 백업해 둔 순정 `misc.img` 를 플래시합니다.
- **USB 연결이 계속 끊긴다면** 케이블부터 교체해 보세요. 대부분 케이블 문제입니다.

---

## 저장소 구성

```
scripts/
  repack_vendor_boot.py        vendor_boot 램디스크 재패킹(lz4 legacy) + product 줄 제거
  find_fastbootd_offsets.py    fastbootd에서 잠금 체크 코드 위치(xref) 탐색
```

**포함하지 않은 항목:** 기기 고유 바이너리(secure storage·vbmeta·env 백업 등)는 기기별 키·식별자를
담을 수 있어 올리지 않았습니다. **각자 본인 기기에서 백업하시기 바랍니다.**
타사 도구(`emmc-tool.sh`, `unlock-bootloader.py`)는 재배포 대신
[chrislennon/A523-root](https://github.com/chrislennon/A523-root) 를 링크로 안내합니다.

## 크레딧

- [chrislennon/A523-root](https://github.com/chrislennon/A523-root) — FEL eMMC 툴 / secure storage 언락
- [xboot/xfel](https://github.com/xboot/xfel) — Allwinner FEL 툴
- [TrebleDroid](https://github.com/TrebleDroid/treble_experimentations) — GSI
- [topjohnwu/Magisk](https://github.com/topjohnwu/Magisk) — 루트

## 라이선스

[MIT](LICENSE) (스크립트 한정). 이 문서를 따라 진행하다 발생한 문제에 대해서는 책임지지 않습니다.
