#!/system/bin/sh
LOG="/tmp/panel-init.log"
echo "[panel-init] $(date)" > "$LOG"

[ -L /system/vendor ] || [ -d /system/vendor ] || ln -sf /vendor /system/vendor
mkdir -p /vendor/log/thplog /odm/etc/firmware/ts

if [ ! -d /sys/module/thp ] && [ -f /lib/modules/modules.load.recovery ]; then
    while read -r mod; do
        [ -n "$mod" ] || continue
        modname="${mod##*/}"
        modprobe -d /lib/modules "$modname" >> "$LOG" 2>&1 || insmod "/lib/modules/$modname" >> "$LOG" 2>&1
    done < /lib/modules/modules.load.recovery
fi

for i in 1 2 3 4 5 6 7 8 9 10; do
    if [ -e /dev/input_mt_wrapper ] || [ -d /sys/touchscreen ]; then
        break
    fi
    usleep 500000 2>/dev/null || sleep 1
done

setprop odm.thp.service_enable 1
start aptouch
setprop twrp.modules.loaded true
exit 0
