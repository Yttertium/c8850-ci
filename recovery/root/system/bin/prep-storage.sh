#!/system/bin/sh
LOG="/tmp/prep-storage.log"
echo "[prep-storage] $(date)" > "$LOG"

SLOT=$(getprop ro.boot.slot_suffix)
[ -n "$SLOT" ] || SLOT="_a"

if [ ! -b "/dev/block/mapper/vendor${SLOT}" ]; then
    snapshotctl map >> "$LOG" 2>&1 || true
fi

mkdir -p /mnt/stock_vendor /mnt/stock_odm /mnt/stock_vdlkm

mount_ro_fs() {
    src="$1"
    dst="$2"
    if mountpoint -q "$dst" 2>/dev/null; then
        return 0
    fi
    if [ -b "$src" ]; then
        mount -t erofs -o ro "$src" "$dst" >> "$LOG" 2>&1 || mount -t ext4 -o ro "$src" "$dst" >> "$LOG" 2>&1
    fi
}

mount_ro_fs "/dev/block/mapper/vendor${SLOT}" /mnt/stock_vendor
mount_ro_fs "/dev/block/mapper/odm${SLOT}" /mnt/stock_odm
mount_ro_fs "/dev/block/mapper/vendor_dlkm${SLOT}" /mnt/stock_vdlkm

MODDIR="/mnt/stock_vdlkm/lib/modules"
if [ -d "$MODDIR" ]; then
    for ko in qrng_dlkm.ko qce50_dlkm.ko qcrypto-msm_dlkm.ko smcinvoke_dlkm.ko qseecom_proxy.ko spcom.ko spss_utils.ko tzdriver_qcom.ko; do
        if [ -f "$MODDIR/$ko" ]; then
            insmod "$MODDIR/$ko" >> "$LOG" 2>&1 || modprobe -d "$MODDIR" "${ko%.ko}" >> "$LOG" 2>&1 || true
        fi
    done
fi

graft_tree() {
    src_dir="$1"
    dst_dir="$2"
    [ -d "$src_dir" ] || return 0
    mkdir -p "$dst_dir"
    for item in "$src_dir"/*; do
        [ -e "$item" ] || continue
        base="${item##*/}"
        if [ -d "$item" ]; then
            graft_tree "$item" "$dst_dir/$base"
        elif [ ! -e "$dst_dir/$base" ]; then
            ln -s "$item" "$dst_dir/$base" 2>/dev/null || true
        fi
    done
}

graft_tree /mnt/stock_vendor/bin /vendor/bin
graft_tree /mnt/stock_vendor/lib64 /vendor/lib64
graft_tree /mnt/stock_vendor/etc/vintf /vendor/etc/vintf
graft_tree /mnt/stock_vendor/etc/avf /vendor/etc/avf
graft_tree /mnt/stock_vendor/etc/ssg /vendor/etc/ssg
[ -f /mnt/stock_vendor/etc/qcvm_config.json ] && ln -sf /mnt/stock_vendor/etc/qcvm_config.json /vendor/etc/qcvm_config.json

graft_tree /mnt/stock_odm/etc /odm/etc
graft_tree /mnt/stock_odm/lib64 /odm/lib64

mkdir -p /mnt/vendor/persist /persist /vendor/htee-system /lib/firmware
if ! mountpoint -q /mnt/vendor/persist 2>/dev/null; then
    mount -t ext4 -o ro,noatime,nosuid,nodev /dev/block/bootdevice/by-name/persist /mnt/vendor/persist >> "$LOG" 2>&1 || true
fi
if ! mountpoint -q /vendor/htee-system 2>/dev/null; then
    mount -t ext4 -o ro,noatime,nosuid,nodev "/dev/block/bootdevice/by-name/vm-htee${SLOT}" /vendor/htee-system >> "$LOG" 2>&1 || true
fi
cp -af /vendor/htee-system/trustedvm/boot/oemvm.* /lib/firmware/ >> "$LOG" 2>&1 || true

setprop vendor.gatekeeper.is_security_level_spu 0
if command -v resetprop >/dev/null 2>&1; then
    resetprop ro.build.version.security_patch 2026-07-01
    resetprop ro.vendor.build.security_patch 2026-07-01
fi
start servicemanager 2>/dev/null || true
start hwservicemanager 2>/dev/null || true
start vndservicemanager 2>/dev/null || true

for svc in vendor.qseecomd vendor.minkdaemon vendor.avf_qcvm vendor.teecd vendor.libteec-aidl vendor.keymint vendor.secretkeeper vendor.gatekeeper_default vendor.security-hal; do
    start "$svc" >> "$LOG" 2>&1 || true
done

sleep 2
setprop twrp.c8850.allow_decrypt 1
setprop twrp.c8850.prepdecrypt.done 1
exit 0
