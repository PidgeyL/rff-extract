import io
import struct

from extract.extract_iso          import extract_file, inspect_iso
from extract.rff_struct_constants import get_dat_structure
from constants import GAME_IDS

HEADER_SIZE = 56
ENTRY_HEADER_SIZE = 16


def extract_entries(iso):
    dat_struct = get_dat_structure(iso)
    region = GAME_IDS.get(inspect_iso(iso)['game_id'])
    if not region:
        raise ValueError("Not a valid Rune Factory Frontier game!")
    match region[0]:
        case "JP" | "US":
            file = "RUNEFACTORY"
        case "EU":
            file = "RUNEFACTORY_EN"
    bin_data = extract_file(iso, file+".bin")
    dat_data = extract_file(iso, file+".dat")

    with io.BytesIO(bin_data) as index_file:
        header = index_file.read(HEADER_SIZE)
        if len(header) != HEADER_SIZE or header[:4] != b"NLCM":
            raise ValueError(f"{bin_path} is not a valid RUNEFACTORY.bin file")

        entry_count = struct.unpack_from(">I", header, 12)[0]

        with io.BytesIO(dat_data) as data_file:
            data_file.seek(0, 2)
            data_size = data_file.tell()

            for index in range(entry_count):
                entry_header = index_file.read(ENTRY_HEADER_SIZE)
                if len(entry_header) != ENTRY_HEADER_SIZE:
                    raise ValueError(f"RUNEFACTORY.bin ends before entry {index}")

                size, offset = struct.unpack(">I4xI4x", entry_header)
                if offset + size > data_size:
                    raise ValueError(
                        f"Entry {index} extends beyond RUNEFACTORY.dat "
                        f"(offset={offset}, size={size})"
                    )

                data_file.seek(offset)
                yield dat_struct.get(index), data_file.read(size)
