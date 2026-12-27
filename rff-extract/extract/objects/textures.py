import io
import struct

from pathlib import Path
from PIL     import Image

_TEXTURE_HEADER = bytes.fromhex("48 58 54 42 30 30 30 31 00 00 00 20 00 00 00 01")


def decode_cmpr_block(block):
    def rgb565(value):
        r = (value >> 11) & 0x1F
        g = (value >> 5) & 0x3F
        b = value & 0x1F

        return (
            (r << 3) | (r >> 2),
            (g << 2) | (g >> 4),
            (b << 3) | (b >> 2),
        )

    c0 = int.from_bytes(block[0:2], "big")
    c1 = int.from_bytes(block[2:4], "big")

    color0 = rgb565(c0)
    color1 = rgb565(c1)

    if c0 > c1:
        color2 = tuple((2*a + b) // 3 for a, b in zip(color0, color1))
        color3 = tuple((a + 2*b) // 3 for a, b in zip(color0, color1))
        colors = [color0, color1, color2, color3]
    else:
        color2 = tuple((a + b) // 2 for a, b in zip(color0, color1))
        colors = [color0, color1, color2, (0, 0, 0, 0)]

    pixels = []

    for y in range(4):
        selectors = block[4 + y]

        for x in range(4):
            index = (selectors >> (6 - 2*x)) & 3
            color = colors[index]

            if index == 3 and c0 <= c1:
                pixels.append((0, 0, 0, 0))
            else:
                pixels.append((*color, 255))

    return pixels


def decode_gx_cmpr(data, width, height):
    image = Image.new("RGBA", (width, height))
    pixels = image.load()

    offset = 0

    # GX CMPR: 8x8 tiles containing four 4x4 blocks.
    for ty in range(0, height, 8):
        for tx in range(0, width, 8):

            # Block order: top-left, top-right,
            #              bottom-left, bottom-right.
            for by in range(2):
                for bx in range(2):
                    block = data[offset:offset + 8]
                    offset += 8

                    decoded = decode_cmpr_block(block)

                    for py in range(4):
                        for px in range(4):
                            x = tx + bx * 4 + px
                            y = ty + by * 4 + py

                            if x < width and y < height:
                                pixels[x, y] = decoded[py * 4 + px]

    return image


class Item():
    def __init__(self, bytestring, offset=None):
        self.raw = bytestring
        self._offset = offset
        self._name   = None

    @property
    def name(self):
        if self._name:
            return self._name
        return self.raw[32:48].split(b"\x00")[0].decode()

    @name.setter
    def name(self, value):
        self._name = value

    def extract_texture(self):
        data_offset = struct.unpack_from(">I", self.raw, 0x40)[0]
        width, height = struct.unpack_from(">HH", self.raw, 0x48)
        data_size = struct.unpack_from(">I", self.raw, 0x4C)[0]

        texture = self.raw[data_offset:data_offset + data_size]

        return {
            "width": width,
            "height": height,
            "offset": data_offset,
            "size": data_size,
            "data": texture,
        }

    def extract_image(self):
        data = self.extract_texture()
        img  = decode_gx_cmpr(data['data'], data['width'], data['height'])
        return img

    def save_image(self, filename):
        file = Path(filename).with_suffix(".png")
        try:
            img = self.extract_image()
        except:
            print(f"WARNING: Failed to extract image ({self.name})")
        try:
            img.verify()
            img.save(file)
        except:
            print(f"WARNING: Invalid image ({self.name})")

    def is_valid(self):
        try:
            img = self.extract_image()
            img.verify()
            return True
        except Exception as e:
            return False


def carve_textures(data):
    items = []
    with io.BytesIO(data) as f:
        offset   = 0
        item_raw = b""
        while chunk := f.read(16):
            if chunk == _TEXTURE_HEADER:
                if item_raw.startswith(_TEXTURE_HEADER):
                    items.append(Item(item_raw, offset))
                item_raw = b""
            item_raw += chunk
        items.append(Item(item_raw, offset))
    return items
