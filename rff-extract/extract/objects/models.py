import struct
import sys
from dataclasses import dataclass
from pathlib import Path


_MODEL_HEADER = b"HXGB0001"
_SUPPORTED_DRAW_OPCODES = (0x90, 0x98, 0xA0)
_POSITION_ATTRIBUTE = 9
_NORMAL_ATTRIBUTE = 10
_TEX0_ATTRIBUTE = 13


@dataclass
class Model:
    name: str
    archive_offset: int
    chunk_size: int
    vertices: list
    normals: list
    texture_coordinates: list
    faces: list
    position_format: str
    batch_count: int

    def to_obj(self):
        lines = [
            f"# {self.name} | offset=0x{self.archive_offset:X} | "
            f"int16_pos={self.position_format == 'int16'} | "
            f"batches={self.batch_count}"
        ]

        for x, y, z in self.vertices:
            lines.append(f"v {x:.6f} {y:.6f} {z:.6f}")

        for u, v in self.texture_coordinates:
            lines.append(f"vt {u:.6f} {v:.6f}")

        for nx, ny, nz in self.normals:
            lines.append(f"vn {nx:.6f} {ny:.6f} {nz:.6f}")

        for (p0, n0, t0), (p1, n1, t1), (p2, n2, t2) in self.faces:
            lines.append(
                f"f {p0 + 1}/{t0 + 1}/{n0 + 1} "
                f"{p1 + 1}/{t1 + 1}/{n1 + 1} "
                f"{p2 + 1}/{t2 + 1}/{n2 + 1}"
            )

        return "\n".join(lines)

    def save_model(self, filename):
        file = Path(filename).with_suffix(".obj")
        file.write_text(self.to_obj())


def parse_gx_display_list(data, vertex_attributes):
    """Parse GX triangle, triangle-strip, and triangle-fan commands."""
    triangles = []
    offset = 0

    while offset < len(data):
        opcode = data[offset]
        offset += 1

        if opcode == 0x00:
            continue
        if opcode not in _SUPPORTED_DRAW_OPCODES or offset + 2 > len(data):
            break

        vertex_count = struct.unpack_from(">H", data, offset)[0]
        offset += 2
        vertices = []

        for _ in range(vertex_count):
            indices = {}
            for attribute, index_size in vertex_attributes:
                if offset + index_size > len(data):
                    offset = len(data)
                    break
                if index_size == 1:
                    index = data[offset]
                else:
                    index = struct.unpack_from(">H", data, offset)[0]
                indices[attribute] = index
                offset += index_size
            else:
                vertices.append(
                    (
                        indices[_POSITION_ATTRIBUTE],
                        indices[_NORMAL_ATTRIBUTE],
                        indices[_TEX0_ATTRIBUTE],
                    )
                )
                continue
            break

        if opcode == 0x90:
            for index in range(0, len(vertices) - 2, 3):
                triangles.append(tuple(vertices[index:index + 3]))
        elif opcode == 0x98:
            for index in range(len(vertices) - 2):
                v0, v1, v2 = vertices[index:index + 3]
                if len({v0[0], v1[0], v2[0]}) == 3:
                    if index % 2 == 0:
                        triangles.append((v0, v1, v2))
                    else:
                        triangles.append((v0, v2, v1))
        else:
            if not vertices:
                continue
            v0 = vertices[0]
            for index in range(1, len(vertices) - 1):
                v1, v2 = vertices[index:index + 2]
                if len({v0[0], v1[0], v2[0]}) == 3:
                    triangles.append((v0, v1, v2))

    return triangles


def _read_attribute_header(data, offset):
    count, quantization, mode, stride, attribute, _, next_offset = struct.unpack_from(
        ">IBBBBII", data, offset
    )
    shift = quantization & 0x0F
    return count, attribute, mode, stride, shift, next_offset


def _read_positions(data, model_offset, data_offset, count, stride, shift):
    scale = 1.0 / (1 << shift)
    vertices = []

    if stride == 6:
        format_string = ">hhh"
    elif stride == 3:
        format_string = ">bbb"
    else:
        raise ValueError(f"Unsupported position stride: {stride}")

    for index in range(count):
        values = struct.unpack_from(
            format_string,
            data,
            model_offset + data_offset + index * stride,
        )
        vertices.append(tuple(value * scale for value in values))

    return vertices


def _read_normals(data, model_offset, data_offset, count, stride, shift):
    if stride != 3:
        raise ValueError(f"Unsupported normal stride: {stride}")

    scale = 1.0 / (1 << shift)
    normals = []

    for index in range(count):
        values = struct.unpack_from(
            ">bbb",
            data,
            model_offset + data_offset + index * stride,
        )
        normals.append(tuple(value * scale for value in values))

    return normals


def _read_texture_coordinates(data, model_offset, data_offset, count, stride, shift):
    if stride != 4:
        raise ValueError(f"Unsupported texture-coordinate stride: {stride}")

    scale = 1.0 / (1 << shift)
    texture_coordinates = []

    for index in range(count):
        u, v = struct.unpack_from(
            ">HH",
            data,
            model_offset + data_offset + index * stride,
        )
        # GX textures use a top-left origin, while OBJ texture coordinates use
        # a bottom-left origin.
        texture_coordinates.append((u * scale, 1.0 - v * scale))

    return texture_coordinates


def _read_faces(
    data,
    model_offset,
    chunk_size,
    display_list_offset,
    batch_count,
    vertex_attributes,
):
    faces = []
    display_list_header = model_offset + display_list_offset
    model_end = model_offset + chunk_size

    for batch_index in range(batch_count):
        entry_offset = display_list_header + batch_index * 16
        relative_offset, size = struct.unpack_from(">II", data, entry_offset + 8)
        list_start = model_offset + relative_offset
        list_end = list_start + size

        if relative_offset > 0 and size > 0 and list_end <= model_end:
            faces.extend(
                parse_gx_display_list(
                    data[list_start:list_end], vertex_attributes
                )
            )

    return faces


def _read_model_name(data, model_offset, name_offset, name_record_size, model_index):
    record_offset = model_offset + name_offset + model_index * name_record_size
    return data[record_offset:record_offset + name_record_size].split(
        b"\x00", 1
    )[0].decode("ascii", errors="ignore")


def _parse_model(data, model_offset, descriptor_offset, name):
    chunk_size = struct.unpack_from(">I", data, model_offset + 0x30)[0]
    descriptor_address = model_offset + descriptor_offset
    batch_count = struct.unpack_from(">H", data, descriptor_address + 0x1C)[0] or 1
    display_list_offset = struct.unpack_from(">I", data, descriptor_address + 0x2C)[0]
    first_attribute_data_offset = struct.unpack_from(
        ">I", data, descriptor_address + 0x38
    )[0]
    attribute_count = data[descriptor_address + 0x19]
    attribute_offset = descriptor_address + 0x3C
    attributes = []
    data_offset = first_attribute_data_offset

    for attribute_index in range(attribute_count):
        count, attribute, mode, stride, shift, next_offset = (
            _read_attribute_header(data, attribute_offset + attribute_index * 0x10)
        )
        attributes.append(
            {
                "count": count,
                "attribute": attribute,
                "mode": mode,
                "stride": stride,
                "shift": shift,
                "data_offset": data_offset,
            }
        )
        data_offset = next_offset

    attributes_by_id = {
        attribute["attribute"]: attribute for attribute in attributes
    }
    position = attributes_by_id[_POSITION_ATTRIBUTE]
    normal = attributes_by_id[_NORMAL_ATTRIBUTE]
    texture = attributes_by_id[_TEX0_ATTRIBUTE]

    position_format = "int16" if position["stride"] == 6 else "int8"

    vertices = _read_positions(
        data,
        model_offset,
        position["data_offset"],
        position["count"],
        position["stride"],
        position["shift"],
    )
    normals = _read_normals(
        data,
        model_offset,
        normal["data_offset"],
        normal["count"],
        normal["stride"],
        normal["shift"],
    )
    texture_coordinates = _read_texture_coordinates(
        data,
        model_offset,
        texture["data_offset"],
        texture["count"],
        texture["stride"],
        texture["shift"],
    )
    vertex_attributes = [
        (attribute["attribute"], 2 if attribute["count"] > 256 else 1)
        for attribute in attributes
    ]
    faces = _read_faces(
        data,
        model_offset,
        chunk_size,
        display_list_offset,
        batch_count,
        vertex_attributes,
    )

    return Model(
        name=name,
        archive_offset=model_offset,
        chunk_size=chunk_size,
        vertices=vertices,
        normals=normals,
        texture_coordinates=texture_coordinates,
        faces=faces,
        position_format=position_format,
        batch_count=batch_count,
    )


def carve_models(data):
    """Extract every HXGB model from an archive byte string."""
    models = []
    search_offset = 0

    while True:
        model_offset = data.find(_MODEL_HEADER, search_offset)
        if model_offset == -1:
            break

        name_count = struct.unpack_from(">I", data, model_offset + 0x08)[0]
        name_offset = struct.unpack_from(">I", data, model_offset + 0x0C)[0]
        model_count = struct.unpack_from(">I", data, model_offset + 0x10)[0]
        descriptor_offset = struct.unpack_from(">I", data, model_offset + 0x14)[0]
        descriptor_stride = struct.unpack_from(">I", data, model_offset + 0x24)[0]
        chunk_size = struct.unpack_from(">I", data, model_offset + 0x30)[0]

        if name_count:
            name_record_size = (descriptor_offset - name_offset) // name_count
        else:
            name_record_size = 0

        for chunk_model_index in range(model_count):
            name = _read_model_name(
                data,
                model_offset,
                name_offset,
                name_record_size,
                chunk_model_index,
            )
            if not name:
                name = f"model_{len(models):03d}"

            models.append(
                _parse_model(
                    data,
                    model_offset,
                    descriptor_offset + chunk_model_index * descriptor_stride,
                    name,
                )
            )

        search_offset = model_offset + chunk_size

    return models

