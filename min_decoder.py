import argparse
import base64
import re
import sys
import zlib
from datetime import datetime
from pathlib import Path

from reedsolo import RSCodec


BASE36_PATTERN = re.compile(r"^[0-9a-z]+$")
BASE64_PAYLOAD_V2 = b"AT2"
LOWERCASE_PAYLOAD_V1 = 1
LOWERCASE_PAYLOAD_V2 = 2
LOWERCASE_FLAG_ENHANCED = 1
BASE64_FLAG_ENHANCED = 1
LEGACY_NSYM_CANDIDATES = [10] + [value for value in range(1, 256) if value != 10]
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent / "decoded_output"

if hasattr(sys, "set_int_max_str_digits"):
    sys.set_int_max_str_digits(0)


def base36_to_bytes(encoded_text):
    compact = "".join(encoded_text.split()).lower()
    if not compact:
        raise ValueError("输入内容不能为空")
    if compact == "0":
        return b""
    try:
        value = int(compact, 36)
    except ValueError as exc:
        raise ValueError("小写模式内容非法，仅允许 0-9 和 a-z") from exc
    byte_length = max(1, (value.bit_length() + 7) // 8)
    return value.to_bytes(byte_length, byteorder="big")


def decode_plain_text(raw_bytes):
    try:
        return raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("解码后的内容不是有效的 UTF-8 文本") from exc


def decode_lowercase_payload(encoded_text):
    payload = base36_to_bytes(encoded_text)
    if len(payload) < 5:
        raise ValueError("小写模式数据长度不足")

    version = payload[0]
    if version == LOWERCASE_PAYLOAD_V1:
        raw_length = int.from_bytes(payload[1:5], byteorder="big")
        compressed = payload[5:]
    elif version == LOWERCASE_PAYLOAD_V2:
        if len(payload) < 8:
            raise ValueError("小写模式增强数据长度不足")
        flags = payload[1]
        n_sym = int.from_bytes(payload[2:4], byteorder="big")
        raw_length = int.from_bytes(payload[4:8], byteorder="big")
        compressed = payload[8:]
        if flags & LOWERCASE_FLAG_ENHANCED:
            try:
                compressed = RSCodec(n_sym).decode(compressed)[0]
            except Exception as exc:
                raise ValueError("小写模式增强解码失败") from exc
    else:
        raise ValueError("小写模式数据头非法")

    try:
        decoded = zlib.decompress(compressed)
    except zlib.error as exc:
        raise ValueError("小写模式压缩数据损坏") from exc
    if len(decoded) != raw_length:
        raise ValueError("小写模式数据长度校验失败")
    return decode_plain_text(decoded)


def decode_wrapped_base64(raw_bytes):
    if len(raw_bytes) < 10 or not raw_bytes.startswith(BASE64_PAYLOAD_V2):
        raise ValueError("不是当前版本的默认模式负载")

    flags = raw_bytes[3]
    n_sym = int.from_bytes(raw_bytes[4:6], byteorder="big")
    raw_length = int.from_bytes(raw_bytes[6:10], byteorder="big")
    payload = raw_bytes[10:]

    if flags & BASE64_FLAG_ENHANCED:
        try:
            payload = RSCodec(n_sym).decode(payload)[0]
        except Exception as exc:
            raise ValueError("默认模式增强解码失败") from exc

    try:
        decoded = zlib.decompress(payload)
    except zlib.error as exc:
        raise ValueError("默认模式压缩数据损坏") from exc
    if len(decoded) != raw_length:
        raise ValueError("默认模式数据长度校验失败")
    return decode_plain_text(decoded)


def decode_legacy_enhanced_base64(raw_bytes):
    last_error = None
    for n_sym in LEGACY_NSYM_CANDIDATES:
        try:
            compressed = RSCodec(n_sym).decode(raw_bytes)[0]
            return decode_plain_text(zlib.decompress(compressed))
        except Exception as exc:
            last_error = exc
    raise ValueError("旧版增强模式解码失败") from last_error


def decode_base64_payload(encoded_text):
    raw_bytes = base64.b64decode("".join(encoded_text.split()), validate=True)
    if raw_bytes.startswith(BASE64_PAYLOAD_V2):
        return decode_wrapped_base64(raw_bytes)
    try:
        return decode_plain_text(raw_bytes)
    except ValueError:
        return decode_legacy_enhanced_base64(raw_bytes)


def decode_payload(encoded_text):
    compact = "".join(encoded_text.split())
    if not compact:
        raise ValueError("输入内容不能为空")

    if BASE36_PATTERN.fullmatch(compact):
        try:
            return decode_lowercase_payload(compact)
        except Exception:
            return decode_base64_payload(compact)
    return decode_base64_payload(compact)


def build_output_path(decoded_text, output_dir):
    output_root = Path(output_dir)
    output_root.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    preview = "".join(decoded_text.strip().split())[:20] or "decoded"
    safe_preview = "".join(char if char not in '<>:"/\\|?*' else "_" for char in preview)
    return output_root / f"{timestamp}_{safe_preview}.txt"


def decode_file(input_file, output_dir):
    input_path = Path(input_file)
    encoded_text = input_path.read_text(encoding="utf-8-sig")
    decoded_text = decode_payload(encoded_text)
    output_path = build_output_path(decoded_text, output_dir)
    output_path.write_text(decoded_text, encoding="utf-8")
    return output_path


def main():
    parser = argparse.ArgumentParser(description="独立最小解码脚本：读取 txt，自动解码并保存结果。")
    parser.add_argument("input_file", help="待解码的 txt 文件")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR), help="输出目录")
    args = parser.parse_args()

    output_path = decode_file(args.input_file, args.output_dir)
    print(f"解码完成，结果已保存到: {output_path}")


if __name__ == "__main__":
    main()
