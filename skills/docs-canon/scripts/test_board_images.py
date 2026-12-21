"""Synthetic screenshots and intercepted CLI requests. No login or provider traffic."""
import base64
import json
import os
from pathlib import Path
import struct
import unittest
from unittest.mock import patch
import zlib

import board_chat as chat
import board_images as images


def data_url(raw, mime="image/png"):
    return "data:" + mime + ";base64," + base64.b64encode(raw).decode("ascii")


def chunk(kind, body=b""):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def png(width=1, height=1, rows=b"\0\x80", extra=b"", color=0, compressed=None, interlace=0):
    header = struct.pack(">IIBBBBB", width, height, 8, color, 0, 0, interlace)
    data = zlib.compress(rows) if compressed is None else compressed
    return images.PNG + chunk(b"IHDR", header) + extra + chunk(b"IDAT", data) + chunk(b"IEND")


def segment(marker, body):
    return b"\xff" + bytes([marker]) + struct.pack(">H", len(body) + 2) + body


def jpeg(width=8, height=8, extra=b"", progressive=False, between=b""):
    # One grayscale 8x8 block. Two one-bit Huffman codes (DC zero and end of block).
    quant = segment(0xdb, b"\0" + b"\x01" * 64)
    frame = segment(0xc2 if progressive else 0xc0, struct.pack(">BHH", 8, height, width) + b"\1\1\x11\0")
    table = b"\1" + b"\0" * 16
    huffman = segment(0xc4, b"\0" + table + b"\x10" + table)
    if progressive:
        scan = (segment(0xda, b"\1\1\0\0\0\0") + b"\x7f" + between
                + segment(0xda, b"\1\1\0\1\x3f\0") + b"\x7f")
    else:
        scan = segment(0xda, b"\1\1\0\0\x3f\0") + b"\x3f"
    return images.JPEG + extra + quant + frame + huffman + scan + b"\xff\xd9"


class ScreenshotTests(unittest.TestCase):
    def test_only_exact_inline_base64_and_matching_binary(self):
        url = data_url(png())
        self.assertEqual(images.decode(url), png())
        self.assertEqual(images.decode(data_url(jpeg(), "image/jpeg")), jpeg())
        with patch("socket.socket", side_effect=AssertionError("Unexpected network access")):
            for bad in (None, True, [], {}, png(), "", "https://example.org/x.png", "http://169.254.169.254/",
                        "//localhost/x", "file:///x.png", r"\\host\image.png", "data:image/png,http://localhost",
                        "data:image/png;base64,http://localhost", "data:image/png;base64,", url + "=", url + "\n",
                        url[:24] + "%" + url[25:], url + "한", url.replace("png", "svg+xml"),
                        url.replace("png", "png;name=x"), data_url(jpeg()), data_url(png(), "image/jpeg"),
                        data_url(b"<svg/>"), data_url(b"GIF89a"), data_url(b"http://localhost")):
                with self.assertRaises(ValueError):
                    images.decode(bad)

    def test_limits_include_metadata_and_are_inclusive(self):
        def padded(n):
            return data_url(png(extra=chunk(b"tEXt", b"x" * (n - len(png()) - 12))))

        mib = 1024 * 1024
        one, two = padded(mib), padded(2 * mib)
        self.assertEqual(images.decode_many([two, two, one]), (png(),) * 3)
        self.assertEqual(images.decode_many([one] * 4), (png(),) * 4)
        for batch in ([two, two, one, data_url(png())], [data_url(png())] * 5, [padded(2 * mib + 1)]):
            with self.assertRaises(ValueError):
                images.decode_many(batch)

    def test_png_preserves_transparency_strips_untrusted_chunks(self):
        palette = chunk(b"PLTE", b"\xff\0\0") + chunk(b"tRNS", b"\x80")
        meta = b"".join(chunk(k, b"secret http://localhost") for k in
                        (b"eXIf", b"tEXt", b"zTXt", b"iTXt", b"iCCP", b"pHYs", b"prIV"))
        raw = png(color=3, rows=b"\0\0", extra=meta + palette)
        raw = raw[:-12] + meta + raw[-12:]
        self.assertEqual(images.decode(data_url(raw)), png(color=3, rows=b"\0\0", extra=palette))
        self.assertEqual(images.decode(data_url(png(interlace=1))), png(interlace=1))

    def test_png_invalid_structure_and_deflate_are_rejected(self):
        valid = png()
        for raw in (images.PNG, valid[:-1], valid + b"secret", valid + valid,
                    valid[:10] + b"\xff\xff" + valid[12:], valid[:-1] + b"\0",
                    png(0), png(1, 8001), png(4097, 4096), png(color=3), png(color=1),
                    png(extra=chunk(b"acTL")), png(extra=chunk(b"FAKE")), png(extra=valid[8:33]),
                    png(rows=b"\5\0"), png(rows=b"\0"), png(rows=bytes(100000)),
                    png(compressed=b"wrong"), png(compressed=zlib.compress(b"\0\0")[:-1]),
                    png(compressed=zlib.compress(b"\0\0") + b"trailing"),
                    png(compressed=zlib.compress(b"\0\0") * 2)):
            with self.assertRaises(ValueError):
                images.decode(data_url(raw))

    def test_png_multiple_idat_and_large_scanline_batches(self):
        stream = zlib.compress(bytes((2048 * 4 + 1) * 1024))
        split = png(2048, 1024, color=6, extra=chunk(b"IDAT", stream[:9]), compressed=stream[9:])
        self.assertEqual(images.decode(data_url(split)), split)
        broken = png(2048, 1024, color=6, extra=chunk(b"IDAT", stream[:9]) + chunk(b"tEXt"),
                     compressed=stream[9:])
        with self.assertRaises(ValueError):
            images.decode(data_url(broken))

    def test_jpeg_strips_metadata_before_between_and_after_scans(self):
        meta = b"".join(segment(m, b"private\xff\xd9http://localhost") for m in (*range(0xe0, 0xf0), 0xfe))
        for progressive in (False, True):
            raw = jpeg(extra=meta, between=meta, progressive=progressive)
            clean = images.decode(data_url(raw[:-2] + meta + raw[-2:], "image/jpeg"))
            self.assertEqual(clean, jpeg(progressive=progressive))
            self.assertEqual(images.checked([clean]), (("image/jpeg", clean),))

    def test_jpeg_requires_frame_tables_scans_and_exact_end(self):
        raw = jpeg()
        for bad in (images.JPEG, raw[:-1], raw + b"\0", raw + raw, raw[:-3] + raw[-2:],
                    jpeg(0), jpeg(height=8001), jpeg(4096, 4097), jpeg(extra=b"\xff\xe1\xff\xff"),
                    jpeg(extra=segment(0xc0, b"")), jpeg(extra=segment(0xdc, b"\0\1")),
                    raw.replace(b"\xff\xc0", b"\xff\xe0"), raw.replace(b"\xff\xc4", b"\xff\xe4"),
                    raw.replace(b"\xff\xdb", b"\xff\xeb"), raw.replace(b"\xff\xda", b"\xff\xea"),
                    raw[:-2] + b"\xff\xd0\x20" + raw[-2:], raw[:-2] + b"\xff\xe1\0\1" + raw[-2:]):
            with self.assertRaises(ValueError):
                images.decode(data_url(bad, "image/jpeg"))


class DeliveryTests(unittest.TestCase):
    prompt = '화면을 설명하세요.\n"quoted"'

    def setUp(self):
        self.files = (png(), jpeg())
        self.exe = patch.object(chat, "executable", return_value="mock")
        self.executable = self.exe.start()
        self.addCleanup(self.exe.stop)
        call = patch.object(chat, "run_call", side_effect=AssertionError("No CLI in tests"))
        self.call = call.start()
        self.addCleanup(call.stop)

    def test_routes_are_explicit(self):
        for vendor, models in chat.MODELS.items():
            for model in models:
                self.assertIs(images.supports(vendor, model), vendor in ("codex", "claude"))
        for route in (("codex", "opus"), ("claude", None), ("codex", []),
                      ("claude", "new"), ("agy", "default"), ("unknown", "default")):
            self.assertIs(images.supports(*route), False)

    def test_invalid_batch_or_route_fails_before_cli(self):
        big = png(1024, 1800, compressed=zlib.compress(bytes(1025 * 1800), level=0))
        for batch in (None, b"", "https://localhost", [data_url(png())], [bytearray(png())],
                      [png(extra=chunk(b"tEXt", b"hidden"))], [jpeg(extra=segment(0xe1, b"secret"))],
                      [b"\xff\xd8bad"], [png()] * 5, [big] * 3):
            with self.assertRaisesRegex(chat.Refused, "^image$"):
                chat.Turn("codex").run(self.prompt, images=batch)
        with self.assertRaisesRegex(chat.Refused, "^image$"):
            chat.Turn("claude").run(None, self.files)
        with self.assertRaisesRegex(chat.Refused, "^unsupported$"):
            chat.Turn("agy").run(self.prompt, self.files)
        self.executable.assert_not_called()
        self.call.assert_not_called()

    def test_rejected_status_never_writes_or_sends(self):
        def reject(job, cwd, args, payload="", authorize=False):
            self.assertTrue(authorize)
            self.assertFalse(payload)
            self.assertFalse(list(Path(cwd).iterdir()))
            self.assertNotIn(self.prompt, repr(args))
            raise chat.Refused("quota")

        self.call.side_effect = reject
        for vendor in ("codex", "claude"):
            with self.assertRaisesRegex(chat.Refused, "^quota$"):
                chat.Turn(vendor).run(self.prompt, self.files)
        self.assertEqual(self.call.call_count, 2)

    def test_codex_private_ordered_files_and_cleanup_on_all_exits(self):
        folders = []

        def observe(job, cwd, args, payload="", authorize=False):
            directory = Path(cwd)
            if authorize:
                self.assertEqual(args, ["app-server"])
                self.assertFalse(payload)
                self.assertFalse(list(directory.iterdir()))
                folders.append(directory)
                return
            self.assertEqual(directory, folders[-1])
            self.assertEqual(payload, self.prompt)
            self.assertEqual(args.count("--image"), 2)
            plain, _ = chat.request_args(job.vendor, self.prompt, job.model)
            self.assertEqual(args[:1] + args[5:], plain)
            for i, (raw, suffix) in enumerate(zip(self.files, (".png", ".jpg"))):
                self.assertEqual(args[1+2*i], "--image")
                path = directory / args[2+2*i]
                self.assertEqual(path.parent, directory)
                self.assertEqual(path.suffix, suffix)
                self.assertEqual(path.read_bytes(), raw)
                if os.name != "nt":
                    self.assertEqual(path.stat().st_mode & 0o077, 0)
            if outcome == "failed":
                raise chat.Refused("failed")
            if outcome == "cancelled":
                job.cancel()

        self.call.side_effect = observe
        for outcome in ("success", "failed", "cancelled"):
            turn = chat.Turn("codex", "gpt-6.2-sol")
            if outcome == "success":
                turn.run(self.prompt, self.files)
            else:
                with self.assertRaisesRegex(chat.Refused, "^" + outcome + "$"):
                    turn.run(self.prompt, self.files)
            self.assertFalse(folders[-1].exists())
        self.assertEqual(self.call.call_count, 6)

    def test_claude_single_stdin_event_no_image_files(self):
        def observe(job, cwd, args, payload="", authorize=False):
            self.assertFalse(list(Path(cwd).iterdir()))
            if authorize:
                self.assertEqual(args, ["auth", "status", "--json"])
                self.assertFalse(payload)
                return
            plain, _ = chat.request_args(job.vendor, self.prompt, job.model)
            self.assertEqual(args, [*plain, "--input-format", "stream-json"])
            self.assertEqual(payload.count("\n"), 1)
            self.assertTrue(payload.endswith("\n"))
            event = json.loads(payload)
            self.assertEqual(event["type"], "user")
            self.assertEqual(event["message"]["role"], "user")
            text, first, second = event["message"]["content"]
            self.assertEqual(text, {"type": "text", "text": self.prompt})
            for item, mime, raw in zip((first, second), ("image/png", "image/jpeg"), self.files):
                self.assertEqual(item["type"], "image")
                self.assertEqual(item["source"], {"type": "base64", "media_type": mime,
                                                  "data": base64.b64encode(raw).decode("ascii")})

        self.call.side_effect = observe
        chat.Turn("claude", "sonnet").run(self.prompt, images=list(self.files))
        self.assertEqual(self.call.call_count, 2)

    def test_plain_turns_keep_original_arguments_and_payload(self):
        def observe(job, cwd, args, payload="", authorize=False):
            if not authorize:
                self.assertEqual((args, payload), chat.request_args(job.vendor, self.prompt, job.model))
            self.assertFalse(list(Path(cwd).iterdir()))

        self.call.side_effect = observe
        for vendor in chat.VENDORS:
            chat.Turn(vendor).run(self.prompt)
        self.assertEqual(self.call.call_count, 2 * len(chat.VENDORS))


if __name__ == "__main__":
    unittest.main()
