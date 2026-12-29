LOCAL_PATH := $(call my-dir)

include $(CLEAR_VARS)
LOCAL_MODULE := c8850_ramdisk_init
LOCAL_MODULE_TAGS := optional
LOCAL_MODULE_CLASS := ETC
LOCAL_MODULE_PATH := $(TARGET_RECOVERY_ROOT_OUT)
LOCAL_POST_INSTALL_CMD := \
    mkdir -p $(TARGET_RECOVERY_ROOT_OUT)/system $(TARGET_RECOVERY_ROOT_OUT)/vendor/etc $(TARGET_RECOVERY_ROOT_OUT)/system/etc $(TARGET_RECOVERY_ROOT_OUT)/mnt/vendor/persist $(TARGET_RECOVERY_ROOT_OUT)/vendor/firmware_mnt $(TARGET_RECOVERY_ROOT_OUT)/vendor/htee-system; \
    ln -sf /vendor $(TARGET_RECOVERY_ROOT_OUT)/system/vendor; \
    ln -sf /init.recovery.qcom.rc $(TARGET_RECOVERY_ROOT_OUT)/init.recovery.canoe.rc; \
    if [ -f $(TARGET_RECOVERY_ROOT_OUT)/vendor/etc/group ]; then \
        cat $(TARGET_RECOVERY_ROOT_OUT)/vendor/etc/group >> $(TARGET_RECOVERY_ROOT_OUT)/system/etc/group 2>/dev/null || true; \
    fi; \
    chmod 0755 $(TARGET_RECOVERY_ROOT_OUT)/system/bin/init-panel.sh $(TARGET_RECOVERY_ROOT_OUT)/system/bin/prep-storage.sh 2>/dev/null || true;
include $(BUILD_PHONY_PACKAGE)
