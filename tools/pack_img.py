#!/usr/bin/env python3
import argparse
import hashlib
import os
import struct
import sys

PARTITION_SIZE = 67108864
PAGE_SIZE = 4096
BASE_HASH_IMAGE_SIZE = 37154816
TARGET_OS_VERSION_RAW = 0x200001A7
EXPECTED_PK_PREFIX = "5b9526439c0af9c81489f6d6"


def align_up(val: int, align: int = PAGE_SIZE) -> int:
    return ((val + align - 1) // align) * align


def decode_os_version(os_ver: int) -> tuple[str, str]:
    if os_ver == 0:
        return "0.0.0", "0000-00"
    ver = os_ver >> 11
    patch = os_ver & 0x7FF
    a, b, c = (ver >> 14) & 0x7F, (ver >> 7) & 0x7F, ver & 0x7F
    yr, mo = 2000 + (patch >> 4), patch & 0xF
    return f"{a}.{b}.{c}", f"{yr:04d}-{mo:02d}"


def parse_boot_hdr_v4(data: bytes) -> dict:
    if len(data) < PAGE_SIZE:
        raise ValueError(f"Image too small ({len(data)} < {PAGE_SIZE})")
    if data[:8] != b"ANDROID!":
        raise ValueError(f"Invalid magic: {data[:8]!r}")
    kernel_sz, ramdisk_sz, os_ver, hdr_sz = struct.unpack("<4I", data[8:24])
    hdr_ver, = struct.unpack("<I", data[40:44])
    cmdline = data[44 : 44 + 1536].split(b"\x00", 1)[0].decode("ascii", "replace")
    sig_sz, = struct.unpack("<I", data[44 + 1536 : 48 + 1536])
    os_str, patch_str = decode_os_version(os_ver)
    return {
        "kernel_size": kernel_sz,
        "ramdisk_size": ramdisk_sz,
        "os_version_raw": os_ver,
        "os_version": os_str,
        "os_patch": patch_str,
        "header_size": hdr_sz,
        "header_version": hdr_ver,
        "cmdline": cmdline,
        "signature_size": sig_sz,
    }


def verify_avb0_blob(avb0: bytes) -> dict:
    if len(avb0) < 256 or avb0[:4] != b"AVB0":
        raise ValueError("Invalid AVB0 block")
    ver_maj, ver_min = struct.unpack(">II", avb0[4:12])
    auth_sz, _ = struct.unpack(">QQ", avb0[12:28])
    algo_type, = struct.unpack(">I", avb0[28:32])
    desc_off, desc_sz = struct.unpack(">QQ", avb0[32:48])
    pk_off, pk_sz = struct.unpack(">QQ", avb0[64:80])
    aux_base = 256 + auth_sz
    pk_bytes = avb0[aux_base + pk_off : aux_base + pk_off + pk_sz]
    pk_sha256 = hashlib.sha256(pk_bytes).hexdigest() if pk_sz else ""

    hash_img_sz = None
    hash_part_name = None
    pos = aux_base + desc_off
    end = pos + desc_sz
    while pos + 16 <= end:
        tag, nbf = struct.unpack(">QQ", avb0[pos : pos + 16])
        body = avb0[pos + 16 : pos + 16 + nbf]
        if tag == 2:
            img_sz, _, plen, _, _, _ = struct.unpack(">Q32sIIII", body[:56])
            hash_img_sz = img_sz
            hash_part_name = body[116 : 116 + plen].decode("utf-8", "replace")
        pos += 16 + nbf

    return {
        "version": f"{ver_maj}.{ver_min}",
        "algo_type": algo_type,
        "pk_sha256": pk_sha256,
        "hash_image_size": hash_img_sz,
        "hash_partition_name": hash_part_name,
        "blob_size": len(avb0),
    }


def inspect_image(path: str) -> int:
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        hdr = parse_boot_hdr_v4(f.read(PAGE_SIZE))
        f.seek(PAGE_SIZE)
        rd_magic = f.read(4)
        footer_info = None
        avb0_info = None
        if size >= 64:
            f.seek(-64, os.SEEK_END)
            ft = f.read(64)
            if ft[:4] == b"AVBf":
                f_maj, f_min, orig_sz, vb_off, vb_sz = struct.unpack(">IIQQQ", ft[4:36])
                footer_info = {
                    "version": f"{f_maj}.{f_min}",
                    "original_image_size": orig_sz,
                    "vbmeta_offset": vb_off,
                    "vbmeta_size": vb_sz,
                }
                if vb_off + vb_sz <= size:
                    f.seek(vb_off)
                    avb0_info = verify_avb0_blob(f.read(vb_sz))

    sha256 = hashlib.sha256(open(path, "rb").read()).hexdigest()
    print(f"File: {path} ({size:,} B / {size/(1024*1024):.2f} MiB) sha256={sha256}")
    print(f"Hdr : v{hdr['header_version']} ksz={hdr['kernel_size']} rdsz={hdr['ramdisk_size']:,} os={hdr['os_version']}/{hdr['os_patch']} rd={rd_magic.hex()}")
    if footer_info and avb0_info:
        pk_ok = avb0_info["pk_sha256"].startswith(EXPECTED_PK_PREFIX)
        len_ok = footer_info["original_image_size"] >= (avb0_info["hash_image_size"] or 0)
        print(f"AVBf: v{footer_info['version']} off=0x{footer_info['vbmeta_offset']:x} sz={footer_info['vbmeta_size']} pk_ok={pk_ok} len_ok={len_ok}")
    else:
        print("AVBf: none")

    if size > PARTITION_SIZE or hdr["header_version"] != 4 or hdr["kernel_size"] != 0 or hdr["ramdisk_size"] == 0:
        return 1
    return 0


def build_image(in_path: str, out_path: str, mode: str, avb0_path: str | None, fix_os_ver: bool) -> int:
    in_data = open(in_path, "rb").read()
    hdr = parse_boot_hdr_v4(in_data[:PAGE_SIZE])
    if hdr["header_version"] != 4 or hdr["kernel_size"] != 0:
        raise ValueError("Invalid header version or non-zero kernel_size")

    payload_end = PAGE_SIZE + hdr["ramdisk_size"]
    header_page = bytearray(in_data[:PAGE_SIZE])
    if fix_os_ver and hdr["os_version_raw"] != TARGET_OS_VERSION_RAW:
        struct.pack_into("<I", header_page, 16, TARGET_OS_VERSION_RAW)
    struct.pack_into("<I", header_page, 44 + 1536, 0)

    payload = bytes(header_page) + in_data[PAGE_SIZE:payload_end]
    payload_aligned = align_up(len(payload), PAGE_SIZE)

    if mode == "strip":
        if payload_aligned > PARTITION_SIZE:
            raise ValueError("Payload exceeds 64MiB")
        out_buf = bytearray(PARTITION_SIZE)
        out_buf[: len(payload)] = payload
    elif mode == "graft":
        if not avb0_path or not os.path.exists(avb0_path):
            raise FileNotFoundError(f"Missing meta block: {avb0_path}")
        avb0 = open(avb0_path, "rb").read()
        avb0_meta = verify_avb0_blob(avb0)
        if not avb0_meta["pk_sha256"].startswith(EXPECTED_PK_PREFIX):
            raise ValueError("Key mismatch")

        min_orig_sz = avb0_meta["hash_image_size"] or BASE_HASH_IMAGE_SIZE
        vbmeta_offset = max(payload_aligned, align_up(min_orig_sz, PAGE_SIZE))
        if vbmeta_offset + len(avb0) + 64 > PARTITION_SIZE:
            raise ValueError("Ramdisk exceeds 64MiB budget")

        footer = b"AVBf" + struct.pack(">IIQQQ", 1, 0, vbmeta_offset, vbmeta_offset, len(avb0)) + (b"\x00" * 28)
        out_buf = bytearray(PARTITION_SIZE)
        out_buf[: len(payload)] = payload
        out_buf[vbmeta_offset : vbmeta_offset + len(avb0)] = avb0
        out_buf[PARTITION_SIZE - 64 : PARTITION_SIZE] = footer
    else:
        raise ValueError(f"Unknown mode: {mode}")

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    open(out_path, "wb").write(out_buf)
    return inspect_image(out_path)


def extract_avb0(src_path: str, out_path: str) -> int:
    with open(src_path, "rb") as f:
        f.seek(-64, os.SEEK_END)
        ft = f.read(64)
        if ft[:4] != b"AVBf":
            raise ValueError("Missing footer")
        _, _, _, vb_off, vb_sz = struct.unpack(">IIQQQ", ft[4:36])
        f.seek(vb_off)
        avb0 = f.read(vb_sz)
    verify_avb0_blob(avb0)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    open(out_path, "wb").write(avb0)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ext = sub.add_parser("extract-avb0")
    p_ext.add_argument("-i", "--input", required=True)
    p_ext.add_argument("-o", "--output", required=True)

    p_gr = sub.add_parser("graft")
    p_gr.add_argument("-i", "--input", required=True)
    p_gr.add_argument("-a", "--avb0", required=True)
    p_gr.add_argument("-o", "--output", required=True)
    p_gr.add_argument("--fix-os-version", action="store_true", default=True)

    p_st = sub.add_parser("strip")
    p_st.add_argument("-i", "--input", required=True)
    p_st.add_argument("-o", "--output", required=True)
    p_st.add_argument("--fix-os-version", action="store_true", default=True)

    p_in = sub.add_parser("inspect")
    p_in.add_argument("image")

    args = ap.parse_args()
    if args.cmd == "extract-avb0":
        return extract_avb0(args.input, args.output)
    if args.cmd == "graft":
        return build_image(args.input, args.output, "graft", args.avb0, args.fix_os_version)
    if args.cmd == "strip":
        return build_image(args.input, args.output, "strip", None, args.fix_os_version)
    if args.cmd == "inspect":
        return inspect_image(args.image)
    return 1


if __name__ == "__main__":
    sys.exit(main())
