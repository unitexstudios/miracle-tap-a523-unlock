# Miracle Tab V10 (Allwinner A523) — Bootloader Unlock · GSI · Root

**English** | [한국어](README.ko.md)

How to run a **stock Android GSI** with **Magisk root** on the Miracle Tab V10 (미라클탭 V10, model
`miracle_tap_10`, Allwinner **A523**, `sun55iw3p1`).
Everything was done from a **Windows PC over FEL**. No custom recovery and no official unlock tool were used.

On this device every `fastboot oem unlock` variant **does nothing** (it returns OKAY but the device stays locked).
Since the standard unlock path is closed, this guide works around it by
**unlocking secure storage directly and binary-patching vendor_boot**.
The steps below are the ones that actually booted.

---

## ⚠️ Before you start

- **Some steps cannot be undone.** One step overwrites the stock ROM, and the **factory firmware for this
  device is not available online.** Once the stock system is erased it **cannot be recovered**.
  Unless you back up everything, including the `super`/`system` partitions, you cannot go back to stock.
- **Verify every value on your own device.** The offsets (`0xa4d1c` etc.), sector numbers and partition sizes
  written here are **from one specific firmware build on my device**. They change between builds, so
  **re-derive them from your own binaries** with the scripts provided.
- **Do not disable AVB (vbmeta).** On a locked device, `vbmeta flags=0x3` (verity/verification disabled)
  gives a **RED "device corrupt" screen and the device refuses to boot.** vbmeta must stay **stock**.
- **You will not brick it.** The A523 can always be recovered through **FEL (BROM)**. As long as you can
  enter FEL over USB, you can rewrite the eMMC from any state. Note that this means "write my images
  again", not "restore stock".
- You do all of this **at your own risk**. This document records what worked on my device and does not
  guarantee anything on another one.

---

## What you need

| Item | Notes |
|---|---|
| Windows PC | The whole process was done on Windows |
| A good USB cable | A bad cable drops the FEL/fastboot connection often. Use a rear port on the PC directly |
| [xfel](https://github.com/xboot/xfel) v1.4.0+ | Reads/writes the eMMC over FEL |
| [Zadig](https://zadig.akeo.ie/) | Installs the WinUSB driver for the FEL/fastboot devices |
| [platform-tools](https://developer.android.com/tools/releases/platform-tools) | `adb` / `fastboot` |
| [chrislennon/A523-root](https://github.com/chrislennon/A523-root) | `tools/emmc-tool.sh`, `unlock-bootloader.py` (secure storage unlock) |
| Python 3.10+ | `pip install lz4 pyelftools capstone` |
| arm-none-eabi-gcc | Builds `fel-emmc.bin` (included in A523-root) |
| GSI image | **TrebleDroid vanilla** (see below) |

### USB modes (VID:PID) and drivers

| Mode | ID | How to enter | Driver |
|---|---|---|---|
| BROM **FEL** | `1F3A:EFE8` | Power off completely, then hold **Volume (−)** while plugging in USB (screen stays off) | Zadig → WinUSB |
| U-Boot **fastboot** | `1F3A:1010` | Switch from FEL / BCB | WinUSB + registry GUID* |

\* If the fastboot device is not recognized, add
`DeviceInterfaceGUIDs = {F72FE0D4-CBCB-407D-8814-9ED673D0DD6B}` to that device's registry key and run `pnputil /restart-device`.

---

## How it works

1. **vbmeta stays stock (flags 0).** The moment AVB is disabled, the locked bootloader treats it as tampering and shows the RED screen.
2. **Unlocking secure storage** (sector 12288: `device_unlock=unlock`,
   `fastboot_status_flag=unlocked`) makes U-Boot **only warn and continue** when it sees a modified
   vendor_boot (it boots and stays in the green state).
3. **vendor_boot is patched in three places** so that an unsigned GSI gets through first-stage mount.
4. The GSI is **TrebleDroid**. Google's own GSI hangs at first-stage mount.

---

## Step by step

### 1. Enter FEL + driver
Power off completely, then hold Volume (−) while plugging in USB. In Zadig, install WinUSB for the
`1F3A:EFE8` device, then check the connection with `xfel version`.

### 2. Back up (⚠️ do not skip)
This is the only way back to stock. Read at least these partitions over FEL:
```
secure_storage · vbmeta_a · vbmeta_system_a · vbmeta_vendor_a
init_boot_a · vendor_boot_a · dtbo_a · misc · (if possible) all of super
```
Check the partition layout with `emmc-tool.sh gpt`. (On my device: `init_boot_a` = sector 599040,
`vendor_boot_a` = 467968, `super` = 631808, `vbmeta_a` = 8004608, `misc` = 7971840, slot `_a`.
**Check again on your own device.**)

### 3. Unlock secure storage
Use `unlock-bootloader.py` from [A523-root](https://github.com/chrislennon/A523-root) to write
`device_unlock=unlock` / `fastboot_status_flag=unlocked` to secure storage (sector 12288).
Read it first with `dump`/`verify`, then run `write`.
After this, U-Boot accepts a modified vendor_boot and stays in the green state.

### 4. Patch vendor_boot (3 changes)
Extract the stock `vendor_boot_a`, unpack the ramdisk and change these three things.

1. **`GetDeviceLocked` in fastbootd** → patch it to always return unlocked.
   In `system/bin/fastbootd` (ELF), replace 8 bytes of the lock-check function with
   `mov w0,#0; ret` (`00 00 80 52  C0 03 5F D6`).
   Find the location by dumping xrefs with [`scripts/find_fastbootd_offsets.py`](scripts/find_fastbootd_offsets.py)
   and disassembling around them. (On my build: file offset **0xa4d1c**.)
2. **Remove AVB from the first-stage fstab.**
   In `first_stage_ramdisk/fstab.sun55iw3p1`, delete `,avb=vbmeta,avb_keys=/avb` from the two `system` lines.
3. **Remove the product line.** If you do not use `product_a` (most GSIs do not), delete the
   `product /product ...` line from the fstab. If it stays, first-stage mount hangs and the device stops at the logo.

Repacking the patched ramdisk is handled by
[`scripts/repack_vendor_boot.py`](scripts/repack_vendor_boot.py)
(this U-Boot uses lz4 "legacy" compression in 8 MB chunks, which the usual mkbootimg cannot handle).
Write the finished image from fastbootd with `flash vendor_boot`.

### 5. Flash the GSI
- Download a **TrebleDroid vanilla** image:
  `system-td-arm64-ab-vanilla.img.xz` from
  [TrebleDroid/treble_experimentations](https://github.com/TrebleDroid/treble_experimentations)
  (it includes fixes for devices with older kernels).
  **Do not use Google's `aosp_arm64` GSI. It hangs at first-stage mount.**
  This is a low-end device, so **Android 13** runs more smoothly than 14.
- Resize `system_a` to fit the GSI, flash `system_a`, then erase `userdata`/`metadata`. (All from fastbootd.)
- init_boot can stay stock (root comes in the next step), and all three vbmeta partitions stay **stock**.

Once it boots, check `sys.boot_completed=1` and `ro.boot.verifiedbootstate=green`.

### 6. Magisk root (optional)
Patch `init_boot_a` with `magiskboot` and flash it back.
Install the [Magisk](https://github.com/topjohnwu/Magisk) APK, patch init_boot with `boot_patch.sh`,
write it from fastbootd with `flash init_boot`, then place the binaries in `/data/adb/magisk/`.
Because the GSI is a userdebug build, `adb root` works as well.

### 7. Performance tuning (optional)
These make a noticeable difference on this low-end device: CPU governor `performance` with
`scaling_min=max`, GPU devfreq `performance`, global animations off
(`settings put global *_animation_scale 0`), and `vm.swappiness=20`.
Apply them at boot with Magisk `post-fs-data.d`/`service.d` scripts.
(On this GSI, init sometimes kills the Magisk daemon, so the scripts do not run on about 25% of boots.
The kernel default governor is already performance, so the speed holds in that case too.)

---

## Recovery / emergencies

- **Recover over FEL:** from any state, enter FEL with Volume (−) + USB and write your backup images again.
  (You only get "stock" back if you have a stock backup. The system image is not available online.)
- **FEL → fastbootd:** write `command="boot-recovery"` +
  `recovery="recovery\n--fastboot"` to `misc` (BCB), then run `xfel reset`.
- **Reset the BCB:** flash the stock `misc.img` you backed up.
- **If the USB connection keeps dropping,** replace the cable first. It is the cable most of the time.

---

## Repository layout

```
scripts/
  repack_vendor_boot.py        Repacks the vendor_boot ramdisk (lz4 legacy) and removes the product line
  find_fastbootd_offsets.py    Finds where the lock-check code is in fastbootd (xrefs)
```

**Not included:** device-specific binaries (secure storage, vbmeta, env backups and so on) can contain
per-device keys and identifiers, so they are not published here. **Back them up from your own device.**
Third-party tools (`emmc-tool.sh`, `unlock-bootloader.py`) are not redistributed; see
[chrislennon/A523-root](https://github.com/chrislennon/A523-root).

## Credits

- [chrislennon/A523-root](https://github.com/chrislennon/A523-root) — FEL eMMC tool / secure storage unlock
- [xboot/xfel](https://github.com/xboot/xfel) — Allwinner FEL tool
- [TrebleDroid](https://github.com/TrebleDroid/treble_experimentations) — GSI
- [topjohnwu/Magisk](https://github.com/topjohnwu/Magisk) — root

## License

[MIT](LICENSE) (scripts only). No responsibility is taken for any problem that results from following this document.
