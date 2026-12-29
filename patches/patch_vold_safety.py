#!/usr/bin/env python3
import os
import re
import sys


def patch_key_storage(vold_dir: str) -> None:
    ks_path = os.path.join(vold_dir, "KeyStorage.cpp")
    if not os.path.exists(ks_path):
        return
    src = open(ks_path, "r", encoding="utf-8").read()
    changed = False

    if "16201" not in src:
        anchor = "paramBuilder.Authorization(km::TAG_STORAGE_KEY);"
        if anchor in src:
            ice_snippet = (
                anchor + "\n"
                "    km::KeyParameter iceParam;\n"
                "    iceParam.tag = static_cast<km::Tag>((7 << 28) | 16201);\n"
                "    iceParam.value = km::KeyParameterValue::make<km::KeyParameterValue::boolValue>(true);\n"
                "    paramBuilder.push_back(iceParam);"
            )
            src = src.replace(anchor, ice_snippet, 1)
            changed = True

    guard_marker = "/* RO_KEYBLOB_GUARD */"
    if guard_marker not in src:
        pattern = r"(\bif\s*\(\s*!opHandle\.getUpgradedBlob\(\)\s*\)\s*return\s+opHandle\s*;)"
        replacement = (
            r"\1\n"
            f"    {guard_marker}\n"
            r'    LOG(WARNING) << "Skipping keyblob writeback in recovery.";\n'
            r"    return opHandle;"
        )
        new_src, count = re.subn(pattern, replacement, src, count=1)
        if count == 1:
            src = new_src
            changed = True

    if changed:
        open(ks_path, "w", encoding="utf-8").write(src)
        print(f"[PATCH] Updated {ks_path}")


def patch_manual_decrypt_guard(rec_dir: str) -> None:
    part_cpp = os.path.join(rec_dir, "partition.cpp")
    if not os.path.exists(part_cpp):
        return
    src = open(part_cpp, "r", encoding="utf-8").read()
    marker = "/* MANUAL_DECRYPT_ONLY_GUARD */"
    if marker in src:
        return
    anchor = 'void TWPartition::SetupDataPartition(bool display_error) {\n  if (mount_point_ != "/data") return;\n\n#ifdef TW_INCLUDE_CRYPTO'
    if anchor in src:
        guard = (
            anchor + "\n"
            f"  {marker}\n"
            '  if (android::base::GetProperty("twrp.c8850.allow_decrypt", "0") != "1") {\n'
            "    can_be_encrypted_ = true;\n"
            "    is_encrypted_ = true;\n"
            "    is_decrypted_ = false;\n"
            "    DataManager::SetValue(TW_IS_ENCRYPTED, 1);\n"
            "    if (datamedia) SetupDataMedia();\n"
            '    LOGINFO("Deferring /data mount until manual prep-storage trigger.\\n");\n'
            "    return;\n"
            "  }"
        )
        src = src.replace(anchor, guard, 1)
        open(part_cpp, "w", encoding="utf-8").write(src)
        print(f"[PATCH] Installed manual decrypt guard in {part_cpp}")


def main() -> int:
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    # NOTE: Do NOT inject `soong_namespace {}` into external/lptools, external/se_omapi, or
    # external/libmicrohttpd! In TWRP-Test twrp-16.0 they intentionally reside in the root
    # Soong namespace so bootable/recovery/Android.bp can depend on them directly.
    patch_key_storage(os.path.join(root, "system", "vold"))
    patch_manual_decrypt_guard(os.path.join(root, "bootable", "recovery"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
